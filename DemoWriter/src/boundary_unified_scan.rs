//! Single-pass unified receiver scan fusing Stage 2-6 audits, writes, events, and lifecycles.
use super::ordered_lifecycle::resolve_single_entry;
use super::*;
use crate::suppress::{
    decode_shot_message, decode_wanted_game_event, record_event_dictionary, GameEvent,
    PacketScanSummary, Shot, GE_FIRE_BULLETS, GE_SOURCE1_LEGACY_GAME_EVENT,
    GE_SOURCE1_LEGACY_GAME_EVENT_LIST,
};
use ahash::{AHashMap, AHashSet};
use csgoproto::CnetMsgTick;
use rayon::prelude::*;
use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};

pub(crate) fn is_resource_handle_schema_type(schema_type: &str) -> bool {
    let outer = schema_type
        .trim()
        .split(['<', '[', '*', ' '])
        .next()
        .unwrap_or("");
    outer == "CStrongHandle" || outer == "ResourceId_t"
}

pub(crate) struct UnifiedScanRequest<'a> {
    pub(crate) include_agent_resource_audits: bool,
    pub(crate) include_nuke_audits: bool,
    pub(crate) extra_class_create_paths: AHashMap<String, Vec<Vec<i32>>>,
    pub(crate) nuke_sig_fields: &'a [&'a str],
    pub(crate) ag2_wanted_fields: &'a [&'a str],
    pub(crate) wanted_game_events: &'a [&'a str],
    pub(crate) capture_raw_game_events: bool,
    pub(crate) collect_usercmd_minima: bool,
    pub(crate) drop_class_name: Option<&'a str>,
    pub(crate) patch_fire_bullets_sound_type: bool,
    pub(crate) track_userinfo_scrub: bool,
    pub(crate) anim_timing_watch_path: Option<&'a [i32]>,
}

#[derive(Clone, Debug)]
pub(crate) struct UnifiedCreateSnapshot {
    pub(crate) frame_index: usize,
    pub(crate) frame_command: u32,
    pub(crate) field: AuditedEntityField,
    pub(crate) compact: CompactVal,
}

pub(crate) struct UnifiedScanResult {
    pub(crate) events: Vec<EntityEvent>,
    pub(crate) ordinary_lifecycle_ticks: HashSet<(i32, i32)>,
    pub(crate) pawn_ordered_rows: Vec<OrderedEntry>,
    pub(crate) resource_writes: Vec<FieldWrite>,
    pub(crate) ag2_field_writes: Vec<CompactFieldWrite>,
    pub(crate) create_snapshots: Vec<UnifiedCreateSnapshot>,
    pub(crate) packet_scan: PacketScanSummary,
    pub(crate) frame_positions: AHashMap<(u32, i32), usize>,
    pub(crate) ambiguous_positions: AHashSet<(u32, i32)>,
    pub(crate) server_info_packet_frames: Vec<usize>,
    pub(crate) manifest_packet_frames: Vec<usize>,
    pub(crate) missing_baseline_cids: BTreeSet<u32>,
    pub(crate) raw_game_events: Vec<(i32, Vec<u8>)>,
    pub(crate) usercmd_scan: Option<crate::recorded_command_minima::FoldedUserCmdScan>,
    pub(crate) drop_class_id: Option<u32>,
    pub(crate) drop_class_ticks: AHashSet<i32>,
    pub(crate) fire_bullets_patch_ticks: AHashSet<i32>,
    pub(crate) max_particle_index: u32,
    pub(crate) userinfo_table_id: Option<u32>,
    pub(crate) userinfo_table_format: Option<crate::upgrader::assets::StringTableFormat>,
    pub(crate) userinfo_packet_frames: Vec<usize>,
    pub(crate) has_legacy_userinfo_prefix: bool,
    pub(crate) anim_timing_oversized_writes: Vec<(i32, i32, u32, u32, bool)>,
}

fn walk_serializer_schema_paths(
    fields: &[Field],
    prefix: &mut Vec<i32>,
    out: &mut Vec<(String, Option<String>, Vec<i32>)>,
) {
    for (i, field) in fields.iter().enumerate() {
        prefix.push(i as i32);
        match field {
            Field::Value(value) => out.push((
                value.full_name.clone(),
                value.schema_type.clone(),
                prefix.clone(),
            )),
            Field::Serializer(inner) => {
                walk_serializer_schema_paths(&inner.serializer.fields, prefix, out)
            }
            Field::Pointer(inner) => {
                walk_serializer_schema_paths(&inner.serializer.fields, prefix, out)
            }
            Field::Vector(_) => out.push((String::from("<vector>"), None, prefix.clone())),
            Field::Array(array) => {
                for element in 0..array.length {
                    prefix.push(element as i32);
                    match array.field_enum.as_ref() {
                        Field::Value(value) => out.push((
                            value.full_name.clone(),
                            value.schema_type.clone(),
                            prefix.clone(),
                        )),
                        Field::Serializer(inner) => {
                            walk_serializer_schema_paths(&inner.serializer.fields, prefix, out)
                        }
                        _ => out.push((String::from("<array element>"), None, prefix.clone())),
                    }
                    prefix.pop();
                }
            }
            Field::None => {}
        }
        prefix.pop();
    }
}

fn serializer_has_any_leaf(fields: &[Field], wanted: &AHashSet<&str>) -> bool {
    for field in fields {
        match field {
            Field::Value(v) => {
                let name = v.full_name.as_str();
                let bare = name.rsplit('.').next().unwrap_or(name);
                if wanted.contains(bare) {
                    return true;
                }
            }
            Field::Serializer(inner) => {
                if serializer_has_any_leaf(&inner.serializer.fields, wanted) {
                    return true;
                }
            }
            Field::Pointer(inner) => {
                if serializer_has_any_leaf(&inner.serializer.fields, wanted) {
                    return true;
                }
            }
            Field::Array(arr) => match arr.field_enum.as_ref() {
                Field::Value(v) => {
                    let name = v.full_name.as_str();
                    let bare = name.rsplit('.').next().unwrap_or(name);
                    if wanted.contains(bare) {
                        return true;
                    }
                }
                Field::Serializer(inner) => {
                    if serializer_has_any_leaf(&inner.serializer.fields, wanted) {
                        return true;
                    }
                }
                _ => {}
            },
            Field::Vector(_) | Field::None => {}
        }
    }
    false
}

fn serializer_has_any_resource_handle(fields: &[Field]) -> bool {
    for field in fields {
        match field {
            Field::Value(v) => {
                if v.schema_type
                    .as_deref()
                    .is_some_and(is_resource_handle_schema_type)
                {
                    return true;
                }
            }
            Field::Serializer(inner) => {
                if serializer_has_any_resource_handle(&inner.serializer.fields) {
                    return true;
                }
            }
            Field::Pointer(inner) => {
                if serializer_has_any_resource_handle(&inner.serializer.fields) {
                    return true;
                }
            }
            Field::Array(arr) => match arr.field_enum.as_ref() {
                Field::Value(v) => {
                    if v.schema_type
                        .as_deref()
                        .is_some_and(is_resource_handle_schema_type)
                    {
                        return true;
                    }
                }
                Field::Serializer(inner) => {
                    if serializer_has_any_resource_handle(&inner.serializer.fields) {
                        return true;
                    }
                }
                _ => {}
            },
            Field::Vector(_) | Field::None => {}
        }
    }
    false
}

#[allow(dead_code)]
pub(crate) fn scan_unified_upgrader_data(
    demo: &[u8],
    req: &UnifiedScanRequest<'_>,
) -> Result<UnifiedScanResult> {
    Ok(scan_unified_upgrader_data_with_builder(demo, req)?.0)
}

#[allow(dead_code)]
pub(crate) fn scan_unified_upgrader_data_with_builder(
    demo: &[u8],
    req: &UnifiedScanRequest<'_>,
) -> Result<(UnifiedScanResult, index::DemoIndex, BoundaryBuilder)> {
    let idx = index::DemoIndex::build(demo)?;
    let builder = BoundaryBuilder::new_schema_only(demo)?;
    let res = scan_unified_upgrader_data_using_builder(demo, &idx, &builder, req)?;
    Ok((res, idx, builder))
}

#[derive(Clone, Copy)]
struct SlimOrderedRow {
    frame_ordinal: usize,
    frame_offset: u64,
    frame_command: u32,
    message_ordinal: usize,
    entry_ordinal: i32,
    tick: i32,
    entity: i32,
    raw_command: u32,
    checkpoint: bool,
    class_id: Option<u32>,
    serial: Option<u32>,
}

enum SegmentScanErr {
    Fallback,
    Fatal(anyhow::Error),
}

