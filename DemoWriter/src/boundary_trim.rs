//! Checkpoint string-table/entity state reconstruction for exact-boundary demo trimming.

use super::*;
use std::borrow::Cow;

fn extract_demo_packet_data<'a>(raw: &'a [u8]) -> Result<Cow<'a, [u8]>> {
    if raw.is_empty() {
        return Ok(Cow::Borrowed(&[]));
    }
    // `CDemoPacket.data` is protobuf field 3, wire type 2 (`(3 << 3) | 2 == 0x1a`).
    if raw[0] == 0x1a {
        let mut len: usize = 0;
        let mut shift = 0u32;
        let mut pos = 1usize;
        while pos < raw.len() && shift < 35 {
            let b = raw[pos];
            pos += 1;
            len |= ((b & 0x7f) as usize) << shift;
            if b & 0x80 == 0 {
                if pos.checked_add(len) == Some(raw.len()) {
                    return Ok(Cow::Borrowed(&raw[pos..]));
                }
                break;
            }
            shift += 7;
        }
    }
    let packet = CDemoPacket::decode(raw)?;
    Ok(Cow::Owned(
        packet.data.map(|b| b.to_vec()).unwrap_or_default(),
    ))
}

enum CheckpointScanEvent {
    StringTables(CDemoStringTables),
    FullPacket {
        frame_index: usize,
        snapshot: Option<CDemoStringTables>,
    },
    TableMessage(NetMessage),
    StatefulMessage(NetMessage),
}

pub(super) fn payload_into<'a>(
    demo: &'a [u8],
    frame: &FrameRef,
    decoder: &mut snap::raw::Decoder,
    buf: &'a mut Vec<u8>,
) -> Result<&'a [u8]> {
    let raw = frame.payload(demo);
    if !frame.compressed {
        return Ok(raw);
    }
    let len = snap::raw::decompress_len(raw)?;
    if buf.len() < len {
        buf.resize(len, 0);
    }
    let actual = decoder.decompress(raw, &mut buf[..len])?;
    Ok(&buf[..actual])
}

#[derive(Clone, Default)]
pub(crate) struct TableFormat {
    pub(super) name: Option<String>,
    pub(super) flags: Option<i32>,
    pub(super) user_data_fixed_size: bool,
    pub(super) user_data_size_bits: i32,
    pub(super) using_varint_bitcounts: bool,
}

#[derive(Clone, Default)]
pub(crate) struct Tables {
    pub(super) formats: Vec<TableFormat>,
    pub(crate) snapshot: CDemoStringTables,
}

impl Tables {
    pub(crate) fn overlay(&mut self, tables: CDemoStringTables) {
        for table in tables.tables {
            if let Some(old) = self
                .snapshot
                .tables
                .iter_mut()
                .find(|t| t.table_name == table.table_name)
            {
                *old = table;
            } else {
                self.snapshot.tables.push(table);
            }
        }
    }

