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

enum PreDecodedMsg {
    PacketEntities(CsvcMsgPacketEntities),
    Raw(Vec<u8>),
}

enum PreDecodedFrame {
    Skip,
    StringTables(CDemoStringTables),
    FullPacket {
        string_table: Option<CDemoStringTables>,
        has_packet: bool,
        msgs: Vec<(usize, u32, PreDecodedMsg)>,
    },
    Packet {
        msgs: Vec<(usize, u32, PreDecodedMsg)>,
    },
}

enum MsgPayload<'a> {
    PacketEntities(&'a CsvcMsgPacketEntities),
    Raw(Vec<u8>),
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
    net_ticks: HashMap<i32, u32>,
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
    drop_class_ticks: AHashSet<i32>,
    fire_bullets_patch_ticks: AHashSet<i32>,
    max_particle_index: u32,
    userinfo_table_id: Option<u32>,
    userinfo_table_format: Option<crate::upgrader::assets::StringTableFormat>,
    userinfo_packet_frames: Vec<usize>,
    has_legacy_userinfo_prefix: bool,
    anim_timing_oversized_writes: Vec<(i32, i32, u32, u32, bool)>,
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

fn decode_frame_for_scan(
    demo: &[u8],
    frame: &FrameRef,
    decoder: &mut snap::raw::Decoder,
    dec_buf: &mut Vec<u8>,
    demo_pkt_scratch: &mut CDemoPacket,
) -> Result<PreDecodedFrame> {
    match frame.cmd {
        CMD_STRING_TABLES => {
            let raw = decompress_frame_into(demo, frame, decoder, dec_buf)?;
            Ok(PreDecodedFrame::StringTables(CDemoStringTables::decode(raw)?))
        }
        CMD_FULL_PACKET => {
            let raw = decompress_frame_into(demo, frame, decoder, dec_buf)?;
            let full = CDemoFullPacket::decode(raw)?;
            let mut msgs = Vec::new();
            let has_packet = if let Some(packet) = full.packet {
                bitwriter::for_each_message_filtered_indexed(
                    packet.data(),
                    want_full_packet_msg,
                    |message_ordinal, msg_type, msg_payload| {
                        let decoded = if msg_type == 55 {
                            PreDecodedMsg::PacketEntities(CsvcMsgPacketEntities::decode(
                                msg_payload.as_slice(),
                            )?)
                        } else {
                            PreDecodedMsg::Raw(msg_payload)
                        };
                        msgs.push((message_ordinal, msg_type, decoded));
                        Ok(())
                    },
                )?;
                true
            } else {
                false
            };
            Ok(PreDecodedFrame::FullPacket {
                string_table: full.string_table,
                has_packet,
                msgs,
            })
        }
        CMD_SIGNON_PACKET | CMD_PACKET => {
            let raw = decompress_frame_into(demo, frame, decoder, dec_buf)?;
            demo_pkt_scratch.clear();
            demo_pkt_scratch.merge(raw)?;
            let mut msgs = Vec::new();
            bitwriter::for_each_message_filtered_indexed(
                demo_pkt_scratch.data(),
                want_packet_msg,
                |message_ordinal, msg_type, msg_payload| {
                    let decoded = if msg_type == 55 {
                        PreDecodedMsg::PacketEntities(CsvcMsgPacketEntities::decode(
                            msg_payload.as_slice(),
                        )?)
                    } else {
                        PreDecodedMsg::Raw(msg_payload)
                    };
                    msgs.push((message_ordinal, msg_type, decoded));
                    Ok(())
                },
            )?;
            Ok(PreDecodedFrame::Packet { msgs })
        }
        _ => Ok(PreDecodedFrame::Skip),
    }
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
            if let Ok(t) = CnetMsgTick::decode(msg_payload.as_slice()) {
                if let Some(val) = t.tick {
                    if is_checkpoint {
                        st.net_ticks.entry(tick).or_insert(val);
                    } else {
                        st.net_ticks.insert(tick, val);
                    }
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
                payload: msg_payload,
            };
            st.table_state.message(&message)?;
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
            if let Some(ref mut tracker) = st.usercmd_tracker {
                tracker.ingest_user_commands(&msg_payload, tick, is_checkpoint, false)?;
            }
        }
        145 => {
            let MsgPayload::Raw(msg_payload) = payload else {
                unreachable!();
            };
            if let Some(pidx) = crate::upgrader::wire::pb_opt_varint(&msg_payload, 2)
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
            record_event_dictionary(&msg_payload, &mut st.dictionary)?;
        }
        GE_SOURCE1_LEGACY_GAME_EVENT if !is_checkpoint => {
            let MsgPayload::Raw(msg_payload) = payload else {
                unreachable!();
            };
            if let Some(ev) = decode_wanted_game_event(
                tick,
                &msg_payload,
                &st.dictionary,
                ctx.req.wanted_game_events,
            ) {
                st.game_events_out.push(ev);
            }
            if ctx.req.capture_raw_game_events {
                st.raw_game_events.push((tick, msg_payload));
            }
        }
        GE_FIRE_BULLETS if !is_checkpoint => {
            let MsgPayload::Raw(msg_payload) = payload else {
                unreachable!();
            };
            if ctx.req.patch_fire_bullets_sound_type
                && crate::upgrader::wire::pb_opt_varint(&msg_payload, 10)
                    .ok()
                    .flatten()
                    == Some(10)
            {
                st.fire_bullets_patch_ticks.insert(tick);
            }
            if let Some(shot) = decode_shot_message(frame.index, tick, &msg_payload) {
                st.shots_out.push(shot);
            }
        }
        55 => {
            let MsgPayload::PacketEntities(pkt_ent) = payload else {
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
            st.state.observe_inner_filtered_with_ag2(
                pkt_ent,
                tick,
                frame_ordinal,
                frame.cmd,
                -1,
                i32::MIN,
                i32::MAX,
                ctx.write_filter,
                &mut st.resource_writes,
                Some((
                    &ctx.ag2_wanted_set,
                    &ctx.ag2_class_mask,
                    Some(&ctx.ag2_lookups),
                    &mut st.ag2_field_writes,
                )),
                resource_mask_opt,
                extra_watch,
                &mut st.events,
                is_checkpoint,
                None,
                Some(&mut st.observed_buf),
                ValueTracking::CreateForClasses(&ctx.wanted_create_class_mask),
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
    let initial_state = State {
        classes: &builder.classes,
        qf: &builder.qf,
        huf: &builder.huf,
        entities: BTreeMap::new(),
        baselines: BTreeMap::new(),
        baseline_entries: Vec::new(),
        alternate_baselines: BTreeMap::new(),
        non_transmitted: BTreeSet::new(),
        template: None,
        decoded_class_baselines: AHashMap::new(),
    };
    let table_state = Tables::default();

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
    let mut st = ScanState {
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
        dictionary: HashMap::new(),
        game_events_out: Vec::new(),
        shots_out: Vec::new(),
        frame_positions: AHashMap::new(),
        ambiguous_positions: AHashSet::new(),
        server_info_packet_frames: Vec::new(),
        manifest_packet_frames: Vec::new(),
        missing_baseline_cids: BTreeSet::new(),
        raw_game_events: Vec::new(),
        usercmd_tracker: req
            .collect_usercmd_minima
            .then(crate::recorded_command_minima::UserCmdMinimaTracker::new),
        drop_class_ticks: AHashSet::new(),
        fire_bullets_patch_ticks: AHashSet::new(),
        max_particle_index: 0,
        userinfo_table_id: None,
        userinfo_table_format: None,
        userinfo_packet_frames: Vec::new(),
        has_legacy_userinfo_prefix: false,
        anim_timing_oversized_writes: Vec::new(),
    };

    if !crate::in_batch_worker() && idx.frames.len() >= 1024 {
        const DECODE_BATCH: usize = 2048;
        for (chunk_idx, chunk) in idx.frames.chunks(DECODE_BATCH).enumerate() {
            let base_ordinal = chunk_idx * DECODE_BATCH;
            let decoded: Vec<PreDecodedFrame> = chunk
                .par_iter()
                .map_init(
                    || {
                        (
                            snap::raw::Decoder::new(),
                            Vec::new(),
                            CDemoPacket::default(),
                        )
                    },
                    |(decoder, dec_buf, demo_pkt_scratch), frame| {
                        decode_frame_for_scan(demo, frame, decoder, dec_buf, demo_pkt_scratch)
                    },
                )
                .collect::<Result<Vec<_>>>()?;
            for (offset, pre) in decoded.into_iter().enumerate() {
                let frame_ordinal = base_ordinal + offset;
                let frame = &chunk[offset];
                let tick = frame.tick();
                match pre {
                    PreDecodedFrame::Skip => {}
                    PreDecodedFrame::StringTables(tables) => {
                        apply_string_tables_snapshot(tables, &ctx, &mut st);
                    }
                    PreDecodedFrame::FullPacket {
                        string_table,
                        has_packet,
                        msgs,
                    } => {
                        begin_full_packet_frame(frame, tick, string_table, &ctx, &mut st);
                        if !has_packet {
                            continue;
                        }
                        st.frame_creates.clear();
                        st.seen_frame_creates.clear();
                        for (message_ordinal, msg_type, msg) in msgs {
                            let payload = match msg {
                                PreDecodedMsg::PacketEntities(ref pe) => {
                                    MsgPayload::PacketEntities(pe)
                                }
                                PreDecodedMsg::Raw(bytes) => MsgPayload::Raw(bytes),
                            };
                            apply_scan_message(
                                frame_ordinal,
                                frame,
                                tick,
                                message_ordinal,
                                msg_type,
                                payload,
                                true,
                                false,
                                &ctx,
                                &mut st,
                            )?;
                        }
                        flush_frame_creates(frame, tick, &ctx, &mut st)?;
                    }
                    PreDecodedFrame::Packet { msgs } => {
                        let is_ordinary_pkt = frame.cmd == CMD_PACKET;
                        if is_ordinary_pkt {
                            begin_ordinary_packet_frame(frame, tick, &mut st);
                        }
                        st.frame_creates.clear();
                        st.seen_frame_creates.clear();
                        for (message_ordinal, msg_type, msg) in msgs {
                            let payload = match msg {
                                PreDecodedMsg::PacketEntities(ref pe) => {
                                    MsgPayload::PacketEntities(pe)
                                }
                                PreDecodedMsg::Raw(bytes) => MsgPayload::Raw(bytes),
                            };
                            apply_scan_message(
                                frame_ordinal,
                                frame,
                                tick,
                                message_ordinal,
                                msg_type,
                                payload,
                                false,
                                is_ordinary_pkt,
                                &ctx,
                                &mut st,
                            )?;
                        }
                        flush_frame_creates(frame, tick, &ctx, &mut st)?;
                    }
                }
            }
        }
    } else {
        let mut decoder = snap::raw::Decoder::new();
        let mut dec_buf = Vec::new();
        let mut demo_pkt_scratch = CDemoPacket::default();
        let mut pkt_ent_scratch = CsvcMsgPacketEntities::default();
        for (frame_ordinal, frame) in idx.frames.iter().enumerate() {
            let tick = frame.tick();
            match frame.cmd {
                CMD_STRING_TABLES => {
                    let raw = decompress_frame_into(demo, frame, &mut decoder, &mut dec_buf)?;
                    let tables = CDemoStringTables::decode(raw)?;
                    apply_string_tables_snapshot(tables, &ctx, &mut st);
                }
                CMD_FULL_PACKET => {
                    let raw = decompress_frame_into(demo, frame, &mut decoder, &mut dec_buf)?;
                    let full = CDemoFullPacket::decode(raw)?;
                    begin_full_packet_frame(frame, tick, full.string_table, &ctx, &mut st);
                    let Some(packet) = full.packet else {
                        continue;
                    };
                    st.frame_creates.clear();
                    st.seen_frame_creates.clear();
                    bitwriter::for_each_message_filtered_indexed(
                        packet.data(),
                        want_full_packet_msg,
                        |message_ordinal, msg_type, msg_payload| {
                            let payload = if msg_type == 55 {
                                pkt_ent_scratch.clear();
                                pkt_ent_scratch.merge(msg_payload.as_slice())?;
                                MsgPayload::PacketEntities(&pkt_ent_scratch)
                            } else {
                                MsgPayload::Raw(msg_payload)
                            };
                            apply_scan_message(
                                frame_ordinal,
                                frame,
                                tick,
                                message_ordinal,
                                msg_type,
                                payload,
                                true,
                                false,
                                &ctx,
                                &mut st,
                            )
                        },
                    )?;
                    flush_frame_creates(frame, tick, &ctx, &mut st)?;
                }
                CMD_SIGNON_PACKET | CMD_PACKET => {
                    let is_ordinary_pkt = frame.cmd == CMD_PACKET;
                    if is_ordinary_pkt {
                        begin_ordinary_packet_frame(frame, tick, &mut st);
                    }
                    let raw = decompress_frame_into(demo, frame, &mut decoder, &mut dec_buf)?;
                    demo_pkt_scratch.clear();
                    demo_pkt_scratch.merge(raw)?;
                    st.frame_creates.clear();
                    st.seen_frame_creates.clear();
                    bitwriter::for_each_message_filtered_indexed(
                        demo_pkt_scratch.data(),
                        want_packet_msg,
                        |message_ordinal, msg_type, msg_payload| {
                            let payload = if msg_type == 55 {
                                pkt_ent_scratch.clear();
                                pkt_ent_scratch.merge(msg_payload.as_slice())?;
                                MsgPayload::PacketEntities(&pkt_ent_scratch)
                            } else {
                                MsgPayload::Raw(msg_payload)
                            };
                            apply_scan_message(
                                frame_ordinal,
                                frame,
                                tick,
                                message_ordinal,
                                msg_type,
                                payload,
                                false,
                                is_ordinary_pkt,
                                &ctx,
                                &mut st,
                            )
                        },
                    )?;
                    flush_frame_creates(frame, tick, &ctx, &mut st)?;
                }
                _ => {}
            }
        }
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
            net_ticks,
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