impl From<anyhow::Error> for SegmentScanErr {
    fn from(err: anyhow::Error) -> Self {
        Self::Fatal(err)
    }
}

enum MsgPayload<'a> {
    PacketEntities(PacketEntitiesView<'a>),
    Raw(&'a [u8]),
}

struct ScanCtx<'r> {
    req: &'r UnifiedScanRequest<'r>,
    wanted_paths_by_class: Vec<Vec<Vec<i32>>>,
    ag2_wanted_set: AHashSet<&'r str>,
    wanted_create_class_mask: Vec<bool>,
    ag2_class_mask: Vec<bool>,
    ag2_lookups: Vec<Option<ClassAg2FieldLookup>>,
    pawn_class_id: Option<u32>,
    write_filter: WriteFilter<'r>,
    resource_handle_class_mask: Vec<bool>,
    drop_class_id: Option<u32>,
}

struct ScanState<'b> {
    state: State<'b>,
    table_state: Tables,
    events: Vec<EntityEvent>,
    ordinary_lifecycle_ticks: HashSet<(i32, i32)>,
    slim_rows: Vec<SlimOrderedRow>,
    pawn_slots: AHashSet<i32>,
    total_ordered: usize,
    previous_order: Option<(usize, usize, i32)>,
    resource_writes: Vec<FieldWrite>,
    ag2_field_writes: Vec<CompactFieldWrite>,
    create_snapshots: Vec<UnifiedCreateSnapshot>,
    observed_buf: Vec<ordered_lifecycle::RawEntry>,
    frame_creates: Vec<(i32, u32, u32)>,
    seen_frame_creates: AHashSet<(i32, u32, u32)>,
    ordinary_packet_ticks: BTreeSet<i32>,
    checkpoint_set: BTreeSet<i32>,
    first_kind_at_tick: AHashMap<i32, u32>,
    checkpoint_before_ordinary_ticks: HashSet<i32>,
    net_ticks: HashMap<i32, (u32, bool)>,
    dictionary: HashMap<i32, (String, Vec<String>)>,
    game_events_out: Vec<GameEvent>,
    shots_out: Vec<Shot>,
    frame_positions: AHashMap<(u32, i32), usize>,
    ambiguous_positions: AHashSet<(u32, i32)>,
    server_info_packet_frames: Vec<usize>,
    manifest_packet_frames: Vec<usize>,
    missing_baseline_cids: BTreeSet<u32>,
    raw_game_events: Vec<(i32, Vec<u8>)>,
    usercmd_tracker: Option<crate::recorded_command_minima::UserCmdMinimaTracker>,
    deferred_usercmds: Vec<(usize, usize, i32, bool, Vec<u8>)>,
    defer_usercmds: bool,
    drop_class_ticks: AHashSet<i32>,
    fire_bullets_patch_ticks: AHashSet<i32>,
    max_particle_index: u32,
    userinfo_table_id: Option<u32>,
    userinfo_table_format: Option<crate::upgrader::assets::StringTableFormat>,
    userinfo_packet_frames: Vec<usize>,
    has_legacy_userinfo_prefix: bool,
    mutated_instancebaseline_in_segment: bool,
    anim_timing_oversized_writes: Vec<(i32, i32, u32, u32, bool)>,
    field_cache: FieldDecoderCache<'b>,
    paths_buf: Vec<FieldPath>,
}

fn table_snapshot_userinfo_has_legacy(tbl_state: &Tables) -> bool {
    tbl_state.snapshot.tables.iter().any(|t| {
        t.table_name() == "userinfo"
            && t.items.iter().any(|it| {
                crate::upgrader::assets::scrub_userinfo_playerinfo(it.data())
                    .ok()
                    .flatten()
                    .is_some()
            })
    })
}

fn decompress_frame_into<'a>(
    demo: &'a [u8],
    frame: &FrameRef,
    decoder: &mut snap::raw::Decoder,
    dec_buf: &'a mut Vec<u8>,
) -> Result<&'a [u8]> {
    let raw = frame.payload(demo);
    if frame.compressed {
        let len = snap::raw::decompress_len(raw)?;
        if dec_buf.len() < len {
            dec_buf.resize(len, 0);
        }
        let n = decoder.decompress(raw, dec_buf)?;
        Ok(&dec_buf[..n])
    } else {
        Ok(raw)
    }
}

#[inline]
fn want_full_packet_msg(t: u32) -> bool {
    matches!(t, 4 | 44 | 45 | 51 | 55 | 76 | 145)
}

#[inline]
fn want_packet_msg(t: u32) -> bool {
    matches!(
        t,
        4 | 8
            | 9
            | 40
            | 44
            | 45
            | 51
            | 55
            | 76
            | 145
            | GE_SOURCE1_LEGACY_GAME_EVENT_LIST
            | GE_SOURCE1_LEGACY_GAME_EVENT
            | GE_FIRE_BULLETS
    )
}

fn apply_string_tables_snapshot(
    tables: CDemoStringTables,
    ctx: &ScanCtx<'_>,
    st: &mut ScanState<'_>,
) {
    st.table_state.overlay(tables);
    if ctx.req.track_userinfo_scrub && !st.has_legacy_userinfo_prefix {
        st.has_legacy_userinfo_prefix = table_snapshot_userinfo_has_legacy(&st.table_state);
    }
    st.state.tables(&st.table_state.snapshot);
}

fn begin_full_packet_frame(
    frame: &FrameRef,
    tick: i32,
    string_table: Option<CDemoStringTables>,
    ctx: &ScanCtx<'_>,
    st: &mut ScanState<'_>,
) {
    if st
        .frame_positions
        .insert((CMD_FULL_PACKET, tick), frame.index)
        .is_some()
    {
        st.ambiguous_positions.insert((CMD_FULL_PACKET, tick));
    }
    st.checkpoint_set.insert(tick);
    st.first_kind_at_tick.entry(tick).or_insert(CMD_FULL_PACKET);
    if let Some(snapshot) = string_table {
        apply_string_tables_snapshot(snapshot, ctx, st);
    }
}

fn begin_ordinary_packet_frame(frame: &FrameRef, tick: i32, st: &mut ScanState<'_>) {
    if st
        .frame_positions
        .insert((CMD_PACKET, tick), frame.index)
        .is_some()
    {
        st.ambiguous_positions.insert((CMD_PACKET, tick));
    }
    st.ordinary_packet_ticks.insert(tick);
    st.first_kind_at_tick.entry(tick).or_insert(CMD_PACKET);
    if st.first_kind_at_tick.get(&tick) == Some(&CMD_FULL_PACKET) {
        st.checkpoint_before_ordinary_ticks.insert(tick);
    }
}

fn extract_full_packet_parts(raw: &[u8]) -> Option<(Option<&[u8]>, Option<&[u8]>)> {
    let mut string_table = None;
    let mut packet = None;
    let mut ambiguous_or_bad = false;
    let res = crate::upgrader::wire::for_each_pb_field(raw, |f| {
        match (f.number, f.value) {
            (1, crate::upgrader::wire::PbValue::Bytes(b)) => {
                if string_table.is_some() {
                    ambiguous_or_bad = true;
                } else {
                    string_table = Some(b);
                }
            }
            (2, crate::upgrader::wire::PbValue::Bytes(b)) => {
                if packet.is_some() {
                    ambiguous_or_bad = true;
                } else {
                    packet = Some(b);
                }
            }
            (1 | 2, _) => ambiguous_or_bad = true,
            _ => {}
        }
        Ok(())
    });
    if res.is_err() || ambiguous_or_bad {
        None
    } else {
        Some((string_table, packet))
    }
}