    pub(crate) fn message(&mut self, message: &NetMessage) -> Result<bool> {
        if message.msg_type == 51 {
            self.formats.clear();
            self.snapshot.tables.clear();
            return Ok(true);
        }
        let (format_idx, data_owned, count) = match message.msg_type {
            44 => {
                let format =
                    csgoproto::CsvcMsgCreateStringTable::decode(message.payload.as_slice())?;
                self.formats.push(TableFormat {
                    name: format.name.clone(),
                    flags: format.flags,
                    user_data_fixed_size: format.user_data_fixed_size(),
                    user_data_size_bits: format.user_data_size_bits(),
                    using_varint_bitcounts: format.using_varint_bitcounts(),
                });
                let data = if format.data_compressed() {
                    snap::raw::Decoder::new().decompress_vec(format.string_data())?
                } else {
                    format.string_data().to_vec()
                };
                let count = format.num_entries();
                (self.formats.len() - 1, data, count)
            }
            45 => {
                let update =
                    csgoproto::CsvcMsgUpdateStringTable::decode(message.payload.as_slice())?;
                let id = update.table_id() as usize;
                anyhow::ensure!(id < self.formats.len(), "unknown string-table update id");
                (
                    id,
                    update.string_data().to_vec(),
                    update.num_changed_entries(),
                )
            }
            _ => return Ok(false),
        };
        let format = &self.formats[format_idx];
        let format_name = format.name.as_deref().unwrap_or("");
        let affects_baseline = format_name == "instancebaseline";
        if !self
            .snapshot
            .tables
            .iter()
            .any(|t| t.table_name() == format_name)
        {
            self.snapshot
                .tables
                .push(csgoproto::c_demo_string_tables::TableT {
                    table_name: format.name.clone(),
                    table_flags: format.flags,
                    ..Default::default()
                });
        }
        let table = self
            .snapshot
            .tables
            .iter_mut()
            .find(|t| t.table_name() == format_name)
            .unwrap();
        let mut reader = Bitreader::new(&data_owned);
        let mut index = -1i32;
        let mut history: Vec<String> = Vec::new();
        for _ in 0..count {
            index = if reader.read_boolean()? {
                index
                    .checked_add(1)
                    .context("string-table index overflow")?
            } else {
                reader
                    .read_varint()?
                    .checked_add(1)
                    .context("string-table index overflow")? as i32
            };
            ensure!(
                (0..1_000_000).contains(&index),
                "invalid string-table index"
            );
            if table.items.len() <= index as usize {
                table
                    .items
                    .resize_with(index as usize + 1, Default::default);
            }
            let item = &mut table.items[index as usize];
            if reader.read_boolean()? {
                let key = if reader.read_boolean()? {
                    let pos = reader.read_nbits(5)? as usize;
                    let len = reader.read_nbits(5)? as usize;
                    let prefix = history
                        .get(pos)
                        .and_then(|s| s.get(..len))
                        .context("invalid string-table key history")?;
                    format!("{}{}", prefix, reader.read_string()?)
                } else {
                    reader.read_string()?
                };
                if history.len() == 32 {
                    history.remove(0);
                }
                history.push(key.clone());
                item.str = Some(key);
            }
            if reader.read_boolean()? {
                let mut compressed = false;
                let bits = if format.user_data_fixed_size {
                    format.user_data_size_bits as u32
                } else {
                    if format.flags.unwrap_or(0) & 1 != 0 {
                        compressed = reader.read_boolean()?;
                    }
                    (if format.using_varint_bitcounts {
                        reader.read_u_bit_var()?
                    } else {
                        reader.read_nbits(17)?
                    }) * 8
                };
                let whole = (bits / 8) as usize;
                let rem = bits % 8;
                let mut value = if whole > 0 {
                    reader.read_n_bytes(whole)?
                } else {
                    Vec::with_capacity(usize::from(rem != 0))
                };
                if rem != 0 {
                    value.push(reader.read_nbits(rem)? as u8);
                }
                if compressed {
                    value = snap::raw::Decoder::new().decompress_vec(&value)?;
                }
                item.data = Some(value.into());
            }
        }
        Ok(affects_baseline)
    }
}

fn push_pb_bytes_field(out: &mut Vec<u8>, tag_byte: u8, payload: &[u8]) {
    out.push(tag_byte);
    let mut len = payload.len();
    while len >= 0x80 {
        out.push(((len & 0x7f) as u8) | 0x80);
        len >>= 7;
    }
    out.push(len as u8);
    out.extend_from_slice(payload);
}

fn encode_full_packet_bytes(string_tables_bytes: &[u8], init_packet: &CDemoPacket) -> Vec<u8> {
    let packet_bytes = init_packet.encode_to_vec();
    let mut out = Vec::with_capacity(string_tables_bytes.len() + packet_bytes.len() + 16);
    push_pb_bytes_field(&mut out, 0x0a, string_tables_bytes);
    push_pb_bytes_field(&mut out, 0x12, &packet_bytes);
    out
}

pub(crate) struct CheckpointSnapshot {
    pub(super) tables: Tables,
    pub(super) stateful_len: usize,
    pub(super) encoded_tables: std::sync::OnceLock<Vec<u8>>,
    pub(super) decoded_baselines:
        std::sync::OnceLock<ahash::AHashMap<u32, BTreeMap<SmallPath, Bits>>>,
}

impl CheckpointSnapshot {
    fn new(tables: Tables, stateful_len: usize) -> Self {
        Self {
            tables,
            stateful_len,
            encoded_tables: std::sync::OnceLock::new(),
            decoded_baselines: std::sync::OnceLock::new(),
        }
    }