fn apply_scan_message(
    frame_ordinal: usize,
    frame: &FrameRef,
    tick: i32,
    message_ordinal: usize,
    msg_type: u32,
    payload: MsgPayload<'_>,
    is_checkpoint: bool,
    is_ordinary_pkt: bool,
    ctx: &ScanCtx<'_>,
    st: &mut ScanState<'_>,
) -> Result<()> {
    match msg_type {
        4 if is_checkpoint || is_ordinary_pkt => {
            let MsgPayload::Raw(msg_payload) = payload else {
                unreachable!();
            };
            let tick_val = match crate::upgrader::wire::pb_opt_varint(msg_payload, 1) {
                Ok(Some(v)) => u32::try_from(v).ok(),
                Ok(None) => None,
                Err(_) => CnetMsgTick::decode(msg_payload).ok().and_then(|t| t.tick),
            };
            if let Some(val) = tick_val {
                if is_checkpoint {
                    st.net_ticks.entry(tick).or_insert((val, false));
                } else {
                    st.net_ticks.insert(tick, (val, true));
                }
            }
        }
        8 | 9 if !is_checkpoint && is_ordinary_pkt => {
            if st.manifest_packet_frames.last().copied() != Some(frame_ordinal) {
                st.manifest_packet_frames.push(frame_ordinal);
            }
        }
        40 if !is_checkpoint && is_ordinary_pkt => {
            st.server_info_packet_frames.push(frame_ordinal);
            if st.manifest_packet_frames.last().copied() != Some(frame_ordinal) {
                st.manifest_packet_frames.push(frame_ordinal);
            }
        }
        44 | 45 | 51 => {
            let MsgPayload::Raw(msg_payload) = payload else {
                unreachable!();
            };
            ensure!(
                msg_type != 51 || st.table_state.snapshot.tables.is_empty(),
                "network-table auditor cannot yet reset populated baseline state"
            );
            if ctx.req.track_userinfo_scrub {
                if msg_type == 51 {
                    st.userinfo_table_id = None;
                    st.userinfo_table_format = None;
                } else if msg_type == 44 {
                    let tid = st.table_state.formats.len() as u32;
                    if crate::upgrader::wire::pb_opt_bytes(&msg_payload, 1)
                        .ok()
                        .flatten()
                        == Some(b"userinfo")
                    {
                        st.userinfo_table_id = Some(tid);
                        st.userinfo_table_format =
                            Some(crate::upgrader::assets::StringTableFormat {
                                fixed: crate::upgrader::wire::pb_opt_varint(&msg_payload, 3)
                                    .ok()
                                    .flatten()
                                    .unwrap_or(0)
                                    != 0,
                                size_bits: crate::upgrader::wire::pb_opt_varint(&msg_payload, 5)
                                    .ok()
                                    .flatten()
                                    .unwrap_or(0) as u32,
                                flags: crate::upgrader::wire::pb_opt_varint(&msg_payload, 6)
                                    .ok()
                                    .flatten()
                                    .unwrap_or(0) as u32,
                                varbit: crate::upgrader::wire::pb_opt_varint(&msg_payload, 10)
                                    .ok()
                                    .flatten()
                                    .unwrap_or(0)
                                    != 0,
                            });
                    }
                } else if !is_checkpoint && msg_type == 45 {
                    if let (Some(uid), Some(ref fmt)) =
                        (st.userinfo_table_id, st.userinfo_table_format)
                    {
                        if crate::upgrader::wire::pb_opt_varint(&msg_payload, 1)
                            .ok()
                            .flatten()
                            == Some(u64::from(uid))
                            && crate::upgrader::assets::userinfo_update_msg_has_legacy_prefix(
                                &msg_payload,
                                fmt,
                            )
                            .unwrap_or(false)
                        {
                            st.has_legacy_userinfo_prefix = true;
                            if is_ordinary_pkt
                                && st.userinfo_packet_frames.last().copied() != Some(frame_ordinal)
                            {
                                st.userinfo_packet_frames.push(frame_ordinal);
                            }
                        }
                    }
                }
            }
            let message = NetMessage {
                msg_type,
                payload: msg_payload.to_vec(),
            };
            let affects_baseline = st.table_state.message(&message)?;
            if msg_type == 45 && affects_baseline {
                st.mutated_instancebaseline_in_segment = true;
            }
            if ctx.req.track_userinfo_scrub {
                if is_checkpoint {
                    if !st.has_legacy_userinfo_prefix
                        && st.userinfo_table_id.is_some()
                        && matches!(msg_type, 44 | 45)
                        && table_snapshot_userinfo_has_legacy(&st.table_state)
                    {
                        st.has_legacy_userinfo_prefix = true;
                    }
                } else if msg_type == 44 && st.userinfo_table_id.is_some() {
                    let legacy = table_snapshot_userinfo_has_legacy(&st.table_state);
                    if legacy {
                        st.has_legacy_userinfo_prefix = true;
                        if is_ordinary_pkt
                            && st.userinfo_packet_frames.last().copied() != Some(frame_ordinal)
                        {
                            st.userinfo_packet_frames.push(frame_ordinal);
                        }
                    }
                }
            }
            st.state.tables(&st.table_state.snapshot);
        }
        76 => {
            let MsgPayload::Raw(msg_payload) = payload else {
                unreachable!();
            };
            if st.defer_usercmds {
                if ctx.req.collect_usercmd_minima {
                    st.deferred_usercmds.push((
                        frame_ordinal,
                        message_ordinal,
                        tick,
                        is_checkpoint,
                        msg_payload.to_vec(),
                    ));
                }
            } else if let Some(ref mut tracker) = st.usercmd_tracker {
                tracker.ingest_user_commands(msg_payload, tick, is_checkpoint, false)?;
            }
        }
        145 => {
            let MsgPayload::Raw(msg_payload) = payload else {
                unreachable!();
            };
            if let Some(pidx) = crate::upgrader::wire::pb_opt_varint(msg_payload, 2)
                .ok()
                .flatten()
            {
                st.max_particle_index = st.max_particle_index.max(pidx as u32);
            }
        }
        GE_SOURCE1_LEGACY_GAME_EVENT_LIST if !is_checkpoint => {
            let MsgPayload::Raw(msg_payload) = payload else {
                unreachable!();
            };
            record_event_dictionary(msg_payload, &mut st.dictionary)?;
        }
        GE_SOURCE1_LEGACY_GAME_EVENT if !is_checkpoint => {
            let MsgPayload::Raw(msg_payload) = payload else {
                unreachable!();
            };
            if let Some(ev) = decode_wanted_game_event(
                tick,
                msg_payload,
                &st.dictionary,
                ctx.req.wanted_game_events,
            ) {
                st.game_events_out.push(ev);
            }
            if ctx.req.capture_raw_game_events {
                st.raw_game_events.push((tick, msg_payload.to_vec()));
            }
        }
        GE_FIRE_BULLETS if !is_checkpoint => {
            let MsgPayload::Raw(msg_payload) = payload else {
                unreachable!();
            };
            if ctx.req.patch_fire_bullets_sound_type
                && crate::upgrader::wire::pb_opt_varint(msg_payload, 10)
                    .ok()
                    .flatten()
                    == Some(10)
            {
                st.fire_bullets_patch_ticks.insert(tick);
            }
            if let Some(shot) = decode_shot_message(frame.index, tick, msg_payload) {
                st.shots_out.push(shot);
            }
        }
        55 => {
            let MsgPayload::PacketEntities(view) = payload else {
                unreachable!();
            };
            st.observed_buf.clear();
            let resource_mask_opt = ctx
                .req
                .include_agent_resource_audits
                .then_some(ctx.resource_handle_class_mask.as_slice());
            let extra_watch = if ctx.drop_class_id.is_some()
                || (ctx.pawn_class_id.is_some() && ctx.req.anim_timing_watch_path.is_some())
            {
                Some((
                    ctx.drop_class_id,
                    ctx.drop_class_id.map(|_| &mut st.drop_class_ticks),
                    ctx.pawn_class_id.and_then(|cid| {
                        ctx.req.anim_timing_watch_path.map(|p| {
                            (cid, p, 24u32, &mut st.anim_timing_oversized_writes)
                        })
                    }),
                ))
            } else {
                None
            };
            let st_state = &mut st.state;
            let resource_writes = &mut st.resource_writes;
            let ag2_field_writes = &mut st.ag2_field_writes;
            let events = &mut st.events;
            let observed_buf = &mut st.observed_buf;
            let paths_buf = &mut st.paths_buf;
            let field_cache = &mut st.field_cache;
            st_state.observe_inner_filtered_with_ag2_view(
                &view,
                tick,
                frame_ordinal,
                frame.cmd,
                -1,
                i32::MIN,
                i32::MAX,
                ctx.write_filter,
                resource_writes,
                Some((
                    &ctx.ag2_wanted_set,
                    &ctx.ag2_class_mask,
                    Some(&ctx.ag2_lookups),
                    ag2_field_writes,
                )),
                resource_mask_opt,
                extra_watch,
                events,
                is_checkpoint,
                None,
                Some(observed_buf),
                ValueTracking::CreateForClasses(&ctx.wanted_create_class_mask),
                paths_buf,
                Some(field_cache),
            )?;
            for row in st.observed_buf.drain(..) {
                if !is_checkpoint {
                    st.ordinary_lifecycle_ticks.insert((row.entity, tick));
                }
                ensure!(
                    st.total_ordered < 262144,
                    "bounded lifecycle event count"
                );
                st.total_ordered += 1;
                let order = (frame_ordinal, message_ordinal, row.entry_ordinal);
                ensure!(
                    st.previous_order.is_none_or(|p| p < order),
                    "non-strict physical lifecycle order"
                );
                st.previous_order = Some(order);
                ensure!(
                    matches!(row.command, 1 | 2 | 3),
                    "not a lifecycle command"
                );
                if row.command == 2 {
                    let create_ids = if is_checkpoint {
                        row.class_id.zip(row.serial)
                    } else {
                        let cid = row.class_id.context("create class absent")?;
                        let ser = row.serial.context("create serial absent")?;
                        ensure!(ser < (1 << 17), "actual17bit create serial");
                        Some((cid, ser))
                    };
                    if let Some((cid, ser)) = create_ids {
                        if !st.state.baselines.contains_key(&cid) {
                            st.missing_baseline_cids.insert(cid);
                        }
                        if !ctx.wanted_paths_by_class[cid as usize].is_empty()
                            && st.seen_frame_creates.insert((row.entity, cid, ser))
                        {
                            st.frame_creates.push((row.entity, cid, ser));
                        }
                    }
                }
                if !is_checkpoint {
                    if let Some(ref mut tracker) = st.usercmd_tracker {
                        tracker.apply_raw_lifecycle(
                            row.entity,
                            row.command,
                            row.class_id,
                            row.serial,
                            false,
                        )?;
                    }
                }
                if row.class_id.is_some() && row.class_id == ctx.pawn_class_id {
                    st.pawn_slots.insert(row.entity);
                }
                st.slim_rows.push(SlimOrderedRow {
                    frame_ordinal,
                    frame_offset: frame.frame_offset,
                    frame_command: frame.cmd,
                    message_ordinal,
                    entry_ordinal: row.entry_ordinal,
                    tick,
                    entity: row.entity,
                    raw_command: row.command,
                    checkpoint: is_checkpoint,
                    class_id: row.class_id,
                    serial: row.serial,
                });
            }
        }
        _ => {}
    }
    Ok(())
}