    fn decoded_class_baselines(
        &self,
        classes: &[Class],
        qf: &QfMapper,
        huf: &[(u8, u8)],
    ) -> ahash::AHashMap<u32, BTreeMap<SmallPath, Bits>> {
        self.decoded_baselines
            .get_or_init(|| {
                let mut decoded = ahash::AHashMap::new();
                let mut paths_buf = Vec::new();
                for table in &self.tables.snapshot.tables {
                    if table.table_name() == "instancebaseline" {
                        decoded.clear();
                        for item in &table.items {
                            let Ok(class_id) = item.str().parse::<u32>() else {
                                continue;
                            };
                            let Some(class) = classes.get(class_id as usize) else {
                                continue;
                            };
                            let data = item.data();
                            if data.is_empty() {
                                continue;
                            }
                            let mut baseline_entity = Entity {
                                class: class_id,
                                serial: 0,
                                unknown: 0,
                                values: BTreeMap::new(),
                            };
                            if update_with_paths(
                                &mut Bitreader::new(data),
                                data,
                                &mut baseline_entity,
                                &class.serializer,
                                qf,
                                huf,
                                &mut paths_buf,
                            )
                            .is_ok()
                            {
                                decoded.insert(class_id, baseline_entity.values);
                            }
                        }
                    }
                }
                decoded
            })
            .clone()
    }
}

pub struct BoundaryBuilder {
    pub(super) classes: Vec<Class>,
    pub(super) qf: QfMapper,
    pub(super) huf: &'static [(u8, u8)],
    pub(super) stateful: Vec<NetMessage>,
    pub(super) checkpoints: BTreeMap<usize, CheckpointSnapshot>,
}

pub enum PreparedBoundary {
    PassThrough {
        plan: plan::TrimPlan,
    },
    Synthesized {
        plan: plan::TrimPlan,
        effective_checkpoint_tick: i32,
        string_tables_bytes: Vec<u8>,
        patched_startup_packets: Vec<(usize, Vec<u8>)>,
        pre_start_anim_frames: Vec<usize>,
        full_packet_bytes: Vec<u8>,
        command_init_bytes: Vec<u8>,
        patched_first_live_packet: Option<(usize, bool, u32, Vec<u8>)>,
        body_last_tick: i32,
        playback_frames: usize,
    },
}

impl PreparedBoundary {
    pub fn plan(&self) -> &plan::TrimPlan {
        match self {
            Self::PassThrough { plan } | Self::Synthesized { plan, .. } => plan,
        }
    }

    pub fn checkpoint_tick(&self) -> i32 {
        match self {
            Self::PassThrough { plan } => plan.checkpoint_tick,
            Self::Synthesized {
                effective_checkpoint_tick,
                ..
            } => *effective_checkpoint_tick,
        }
    }

    pub fn body_last_tick(&self) -> i32 {
        match self {
            Self::PassThrough { plan } => plan.body_last_tick,
            Self::Synthesized { body_last_tick, .. } => *body_last_tick,
        }
    }

    pub fn packet_frames(&self) -> usize {
        match self {
            Self::PassThrough { plan } => plan.packet_frames,
            Self::Synthesized {
                playback_frames, ..
            } => *playback_frames,
        }
    }
}

impl BoundaryBuilder {
    /// Schema-only `BoundaryBuilder` (classes + field quality filters + Huffman table) without
    /// scanning packet streams for checkpoint snapshots. Used by scan/edit paths that do not call
    /// [`BoundaryBuilder::prepare`].
    pub(crate) fn new_schema_only(demo: &[u8]) -> Result<Self> {
        let huf = crate::rounds::shared_huffman_table().as_slice();
        let settings = ParserInputs {
            real_name_to_og_name: Default::default(),
            wanted_players: vec![],
            wanted_player_props: vec![],
            wanted_other_props: vec![],
            wanted_prop_states: Default::default(),
            wanted_ticks: vec![],
            wanted_events: vec![],
            parse_ents: true,
            parse_projectiles: false,
            parse_grenades: false,
            parse_weapons: false,
            vector_props_as_lists: false,
            only_header: false,
            only_convars: false,
            huffman_lookup_table: crate::rounds::shared_huffman_table(),
            order_by_steamid: false,
            list_props: false,
            fallback_bytes: None,
        };
        let mut first = FirstPassParser::new(&settings);
        first.anim_context = parser::first_pass::anim_context::AnimContextCapture::new(false);
        let schema = first.parse_demo(demo, true)?;
        Ok(Self {
            classes: schema.cls_by_id.to_vec(),
            qf: schema.qfmap.clone(),
            huf,
            stateful: Vec::new(),
            checkpoints: BTreeMap::new(),
        })
    }

    pub fn new(demo: &[u8], idx: &index::DemoIndex) -> Result<Self> {
        Self::new_for_checkpoints(demo, idx, None)
    }