fn flush_frame_creates(
    frame: &FrameRef,
    tick: i32,
    ctx: &ScanCtx<'_>,
    st: &mut ScanState<'_>,
) -> Result<()> {
    if !st.frame_creates.is_empty() {
        collect_create_snapshots(
            frame.index,
            frame.cmd,
            tick,
            &st.state,
            &ctx.wanted_paths_by_class,
            &st.frame_creates,
            &mut st.create_snapshots,
        )?;
        for &(eid, _, _) in &st.frame_creates {
            if let Some(ent) = st.state.entities.get_mut(&eid) {
                ent.values.clear();
            }
        }
    }
    Ok(())
}

pub(crate) fn scan_unified_upgrader_data_using_builder(
    demo: &[u8],
    idx: &index::DemoIndex,
    builder: &BoundaryBuilder,
    req: &UnifiedScanRequest<'_>,
) -> Result<UnifiedScanResult> {
    scan_unified_upgrader_data_using_builder_inner(demo, idx, builder, req, true)
        .map(|(res, _)| res)
}

fn new_scan_state<'b>(
    builder: &'b BoundaryBuilder,
    table_state: Tables,
    dictionary: HashMap<i32, (String, Vec<String>)>,
    userinfo_table_id: Option<u32>,
    userinfo_table_format: Option<crate::upgrader::assets::StringTableFormat>,
    has_legacy_userinfo_prefix: bool,
    collect_usercmd_immediate: bool,
    defer_usercmds: bool,
) -> ScanState<'b> {
    let mut initial_state = State {
        classes: &builder.classes,
        qf: &builder.qf,
        huf: &builder.huf,
        entities: ahash::AHashMap::new(),
        baselines: BTreeMap::new(),
        baseline_entries: Vec::new(),
        alternate_baselines: BTreeMap::new(),
        non_transmitted: BTreeSet::new(),
        template: None,
        decoded_class_baselines: AHashMap::new(),
    };
    initial_state.tables(&table_state.snapshot);
    ScanState {
        state: initial_state,
        table_state,
        events: Vec::new(),
        ordinary_lifecycle_ticks: HashSet::new(),
        slim_rows: Vec::new(),
        pawn_slots: AHashSet::new(),
        total_ordered: 0,
        previous_order: None,
        resource_writes: Vec::new(),
        ag2_field_writes: Vec::new(),
        create_snapshots: Vec::new(),
        observed_buf: Vec::new(),
        frame_creates: Vec::new(),
        seen_frame_creates: AHashSet::new(),
        ordinary_packet_ticks: BTreeSet::new(),
        checkpoint_set: BTreeSet::new(),
        first_kind_at_tick: AHashMap::new(),
        checkpoint_before_ordinary_ticks: HashSet::new(),
        net_ticks: HashMap::new(),
        dictionary,
        game_events_out: Vec::new(),
        shots_out: Vec::new(),
        frame_positions: AHashMap::new(),
        ambiguous_positions: AHashSet::new(),
        server_info_packet_frames: Vec::new(),
        manifest_packet_frames: Vec::new(),
        missing_baseline_cids: BTreeSet::new(),
        raw_game_events: Vec::new(),
        usercmd_tracker: collect_usercmd_immediate
            .then(crate::recorded_command_minima::UserCmdMinimaTracker::new),
        deferred_usercmds: Vec::new(),
        defer_usercmds,
        drop_class_ticks: AHashSet::new(),
        fire_bullets_patch_ticks: AHashSet::new(),
        max_particle_index: 0,
        userinfo_table_id,
        userinfo_table_format,
        userinfo_packet_frames: Vec::new(),
        has_legacy_userinfo_prefix,
        mutated_instancebaseline_in_segment: false,
        anim_timing_oversized_writes: Vec::new(),
        field_cache: AHashMap::new(),
        paths_buf: Vec::new(),
    }
}

#[allow(clippy::too_many_arguments)]
fn scan_packet_messages(
    pkt_data: &[u8],
    frame_ordinal: usize,
    local_idx: usize,
    frame: &FrameRef,
    tick: i32,
    is_checkpoint: bool,
    is_ordinary_pkt: bool,
    segment_mode: bool,
    ctx: &ScanCtx<'_>,
    st: &mut ScanState<'_>,
    msg_scratch: &mut Vec<u8>,
    pkt_ent_scratch: &mut CsvcMsgPacketEntities,
) -> std::result::Result<(), SegmentScanErr> {
    st.frame_creates.clear();
    st.seen_frame_creates.clear();
    let want: fn(u32) -> bool = if is_checkpoint {
        want_full_packet_msg
    } else {
        want_packet_msg
    };
    let mut res_err: Option<SegmentScanErr> = None;
    let iter_res = bitwriter::for_each_message_filtered_slice_indexed_with_scratch(
        pkt_data,
        msg_scratch,
        want,
        |message_ordinal, msg_type, msg_payload| {
            if segment_mode
                && (msg_type == 51
                    || msg_type == 44
                    || (!is_checkpoint && msg_type == GE_SOURCE1_LEGACY_GAME_EVENT_LIST))
            {
                res_err = Some(SegmentScanErr::Fallback);
                anyhow::bail!("segment fallback");
            }
            let apply_res = if msg_type == 55 {
                if let Some(wire) = parse_packet_entities_wire(msg_payload) {
                    if is_checkpoint && segment_mode && local_idx == 0 && wire.view.legacy_is_delta {
                        res_err = Some(SegmentScanErr::Fallback);
                        anyhow::bail!("segment fallback");
                    }
                    apply_scan_message(
                        frame_ordinal,
                        frame,
                        tick,
                        message_ordinal,
                        msg_type,
                        MsgPayload::PacketEntities(wire.view),
                        is_checkpoint,
                        is_ordinary_pkt,
                        ctx,
                        st,
                    )
                } else {
                    pkt_ent_scratch.clear();
                    pkt_ent_scratch.merge(msg_payload)?;
                    if is_checkpoint
                        && segment_mode
                        && local_idx == 0
                        && pkt_ent_scratch.legacy_is_delta()
                    {
                        res_err = Some(SegmentScanErr::Fallback);
                        anyhow::bail!("segment fallback");
                    }
                    apply_scan_message(
                        frame_ordinal,
                        frame,
                        tick,
                        message_ordinal,
                        msg_type,
                        MsgPayload::PacketEntities(PacketEntitiesView::from_prost(pkt_ent_scratch)),
                        is_checkpoint,
                        is_ordinary_pkt,
                        ctx,
                        st,
                    )
                }
            } else {
                apply_scan_message(
                    frame_ordinal,
                    frame,
                    tick,
                    message_ordinal,
                    msg_type,
                    MsgPayload::Raw(msg_payload),
                    is_checkpoint,
                    is_ordinary_pkt,
                    ctx,
                    st,
                )
            };
            if let Err(err) = apply_res {
                let msg_txt = format!("{err:#}");
                if segment_mode && msg_txt.contains("update before entity create") {
                    res_err = Some(SegmentScanErr::Fallback);
                } else {
                    res_err = Some(SegmentScanErr::Fatal(err));
                }
                anyhow::bail!("segment error");
            }
            Ok(())
        },
    );
    if let Some(seg_err) = res_err {
        return Err(seg_err);
    }
    iter_res?;
    flush_frame_creates(frame, tick, ctx, st)?;
    Ok(())
}

fn scan_frame_range(
    demo: &[u8],
    frames: &[FrameRef],
    base_ordinal: usize,
    ctx: &ScanCtx<'_>,
    st: &mut ScanState<'_>,
    decoder: &mut snap::raw::Decoder,
    dec_buf: &mut Vec<u8>,
    demo_pkt_scratch: &mut CDemoPacket,
    pkt_ent_scratch: &mut CsvcMsgPacketEntities,
    segment_mode: bool,
) -> std::result::Result<(), SegmentScanErr> {
    let mut msg_scratch = Vec::new();
    for (local_idx, frame) in frames.iter().enumerate() {
        let frame_ordinal = base_ordinal + local_idx;
        let tick = frame.tick();
        match frame.cmd {
            CMD_STRING_TABLES => {
                if segment_mode && local_idx > 0 {
                    return Err(SegmentScanErr::Fallback);
                }
                let raw = decompress_frame_into(demo, frame, decoder, dec_buf)?;
                let tables = CDemoStringTables::decode(raw).map_err(anyhow::Error::from)?;
                apply_string_tables_snapshot(tables, ctx, st);
            }
            CMD_FULL_PACKET => {
                let raw = decompress_frame_into(demo, frame, decoder, dec_buf)?;
                if let Some((st_bytes_opt, pkt_bytes_opt)) = extract_full_packet_parts(raw) {
                    let st_opt = st_bytes_opt
                        .map(CDemoStringTables::decode)
                        .transpose()
                        .map_err(anyhow::Error::from)?;
                    begin_full_packet_frame(frame, tick, st_opt, ctx, st);
                    let Some(pkt_bytes) = pkt_bytes_opt else {
                        if segment_mode && local_idx == 0 {
                            return Err(SegmentScanErr::Fallback);
                        }
                        continue;
                    };
                    let pkt_data = if let Some((_, span)) =
                        crate::upgrader::wire::find_unique_pb_bytes_span(pkt_bytes, 3)
                    {
                        &pkt_bytes[span]
                    } else {
                        demo_pkt_scratch.clear();
                        demo_pkt_scratch.merge(pkt_bytes).map_err(anyhow::Error::from)?;
                        demo_pkt_scratch.data()
                    };
                    scan_packet_messages(
                        pkt_data,
                        frame_ordinal,
                        local_idx,
                        frame,
                        tick,
                        true,
                        false,
                        segment_mode,
                        ctx,
                        st,
                        &mut msg_scratch,
                        pkt_ent_scratch,
                    )?;
                } else {
                    let full = CDemoFullPacket::decode(raw).map_err(anyhow::Error::from)?;
                    begin_full_packet_frame(frame, tick, full.string_table, ctx, st);
                    let Some(packet) = full.packet else {
                        if segment_mode && local_idx == 0 {
                            return Err(SegmentScanErr::Fallback);
                        }
                        continue;
                    };
                    scan_packet_messages(
                        packet.data(),
                        frame_ordinal,
                        local_idx,
                        frame,
                        tick,
                        true,
                        false,
                        segment_mode,
                        ctx,
                        st,
                        &mut msg_scratch,
                        pkt_ent_scratch,
                    )?;
                }
            }
            CMD_SIGNON_PACKET | CMD_PACKET => {
                let is_ordinary_pkt = frame.cmd == CMD_PACKET;
                if is_ordinary_pkt {
                    begin_ordinary_packet_frame(frame, tick, st);
                }
                let raw = decompress_frame_into(demo, frame, decoder, dec_buf)?;
                let pkt_data = if let Some((_, span)) =
                    crate::upgrader::wire::find_unique_pb_bytes_span(raw, 3)
                {
                    &raw[span]
                } else {
                    demo_pkt_scratch.clear();
                    demo_pkt_scratch.merge(raw).map_err(anyhow::Error::from)?;
                    demo_pkt_scratch.data()
                };
                scan_packet_messages(
                    pkt_data,
                    frame_ordinal,
                    local_idx,
                    frame,
                    tick,
                    false,
                    is_ordinary_pkt,
                    segment_mode,
                    ctx,
                    st,
                    &mut msg_scratch,
                    pkt_ent_scratch,
                )?;
            }
            _ => {}
        }
    }
    Ok(())
}

fn finish_unified_scan(ctx: &ScanCtx<'_>, mut st: ScanState<'_>) -> Result<UnifiedScanResult> {
    if ctx.req.collect_usercmd_minima && st.defer_usercmds {
        let mut tracker = crate::recorded_command_minima::UserCmdMinimaTracker::new();
        let slim = &st.slim_rows;
        let ucmds = &st.deferred_usercmds;
        let mut si = 0usize;
        let mut ui = 0usize;
        while si < slim.len() || ui < ucmds.len() {
            while si < slim.len() && slim[si].checkpoint {
                si += 1;
            }
            let take_slim = match (slim.get(si), ucmds.get(ui)) {
                (Some(s), Some(u)) => (s.frame_ordinal, s.message_ordinal) <= (u.0, u.1),
                (Some(_), None) => true,
                (None, Some(_)) => false,
                (None, None) => break,
            };
            if take_slim {
                let r = &slim[si];
                tracker.apply_raw_lifecycle(
                    r.entity,
                    r.raw_command,
                    r.class_id,
                    r.serial,
                    false,
                )?;
                si += 1;
            } else {
                let (_, _, tick, is_cp, ref payload) = ucmds[ui];
                tracker.ingest_user_commands(payload, tick, is_cp, false)?;
                ui += 1;
            }
        }
        st.usercmd_tracker = Some(tracker);
    }

    let drop_class_id = ctx.drop_class_id;
    let ScanState {
        state,
        events,
        ordinary_lifecycle_ticks,
        slim_rows,
        pawn_slots,
        resource_writes,
        ag2_field_writes,
        create_snapshots,
        ordinary_packet_ticks,
        checkpoint_set,
        checkpoint_before_ordinary_ticks,
        net_ticks,
        game_events_out,
        shots_out,
        frame_positions,
        ambiguous_positions,
        server_info_packet_frames,
        manifest_packet_frames,
        missing_baseline_cids,
        raw_game_events,
        usercmd_tracker,
        drop_class_ticks,
        fire_bullets_patch_ticks,
        max_particle_index,
        userinfo_table_id,
        userinfo_table_format,
        userinfo_packet_frames,
        has_legacy_userinfo_prefix,
        anim_timing_oversized_writes,
        ..
    } = st;

    let net_ticks_plain: HashMap<i32, u32> = net_ticks
        .into_iter()
        .map(|(t, (val, _))| (t, val))
        .collect();

    let mut pawn_ordered_rows = Vec::new();
    let mut identities = AHashMap::<i32, (u32, u32)>::new();
    let mut invalid = AHashSet::new();
    for row in slim_rows {
        if !pawn_slots.contains(&row.entity) {
            continue;
        }
        let mut entry = OrderedEntry {
            frame_ordinal: row.frame_ordinal,
            frame_offset: row.frame_offset,
            frame_command: row.frame_command,
            message_ordinal: row.message_ordinal,
            entry_ordinal: row.entry_ordinal,
            tick: row.tick,
            entity: row.entity,
            raw_command: row.raw_command,
            kind: match row.raw_command {
                1 => "pvs_leave",
                2 => "create_or_reenter",
                3 => "delete",
                _ => anyhow::bail!("not a lifecycle command"),
            },
            checkpoint: row.checkpoint,
            class_id: row.class_id,
            serial: row.serial,
            full_wire14: None,
            identity_source: if row.class_id.is_some() {
                "actual_decoder"
            } else {
                "Unknown"
            },
            raw_decoder_class_id: row.class_id,
            raw_decoder_class_name: row
                .class_id
                .map(|id| state.classes[id as usize].name.clone()),
            raw_decoder_serial: row.serial,
            legacy_event_emitted: false,
            chronological_class_id: None,
            chronological_serial: None,
            chronological_full_wire14: None,
            chronology_state: "Unknown",
            identity_conflict: false,
        };
        resolve_single_entry(&mut entry, &mut identities, &mut invalid)?;
        pawn_ordered_rows.push(entry);
    }
    Ok(UnifiedScanResult {
        events,
        ordinary_lifecycle_ticks,
        pawn_ordered_rows,
        resource_writes,
        ag2_field_writes,
        create_snapshots,
        packet_scan: PacketScanSummary {
            ordinary_packet_ticks,
            checkpoint_ticks: checkpoint_set.into_iter().collect(),
            checkpoint_before_ordinary_ticks,
            net_ticks: net_ticks_plain,
            game_events: game_events_out,
            shots: shots_out,
        },
        frame_positions,
        ambiguous_positions,
        server_info_packet_frames,
        manifest_packet_frames,
        missing_baseline_cids,
        raw_game_events,
        usercmd_scan: usercmd_tracker.map(|t| t.finish()),
        drop_class_id,
        drop_class_ticks,
        fire_bullets_patch_ticks,
        max_particle_index,
        userinfo_table_id,
        userinfo_table_format,
        userinfo_packet_frames,
        has_legacy_userinfo_prefix,
        anim_timing_oversized_writes,
    })
}