    pub fn new_for_checkpoints(
        demo: &[u8],
        idx: &index::DemoIndex,
        needed: Option<&BTreeSet<usize>>,
    ) -> Result<Self> {
        let builder = Self::new_schema_only(demo)?;
        Self::new_for_checkpoints_with_schema(builder, demo, idx, needed)
    }

    pub(crate) fn new_for_checkpoints_with_schema(
        mut builder: Self,
        demo: &[u8],
        idx: &index::DemoIndex,
        needed: Option<&BTreeSet<usize>>,
    ) -> Result<Self> {
        if matches!(needed, Some(set) if set.is_empty()) {
            return Ok(builder);
        }
        let max_frame = needed
            .and_then(|set| set.last().copied())
            .unwrap_or(usize::MAX);
        let first_full = *idx
            .full_packets
            .first()
            .context("source has no checkpoint")?;
        let scan_end = idx.frames.len().min(max_frame.saturating_add(1));
        let scan_frames = &idx.frames[..scan_end];
        let mut tables = Tables::default();
        let mut checkpoints = BTreeMap::new();
        let mut stateful = Vec::new();
        if scan_frames.len() >= 1024 {
            use rayon::prelude::*;
            let chunk_events: Vec<Vec<CheckpointScanEvent>> = scan_frames
                .par_chunks(1024)
                .map(|chunk| -> Result<Vec<CheckpointScanEvent>> {
                    let mut decoder = snap::raw::Decoder::new();
                    let mut decomp_buf = Vec::new();
                    let mut events = Vec::new();
                    for frame in chunk {
                        match frame.cmd {
                            CMD_STRING_TABLES => {
                                let raw = payload_into(demo, frame, &mut decoder, &mut decomp_buf)?;
                                events.push(CheckpointScanEvent::StringTables(
                                    CDemoStringTables::decode(raw)?,
                                ));
                            }
                            CMD_FULL_PACKET => {
                                let raw = payload_into(demo, frame, &mut decoder, &mut decomp_buf)?;
                                let full = CDemoFullPacket::decode(raw)?;
                                events.push(CheckpointScanEvent::FullPacket {
                                    frame_index: frame.index,
                                    snapshot: full.string_table,
                                });
                            }
                            CMD_SIGNON_PACKET | CMD_PACKET => {
                                let raw = payload_into(demo, frame, &mut decoder, &mut decomp_buf)?;
                                let packet_data = extract_demo_packet_data(raw)?;
                                let after_first_full = frame.index >= first_full;
                                bitwriter::for_each_message_filtered(
                                    &packet_data,
                                    |msg_type| {
                                        matches!(msg_type, 44 | 45 | 51)
                                            || (after_first_full
                                                && matches!(
                                                    msg_type,
                                                    6 | 8
                                                        | 9
                                                        | 11
                                                        | 12
                                                        | 13
                                                        | 43
                                                        | 46
                                                        | 50
                                                        | 53
                                                        | 54
                                                        | 63
                                                        | 75
                                                ))
                                    },
                                    |msg_type, payload| {
                                        let message = NetMessage { msg_type, payload };
                                        if matches!(msg_type, 44 | 45 | 51) {
                                            events.push(CheckpointScanEvent::TableMessage(message));
                                        } else {
                                            events
                                                .push(CheckpointScanEvent::StatefulMessage(message));
                                        }
                                        Ok(())
                                    },
                                )?;
                            }
                            _ => {}
                        }
                    }
                    Ok(events)
                })
                .collect::<Result<Vec<_>>>()?;

            for chunk in chunk_events {
                for event in chunk {
                    match event {
                        CheckpointScanEvent::StringTables(snapshot) => {
                            tables.overlay(snapshot);
                        }
                        CheckpointScanEvent::FullPacket {
                            frame_index,
                            snapshot,
                        } => {
                            if let Some(snapshot) = snapshot {
                                tables.overlay(snapshot);
                            }
                            if needed.is_none_or(|set| set.contains(&frame_index)) {
                                checkpoints.insert(
                                    frame_index,
                                    CheckpointSnapshot::new(tables.clone(), stateful.len()),
                                );
                            }
                        }
                        CheckpointScanEvent::TableMessage(message) => {
                            tables.message(&message)?;
                        }
                        CheckpointScanEvent::StatefulMessage(message) => {
                            stateful.push(message);
                        }
                    }
                }
            }
        } else {
            let mut decoder = snap::raw::Decoder::new();
            let mut decomp_buf = Vec::new();
            for frame in scan_frames {
                match frame.cmd {
                    CMD_STRING_TABLES => {
                        let raw = payload_into(demo, frame, &mut decoder, &mut decomp_buf)?;
                        tables.overlay(CDemoStringTables::decode(raw)?);
                    }
                    CMD_FULL_PACKET => {
                        let raw = payload_into(demo, frame, &mut decoder, &mut decomp_buf)?;
                        let full = CDemoFullPacket::decode(raw)?;
                        if let Some(snapshot) = full.string_table {
                            tables.overlay(snapshot);
                        }
                        if needed.is_none_or(|set| set.contains(&frame.index)) {
                            checkpoints.insert(
                                frame.index,
                                CheckpointSnapshot::new(tables.clone(), stateful.len()),
                            );
                        }
                    }
                    CMD_SIGNON_PACKET | CMD_PACKET => {
                        let raw = payload_into(demo, frame, &mut decoder, &mut decomp_buf)?;
                        let packet_data = extract_demo_packet_data(raw)?;
                        let after_first_full = frame.index >= first_full;
                        bitwriter::for_each_message_filtered(
                            &packet_data,
                            |msg_type| {
                                matches!(msg_type, 44 | 45 | 51)
                                    || (after_first_full
                                        && matches!(
                                            msg_type,
                                            6 | 8
                                                | 9
                                                | 11
                                                | 12
                                                | 13
                                                | 43
                                                | 46
                                                | 50
                                                | 53
                                                | 54
                                                | 63
                                                | 75
                                        ))
                            },
                            |msg_type, payload| {
                                let message = NetMessage { msg_type, payload };
                                if matches!(msg_type, 44 | 45 | 51) {
                                    tables.message(&message)?;
                                } else {
                                    stateful.push(message);
                                }
                                Ok(())
                            },
                        )?;
                    }
                    _ => {}
                }
            }
        }
        builder.stateful = stateful;
        builder.checkpoints = checkpoints;
        Ok(builder)
    }