fn scan_unified_upgrader_data_using_builder_inner(
    demo: &[u8],
    idx: &index::DemoIndex,
    builder: &BoundaryBuilder,
    req: &UnifiedScanRequest<'_>,
    allow_parallel: bool,
) -> Result<(UnifiedScanResult, bool)> {
    let nuke_sig_set: AHashSet<&str> = req.nuke_sig_fields.iter().copied().collect();
    let mut wanted_paths_by_class: Vec<Vec<Vec<i32>>> = vec![Vec::new(); builder.classes.len()];
    let mut prefix_buf = Vec::new();
    let mut schema_fields_buf = Vec::new();
    for (class_idx, class) in builder.classes.iter().enumerate() {
        let mut seen = AHashSet::<Vec<i32>>::new();
        let mut class_paths = Vec::<Vec<i32>>::new();
        let mut push_unique = |p: Vec<i32>| {
            if seen.insert(p.clone()) {
                class_paths.push(p);
            }
        };
        if let Some(extra) = req.extra_class_create_paths.get(&class.name) {
            for p in extra {
                push_unique(p.clone());
            }
        }
        if req.include_agent_resource_audits || req.include_nuke_audits {
            schema_fields_buf.clear();
            walk_serializer_schema_paths(
                &class.serializer.fields,
                &mut prefix_buf,
                &mut schema_fields_buf,
            );
            let mut nuke_has_model = false;
            if req.include_nuke_audits {
                nuke_has_model = schema_fields_buf.iter().any(|(full_name, _, _)| {
                    full_name.rsplit('.').next().unwrap_or(full_name.as_str()) == "m_hModel"
                });
            }
            for (full_name, schema_type, path) in &schema_fields_buf {
                let mut take = false;
                if req.include_agent_resource_audits
                    && schema_type
                        .as_deref()
                        .is_some_and(is_resource_handle_schema_type)
                {
                    take = true;
                }
                if req.include_nuke_audits && nuke_has_model {
                    let bare = full_name.rsplit('.').next().unwrap_or(full_name.as_str());
                    if bare == "m_hModel" || nuke_sig_set.contains(bare) {
                        take = true;
                    }
                }
                if take {
                    push_unique(path.clone());
                }
            }
        }
        wanted_paths_by_class[class_idx] = class_paths;
    }

    let ag2_wanted_set: AHashSet<&str> = req.ag2_wanted_fields.iter().copied().collect();
    let wanted_create_class_mask: Vec<bool> = wanted_paths_by_class.iter().map(|v| !v.is_empty()).collect();
    let ag2_class_mask: Vec<bool> = builder
        .classes
        .iter()
        .map(|cls| serializer_has_any_leaf(&cls.serializer.fields, &ag2_wanted_set))
        .collect();
    let ag2_lookups: Vec<Option<ClassAg2FieldLookup>> = builder
        .classes
        .iter()
        .enumerate()
        .map(|(cid, cls)| {
            ag2_class_mask[cid]
                .then(|| ClassAg2FieldLookup::from_serializer(&cls.serializer, &ag2_wanted_set))
        })
        .collect();
    let pawn_class_id: Option<u32> = builder
        .classes
        .iter()
        .position(|c| c.name == "CCSPlayerPawn")
        .map(|i| i as u32);
    let write_filter = if req.include_agent_resource_audits {
        WriteFilter::OnlyResourceHandles
    } else {
        WriteFilter::None
    };
    let resource_handle_class_mask: Vec<bool> = if req.include_agent_resource_audits {
        builder
            .classes
            .iter()
            .map(|cls| serializer_has_any_resource_handle(&cls.serializer.fields))
            .collect()
    } else {
        Vec::new()
    };
    let ctx = ScanCtx {
        req,
        wanted_paths_by_class,
        ag2_wanted_set,
        wanted_create_class_mask,
        ag2_class_mask,
        ag2_lookups,
        pawn_class_id,
        write_filter,
        resource_handle_class_mask,
        drop_class_id: req.drop_class_name.and_then(|name| {
            builder
                .classes
                .iter()
                .position(|c| c.name == name)
                .map(|i| i as u32)
        }),
    };

    if allow_parallel && !crate::in_batch_worker() {
        let init_end = idx
            .frames
            .iter()
            .enumerate()
            .filter_map(|(i, f)| {
                matches!(
                    f.cmd,
                    CMD_SIGNON_PACKET
                        | CMD_STRING_TABLES
                        | crate::frame::CMD_SEND_TABLES
                        | crate::frame::CMD_CLASS_INFO
                )
                .then_some(i)
            })
            .max();
        let cp_indices: Vec<usize> = idx
            .frames
            .iter()
            .enumerate()
            .filter_map(|(i, f)| {
                (f.cmd == CMD_FULL_PACKET && init_end.is_none_or(|e| i > e)).then_some(i)
            })
            .collect();
        if cp_indices.len() >= 2 {
            let mut prefix_st = new_scan_state(
                builder,
                Tables::default(),
                HashMap::new(),
                None,
                None,
                false,
                false,
                req.collect_usercmd_minima,
            );
            let mut decoder = snap::raw::Decoder::new();
            let mut dec_buf = Vec::new();
            let mut demo_pkt_scratch = CDemoPacket::default();
            let mut pkt_ent_scratch = CsvcMsgPacketEntities::default();
            let first_cp = cp_indices[0];
            match scan_frame_range(
                demo,
                &idx.frames[..first_cp],
                0,
                &ctx,
                &mut prefix_st,
                &mut decoder,
                &mut dec_buf,
                &mut demo_pkt_scratch,
                &mut pkt_ent_scratch,
                false,
            ) {
                Err(SegmentScanErr::Fatal(e)) => return Err(e),
                Err(SegmentScanErr::Fallback) => {}
                Ok(()) => {
                    let mut running_tables = prefix_st.table_state.clone();
                    let mut seg_init_tables = Vec::with_capacity(cp_indices.len());
                    let mut cp_has_ib = Vec::with_capacity(cp_indices.len());
                    let cp_decoded: Vec<(Option<CDemoStringTables>, bool)> = cp_indices
                        .par_iter()
                        .map_init(
                            || (snap::raw::Decoder::new(), Vec::new()),
                            |(cp_dec, cp_buf), &cp_frame_idx| -> Result<(Option<CDemoStringTables>, bool)> {
                                let raw = decompress_frame_into(
                                    demo,
                                    &idx.frames[cp_frame_idx],
                                    cp_dec,
                                    cp_buf,
                                )?;
                                let st_opt = match crate::upgrader::wire::pb_opt_bytes(raw, 1) {
                                    Ok(Some(st_bytes)) => Some(CDemoStringTables::decode(st_bytes)?),
                                    Ok(None) => None,
                                    Err(_) => CDemoFullPacket::decode(raw)?.string_table,
                                };
                                let has_ib = st_opt.as_ref().is_some_and(|tbls| {
                                    tbls.tables
                                        .iter()
                                        .any(|t| {
                                            t.table_name() == "instancebaseline"
                                                && !t.items.is_empty()
                                        })
                                });
                                Ok((st_opt, has_ib))
                            },
                        )
                        .collect::<Result<Vec<_>>>()?;
                    for (st_opt, has_ib) in cp_decoded {
                        seg_init_tables.push(running_tables.clone());
                        cp_has_ib.push(has_ib);
                        if let Some(tbls) = st_opt {
                            running_tables.overlay(tbls);
                        }
                    }

                    let init_dict = &prefix_st.dictionary;
                    let init_uid = prefix_st.userinfo_table_id;
                    let init_ufmt = prefix_st.userinfo_table_format;
                    let seg_work: Vec<((usize, usize), Tables)> = (0..cp_indices.len())
                        .zip(seg_init_tables)
                        .map(|(k, seg_tables)| {
                            let start = cp_indices[k];
                            let end = cp_indices.get(k + 1).copied().unwrap_or(idx.frames.len());
                            ((start, end), seg_tables)
                        })
                        .collect();
                    let seg_results: Vec<std::result::Result<ScanState<'_>, SegmentScanErr>> =
                        seg_work
                            .into_par_iter()
                            .map_init(
                                || {
                                    (
                                        snap::raw::Decoder::new(),
                                        Vec::new(),
                                        CDemoPacket::default(),
                                        CsvcMsgPacketEntities::default(),
                                    )
                                },
                                |(dec, d_buf, pkt_sc, pe_sc), ((start, end), seg_tables)| {
                                    let mut seg_st = new_scan_state(
                                        builder,
                                        seg_tables,
                                        init_dict.clone(),
                                        init_uid,
                                        init_ufmt,
                                        false,
                                        false,
                                        req.collect_usercmd_minima,
                                    );
                                    scan_frame_range(
                                        demo,
                                        &idx.frames[start..end],
                                        start,
                                        &ctx,
                                        &mut seg_st,
                                        dec,
                                        d_buf,
                                        pkt_sc,
                                        pe_sc,
                                        true,
                                    )?;
                                    Ok(seg_st)
                                },
                            )
                            .collect();

                    let mut segments = Vec::with_capacity(seg_results.len());
                    let mut need_fallback = false;
                    for res in seg_results {
                        match res {
                            Ok(s) => segments.push(s),
                            Err(SegmentScanErr::Fatal(e)) => return Err(e),
                            Err(SegmentScanErr::Fallback) => {
                                need_fallback = true;
                                break;
                            }
                        }
                    }
                    if !need_fallback {
                        for k in 0..segments.len().saturating_sub(1) {
                            if segments[k].mutated_instancebaseline_in_segment && !cp_has_ib[k + 1] {
                                need_fallback = true;
                                break;
                            }
                        }
                    }

                    if !need_fallback {
                        let mut merged = prefix_st;
                        let (mut ev_cap, mut ol_cap, mut sr_cap, mut rw_cap, mut afw_cap, mut cs_cap, mut fp_cap, mut rge_cap) =
                            (0usize, 0usize, 0usize, 0usize, 0usize, 0usize, 0usize, 0usize);
                        for seg in &segments {
                            ev_cap += seg.events.len();
                            ol_cap += seg.ordinary_lifecycle_ticks.len();
                            sr_cap += seg.slim_rows.len();
                            rw_cap += seg.resource_writes.len();
                            afw_cap += seg.ag2_field_writes.len();
                            cs_cap += seg.create_snapshots.len();
                            fp_cap += seg.frame_positions.len();
                            rge_cap += seg.raw_game_events.len();
                        }
                        merged.events.reserve(ev_cap);
                        merged.ordinary_lifecycle_ticks.reserve(ol_cap);
                        merged.slim_rows.reserve(sr_cap);
                        merged.resource_writes.reserve(rw_cap);
                        merged.ag2_field_writes.reserve(afw_cap);
                        merged.create_snapshots.reserve(cs_cap);
                        merged.frame_positions.reserve(fp_cap);
                        merged.raw_game_events.reserve(rge_cap);
                        for seg in segments {
                            merged.total_ordered += seg.total_ordered;
                            ensure!(merged.total_ordered < 262144, "bounded lifecycle event count");
                            for r in &seg.slim_rows {
                                let order = (r.frame_ordinal, r.message_ordinal, r.entry_ordinal);
                                ensure!(
                                    merged.previous_order.is_none_or(|p| p < order),
                                    "non-strict physical lifecycle order"
                                );
                                merged.previous_order = Some(order);
                            }
                            merged.events.extend(seg.events);
                            merged.ordinary_lifecycle_ticks.extend(seg.ordinary_lifecycle_ticks);
                            merged.slim_rows.extend(seg.slim_rows);
                            merged.pawn_slots.extend(seg.pawn_slots);
                            merged.resource_writes.extend(seg.resource_writes);
                            merged.ag2_field_writes.extend(seg.ag2_field_writes);
                            merged.create_snapshots.extend(seg.create_snapshots);
                            merged.ordinary_packet_ticks.extend(seg.ordinary_packet_ticks);
                            merged.checkpoint_set.extend(seg.checkpoint_set);
                            for (t, kind) in seg.first_kind_at_tick {
                                merged.first_kind_at_tick.entry(t).or_insert(kind);
                            }
                            for (t, (val, is_ord)) in seg.net_ticks {
                                if is_ord {
                                    merged.net_ticks.insert(t, (val, true));
                                } else {
                                    merged.net_ticks.entry(t).or_insert((val, false));
                                }
                            }
                            merged.game_events_out.extend(seg.game_events_out);
                            merged.shots_out.extend(seg.shots_out);
                            for (k, pos) in seg.frame_positions {
                                if merged.frame_positions.insert(k, pos).is_some() {
                                    merged.ambiguous_positions.insert(k);
                                }
                            }
                            merged.ambiguous_positions.extend(seg.ambiguous_positions);
                            merged.server_info_packet_frames.extend(seg.server_info_packet_frames);
                            merged.manifest_packet_frames.extend(seg.manifest_packet_frames);
                            merged.missing_baseline_cids.extend(seg.missing_baseline_cids);
                            merged.raw_game_events.extend(seg.raw_game_events);
                            merged.deferred_usercmds.extend(seg.deferred_usercmds);
                            merged.drop_class_ticks.extend(seg.drop_class_ticks);
                            merged.fire_bullets_patch_ticks.extend(seg.fire_bullets_patch_ticks);
                            merged.max_particle_index =
                                merged.max_particle_index.max(seg.max_particle_index);
                            merged.userinfo_packet_frames.extend(seg.userinfo_packet_frames);
                            merged.has_legacy_userinfo_prefix |= seg.has_legacy_userinfo_prefix;
                            merged
                                .anim_timing_oversized_writes
                                .extend(seg.anim_timing_oversized_writes);
                        }
                        merged.checkpoint_before_ordinary_ticks.clear();
                        for &t in &merged.ordinary_packet_ticks {
                            if merged.first_kind_at_tick.get(&t) == Some(&CMD_FULL_PACKET) {
                                merged.checkpoint_before_ordinary_ticks.insert(t);
                            }
                        }
                        return Ok((finish_unified_scan(&ctx, merged)?, true));
                    }
                }
            }
        }
    }

    let mut st = new_scan_state(
        builder,
        Tables::default(),
        HashMap::new(),
        None,
        None,
        false,
        req.collect_usercmd_minima,
        false,
    );
    let mut decoder = snap::raw::Decoder::new();
    let mut dec_buf = Vec::new();
    let mut demo_pkt_scratch = CDemoPacket::default();
    let mut pkt_ent_scratch = CsvcMsgPacketEntities::default();
    match scan_frame_range(
        demo,
        &idx.frames,
        0,
        &ctx,
        &mut st,
        &mut decoder,
        &mut dec_buf,
        &mut demo_pkt_scratch,
        &mut pkt_ent_scratch,
        false,
    ) {
        Ok(()) => Ok((finish_unified_scan(&ctx, st)?, false)),
        Err(SegmentScanErr::Fatal(e)) => Err(e),
        Err(SegmentScanErr::Fallback) => unreachable!("sequential scan never triggers fallback"),
    }
}

#[cfg(all(test, feature = "fixture-tests"))]
mod unified_scan_tests {
    use super::*;
    use std::path::Path;

    #[test]
    fn unified_scan_parallel_matches_sequential() {
        let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("../src/parser/test_demo.dem");
        let demo = std::fs::read(&path).expect("read test_demo.dem");
        let idx = index::DemoIndex::build(&demo).expect("index test_demo.dem");
        let builder = BoundaryBuilder::new_schema_only(&demo).expect("builder test_demo.dem");
        let req = UnifiedScanRequest {
            include_agent_resource_audits: true,
            include_nuke_audits: false,
            extra_class_create_paths: AHashMap::new(),
            nuke_sig_fields: crate::upgrader::assets::NUKE_SIG_FIELDS,
            ag2_wanted_fields: crate::ag2_synth::AG2_WANTED_FIELD_NAMES,
            wanted_game_events: &[
                "weapon_fire",
                "weapon_reload",
                "item_equip",
                "player_jump",
                "player_hurt",
            ],
            capture_raw_game_events: true,
            collect_usercmd_minima: true,
            drop_class_name: Some("CInfoOffscreenPanoramaTexture"),
            patch_fire_bullets_sound_type: true,
            track_userinfo_scrub: true,
            anim_timing_watch_path: None,
        };
        let (seq, used_seq_par) =
            scan_unified_upgrader_data_using_builder_inner(&demo, &idx, &builder, &req, false)
                .expect("sequential unified scan");
        assert!(!used_seq_par);
        let (par, used_par) =
            scan_unified_upgrader_data_using_builder_inner(&demo, &idx, &builder, &req, true)
                .expect("parallel unified scan");
        assert!(used_par, "expected checkpoint-segment parallel scan to run without fallback on test_demo.dem");

        assert_eq!(par.events.len(), seq.events.len(), "events.len mismatch");
        for (i, (a, b)) in par.events.iter().zip(&seq.events).enumerate() {
            assert_eq!(
                (a.tick, a.entity, a.class_id, &a.class_name, a.serial, a.kind, a.checkpoint, a.frame_ordinal, a.frame_command),
                (b.tick, b.entity, b.class_id, &b.class_name, b.serial, b.kind, b.checkpoint, b.frame_ordinal, b.frame_command),
                "event[{i}] mismatch"
            );
        }
        assert_eq!(par.ordinary_lifecycle_ticks, seq.ordinary_lifecycle_ticks);
        assert_eq!(par.ag2_field_writes.len(), seq.ag2_field_writes.len(), "ag2_field_writes len");
        for (i, (a, b)) in par.ag2_field_writes.iter().zip(&seq.ag2_field_writes).enumerate() {
            assert_eq!(a.tick, b.tick, "ag2[{i}].tick");
            assert_eq!(a.entity, b.entity, "ag2[{i}].entity");
            assert_eq!(a.kind, b.kind, "ag2[{i}].kind");
            assert_eq!(format!("{:?}", a.value), format!("{:?}", b.value), "ag2[{i}].value");
        }
        assert_eq!(par.resource_writes.len(), seq.resource_writes.len(), "resource_writes len");
        for (i, (a, b)) in par.resource_writes.iter().zip(&seq.resource_writes).enumerate() {
            assert_eq!(
                (a.tick, a.entity, a.class_id, a.serial, &a.path, &a.name, &a.value),
                (b.tick, b.entity, b.class_id, b.serial, &b.path, &b.name, &b.value),
                "resource_writes[{i}] mismatch"
            );
        }
        assert_eq!(par.create_snapshots.len(), seq.create_snapshots.len(), "create_snapshots len");
        for (i, (a, b)) in par.create_snapshots.iter().zip(&seq.create_snapshots).enumerate() {
            assert_eq!(
                (a.frame_index, a.frame_command, a.field.tick, a.field.entity_id, a.field.class_id, a.field.serial, &a.field.field_path, &a.field.value),
                (b.frame_index, b.frame_command, b.field.tick, b.field.entity_id, b.field.class_id, b.field.serial, &b.field.field_path, &b.field.value),
                "create_snapshots[{i}] mismatch"
            );
        }
        assert_eq!(par.pawn_ordered_rows.len(), seq.pawn_ordered_rows.len(), "pawn_ordered_rows len");
        for (i, (a, b)) in par.pawn_ordered_rows.iter().zip(&seq.pawn_ordered_rows).enumerate() {
            assert_eq!(
                (a.frame_ordinal, a.message_ordinal, a.entry_ordinal, a.tick, a.entity, a.raw_command, a.checkpoint),
                (b.frame_ordinal, b.message_ordinal, b.entry_ordinal, b.tick, b.entity, b.raw_command, b.checkpoint),
                "pawn_ordered_rows[{i}] header mismatch"
            );
            assert_eq!(
                (a.class_id, a.serial, a.chronological_class_id, a.chronological_serial, a.chronology_state, a.identity_conflict),
                (b.class_id, b.serial, b.chronological_class_id, b.chronological_serial, b.chronology_state, b.identity_conflict),
                "pawn_ordered_rows[{i}] body mismatch"
            );
        }
        assert_eq!(par.packet_scan.ordinary_packet_ticks, seq.packet_scan.ordinary_packet_ticks);
        assert_eq!(par.packet_scan.checkpoint_ticks, seq.packet_scan.checkpoint_ticks);
        assert_eq!(par.packet_scan.checkpoint_before_ordinary_ticks, seq.packet_scan.checkpoint_before_ordinary_ticks);
        assert_eq!(par.packet_scan.net_ticks, seq.packet_scan.net_ticks);
        assert_eq!(par.packet_scan.game_events.len(), seq.packet_scan.game_events.len());
        assert_eq!(par.packet_scan.shots.len(), seq.packet_scan.shots.len());
        assert_eq!(par.raw_game_events, seq.raw_game_events);
        match (&par.usercmd_scan, &seq.usercmd_scan) {
            (Some(a), Some(b)) => {
                assert_eq!(a.generation_count, b.generation_count);
                assert_eq!(a.decode_failures, b.decode_failures);
                assert_eq!(a.qualified_witnesses.len(), b.qualified_witnesses.len());
                for (wa, wb) in a.qualified_witnesses.iter().zip(&b.qualified_witnesses) {
                    assert_eq!(
                        (wa.packet, wa.entity, wa.class_id, wa.serial, wa.full_wire14, wa.positive_semantics_qualified, wa.checkpoint_baseline_dependent),
                        (wb.packet, wb.entity, wb.class_id, wb.serial, wb.full_wire14, wb.positive_semantics_qualified, wb.checkpoint_baseline_dependent),
                    );
                }
            }
            (None, None) => {}
            _ => panic!("usercmd_scan presence mismatch"),
        }
        assert_eq!(par.frame_positions, seq.frame_positions);
        assert_eq!(par.ambiguous_positions, seq.ambiguous_positions);
        assert_eq!(par.server_info_packet_frames, seq.server_info_packet_frames);
        assert_eq!(par.manifest_packet_frames, seq.manifest_packet_frames);
        assert_eq!(par.missing_baseline_cids, seq.missing_baseline_cids);
        assert_eq!(par.drop_class_id, seq.drop_class_id);
        assert_eq!(par.drop_class_ticks, seq.drop_class_ticks);
        assert_eq!(par.fire_bullets_patch_ticks, seq.fire_bullets_patch_ticks);
        assert_eq!(par.max_particle_index, seq.max_particle_index);
        assert_eq!(par.userinfo_table_id, seq.userinfo_table_id);
        assert_eq!(par.userinfo_table_format, seq.userinfo_table_format);
        assert_eq!(par.userinfo_packet_frames, seq.userinfo_packet_frames);
        assert_eq!(par.has_legacy_userinfo_prefix, seq.has_legacy_userinfo_prefix);
        assert_eq!(par.anim_timing_oversized_writes, seq.anim_timing_oversized_writes);
    }
}