    pub fn prepare_direct(
        &self,
        demo: &[u8],
        idx: &index::DemoIndex,
        start: i32,
        end: i32,
        policies: plan::Policies,
    ) -> Result<PreparedBoundary> {
        ensure!(
            policies.include_startup && policies.sync_string_tables,
            "exact-boundary playback requires startup and string tables"
        );
        let selected = plan::plan_trim(idx, start, end, policies)?;
        // The opening source checkpoint already has its complete original startup.
        if selected.checkpoint_tick >= start {
            return Ok(PreparedBoundary::PassThrough { plan: selected });
        }
        let huf = self.huf;
        let ckpt = self
            .checkpoints
            .get(&selected.checkpoint_frame)
            .context("missing checkpoint state")?;
        let prefix_len = ckpt.stateful_len;
        let mut table_state = Cow::Borrowed(&ckpt.tables);
        let mut preserved = self.stateful[..prefix_len].to_vec();
        let mut state = State {
            non_transmitted: BTreeSet::new(),
            entities: ahash::AHashMap::new(),
            classes: &self.classes,
            qf: &self.qf,
            huf,
            baselines: BTreeMap::new(),
            baseline_entries: Vec::new(),
            alternate_baselines: BTreeMap::new(),
            template: None,
            decoded_class_baselines: ahash::AHashMap::new(),
        };
        state.tables(&table_state.snapshot);
        state.decoded_class_baselines =
            ckpt.decoded_class_baselines(&self.classes, &self.qf, huf);
        let mut last_tick_message = None;
        let mut decoder = snap::raw::Decoder::new();
        let mut decomp_buf = Vec::new();
        for frame in &idx.frames[selected.checkpoint_frame..=selected.body_last_frame] {
            if frame.tick() >= start {
                break;
            }
            if !matches!(frame.cmd, CMD_PACKET | CMD_FULL_PACKET) {
                continue;
            }
            let raw = payload_into(demo, frame, &mut decoder, &mut decomp_buf)?;
            let packet_data: Cow<'_, [u8]> = if frame.cmd == CMD_FULL_PACKET {
                let full = CDemoFullPacket::decode(raw)?;
                if let Some(tables) = full.string_table {
                    let owned = table_state.to_mut();
                    owned.overlay(tables);
                    state.tables(&owned.snapshot);
                }
                Cow::Owned(
                    full.packet
                        .context("empty checkpoint")?
                        .data
                        .map(|b| b.to_vec())
                        .unwrap_or_default(),
                )
            } else {
                extract_demo_packet_data(raw)?
            };
            bitwriter::for_each_message_filtered(
                &packet_data,
                |msg_type| {
                    matches!(
                        msg_type,
                        4 | 6 | 8 | 9 | 11 | 12 | 13 | 43 | 44 | 45 | 46 | 50 | 51 | 53 | 54 | 55
                            | 63 | 75 | 76
                    )
                },
                |msg_type, payload| {
                    match msg_type {
                        76 => preserved.push(NetMessage { msg_type, payload }),
                        55 => state
                            .packet(&payload)
                            .with_context(|| format!("source tick {}", frame.tick()))?,
                        4 => last_tick_message = Some(NetMessage { msg_type, payload }),
                        // Preserve stateful network channels; transient events/audio are excluded.
                        44 | 45 | 51 => {
                            let message = NetMessage { msg_type, payload };
                            let owned = table_state.to_mut();
                            if owned.message(&message)? {
                                state.tables(&owned.snapshot);
                            }
                            preserved.push(message);
                        }
                        6 | 8 | 9 | 11 | 12 | 13 | 43 | 46 | 50 | 53 | 54 | 63 | 75 => {
                            preserved.push(NetMessage { msg_type, payload })
                        }
                        _ => {}
                    }
                    Ok(())
                },
            )?;
        }
        let encoded = state.encode()?;
        // Verify the raw-field checkpoint decodes to exactly the same wire values.
        #[cfg(debug_assertions)]
        {
            let mut roundtrip = State {
                non_transmitted: BTreeSet::new(),
                entities: ahash::AHashMap::new(),
                classes: &self.classes,
                qf: &self.qf,
                huf,
                baselines: std::mem::take(&mut state.baselines),
                baseline_entries: std::mem::take(&mut state.baseline_entries),
                alternate_baselines: BTreeMap::new(),
                template: None,
                decoded_class_baselines: std::mem::take(&mut state.decoded_class_baselines),
            };
            roundtrip.packet(&encoded)?;
            ensure!(
                state.non_transmitted == roundtrip.non_transmitted,
                "snapshot changed non-transmitted entities"
            );
            ensure!(
                state.entities.len() == roundtrip.entities.len(),
                "snapshot lost entities"
            );
            for (id, entity) in &state.entities {
                let decoded = &roundtrip.entities[id];
                ensure!(
                    entity.values.len() == decoded.values.len(),
                    "entity {id} fields changed: expected {}, decoded {}, missing {:?}, extra {:?}",
                    entity.values.len(),
                    decoded.values.len(),
                    entity
                        .values
                        .keys()
                        .filter(|k| !decoded.values.contains_key(*k))
                        .collect::<Vec<_>>(),
                    decoded
                        .values
                        .keys()
                        .filter(|k| !entity.values.contains_key(*k))
                        .collect::<Vec<_>>()
                );
                for (key, bits) in &entity.values {
                    let other = &decoded.values[key];
                    ensure!(
                        bits.len == other.len && bits.bytes == other.bytes,
                        "entity {id} field {key:?} changed"
                    );
                }
            }
        }
        if let Some(tick) = last_tick_message.clone() {
            preserved.push(tick);
        }
        let mut commands_by_slot: BTreeMap<
            i32,
            (csgoproto::CMsgServerUserCmd, csgoproto::CsgoUserCmdPb),
        > = BTreeMap::new();
        for message in preserved.iter().filter(|m| m.msg_type == 76) {
            for cmd in csgoproto::CsvcMsgUserCommands::decode(message.payload.as_slice())?.commands
            {
                let slot = cmd.player_slot();
                let mut data = if !cmd.data().is_empty() {
                    csgoproto::CsgoUserCmdPb::decode(cmd.data())?
                } else {
                    commands_by_slot
                        .get(&slot)
                        .context("usercmd delta without seed")?
                        .1
                        .clone()
                };
                if !cmd.delta_data().is_empty() {
                    data = usercmd_delta::apply_delta(&data, cmd.delta_data()).with_context(|| {
                        format!(
                            "unsupported usercmd delta slot {slot} cmd {} tick {} bytes {:02x?}",
                            cmd.cmd_number(),
                            cmd.server_tick_executed(),
                            cmd.delta_data()
                        )
                    })?;
                }
                commands_by_slot.insert(slot, (cmd, data));
            }
        }
        let finalized_commands: Vec<csgoproto::CMsgServerUserCmd> = commands_by_slot
            .into_values()
            .map(|(mut cmd, data)| {
                cmd.data = Some(data.encode_to_vec().into());
                cmd.delta_data = None;
                cmd
            })
            .collect();
        let commands = vec![NetMessage {
            msg_type: 76,
            payload: csgoproto::CsvcMsgUserCommands {
                commands: finalized_commands,
            }
            .encode_to_vec(),
        }];
        preserved.retain(|m| m.msg_type != 76);
        preserved.push(NetMessage {
            msg_type: 55,
            payload: encoded,
        });
        preserved.extend(commands.clone());
        let init_packet = CDemoPacket {
            data: Some(write_messages(&preserved).into()),
        };
        let string_tables_bytes = match &table_state {
            Cow::Borrowed(t) => ckpt
                .encoded_tables
                .get_or_init(|| t.snapshot.encode_to_vec())
                .clone(),
            Cow::Owned(t) => t.snapshot.encode_to_vec(),
        };
        let full_packet_bytes = encode_full_packet_bytes(&string_tables_bytes, &init_packet);

        let mut patched_startup_packets = Vec::new();
        for &i in &selected.selected[..selected.prefix_count()] {
            let f = &idx.frames[i];
            if f.cmd == CMD_PACKET {
                let raw = payload_into(demo, f, &mut decoder, &mut decomp_buf)?;
                let packet = CDemoPacket::decode(raw)?;
                let mut messages = Vec::new();
                for m in read_messages(packet.data())? {
                    if m.msg_type == 55 {
                        messages.extend(preserved.clone());
                    } else if m.msg_type == 4 {
                        if let Some(tick) = last_tick_message.clone() {
                            messages.push(tick);
                        } else {
                            messages.push(m);
                        }
                    } else if m.msg_type != 76 {
                        messages.push(m);
                    }
                }
                let raw = CDemoPacket {
                    data: Some(write_messages(&messages).into()),
                }
                .encode_to_vec();
                patched_startup_packets.push((f.index, raw));
            }
        }

        let pre_start_anim_frames: Vec<usize> = if policies.animation != plan::AnimationPolicy::Drop
        {
            let prefix: std::collections::HashSet<_> = selected.selected
                [..selected.prefix_count()]
                .iter()
                .copied()
                .collect();
            let mut out = Vec::new();
            for &frame_idx in &idx.animation_frames {
                if frame_idx > selected.body_last_frame {
                    break;
                }
                if !prefix.contains(&frame_idx) && idx.frames[frame_idx].tick() < start {
                    out.push(frame_idx);
                }
            }
            out
        } else {
            Vec::new()
        };