fn collect_create_snapshots(
    frame_index: usize,
    frame_command: u32,
    tick: i32,
    state: &State<'_>,
    wanted_paths_by_class: &[Vec<Vec<i32>>],
    frame_creates: &[(i32, u32, u32)],
    out: &mut Vec<UnifiedCreateSnapshot>,
) -> Result<()> {
    for &(entity_id, class_id, serial) in frame_creates {
        let Some(current) = state.entities.get(&entity_id) else {
            continue;
        };
        if current.class != class_id || current.serial != serial {
            continue;
        }
        let serializer = &state.classes[class_id as usize].serializer;
        for path in &wanted_paths_by_class[class_id as usize] {
            ensure!(path.len() <= 7, "audited field path exceeds max length");
            let mut fp = generate_fp();
            fp.last = path
                .len()
                .checked_sub(1)
                .context("empty audited field path")?;
            fp.path[..path.len()].copy_from_slice(path);
            let field = find_field(&fp, serializer)
                .with_context(|| format!("resolve audited field path {path:?}"))?;
            let (value, compact) = if let Some(bits) = current.values.get(&SmallPath::from_slice(path)) {
                let decoded = decode_stored_variant(bits, &get_decoder_from_field(field)?, state.qf)?;
                let c = CompactVal::from_variant(&decoded);
                (format!("{decoded:?}"), c)
            } else {
                ("<absent/default>".to_owned(), CompactVal::Absent)
            };
            out.push(UnifiedCreateSnapshot {
                frame_index,
                frame_command,
                field: AuditedEntityField {
                    tick,
                    entity_id,
                    class_id,
                    serial,
                    field_path: path.clone(),
                    field_name: field_name(field),
                    schema_type: field_schema_type(field),
                    value,
                },
                compact,
            });
        }
    }
    Ok(())
}