        let command_init_bytes = CDemoPacket {
            data: Some(write_messages(&commands).into()),
        }
        .encode_to_vec();

        let mut restore_pending = !state.alternate_baselines.is_empty();
        let mut patched_first_live_packet = None;
        let mut playback_frames = patched_startup_packets.len() + 1;
        let mut body_last_tick = None;
        for &i in &selected.selected[selected.prefix_count()..] {
            let f = &idx.frames[i];
            if f.tick() >= start {
                body_last_tick = Some(f.tick());
                if f.cmd == CMD_PACKET {
                    playback_frames += 1;
                }
                if restore_pending && f.cmd == CMD_FULL_PACKET {
                    restore_pending = false;
                }
                if restore_pending && f.cmd == CMD_PACKET {
                    let raw = payload_into(demo, f, &mut decoder, &mut decomp_buf)?;
                    let mut packet = CDemoPacket::decode(raw)?;
                    let mut messages = read_messages(packet.data())?;
                    if let Some(message) = messages.iter_mut().find(|m| m.msg_type == 55) {
                        let mut entities =
                            CsvcMsgPacketEntities::decode(message.payload.as_slice())?;
                        restore_alternates(&mut entities, &state.alternate_baselines);
                        message.payload = entities.encode_to_vec();
                        packet.data = Some(write_messages(&messages).into());
                        let raw = packet.encode_to_vec();
                        let raw = if f.compressed {
                            snap::raw::Encoder::new().compress_vec(&raw)?
                        } else {
                            raw
                        };
                        patched_first_live_packet = Some((f.index, f.compressed, f.tick_raw, raw));
                        restore_pending = false;
                    }
                }
            }
        }
        let effective_checkpoint_tick = start - 1;
        let body_last_tick = body_last_tick.unwrap_or(effective_checkpoint_tick);

        Ok(PreparedBoundary::Synthesized {
            plan: selected,
            effective_checkpoint_tick,
            string_tables_bytes,
            patched_startup_packets,
            pre_start_anim_frames,
            full_packet_bytes,
            command_init_bytes,
            patched_first_live_packet,
            body_last_tick,
            playback_frames,
        })
    }

    /// Returns source-timeline frames for the ordinary writer to verify and rebase.
    pub fn prepare(
        &self,
        demo: &[u8],
        idx: &index::DemoIndex,
        start: i32,
        end: i32,
        policies: plan::Policies,
    ) -> Result<Vec<u8>> {
        let prepared = self.prepare_direct(demo, idx, start, end, policies)?;
        match prepared {
            PreparedBoundary::PassThrough { .. } => Ok(demo.to_vec()),
            PreparedBoundary::Synthesized {
                plan,
                effective_checkpoint_tick,
                patched_startup_packets,
                pre_start_anim_frames,
                full_packet_bytes,
                command_init_bytes,
                patched_first_live_packet,
                ..
            } => {
                let mut intermediate = demo[..16].to_vec();
                for &i in &plan.selected[..plan.prefix_count()] {
                    let f = &idx.frames[i];
                    if f.cmd == CMD_PACKET {
                        if let Some((_, raw)) =
                            patched_startup_packets.iter().find(|(idx, _)| *idx == f.index)
                        {
                            let head = frame_header_buf(
                                CMD_PACKET,
                                false,
                                f.tick() as u32,
                                raw.len() as u32,
                            );
                            intermediate.extend_from_slice(head.as_slice());
                            intermediate.extend_from_slice(raw);
                            continue;
                        }
                    }
                    intermediate.extend_from_slice(f.bytes(demo));
                }
                for frame_idx in pre_start_anim_frames {
                    let f = &idx.frames[frame_idx];
                    let head = frame_header_buf(
                        f.cmd,
                        f.compressed,
                        (start - 2).max(0) as u32,
                        f.payload_len,
                    );
                    intermediate.extend_from_slice(head.as_slice());
                    intermediate.extend_from_slice(f.payload(demo));
                }
                let head = frame_header_buf(
                    CMD_FULL_PACKET,
                    false,
                    effective_checkpoint_tick as u32,
                    full_packet_bytes.len() as u32,
                );
                intermediate.extend_from_slice(head.as_slice());
                intermediate.extend_from_slice(&full_packet_bytes);
                let head = frame_header_buf(
                    CMD_PACKET,
                    false,
                    effective_checkpoint_tick as u32,
                    command_init_bytes.len() as u32,
                );
                intermediate.extend_from_slice(head.as_slice());
                intermediate.extend_from_slice(&command_init_bytes);

                for &i in &plan.selected[plan.prefix_count()..] {
                    let f = &idx.frames[i];
                    if f.tick() >= start {
                        if let Some((patched_idx, compressed, tick_raw, ref raw)) =
                            patched_first_live_packet
                        {
                            if f.index == patched_idx {
                                let head = frame_header_buf(
                                    CMD_PACKET,
                                    compressed,
                                    tick_raw,
                                    raw.len() as u32,
                                );
                                intermediate.extend_from_slice(head.as_slice());
                                intermediate.extend_from_slice(raw);
                                continue;
                            }
                        }
                        intermediate.extend_from_slice(f.bytes(demo));
                    }
                }
                let head = frame_header_buf(CMD_STOP, false, end as u32, 0);
                intermediate.extend_from_slice(head.as_slice());
                let spawn = intermediate.len() as u32;
                if let Some(i) = idx.spawn_groups_trailer {
                    intermediate.extend_from_slice(idx.frames[i].bytes(demo));
                } else {
                    let head = frame_header_buf(CMD_SPAWN_GROUPS, false, end as u32, 0);
                    intermediate.extend_from_slice(head.as_slice());
                }
                let info = intermediate.len() as u32;
                intermediate
                    .extend_from_slice(idx.frames[idx.file_info.context("no file info")?].bytes(demo));
                ensure!(
                    intermediate.len() <= u32::MAX as usize,
                    "trim exceeds demo container limit"
                );
                intermediate[8..12].copy_from_slice(&info.to_le_bytes());
                intermediate[12..16].copy_from_slice(&spawn.to_le_bytes());
                Ok(intermediate)
            }
        }
    }
}
