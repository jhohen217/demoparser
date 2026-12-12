use anyhow::Context;

mod bitwriter;
mod boundary;
mod cli;
mod frame;
mod index;
mod plan;
pub mod poserecipe;
mod props;
mod retarget;
mod rounds;
mod serverinfo;
mod suppress;
pub mod trim;
mod write;

pub use cli::{run_from, run_trim, run_trim_with_converter, verify_demo_file, TrimArgs};
pub use trim::{
    inspect_existing_round_clips, inspect_round_trim_metadata, inspect_verified_clip, map_demo,
    round_tick_window, source_demo_stem, trim_rounds_verified, trim_rounds_verified_with_bytes,
    trim_rounds_verified_with_source_data, trim_rounds_verified_with_source_data_and_upgrader,
    DemoData, ParserWindowBuilder, RoundTrimMetadata, VerifiedClipInspection,
    VerifiedRoundTrimOutcome, VerifiedRoundTrimRequest, VerifiedTrimOptions, DEFAULT_TAIL_TICKS,
    VERIFIED_TRIM_FORMAT_VERSION,
};
mod recorded_usercmd;
pub use recorded_usercmd::decode_recorded_usercmd;
mod recorded_command_minima;
pub use recorded_command_minima::inspect_recorded_command_minima;
pub mod ag2_synth;
pub mod upgrader;

std::thread_local! {
    static IN_BATCH_WORKER: std::cell::Cell<bool> = const { std::cell::Cell::new(false) };
}

pub(crate) struct BatchWorkerGuard(bool);

impl BatchWorkerGuard {
    pub(crate) fn enter(active: bool) -> Self {
        let prev = IN_BATCH_WORKER.with(|flag| {
            let prev = flag.get();
            flag.set(active);
            prev
        });
        Self(prev)
    }
}

impl Drop for BatchWorkerGuard {
    fn drop(&mut self) {
        IN_BATCH_WORKER.with(|flag| flag.set(self.0));
    }
}

pub(crate) fn in_batch_worker() -> bool {
    IN_BATCH_WORKER.with(std::cell::Cell::get)
}

pub(crate) fn maybe_join<A, B, RA, RB>(a: A, b: B) -> (RA, RB)
where
    A: FnOnce() -> RA + Send,
    B: FnOnce() -> RB + Send,
    RA: Send,
    RB: Send,
{
    if IN_BATCH_WORKER.with(std::cell::Cell::get) {
        (a(), b())
    } else {
        rayon::join(a, b)
    }
}

pub use boundary::HudWeaponStateSeed;
pub use boundary::PawnMeshGroupRemap;
pub use boundary::RestorePoseSeed;
pub use boundary::WeaponTimingSeed;
pub use boundary::{
    borrow_generated_body_native_zero_exit, qualify_native_body_zero_restore, NativeBodyZeroRestore,
};
pub use boundary::{borrow_generated_body_state, BorrowedBodyMapping, BorrowedBodyTick};
pub use boundary::{
    borrow_systemic_generated_body_state, qualify_systemic_native_body_zero_restore,
    validate_systemic_body_mapping, SystemicBodyGroup, SystemicBodyMapping,
    SystemicNativeZeroRestore,
};
pub use boundary::{
    borrow_systemic_generated_body_state_v4, qualify_systemic_body_v4_native_boundaries,
    validate_systemic_body_v4_contract, validate_systemic_body_v4_sources, SystemicBodyV4Actor,
    SystemicBodyV4Contract, SystemicBodyV4Group, SystemicBodyV4Island, SystemicBodyV4NativeProof,
    SystemicBodyV4OwnerInterval, SystemicBodyV4Seam,
};
pub use boundary::{
    borrow_systemic_generated_body_state_v5, qualify_systemic_body_v5_native_boundaries,
    validate_systemic_body_v5_contract, validate_systemic_body_v5_sources, SystemicBodyV5Actor,
    SystemicBodyV5Contract, SystemicBodyV5Group, SystemicBodyV5Island, SystemicBodyV5NativeProof,
    SystemicBodyV5OwnerInterval, SystemicBodyV5PacketBoundary, SystemicBodyV5Seam,
};
pub use boundary::{AuditedEntityField, EntityFieldAuditQuery};
mod resident_field_stream;
pub use resident_field_stream::{
    audit_resident_field_groups_with_packet_roles, write_resident_field_stream,
    write_resident_field_stream_with_packet_roles,
};

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
pub struct TypedResourceFieldWrite {
    pub tick: i32,
    pub entity_id: i32,
    pub class_id: u32,
    pub serial: u32,
    pub field_path: Vec<i32>,
    pub field_name: String,
    pub schema_type: String,
    pub value: String,
}

fn is_resource_handle_schema_type(schema_type: &str) -> bool {
    let outer = schema_type.trim().split(['<', '[', '*', ' ']).next().unwrap_or("");
    outer == "CStrongHandle" || outer == "ResourceId_t"
}

/// Export resource leaves identified by serializer type, never by integer width.
pub fn inspect_restore_typed_resource_field_writes(
    demo: &[u8],
) -> anyhow::Result<Vec<TypedResourceFieldWrite>> {
    let idx = index::DemoIndex::build(demo)?;
    let writes = boundary::field_writes_resource_handles(demo, &idx)?;
    Ok(writes.into_iter().filter_map(|write| {
        let schema_type = write.schema_type?;
        is_resource_handle_schema_type(&schema_type).then_some(TypedResourceFieldWrite {
            tick: write.tick,
            entity_id: write.entity,
            class_id: write.class_id,
            serial: write.serial,
            field_path: write.path,
            field_name: write.name,
            schema_type,
            value: write.value,
        })
    }).collect())
}

pub use boundary::{ScheduledFieldWrite, ScheduledScalar, SmallPath};
pub use boundary::{inspect_scheduled_quantized_encodings, QuantizedScalarEncodingAudit, ScheduledQuantizedEncodingAudit};
pub use boundary::{inspect_scheduled_scalar_encodings, ScheduledScalarEncodingAudit};
pub use boundary::write_packet_inventory_economy_jsonl;

/// Decode selected resident entity fields at exact tick/class/serial boundaries without editing
/// the demo. Replays network string-table messages in packet order so entity creates see
/// class and alternate baselines as well as subsequent packet writes.
pub fn audit_restore_entity_fields(
    demo: &[u8],
    queries: Vec<EntityFieldAuditQuery>,
) -> anyhow::Result<Vec<AuditedEntityField>> {
    audit_restore_entity_fields_impl(demo, queries, true)
}

/// Compatibility alias for the network-table-aware resident field audit.
pub fn audit_restore_entity_fields_network_tables(
    demo: &[u8],
    queries: Vec<EntityFieldAuditQuery>,
) -> anyhow::Result<Vec<AuditedEntityField>> {
    audit_restore_entity_fields_impl(demo, queries, true)
}

fn audit_restore_entity_fields_impl(
    demo: &[u8],
    queries: Vec<EntityFieldAuditQuery>,
    network_tables: bool,
) -> anyhow::Result<Vec<AuditedEntityField>> {
    use anyhow::ensure;
    ensure!(
        !queries.is_empty(),
        "entity field audit query list is empty"
    );
    for query in &queries {
        ensure!(
            (0..32768).contains(&query.entity_id),
            "audited entity index is invalid"
        );
        ensure!(
            query.serial < (1 << 17),
            "audited entity serial exceeds 17 bits"
        );
        // An empty list requests all resident fields, including fields inherited from baseline.
        ensure!(
            query
                .field_paths
                .iter()
                .all(|path| !path.is_empty() && path.len() <= 7),
            "audited field path is empty or too long"
        );
    }
    let edit = boundary::EntityEdit {
        audit_entity_fields: queries.clone(),
        from_tick: i32::MIN,
        to_tick: i32::MAX,
        ..Default::default()
    };
    let stats = walk_read_only_entity_audit(demo, edit, network_tables)?;
    let found = stats
        .audited_entity_fields
        .iter()
        .map(|row| (row.tick, row.entity_id, row.serial, row.field_path.clone()))
        .collect::<std::collections::BTreeSet<_>>();
    for query in &queries {
        if query.field_paths.is_empty() {
            let first_path = (query.tick, query.entity_id, query.serial, Vec::new());
            ensure!(
                found
                    .range(first_path..)
                    .next()
                    .is_some_and(|(tick, entity, serial, _)| *tick == query.tick
                        && *entity == query.entity_id
                        && *serial == query.serial),
                "audited entity {} serial {} had no snapshot at tick {}",
                query.entity_id,
                query.serial,
                query.tick
            );
            continue;
        }
        for path in &query.field_paths {
            ensure!(
                found.contains(&(query.tick, query.entity_id, query.serial, path.clone())),
                "audited field {:?} was absent on entity {} serial {} at tick {}",
                path,
                query.entity_id,
                query.serial,
                query.tick
            );
        }
    }
    Ok(stats.audited_entity_fields)
}

#[derive(Clone, Debug, Default, serde::Deserialize, serde::Serialize)]
pub struct PawnMeshGroupRemapStats {
    pub matched: std::collections::BTreeMap<i32, usize>,
    pub rewritten: std::collections::BTreeMap<i32, usize>,
}

/// Rewrite explicitly transmitted pawn mesh-group masks under a strict
/// entity/class/model/current-value guard. Packet creates, ordinary updates,
/// and full-packet checkpoint copies all pass through the same entity walker.
pub fn remap_restore_pawn_mesh_groups(
    demo: &[u8],
    remaps: Vec<PawnMeshGroupRemap>,
) -> anyhow::Result<(Vec<u8>, PawnMeshGroupRemapStats)> {
    use anyhow::ensure;
    validate_pawn_mesh_group_remaps(&remaps)?;
    let expected_ids = remaps
        .iter()
        .map(|r| r.entity_id)
        .collect::<std::collections::BTreeSet<_>>();
    let edit = boundary::EntityEdit {
        pawn_mesh_group_remaps: remaps,
        from_tick: i32::MIN,
        to_tick: i32::MAX,
        ..Default::default()
    };
    let (out, stats) = rewrite_restore_entity_fields(demo, edit)?;
    for id in expected_ids {
        ensure!(
            stats
                .pawn_mesh_group_masks_matched
                .get(&id)
                .copied()
                .unwrap_or(0)
                > 0,
            "mesh-group manifest target pawn {id} had no matching explicit mask field"
        );
    }
    ensure!(
        stats.identity_failures == 0,
        "{} entity packet rewrites failed readback",
        stats.identity_failures
    );
    Ok((
        out,
        PawnMeshGroupRemapStats {
            matched: stats.pawn_mesh_group_masks_matched,
            rewritten: stats.pawn_mesh_group_masks_rewritten,
        },
    ))
}

fn validate_pawn_mesh_group_remaps(remaps: &[PawnMeshGroupRemap]) -> anyhow::Result<()> {
    use anyhow::ensure;
    ensure!(!remaps.is_empty(), "mesh-group remap manifest is empty");
    let mut keys = std::collections::BTreeSet::new();
    for remap in remaps {
        ensure!(
            (0..32768).contains(&remap.entity_id),
            "mesh-group pawn entity index is invalid"
        );
        ensure!(
            remap.class_name == "CCSPlayerPawn",
            "mesh-group manifest schema class must be CCSPlayerPawn (runtime RTTI C_CSPlayerPawn)"
        );
        ensure!(
            !remap.model_field_path.is_empty(),
            "mesh-group model guard path is empty"
        );
        ensure!(
            remap.mask_path == [12, 17],
            "mesh-group mask path must be [12,17]"
        );
        ensure!(
            remap.model_handle != 0,
            "mesh-group model guard handle is zero"
        );
        if let Some(serial) = remap.serial {
            ensure!(serial < (1 << 17), "mesh-group pawn serial exceeds 17 bits");
        }
        ensure!(
            keys.insert(remap.entity_id),
            "duplicate mesh-group manifest target for entity {}",
            remap.entity_id
        );
    }
    Ok(())
}

#[cfg(test)]
mod pawn_mesh_group_manifest_tests {
    use super::*;

    fn valid() -> PawnMeshGroupRemap {
        PawnMeshGroupRemap {
            entity_id: 298,
            serial: Some(4),
            class_name: "CCSPlayerPawn".into(),
            model_field_path: vec![12, 10],
            model_handle: 0x1234,
            mask_path: vec![12, 17],
            old_mask: 4,
            new_mask: 1,
            preserve_mask_bits: 0,
        }
    }

    #[test]
    fn accepts_only_explicit_pawn_model_and_old_mask_guards() {
        assert!(validate_pawn_mesh_group_remaps(&[valid()]).is_ok());
        let mut wrong_class = valid();
        wrong_class.class_name = "C_CSPlayerPawn".into();
        assert!(validate_pawn_mesh_group_remaps(&[wrong_class]).is_err());
        let mut wrong_mask_path = valid();
        wrong_mask_path.mask_path = vec![12, 16];
        assert!(validate_pawn_mesh_group_remaps(&[wrong_mask_path]).is_err());
        let mut identity = valid();
        identity.new_mask = identity.old_mask;
        assert!(validate_pawn_mesh_group_remaps(&[identity]).is_ok());
        assert!(validate_pawn_mesh_group_remaps(&[valid(), valid()]).is_err());
    }
}

/// Read-only cached vector bounds with exact packet/create/field ordering.
pub fn audit_restore_cached_ag2_bounds(
    demo: &[u8],
    pawns: &[i32],
) -> anyhow::Result<serde_json::Value> {
    boundary::audit_cached_ag2_bounds(demo, pawns)
}

/// Apply exact scheduled scalar writes while walking the original entity stream.
/// Field paths are explicit and checked against the target class serializer.
pub fn apply_scheduled_entity_writes(
    demo: &[u8],
    writes: Vec<ScheduledFieldWrite>,
) -> anyhow::Result<(Vec<u8>, usize)> {
    apply_scheduled_entity_writes_with_create(demo, writes, false)
}

/// Apply exact scheduled scalar writes while walking the original entity stream.
///
/// When `allow_create_writes` is true, a scheduled write may be inserted directly
/// into an existing create entry for the exact class/serial lifetime at that tick.
/// Writes to absent entities are never converted into synthetic creates. The
/// existing API remains delta-only by calling this with `false`.
pub fn apply_scheduled_entity_writes_with_create(
    demo: &[u8],
    writes: Vec<ScheduledFieldWrite>,
    allow_create_writes: bool,
) -> anyhow::Result<(Vec<u8>, usize)> {
    apply_scheduled_entity_writes_mode(demo, writes, allow_create_writes, false, false)
}

/// Opt in to replacing existing delta leaves at exactly scheduled lifetimes.
/// Missing entities, duplicate planned cells and decoder/type mismatches remain
/// errors. Vector writes retain the normal descendant-pruning behavior.
pub fn replace_scheduled_entity_writes_with_create(
    demo: &[u8],
    writes: Vec<ScheduledFieldWrite>,
    allow_create_writes: bool,
) -> anyhow::Result<(Vec<u8>, usize)> {
    apply_scheduled_entity_writes_mode(demo, writes, allow_create_writes, false, true)
}

/// Apply scheduled scalar writes exclusively inside matching existing create
/// entries. Same-tick deltas are ignored, and unmatched rows fail the final
/// applied-count check instead of becoming synthetic updates.
pub fn apply_scheduled_entity_writes_create_only(
    demo: &[u8],
    writes: Vec<ScheduledFieldWrite>,
) -> anyhow::Result<(Vec<u8>, usize)> {
    apply_scheduled_entity_writes_mode(demo, writes, true, true, false)
}

#[derive(Clone, Copy, Debug, Default)]
pub struct ScheduledWriteOptions {
    pub skip_verify_rebuilt: bool,
    pub compress_rewritten: bool,
    pub compress_all_uncompressed: bool,
    pub parallel_single_clip: bool,
}

pub type Stage6FramePatcher<'a> =
    dyn Fn(&frame::FrameRef, &[u8]) -> anyhow::Result<Option<Vec<u8>>> + Sync + 'a;

/// Extra fused Stage 6 transformations folded into the same single pass as `ScheduledFieldWrite`s.
#[derive(Default)]
pub struct Stage6FrameHooks<'a> {
    pub drop_class_ids: ahash::AHashSet<u32>,
    pub drop_class_ticks: ahash::AHashSet<i32>,
    pub fire_bullets_patch_ticks: ahash::AHashSet<i32>,
    pub extra_net_messages_by_tick: ahash::AHashMap<i32, Vec<(u32, Vec<u8>)>>,
    pub packet_patch_frames: ahash::AHashSet<usize>,
    pub patch_string_and_manifest_frames: bool,
    pub frame_patcher: Option<&'a Stage6FramePatcher<'a>>,
}

impl<'a> Stage6FrameHooks<'a> {
    #[inline]
    fn has_any_work(&self) -> bool {
        !self.drop_class_ids.is_empty()
            || !self.fire_bullets_patch_ticks.is_empty()
            || !self.extra_net_messages_by_tick.is_empty()
            || !self.packet_patch_frames.is_empty()
            || (self.patch_string_and_manifest_frames && self.frame_patcher.is_some())
    }

    #[inline]
    fn frame_needs_patch(&self, frame: &frame::FrameRef) -> bool {
        if self.frame_patcher.is_none() {
            return false;
        }
        if self.packet_patch_frames.contains(&frame.index) {
            return frame.cmd == frame::CMD_PACKET;
        }
        self.patch_string_and_manifest_frames
            && matches!(
                frame.cmd,
                frame::CMD_STRING_TABLES
                    | frame::CMD_SIGNON_PACKET
                    | frame::CMD_FULL_PACKET
                    | frame::CMD_SPAWN_GROUPS
            )
    }

    fn max_tick(&self) -> Option<i32> {
        self.fire_bullets_patch_ticks
            .iter()
            .copied()
            .chain(self.extra_net_messages_by_tick.keys().copied())
            .max()
    }
}

/// Apply scheduled create writes and ordinary delta/synthetic writes in a single demo pass.
pub fn apply_scheduled_entity_writes_combined(
    demo: &[u8],
    create_writes: Vec<ScheduledFieldWrite>,
    ordinary_writes: Vec<ScheduledFieldWrite>,
) -> anyhow::Result<(Vec<u8>, usize, usize)> {
    apply_scheduled_entity_writes_combined_with_opts(
        demo,
        create_writes,
        ordinary_writes,
        ScheduledWriteOptions::default(),
        None,
    )
}

pub fn apply_scheduled_entity_writes_combined_with_opts(
    demo: &[u8],
    create_writes: Vec<ScheduledFieldWrite>,
    ordinary_writes: Vec<ScheduledFieldWrite>,
    opts: ScheduledWriteOptions,
    precomputed_events: Option<&[boundary::EntityEvent]>,
) -> anyhow::Result<(Vec<u8>, usize, usize)> {
    let create_count = create_writes.len();
    let ordinary_count = ordinary_writes.len();
    if create_count == 0 && ordinary_count == 0 {
        return Ok((demo.to_vec(), 0, 0));
    }
    if create_count > 0 && ordinary_count == 0 && !opts.compress_rewritten && !opts.compress_all_uncompressed && !opts.skip_verify_rebuilt && !opts.parallel_single_clip {
        let (out, applied) = apply_scheduled_entity_writes_create_only(demo, create_writes)?;
        return Ok((out, applied, 0));
    }
    if create_count == 0 && ordinary_count > 0 && !opts.compress_rewritten && !opts.compress_all_uncompressed && !opts.skip_verify_rebuilt && !opts.parallel_single_clip {
        let (out, applied) = replace_scheduled_entity_writes_with_create(demo, ordinary_writes, false)?;
        return Ok((out, 0, applied));
    }
    let idx = index::DemoIndex::build(demo)?;
    let builder = boundary::BoundaryBuilder::new_schema_only(demo)?;
    apply_scheduled_entity_writes_combined_with_builder(
        demo,
        &idx,
        &builder,
        create_writes,
        ordinary_writes,
        opts,
        precomputed_events,
    )
}

/// Apply scheduled create and ordinary writes reusing a pre-built `DemoIndex` and `BoundaryBuilder`.
pub fn apply_scheduled_entity_writes_combined_with_builder(
    demo: &[u8],
    idx: &index::DemoIndex,
    builder: &boundary::BoundaryBuilder,
    create_writes: Vec<ScheduledFieldWrite>,
    ordinary_writes: Vec<ScheduledFieldWrite>,
    opts: ScheduledWriteOptions,
    precomputed_events: Option<&[boundary::EntityEvent]>,
) -> anyhow::Result<(Vec<u8>, usize, usize)> {
    apply_scheduled_entity_writes_stage6_with_builder(
        demo,
        idx,
        builder,
        create_writes,
        ordinary_writes,
        opts,
        precomputed_events,
        &Stage6FrameHooks::default(),
    )
}

/// Fused Stage 6 single-pass rewriter combining scheduled entity writes, entity class drops,
/// `GE_FireBullets` patches, pre-`NET_TICK` message injection, and manifest/baseline/userinfo frame patches.
pub struct Stage6ChunkedOutput {
    pub header: [u8; 16],
    pub chunks: Vec<Vec<u8>>,
    pub total_len: usize,
}

impl Stage6ChunkedOutput {
    pub fn into_bytes(self) -> Vec<u8> {
        let Self {
            header,
            chunks,
            total_len,
        } = self;
        if !in_batch_worker() && total_len >= 1_000_000 && chunks.len() > 1 {
            use rayon::prelude::*;
            let mut buf: Vec<u8> = Vec::with_capacity(total_len);
            {
                let spare = &mut buf.spare_capacity_mut()[..total_len];
                // SAFETY: `spare.len() == total_len >= 16` and `header.len() == 16`.
                unsafe {
                    std::ptr::copy_nonoverlapping(
                        header.as_ptr(),
                        spare.as_mut_ptr().cast::<u8>(),
                        16,
                    );
                }
                let mut tail = &mut spare[16..];
                let mut jobs = Vec::with_capacity(chunks.len());
                for c_bytes in chunks {
                    let len = c_bytes.len();
                    let (dst, rest) = tail.split_at_mut(len);
                    tail = rest;
                    jobs.push((dst, c_bytes));
                }
                debug_assert!(tail.is_empty());
                jobs.into_par_iter().for_each(|(dst, src)| {
                    debug_assert_eq!(dst.len(), src.len());
                    // SAFETY: `dst` and `src` have equal length and disjoint memory.
                    unsafe {
                        std::ptr::copy_nonoverlapping(
                            src.as_ptr(),
                            dst.as_mut_ptr().cast::<u8>(),
                            src.len(),
                        );
                    }
                });
            }
            // SAFETY: header `[0..16]` and every chunk slice summing to `total_len - 16` have been written.
            unsafe {
                buf.set_len(total_len);
            }
            return buf;
        }
        let mut buf = Vec::with_capacity(total_len);
        buf.extend_from_slice(&header);
        for c_bytes in chunks {
            buf.extend_from_slice(&c_bytes);
        }
        buf
    }
}

#[allow(clippy::too_many_arguments)]
pub fn apply_scheduled_entity_writes_stage6_chunked_with_builder(
    demo: &[u8],
    idx: &index::DemoIndex,
    builder: &boundary::BoundaryBuilder,
    create_writes: Vec<ScheduledFieldWrite>,
    ordinary_writes: Vec<ScheduledFieldWrite>,
    opts: ScheduledWriteOptions,
    precomputed_events: Option<&[boundary::EntityEvent]>,
    hooks: &Stage6FrameHooks<'_>,
) -> anyhow::Result<(Stage6ChunkedOutput, usize, usize)> {
    use anyhow::ensure;
    let create_count = create_writes.len();
    let ordinary_count = ordinary_writes.len();
    if create_count == 0
        && ordinary_count == 0
        && !hooks.has_any_work()
        && !opts.compress_all_uncompressed
    {
        ensure!(demo.len() >= 16, "demo shorter than 16-byte header");
        return Ok((
            Stage6ChunkedOutput {
                header: demo[..16].try_into().unwrap(),
                chunks: vec![demo[16..].to_vec()],
                total_len: demo.len(),
            },
            0,
            0,
        ));
    }

    let mut writes = Vec::with_capacity(create_count + ordinary_count);
    let mut is_create = Vec::with_capacity(create_count + ordinary_count);
    writes.extend(create_writes);
    is_create.resize(create_count, true);
    writes.extend(ordinary_writes);
    is_create.resize(create_count + ordinary_count, false);

    let keys = validate_and_sort_combined_keys(&writes, &is_create)?;

    let expected = writes.len();
    let edit = boundary::EntityEdit {
        from_tick: i32::MIN,
        to_tick: i32::MAX,
        scheduled_writes: writes,
        scheduled_write_is_create: is_create,
        allow_scheduled_create_writes: create_count > 0,
        replace_scheduled_delta_writes: ordinary_count > 0,
        create_only_scheduled_writes: ordinary_count == 0 && create_count > 0,
        drop_class_ids: hooks.drop_class_ids.clone(),
        drop_class_ticks: hooks.drop_class_ticks.clone(),
        skip_verify_rebuilt: opts.skip_verify_rebuilt,
        ..Default::default()
    };
    let parallel_ev = precomputed_events;
    let (out, stats) = rewrite_restore_entity_fields_stage6_chunked_core(
        demo,
        idx,
        builder,
        edit,
        false,
        opts.compress_rewritten,
        opts.compress_all_uncompressed,
        opts.parallel_single_clip,
        parallel_ev,
        hooks,
        Some(keys),
    )?;
    ensure!(
        stats.scheduled_writes == expected,
        "applied {} of {expected} combined scheduled writes",
        stats.scheduled_writes
    );
    ensure!(
        stats.identity_failures == 0,
        "{} entity packet rewrites failed readback",
        stats.identity_failures
    );
    Ok((out, create_count, ordinary_count))
}

#[allow(clippy::too_many_arguments)]
pub fn apply_scheduled_entity_writes_stage6_with_builder(
    demo: &[u8],
    idx: &index::DemoIndex,
    builder: &boundary::BoundaryBuilder,
    create_writes: Vec<ScheduledFieldWrite>,
    ordinary_writes: Vec<ScheduledFieldWrite>,
    opts: ScheduledWriteOptions,
    precomputed_events: Option<&[boundary::EntityEvent]>,
    hooks: &Stage6FrameHooks<'_>,
) -> anyhow::Result<(Vec<u8>, usize, usize)> {
    let (chunked, create_count, ordinary_count) =
        apply_scheduled_entity_writes_stage6_chunked_with_builder(
            demo,
            idx,
            builder,
            create_writes,
            ordinary_writes,
            opts,
            precomputed_events,
            hooks,
        )?;
    Ok((chunked.into_bytes(), create_count, ordinary_count))
}

fn validate_and_sort_combined_keys(
    writes: &[ScheduledFieldWrite],
    is_create: &[bool],
) -> anyhow::Result<Vec<(i32, i32, u32)>> {
    use anyhow::ensure;
    use rayon::prelude::*;

    ensure!(
        writes.len() <= u32::MAX as usize,
        "scheduled writes count exceeds u32::MAX"
    );
    if writes.is_empty() {
        return Ok(Vec::new());
    }
    let check_bounds = |write: &ScheduledFieldWrite| -> anyhow::Result<()> {
        ensure!(
            (0..32768).contains(&write.entity_id),
            "scheduled entity index is invalid"
        );
        ensure!(write.serial < (1 << 17), "scheduled serial exceeds 17 bits");
        ensure!(
            !write.field_path.is_empty() && write.field_path.len() <= 7,
            "scheduled field path is empty"
        );
        Ok(())
    };
    let use_par = writes.len() >= 256 && !in_batch_worker();
    let mut keys: Vec<(i32, i32, u32)> = if use_par {
        writes.par_iter().try_for_each(check_bounds)?;
        let mut k: Vec<(i32, i32, u32)> = writes
            .par_iter()
            .enumerate()
            .map(|(i, w)| (w.tick, w.entity_id, i as u32))
            .collect();
        k.par_sort_unstable();
        k
    } else {
        for w in writes {
            check_bounds(w)?;
        }
        let mut k: Vec<(i32, i32, u32)> = writes
            .iter()
            .enumerate()
            .map(|(i, w)| (w.tick, w.entity_id, i as u32))
            .collect();
        k.sort_unstable();
        k
    };

    let mut group_starts = Vec::with_capacity(keys.len() / 8 + 2);
    group_starts.push(0usize);
    let mut prev = (keys[0].0, keys[0].1);
    for (idx, &(t, e, _)) in keys.iter().enumerate().skip(1) {
        if (t, e) != prev {
            group_starts.push(idx);
            prev = (t, e);
        }
    }
    group_starts.push(keys.len());

    let validate_sub = |items: &mut [(boundary::SmallPath, bool)],
                        tick: i32,
                        entity_id: i32|
     -> anyhow::Result<()> {
        if items.len() <= 1 {
            return Ok(());
        }
        items.sort_unstable_by(|a, b| a.0.cmp(&b.0));
        for k in 0..items.len() - 1 {
            ensure!(
                items[k].0 != items[k + 1].0,
                "duplicate scheduled field write at tick {} entity {} path {:?}",
                tick,
                entity_id,
                items[k].0.as_slice()
            );
            if items[k].1 && items[k + 1].0.as_slice().starts_with(items[k].0.as_slice()) {
                anyhow::bail!(
                    "scheduled byte vector overlaps another write at tick {} entity {} path {:?}",
                    tick,
                    entity_id,
                    items[k].0.as_slice()
                );
            }
        }
        Ok(())
    };

    let validate_group = |start: usize, end: usize| -> anyhow::Result<()> {
        if end - start <= 1 {
            return Ok(());
        }
        let tick = keys[start].0;
        let entity_id = keys[start].1;
        let mut creates: smallvec::SmallVec<[(boundary::SmallPath, bool); 8]> =
            smallvec::SmallVec::new();
        let mut ordinaries: smallvec::SmallVec<[(boundary::SmallPath, bool); 16]> =
            smallvec::SmallVec::new();
        for &(_, _, orig_idx) in &keys[start..end] {
            let idx = orig_idx as usize;
            let w = &writes[idx];
            let entry = (
                w.field_path,
                matches!(&w.value, ScheduledScalar::ByteVector(_)),
            );
            if is_create[idx] {
                creates.push(entry);
            } else {
                ordinaries.push(entry);
            }
        }
        validate_sub(&mut creates, tick, entity_id)?;
        validate_sub(&mut ordinaries, tick, entity_id)?;
        Ok(())
    };

    if use_par && group_starts.len() >= 128 {
        group_starts
            .par_windows(2)
            .try_for_each(|w| validate_group(w[0], w[1]))?;
    } else {
        for w in group_starts.windows(2) {
            validate_group(w[0], w[1])?;
        }
    }

    let _ = &mut keys;
    Ok(keys)
}

fn validate_scheduled_writes_group(writes: &[ScheduledFieldWrite]) -> anyhow::Result<()> {
    use anyhow::ensure;
    let mut keys = Vec::with_capacity(writes.len());
    let mut has_byte_vectors = false;
    for write in writes {
        ensure!(
            (0..32768).contains(&write.entity_id),
            "scheduled entity index is invalid"
        );
        ensure!(write.serial < (1 << 17), "scheduled serial exceeds 17 bits");
        ensure!(
            !write.field_path.is_empty() && write.field_path.len() <= 7,
            "scheduled field path is empty"
        );
        if matches!(&write.value, ScheduledScalar::ByteVector(_)) {
            has_byte_vectors = true;
        }
        keys.push((
            write.tick,
            write.entity_id,
            write.field_path,
        ));
    }
    keys.sort_unstable();
    for pair in keys.windows(2) {
        ensure!(
            pair[0] != pair[1],
            "duplicate scheduled field write at tick {} entity {} path {:?}",
            pair[0].0,
            pair[0].1,
            pair[0].2.as_slice()
        );
    }
    if has_byte_vectors {
        for write in writes
            .iter()
            .filter(|write| matches!(&write.value, ScheduledScalar::ByteVector(_)))
        {
            let key = (
                write.tick,
                write.entity_id,
                boundary::SmallPath::from_slice(&write.field_path),
            );
            let next_pos = keys.partition_point(|k| k <= &key);
            ensure!(
                !keys
                    .get(next_pos)
                    .is_some_and(|(tick, entity, path)| {
                        *tick == write.tick
                            && *entity == write.entity_id
                            && path.as_slice().starts_with(&write.field_path)
                    }),
                "scheduled byte vector overlaps another write at tick {} entity {} path {:?}",
                write.tick,
                write.entity_id,
                write.field_path
            );
        }
    }
    Ok(())
}

fn apply_scheduled_entity_writes_mode(
    demo: &[u8],
    writes: Vec<ScheduledFieldWrite>,
    allow_create_writes: bool,
    create_only: bool,
    replace_delta_writes: bool,
) -> anyhow::Result<(Vec<u8>, usize)> {
    use anyhow::ensure;
    ensure!(!writes.is_empty(), "scheduled write list is empty");
    validate_scheduled_writes_group(&writes)?;
    let expected = writes.len();
    let edit = boundary::EntityEdit {
        from_tick: i32::MIN,
        to_tick: i32::MAX,
        scheduled_writes: writes,
        allow_scheduled_create_writes: allow_create_writes,
        replace_scheduled_delta_writes: replace_delta_writes,
        create_only_scheduled_writes: create_only,
        ..Default::default()
    };
    let (out, stats) = rewrite_restore_entity_fields(demo, edit)?;
    ensure!(
        stats.scheduled_writes == expected,
        "applied {} of {expected} scheduled writes",
        stats.scheduled_writes
    );
    ensure!(
        stats.identity_failures == 0,
        "{} entity packet rewrites failed readback",
        stats.identity_failures
    );
    Ok((out, stats.scheduled_writes))
}

#[cfg(test)]
#[test]
fn scheduled_byte_vector_cannot_overlap_explicit_child_writes() {
    let vector = ScheduledFieldWrite {
        tick: 8, entity_id: 73, class_id: 41, serial: 5,
        field_path: SmallPath::from_slice(&[12, 60]), value: ScheduledScalar::ByteVector(vec![1, 2]),
    };
    let child = ScheduledFieldWrite {
        field_path: SmallPath::from_slice(&[12, 60, 7]), value: ScheduledScalar::U32(3), ..vector.clone()
    };
    let error = apply_scheduled_entity_writes(&[], vec![child, vector]).unwrap_err();
    assert!(error.to_string().contains("scheduled byte vector overlaps another write"));
}

/// One guarded CAK47 packet write for the 14184 HUD render-gate experiment.
/// The appended descriptor is provided by augment_hud_weapon_state_schema.py.
pub fn seed_restore_hud_weapon_state(
    demo: &[u8],
    seed: HudWeaponStateSeed,
) -> anyhow::Result<Vec<u8>> {
    use anyhow::ensure;
    ensure!(
        seed.entity_id == 808
            && seed.class_id == 0
            && seed.serial == 140
            && seed.tick == 425
            && seed.field_path == 137
            && seed.value == 50,
        "HUD weapon-state pilot is pinned to old AK 808 at tick 425"
    );
    let edit = boundary::EntityEdit {
        from_tick: seed.tick,
        to_tick: seed.tick,
        hud_weapon_state_seed: Some(seed),
        ..Default::default()
    };
    let (out, stats) = rewrite_restore_entity_fields(demo, edit)?;
    ensure!(
        stats.hud_weapon_state_writes == 1,
        "expected exactly one HUD weapon-state write, got {}",
        stats.hud_weapon_state_writes
    );
    ensure!(
        stats.identity_failures == 0,
        "entity packet readback failed"
    );
    Ok(out)
}

/// Diagnostic-only 14184 HUD pilot. The schema must already contain the
/// appended scalar descriptor; the source handle is copied from the same
/// pawn's create packet, preserving every other packet value.
pub fn seed_restore_default_controller(
    demo: &[u8],
    entity_id: i32,
    class_id: u32,
    source_path: i32,
    target_path: i32,
    expected_handle: u32,
) -> anyhow::Result<(Vec<u8>, usize)> {
    use anyhow::ensure;
    let edit = boundary::EntityEdit {
        default_controller_seed: Some(boundary::DefaultControllerSeed {
            entity_id,
            class_id,
            source_path,
            target_path,
            expected_handle,
        }),
        from_tick: 0,
        to_tick: 1,
        ..Default::default()
    };
    let (out, stats) = rewrite_restore_entity_fields(demo, edit)?;
    ensure!(
        stats.default_controller_seeds > 0,
        "selected pawn had no eligible controller create writes"
    );
    ensure!(
        stats.identity_failures == 0,
        "{} packet identity verification failures",
        stats.identity_failures
    );
    Ok((out, stats.default_controller_seeds))
}

/// Diagnostic-only, source-switched 14184 AK timing vector. The input demo
/// must already have the appended uint8-vector descriptor in its old service
/// serializer. This does not run in the broad restoration pipeline.
pub fn seed_restore_weapon_timing(
    demo: &[u8],
    seed: boundary::WeaponTimingSeed,
) -> anyhow::Result<(Vec<u8>, usize, usize)> {
    use anyhow::ensure;
    ensure!(
        seed.end_tick - seed.switch_tick == 31,
        "the 14184 AK clock is calibrated for exactly 32 ticks"
    );
    ensure!(
        seed.service_path == 88 && seed.active_field == 1 && seed.timing_field == 7,
        "the pilot only supports verified old pawn paths [88,1] and [88,7]"
    );
    let edit = boundary::EntityEdit {
        from_tick: seed.switch_tick,
        to_tick: seed.end_tick,
        weapon_timing_seed: Some(seed),
        ..Default::default()
    };
    let (out, stats) = rewrite_restore_entity_fields(demo, edit)?;
    ensure!(
        stats.weapon_timing_ticks == 32,
        "expected 32 source pawn updates, got {}",
        stats.weapon_timing_ticks
    );
    ensure!(
        stats.identity_failures == 0,
        "{} packet identity verification failures",
        stats.identity_failures
    );
    Ok((out, stats.weapon_timing_ticks, stats.weapon_timing_fields))
}

/// Read-only create/delete command inventory for cross-build restoration.
pub fn inspect_restore_entity_events(demo: &[u8]) -> anyhow::Result<String> {
    let idx = index::DemoIndex::build(demo)?;
    let events = boundary::entity_events(demo, &idx)?;
    let rows = events
        .into_iter()
        .map(|event| {
            serde_json::json!({
                "tick": event.tick,
                "entity": event.entity,
                "class_id": event.class_id,
                "class_name": event.class_name,
                "serial": event.serial,
                "kind": event.kind,
                "checkpoint": event.checkpoint,
            })
        })
        .collect::<Vec<_>>();
    Ok(serde_json::to_string(&rows)?)
}

/// Additive compact ordered lifecycle; the legacy JSON/function stays unchanged.
pub fn inspect_ordered_entity_lifecycle(demo: &[u8]) -> anyhow::Result<String> {
    let idx = index::DemoIndex::build(demo)?;
    boundary::ordered_entity_lifecycle(demo, &idx)
}

pub fn inspect_ordered_entity_lifecycle_class(demo: &[u8], class_name: &str) -> anyhow::Result<String> {
    let idx = index::DemoIndex::build(demo)?;
    boundary::ordered_entity_lifecycle_class(demo, &idx, class_name)
}

pub fn inspect_ordered_entity_creates_for_classes(
    demo: &[u8], classes: &std::collections::BTreeSet<&str>,
) -> anyhow::Result<String> {
    let idx = index::DemoIndex::build(demo)?;
    boundary::ordered_entity_creates_for_classes(demo, &idx, classes)
}

/// Diagnostic for a cross-build playback gap: add the checkpoint's absolute
/// packet to the sequential DEM_Packet stream at the same tick. Keep the
/// DEM_FullPacket unchanged so ordinary seeking can still use it.
pub fn duplicate_restore_checkpoint_packet(
    demo: &[u8],
    checkpoint_tick: i32,
) -> anyhow::Result<Vec<u8>> {
    use anyhow::{ensure, Context};
    use prost::Message as _;
    let idx = index::DemoIndex::build(demo)?;
    let checkpoint = idx
        .frames
        .iter()
        .find(|frame| frame.cmd == frame::CMD_FULL_PACKET && frame.tick() == checkpoint_tick)
        .context("requested checkpoint tick is absent")?;
    ensure!(
        !idx.frames
            .iter()
            .any(|frame| frame.cmd == frame::CMD_PACKET && frame.tick() == checkpoint_tick),
        "sequential packet already exists at checkpoint tick"
    );
    let full =
        csgoproto::CDemoFullPacket::decode(suppress::frame_payload(demo, checkpoint)?.as_slice())?;
    let packet = full
        .packet
        .context("checkpoint has no packet")?
        .encode_to_vec();
    let mut out = demo[..frame::HEADER_LEN].to_vec();
    let mut offsets = std::collections::BTreeMap::new();
    for frame in &idx.frames {
        offsets.insert(frame.frame_offset as u32, out.len() as u32);
        out.extend_from_slice(frame.bytes(demo));
        if frame.index == checkpoint.index {
            out.extend(frame::frame_header(
                frame::CMD_PACKET,
                false,
                checkpoint.tick_raw,
                packet.len() as u32,
            ));
            out.extend_from_slice(&packet);
        }
    }
    ensure!(
        out.len() <= u32::MAX as usize,
        "diagnostic demo exceeds header offset range"
    );
    for at in [8usize, 12] {
        let old = u32::from_le_bytes(demo[at..at + 4].try_into()?);
        if old != 0 {
            let new = *offsets.get(&old).context("header offset is not a frame")?;
            out[at..at + 4].copy_from_slice(&new.to_le_bytes());
        }
    }
    let rewritten = index::DemoIndex::build(&out)?;
    ensure!(
        rewritten.frames.len() == idx.frames.len() + 1,
        "diagnostic packet insertion did not add exactly one frame"
    );
    Ok(out)
}

/// Experimental helper for cross-build demo restoration probes.
pub fn append_restore_baseline_scalar(
    demo: &[u8],
    baseline: &[u8],
    class_id: usize,
    path: &[i32],
    value: u32,
) -> anyhow::Result<Vec<u8>> {
    boundary::append_baseline_scalar(demo, baseline, class_id, path, value)
}

pub fn append_restore_baseline_raw(
    demo: &[u8],
    baseline: &[u8],
    class_id: usize,
    path: &[i32],
    bytes: &[u8],
) -> anyhow::Result<Vec<u8>> {
    boundary::append_baseline_raw(demo, baseline, class_id, path, bytes)
}

pub fn append_restore_baseline_bits(
    demo: &[u8],
    baseline: &[u8],
    class_id: usize,
    path: &[i32],
    bytes: &[u8],
    bit_length: usize,
) -> anyhow::Result<Vec<u8>> {
    boundary::append_baseline_bits(demo, baseline, class_id, path, bytes, bit_length)
}

pub fn inspect_restore_baseline(
    demo: &[u8],
    baseline: &[u8],
    class_id: usize,
) -> anyhow::Result<String> {
    boundary::inspect_restore_baseline(demo, baseline, class_id)
}

pub fn replace_restore_baseline_model_id(
    demo: &[u8],
    baseline: &[u8],
    class_id: usize,
    path: &[i32],
    old: u64,
    new: u64,
) -> anyhow::Result<Vec<u8>> {
    boundary::replace_baseline_model_id(demo, baseline, class_id, path, old, new)
}

fn remap_restore_packet(
    data: &[u8],
    tick: i32,
    editor: &mut boundary::EntityEditor,
    mut tables: Option<&mut boundary::Tables>,
) -> anyhow::Result<Option<Vec<u8>>> {
    if tables.is_none() {
        return bitwriter::splice_packet_entities(data, |payload, is_last| {
            editor.packet_entities_slice_with_packet_end(payload, tick, is_last)
        });
    }
    let mut messages = bitwriter::read_messages(data)?;
    let mut changed = false;
    let last_entity_message = messages
        .iter()
        .rposition(|message| message.msg_type == suppress::SVC_PACKET_ENTITIES);
    for (index, message) in messages.iter_mut().enumerate() {
        if matches!(message.msg_type, 44 | 45 | 51) {
            if let Some(table_state) = tables.as_deref_mut() {
                anyhow::ensure!(message.msg_type != 51 || table_state.snapshot.tables.is_empty(),
                    "network-table auditor cannot yet reset populated baseline state");
                table_state.message(message)?;
                editor.string_tables(&table_state.snapshot);
            }
        }
        if message.msg_type == suppress::SVC_PACKET_ENTITIES {
            if let Some(replacement) = editor.packet_entities_with_packet_end(
                message,
                tick,
                Some(index) == last_entity_message,
            )? {
                message.payload = replacement;
                changed = true;
            }
        }
    }
    Ok(changed.then(|| bitwriter::write_messages(&messages)))
}

fn remap_restore_packet_with_hooks(
    data: &[u8],
    tick: i32,
    is_ordinary_packet: bool,
    editor: &mut boundary::EntityEditor,
    tables: Option<&mut boundary::Tables>,
    hooks: &Stage6FrameHooks<'_>,
) -> anyhow::Result<Option<Vec<u8>>> {
    if tables.is_some() {
        return remap_restore_packet(data, tick, editor, tables);
    }
    let inject = if is_ordinary_packet {
        hooks
            .extra_net_messages_by_tick
            .get(&tick)
            .map(Vec::as_slice)
            .unwrap_or(&[])
    } else {
        &[]
    };
    let patch_fb = is_ordinary_packet && hooks.fire_bullets_patch_ticks.contains(&tick);
    if inject.is_empty() && !patch_fb {
        return bitwriter::splice_packet_entities(data, |payload, is_last| {
            editor.packet_entities_slice_with_packet_end(payload, tick, is_last)
        });
    }
    bitwriter::splice_packet_messages(
        data,
        inject,
        |payload, is_last| editor.packet_entities_slice_with_packet_end(payload, tick, is_last),
        |mt| patch_fb && mt == suppress::GE_FIRE_BULLETS,
        |_mt, payload| {
            if upgrader::wire::pb_opt_varint(payload, 10)? == Some(10) {
                Ok(Some(upgrader::wire::pb_edit_varint(payload, 10, |_| Ok(9))?))
            } else {
                Ok(None)
            }
        },
    )
}

/// Rewrite only matching model-handle fields inside entity updates, retaining
/// every other message and frame. The class baseline must already be patched
/// separately, because it lives in DEM_StringTables rather than entity packets.
pub fn remap_restore_model_fields(
    demo: &[u8],
    mappings: &[(u64, u64)],
) -> anyhow::Result<(Vec<u8>, usize)> {
    use anyhow::ensure;
    let map = mappings
        .iter()
        .copied()
        .collect::<std::collections::BTreeMap<_, _>>();
    ensure!(
        !map.is_empty() && map.len() == mappings.len(),
        "empty or duplicate model map"
    );
    ensure!(
        map.iter().all(|(old, new)| old != new),
        "model map contains an identity entry"
    );
    let (out, stats) =
        rewrite_restore_entity_fields(demo, boundary::EntityEdit::for_model_remap(map))?;
    ensure!(
        stats.models_rewritten > 0,
        "no model fields matched the mapping"
    );
    Ok((out, stats.models_rewritten))
}

/// Census every nonzero model handle explicitly written by entity packets.
/// The shared packet walker leaves the demo byte-for-byte unchanged.
pub fn inventory_restore_packet_models(
    demo: &[u8],
) -> anyhow::Result<std::collections::BTreeMap<u64, usize>> {
    let (unchanged, stats) = rewrite_restore_entity_fields(demo, boundary::EntityEdit::default())?;
    anyhow::ensure!(
        unchanged == demo,
        "read-only packet model census modified the demo"
    );
    Ok(stats.packet_model_ids)
}

/// Read-only census of packet model writes by exact entity generation.
pub fn inventory_restore_packet_model_generations(
    demo: &[u8],
) -> anyhow::Result<std::collections::BTreeMap<(u64, u32, i32, u32), usize>> {
    let edit = boundary::EntityEdit {
        audit_model_generations: true,
        ..Default::default()
    };
    let (unchanged, stats) = rewrite_restore_entity_fields(demo, edit)?;
    anyhow::ensure!(unchanged == demo, "model-generation census modified the demo");
    Ok(stats.packet_model_generations)
}

/// Seed an AG2 pose on the selected pawn's create update. Experimental and
/// intended only for a demo whose schema and baseline were already grafted.
pub fn seed_restore_pose_fields(
    demo: &[u8],
    seed: RestorePoseSeed,
) -> anyhow::Result<(Vec<u8>, usize)> {
    use anyhow::ensure;
    ensure!(
        !seed.topology.is_empty() && !seed.dynamic.is_empty(),
        "empty AG2 recipe"
    );
    let expected_donor_ticks = seed
        .donor_dynamic_by_tick
        .keys()
        .copied()
        .collect::<std::collections::BTreeSet<_>>();
    let require_all_donor_ticks =
        !seed.preserved_slot_topologies.is_empty() || !seed.donor_slot_tables.is_empty();
    let mut targets = std::collections::BTreeMap::new();
    if seed.suppress_legacy_predicted {
        let mut fields = Vec::new();
        for prefix in ["m_Pred", "m_OwnerOnlyPredNet"] {
            for suffix in [
                "Bool",
                "Byte",
                "UInt16",
                "Int",
                "UInt32",
                "UInt64",
                "Float",
                "Vector",
                "Quaternion",
                "GlobalSymbol",
            ] {
                fields.push(format!("{prefix}{suffix}Variables"));
            }
        }
        targets.insert(seed.entity_id, fields);
    }
    let edit = boundary::EntityEdit {
        targets,
        pose_seed: Some(seed),
        from_tick: i32::MIN,
        to_tick: i32::MAX,
        ..Default::default()
    };
    let (out, stats) = rewrite_restore_entity_fields(demo, edit)?;
    ensure!(stats.pose_seeds > 0, "selected pawn was never created");
    if require_all_donor_ticks {
        let missing = expected_donor_ticks
            .difference(&stats.donor_pose_ticks)
            .copied()
            .collect::<Vec<_>>();
        let extra = stats
            .donor_pose_ticks
            .difference(&expected_donor_ticks)
            .copied()
            .collect::<Vec<_>>();
        ensure!(missing.is_empty() && extra.is_empty(),
            "pinned AG2 graft did not apply every scheduled tick: {} missing (first {:?}), {} unexpected (first {:?})",
            missing.len(), &missing[..missing.len().min(24)], extra.len(), &extra[..extra.len().min(24)]);
    }
    Ok((out, stats.pose_seeds))
}

fn rewrite_restore_entity_fields(
    demo: &[u8],
    edit: boundary::EntityEdit,
) -> anyhow::Result<(Vec<u8>, boundary::EntityEditStats)> {
    rewrite_restore_entity_fields_impl(demo, edit, false)
}

fn find_unique_packet_bytes_field(
    message: &[u8], field: u32,
) -> anyhow::Result<Option<(usize, std::ops::Range<usize>)>> {
    use prost::encoding::{decode_key, decode_varint, skip_field, DecodeContext, WireType};

    let mut remaining = message;
    let mut found = None;
    while !remaining.is_empty() {
        let (tag, wire_type) = decode_key(&mut remaining)?;
        if tag != field {
            skip_field(wire_type, tag, &mut remaining, DecodeContext::default())?;
            continue;
        }
        if found.is_some() || wire_type != WireType::LengthDelimited {
            return Ok(None);
        }
        let length_offset = message.len() - remaining.len();
        let length = usize::try_from(decode_varint(&mut remaining)?)?;
        let start = message.len() - remaining.len();
        anyhow::ensure!(length <= remaining.len(), "truncated packet bytes field {field}");
        remaining = &remaining[length..];
        found = Some((length_offset, start..start + length));
    }
    Ok(found)
}

#[derive(Default)]
struct Stage6Scratch {
    payload_buf: Vec<u8>,
    pe_out_buf: Vec<u8>,
    pkt_stream_buf: Vec<u8>,
    frame_out_buf: Vec<u8>,
}

fn splice_packet_bytes_field_into(
    message: &[u8],
    length_offset: usize,
    end: usize,
    data: &[u8],
    out: &mut Vec<u8>,
) {
    let cap = length_offset + data.len() + message.len().saturating_sub(end) + 10;
    out.clear();
    out.reserve(cap);
    out.extend_from_slice(&message[..length_offset]);
    prost::encoding::encode_varint(data.len() as u64, out);
    out.extend_from_slice(data);
    out.extend_from_slice(&message[end..]);
}

fn splice_packet_bytes_field(message: &[u8], length_offset: usize, end: usize, data: &[u8]) -> Vec<u8> {
    let mut output = Vec::new();
    splice_packet_bytes_field_into(message, length_offset, end, data, &mut output);
    output
}

/// Preserve the original wire order and opaque data around the packet stream.
/// Multiple occurrences retain the caller's existing protobuf merge behavior.
fn replace_packet_data_wire(raw: &[u8], data: &[u8], full: bool) -> anyhow::Result<Option<Vec<u8>>> {
    if full {
        let Some((length_offset, packet)) = find_unique_packet_bytes_field(raw, 2)? else {
            return Ok(None);
        };
        return Ok(replace_packet_data_wire(&raw[packet.clone()], data, false)?
            .map(|new_packet| splice_packet_bytes_field(raw, length_offset, packet.end, &new_packet)));
    }
    Ok(find_unique_packet_bytes_field(raw, 3)?
        .map(|(length_offset, field)| splice_packet_bytes_field(raw, length_offset, field.end, data)))
}

fn decompress_frame_payload<'a>(
    demo: &'a [u8],
    frame: &frame::FrameRef,
    decoder: &mut snap::raw::Decoder,
    dec_buf: &'a mut Vec<u8>,
) -> anyhow::Result<&'a [u8]> {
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

fn replay_restore_entity_frame_with_hooks(
    demo: &[u8],
    frame: &frame::FrameRef,
    editor: &mut boundary::EntityEditor<'_>,
    mut table_state: Option<&mut boundary::Tables>,
    decoder: &mut snap::raw::Decoder,
    dec_buf: &mut Vec<u8>,
    hooks: &Stage6FrameHooks<'_>,
) -> anyhow::Result<Option<Vec<u8>>> {
    use prost::Message as _;
    let tick = frame.tick();
    let has_table_state = table_state.is_some();
    let mut restore_tables = |editor: &mut boundary::EntityEditor<'_>, tables| {
        if let Some(state) = table_state.as_deref_mut() {
            state.overlay(tables);
            editor.string_tables(&state.snapshot);
        } else {
            editor.string_tables(&tables);
        }
    };
    let mut replacement = match frame.cmd {
        frame::CMD_STRING_TABLES => {
            if !has_table_state && editor.is_pure_scheduled_writes() {
                None
            } else {
                let raw = decompress_frame_payload(demo, frame, decoder, dec_buf)?;
                let tables = csgoproto::CDemoStringTables::decode(raw)?;
                restore_tables(editor, tables);
                None
            }
        }
        frame::CMD_FULL_PACKET => {
            editor.note_checkpoint(tick);
            let raw = decompress_frame_payload(demo, frame, decoder, dec_buf)?;
            let raw_spliced = if !has_table_state && editor.is_pure_scheduled_writes() {
                if let Some((outer_len_off, outer_range)) = find_unique_packet_bytes_field(raw, 2)?
                {
                    let outer_slice = &raw[outer_range.clone()];
                    if let Some((inner_len_off, inner_range)) =
                        find_unique_packet_bytes_field(outer_slice, 3)?
                    {
                        Some(
                            remap_restore_packet_with_hooks(
                                &outer_slice[inner_range.clone()],
                                tick,
                                false,
                                editor,
                                None,
                                hooks,
                            )?
                            .map(|data| {
                                let new_pkt = splice_packet_bytes_field(
                                    outer_slice,
                                    inner_len_off,
                                    inner_range.end,
                                    &data,
                                );
                                splice_packet_bytes_field(
                                    raw,
                                    outer_len_off,
                                    outer_range.end,
                                    &new_pkt,
                                )
                            }),
                        )
                    } else {
                        None
                    }
                } else {
                    None
                }
            } else {
                None
            };
            if let Some(res) = raw_spliced {
                res
            } else {
                let mut full = csgoproto::CDemoFullPacket::decode(raw)?;
                if has_table_state || !editor.is_pure_scheduled_writes() {
                    if let Some(snapshot) = &full.string_table {
                        restore_tables(editor, snapshot.clone());
                    }
                }
                if let Some(packet) = &mut full.packet {
                    if let Some(data) = remap_restore_packet_with_hooks(
                        packet.data(),
                        tick,
                        false,
                        editor,
                        table_state,
                        hooks,
                    )? {
                        if let Some(rep) = replace_packet_data_wire(raw, &data, true)? {
                            Some(rep)
                        } else {
                            packet.data = Some(data.into());
                            Some(full.encode_to_vec())
                        }
                    } else {
                        None
                    }
                } else {
                    None
                }
            }
        }
        frame::CMD_PACKET | frame::CMD_SIGNON_PACKET => {
            let raw = decompress_frame_payload(demo, frame, decoder, dec_buf)?;
            let is_ord = frame.cmd == frame::CMD_PACKET;
            if let Some((length_offset, range)) = find_unique_packet_bytes_field(raw, 3)? {
                remap_restore_packet_with_hooks(
                    &raw[range.clone()],
                    tick,
                    is_ord,
                    editor,
                    table_state,
                    hooks,
                )?
                .map(|data| splice_packet_bytes_field(raw, length_offset, range.end, &data))
            } else {
                let mut packet = csgoproto::CDemoPacket::decode(raw)?;
                if let Some(data) = remap_restore_packet_with_hooks(
                    packet.data(),
                    tick,
                    is_ord,
                    editor,
                    table_state,
                    hooks,
                )? {
                    Some(replace_packet_data_wire(raw, &data, false)?.unwrap_or_else(|| {
                        packet.data = Some(data.into());
                        packet.encode_to_vec()
                    }))
                } else {
                    None
                }
            }
        }
        _ => None,
    };

    if hooks.frame_needs_patch(frame) {
        if let Some(patcher) = hooks.frame_patcher {
            if let Some(ref cur_dec) = replacement {
                if let Some(newer) = patcher(frame, cur_dec)? {
                    replacement = Some(newer);
                }
            } else {
                let raw = decompress_frame_payload(demo, frame, decoder, dec_buf)?;
                if let Some(newer) = patcher(frame, raw)? {
                    replacement = Some(newer);
                }
            }
        }
    }
    Ok(replacement)
}

fn replay_restore_entity_frame(
    demo: &[u8],
    frame: &frame::FrameRef,
    editor: &mut boundary::EntityEditor<'_>,
    table_state: Option<&mut boundary::Tables>,
    decoder: &mut snap::raw::Decoder,
    dec_buf: &mut Vec<u8>,
) -> anyhow::Result<Option<Vec<u8>>> {
    replay_restore_entity_frame_with_hooks(
        demo,
        frame,
        editor,
        table_state,
        decoder,
        dec_buf,
        &Stage6FrameHooks::default(),
    )
}

#[cfg(test)]
mod replay_packet_wire_tests {
    use super::replace_packet_data_wire;

    #[test]
    fn preserves_checkpoint_string_table_wire_order_and_other_fields() {
        let raw = [0x28, 2, 0x12, 5, 0x1a, 1, 0xaa, 0x58, 7, 0x0a, 2, 0x20, 1];
        let expected = [0x28, 2, 0x12, 6, 0x1a, 2, 0xbb, 0xcc, 0x58, 7, 0x0a, 2, 0x20, 1];
        assert_eq!(replace_packet_data_wire(&raw, &[0xbb, 0xcc], true).unwrap().unwrap(), expected);
    }

    #[test]
    fn leaves_duplicate_data_fields_to_protobuf_merge() {
        let raw = [0x1a, 1, 0xaa, 0x1a, 1, 0xbb];
        assert!(replace_packet_data_wire(&raw, &[0xcc], false).unwrap().is_none());
    }
}

fn walk_read_only_entity_audit(
    demo: &[u8],
    edit: boundary::EntityEdit,
    network_tables: bool,
) -> anyhow::Result<boundary::EntityEditStats> {
    let idx = index::DemoIndex::build(demo)?;
    let builder = boundary::BoundaryBuilder::new_schema_only(demo)?;
    let mut editor = boundary::EntityEditor::new(&builder, edit);
    let mut table_state = boundary::Tables::default();
    let mut decoder = snap::raw::Decoder::new();
    let mut dec_buf = Vec::new();
    let stop_after = editor.max_audit_tick();
    for frame in &idx.frames {
        if stop_after.is_some_and(|max_t| frame.tick() > max_t)
            && matches!(
                frame.cmd,
                frame::CMD_PACKET | frame::CMD_FULL_PACKET | frame::CMD_STRING_TABLES
            )
        {
            continue;
        }
        let replacement = replay_restore_entity_frame(
            demo,
            frame,
            &mut editor,
            network_tables.then_some(&mut table_state),
            &mut decoder,
            &mut dec_buf,
        )?;
        anyhow::ensure!(
            replacement.is_none(),
            "read-only entity field audit modified frame {}",
            frame.index
        );
    }
    Ok(editor.stats)
}

fn replay_restore_entity_frame_pure_fast(
    demo: &[u8],
    frame: &frame::FrameRef,
    editor: &mut boundary::EntityEditor<'_>,
    decoder: &mut snap::raw::Decoder,
    dec_buf: &mut Vec<u8>,
    hooks: &Stage6FrameHooks<'_>,
    scratch: &mut Stage6Scratch,
) -> anyhow::Result<Option<bool>> {
    if !matches!(frame.cmd, frame::CMD_PACKET | frame::CMD_SIGNON_PACKET) {
        return Ok(None);
    }
    let tick = frame.tick();
    let is_ord = frame.cmd == frame::CMD_PACKET;
    let needs_pkt_hook = is_ord
        && (hooks.fire_bullets_patch_ticks.contains(&tick)
            || hooks.extra_net_messages_by_tick.contains_key(&tick));
    if needs_pkt_hook || hooks.frame_needs_patch(frame) {
        return Ok(None);
    }
    let raw = decompress_frame_payload(demo, frame, decoder, dec_buf)?;
    let Some((length_offset, range)) = find_unique_packet_bytes_field(raw, 3)? else {
        return Ok(None);
    };
    let changed = bitwriter::splice_packet_entities_into(
        &raw[range.clone()],
        &mut scratch.payload_buf,
        &mut scratch.pe_out_buf,
        &mut scratch.pkt_stream_buf,
        |payload, is_last, pe_out| {
            editor.packet_entities_slice_with_packet_end_into(payload, tick, is_last, pe_out)
        },
    )?;
    if !changed {
        return Ok(Some(false));
    }
    splice_packet_bytes_field_into(
        raw,
        length_offset,
        range.end,
        &scratch.pkt_stream_buf,
        &mut scratch.frame_out_buf,
    );
    Ok(Some(true))
}

#[allow(clippy::too_many_arguments)]
fn process_pure_scheduled_frame_into(
    out: &mut Vec<u8>,
    demo: &[u8],
    frame: &frame::FrameRef,
    editor: &mut boundary::EntityEditor<'_>,
    events: &[boundary::EntityEvent],
    ev_cur: &mut usize,
    decoder: &mut snap::raw::Decoder,
    dec_buf: &mut Vec<u8>,
    encoder: &mut snap::raw::Encoder,
    snap_buf: &mut Vec<u8>,
    hooks: &Stage6FrameHooks<'_>,
    scratch: &mut Stage6Scratch,
    stop_after: Option<i32>,
    compress_rewritten: bool,
    compress_all_uncompressed: bool,
) -> anyhow::Result<()> {
    let needs_hook_patch = hooks.frame_needs_patch(frame);
    let needs_pkt_hook = frame.cmd == frame::CMD_PACKET
        && (hooks.fire_bullets_patch_ticks.contains(&frame.tick())
            || hooks
                .extra_net_messages_by_tick
                .contains_key(&frame.tick()));
    let needs_work = editor.has_work_at_tick(frame.tick()) || needs_hook_patch || needs_pkt_hook;

    if stop_after.is_none_or(|max_t| frame.tick() > max_t)
        && !needs_hook_patch
        && !needs_pkt_hook
        && matches!(
            frame.cmd,
            frame::CMD_PACKET
                | frame::CMD_FULL_PACKET
                | frame::CMD_STRING_TABLES
                | frame::CMD_SPAWN_GROUPS
        )
    {
        if frame.cmd == frame::CMD_FULL_PACKET {
            editor.note_checkpoint(frame.tick());
        }
        emit_rewritten_frame_slice(
            out,
            frame,
            None,
            compress_rewritten,
            compress_all_uncompressed,
            demo,
            encoder,
            snap_buf,
        );
        return Ok(());
    }
    if matches!(
        frame.cmd,
        frame::CMD_STRING_TABLES
            | frame::CMD_SPAWN_GROUPS
            | frame::CMD_PACKET
            | frame::CMD_FULL_PACKET
            | frame::CMD_SIGNON_PACKET
    ) && !needs_work
    {
        if frame.cmd == frame::CMD_FULL_PACKET {
            editor.note_checkpoint(frame.tick());
        }
        emit_rewritten_frame_slice(
            out,
            frame,
            None,
            compress_rewritten,
            compress_all_uncompressed,
            demo,
            encoder,
            snap_buf,
        );
        return Ok(());
    }
    while *ev_cur < events.len() && events[*ev_cur].frame_ordinal < frame.index {
        editor.apply_lifecycle_event(&events[*ev_cur]);
        *ev_cur += 1;
    }
    let fast_res = replay_restore_entity_frame_pure_fast(
        demo, frame, editor, decoder, dec_buf, hooks, scratch,
    )?;
    while *ev_cur < events.len() && events[*ev_cur].frame_ordinal <= frame.index {
        *ev_cur += 1;
    }
    match fast_res {
        Some(true) => emit_rewritten_frame_slice(
            out,
            frame,
            Some(&scratch.frame_out_buf),
            compress_rewritten,
            compress_all_uncompressed,
            demo,
            encoder,
            snap_buf,
        ),
        Some(false) => emit_rewritten_frame_slice(
            out,
            frame,
            None,
            compress_rewritten,
            compress_all_uncompressed,
            demo,
            encoder,
            snap_buf,
        ),
        None => {
            let replacement = replay_restore_entity_frame_with_hooks(
                demo,
                frame,
                editor,
                None,
                decoder,
                dec_buf,
                hooks,
            )?;
            emit_rewritten_frame_slice(
                out,
                frame,
                replacement.as_deref(),
                compress_rewritten,
                compress_all_uncompressed,
                demo,
                encoder,
                snap_buf,
            );
        }
    }
    Ok(())
}

fn emit_rewritten_frame_slice(
    out: &mut Vec<u8>,
    frame: &frame::FrameRef,
    replacement: Option<&[u8]>,
    compress_rewritten: bool,
    compress_all_uncompressed: bool,
    demo: &[u8],
    encoder: &mut snap::raw::Encoder,
    snap_buf: &mut Vec<u8>,
) {
    let mut try_write_compressed = |out: &mut Vec<u8>, src: &[u8]| -> bool {
        let max_len = snap::raw::max_compress_len(src.len());
        if snap_buf.len() < max_len {
            snap_buf.resize(max_len, 0);
        }
        if let Ok(n) = encoder.compress(src, snap_buf) {
            if n < src.len() {
                let hdr = frame::frame_header_buf(frame.cmd, true, frame.tick_raw, n as u32);
                out.extend_from_slice(hdr.as_slice());
                out.extend_from_slice(&snap_buf[..n]);
                return true;
            }
        }
        false
    };
    if let Some(payload) = replacement {
        if compress_rewritten && payload.len() >= 128 && try_write_compressed(out, payload) {
            return;
        }
        let hdr = frame::frame_header_buf(
            frame.cmd,
            false,
            frame.tick_raw,
            payload.len() as u32,
        );
        out.extend_from_slice(hdr.as_slice());
        out.extend_from_slice(payload);
    } else {
        if compress_all_uncompressed
            && !frame.compressed
            && matches!(frame.cmd, frame::CMD_PACKET | frame::CMD_FULL_PACKET)
        {
            let raw = frame.payload(demo);
            if raw.len() >= 256 && try_write_compressed(out, raw) {
                return;
            }
        }
        out.extend_from_slice(frame.bytes(demo));
    }
}

fn emit_rewritten_frame(
    out: &mut Vec<u8>,
    frame: &frame::FrameRef,
    replacement: Option<Vec<u8>>,
    compress_rewritten: bool,
    compress_all_uncompressed: bool,
    demo: &[u8],
    encoder: &mut snap::raw::Encoder,
    snap_buf: &mut Vec<u8>,
) {
    emit_rewritten_frame_slice(
        out,
        frame,
        replacement.as_deref(),
        compress_rewritten,
        compress_all_uncompressed,
        demo,
        encoder,
        snap_buf,
    );
}

fn clone_pure_scheduled_edit_flags(edit: &boundary::EntityEdit) -> boundary::EntityEdit {
    boundary::EntityEdit {
        allow_scheduled_create_writes: edit.allow_scheduled_create_writes,
        replace_scheduled_delta_writes: edit.replace_scheduled_delta_writes,
        create_only_scheduled_writes: edit.create_only_scheduled_writes,
        drop_class_ids: edit.drop_class_ids.clone(),
        drop_class_ticks: edit.drop_class_ticks.clone(),
        from_tick: edit.from_tick,
        to_tick: edit.to_tick,
        skip_verify_rebuilt: edit.skip_verify_rebuilt,
        ..Default::default()
    }
}

fn rewrite_restore_entity_fields_impl(
    demo: &[u8],
    edit: boundary::EntityEdit,
    network_tables: bool,
) -> anyhow::Result<(Vec<u8>, boundary::EntityEditStats)> {
    rewrite_restore_entity_fields_with_opts(demo, edit, network_tables, false, false, false, None)
}

fn rewrite_restore_entity_fields_with_opts(
    demo: &[u8],
    edit: boundary::EntityEdit,
    network_tables: bool,
    compress_rewritten: bool,
    compress_all_uncompressed: bool,
    allow_parallel: bool,
    precomputed_events: Option<&[boundary::EntityEvent]>,
) -> anyhow::Result<(Vec<u8>, boundary::EntityEditStats)> {
    let idx = index::DemoIndex::build(demo)?;
    let builder = boundary::BoundaryBuilder::new_schema_only(demo)?;
    rewrite_restore_entity_fields_with_builder(
        demo,
        &idx,
        &builder,
        edit,
        network_tables,
        compress_rewritten,
        compress_all_uncompressed,
        allow_parallel,
        precomputed_events,
    )
}

fn rewrite_restore_entity_fields_with_builder(
    demo: &[u8],
    idx: &index::DemoIndex,
    builder: &boundary::BoundaryBuilder,
    edit: boundary::EntityEdit,
    network_tables: bool,
    compress_rewritten: bool,
    compress_all_uncompressed: bool,
    allow_parallel: bool,
    precomputed_events: Option<&[boundary::EntityEvent]>,
) -> anyhow::Result<(Vec<u8>, boundary::EntityEditStats)> {
    rewrite_restore_entity_fields_stage6_with_builder(
        demo,
        idx,
        builder,
        edit,
        network_tables,
        compress_rewritten,
        compress_all_uncompressed,
        allow_parallel,
        precomputed_events,
        &Stage6FrameHooks::default(),
    )
}

#[allow(clippy::too_many_arguments)]
fn rewrite_restore_entity_fields_stage6_with_builder(
    demo: &[u8],
    idx: &index::DemoIndex,
    builder: &boundary::BoundaryBuilder,
    edit: boundary::EntityEdit,
    network_tables: bool,
    compress_rewritten: bool,
    compress_all_uncompressed: bool,
    allow_parallel: bool,
    precomputed_events: Option<&[boundary::EntityEvent]>,
    hooks: &Stage6FrameHooks<'_>,
) -> anyhow::Result<(Vec<u8>, boundary::EntityEditStats)> {
    let (chunked, stats) = rewrite_restore_entity_fields_stage6_chunked_core(
        demo,
        idx,
        builder,
        edit,
        network_tables,
        compress_rewritten,
        compress_all_uncompressed,
        allow_parallel,
        precomputed_events,
        hooks,
        None,
    )?;
    Ok((chunked.into_bytes(), stats))
}

#[allow(clippy::too_many_arguments)]
fn rewrite_restore_entity_fields_stage6_chunked_core(
    demo: &[u8],
    idx: &index::DemoIndex,
    builder: &boundary::BoundaryBuilder,
    edit: boundary::EntityEdit,
    network_tables: bool,
    compress_rewritten: bool,
    compress_all_uncompressed: bool,
    allow_parallel: bool,
    precomputed_events: Option<&[boundary::EntityEvent]>,
    hooks: &Stage6FrameHooks<'_>,
    presorted_keys: Option<Vec<(i32, i32, u32)>>,
) -> anyhow::Result<(Stage6ChunkedOutput, boundary::EntityEditStats)> {
    use anyhow::{bail, ensure};
    use rayon::prelude::*;

    let old_hdr8 = u32::from_le_bytes(demo[8..12].try_into()?);
    let old_hdr12 = u32::from_le_bytes(demo[12..16].try_into()?);
    let mut edit = edit;

    if edit.is_pure_scheduled_writes()
        && !network_tables
        && allow_parallel
        && !in_batch_worker()
        && idx.frames.len() >= 1200
        && edit.scheduled_writes.len() <= u32::MAX as usize
    {
        if let Some(events) = precomputed_events {
            let n = idx.frames.len();
            let entity_start = idx
                .frames
                .iter()
                .position(|f| matches!(f.cmd, frame::CMD_PACKET | frame::CMD_FULL_PACKET))
                .unwrap_or(n);
            let entity_end = idx
                .frames
                .iter()
                .rposition(|f| matches!(f.cmd, frame::CMD_PACKET | frame::CMD_FULL_PACKET))
                .map_or(entity_start, |p| p + 1);
            let mut safe_splits = Vec::new();
            if entity_end > entity_start + 32 {
                let len = entity_end - entity_start;
                let mut min_suffix = vec![i32::MAX; len];
                let last_f = &idx.frames[entity_end - 1];
                min_suffix[len - 1] = if matches!(last_f.cmd, frame::CMD_PACKET | frame::CMD_FULL_PACKET) {
                    last_f.tick()
                } else {
                    i32::MAX
                };
                for rel in (0..len - 1).rev() {
                    let f = &idx.frames[entity_start + rel];
                    let t = if matches!(f.cmd, frame::CMD_PACKET | frame::CMD_FULL_PACKET) {
                        f.tick()
                    } else {
                        i32::MAX
                    };
                    min_suffix[rel] = min_suffix[rel + 1].min(t);
                }
                let mut prefix_max = idx.frames[entity_start].tick();
                for rel in 1..len {
                    let i = entity_start + rel;
                    let f = &idx.frames[i];
                    if matches!(f.cmd, frame::CMD_PACKET | frame::CMD_FULL_PACKET) {
                        let t = f.tick();
                        if prefix_max < min_suffix[rel] && f.cmd == frame::CMD_PACKET {
                            safe_splits.push(i);
                        }
                        prefix_max = prefix_max.max(t);
                    }
                }
            }
            let max_chunks = (rayon::current_num_threads() * 4).clamp(4, 64);
            let target_chunks = if idx.frames.len() < 3000 {
                2
            } else {
                (idx.frames.len() / 450).clamp(2, max_chunks)
            };
            if safe_splits.len() >= target_chunks {
                let orig_writes = std::mem::take(&mut edit.scheduled_writes);
                let orig_is_create = std::mem::take(&mut edit.scheduled_write_is_create);
                let keys: Vec<(i32, i32, u32)> = match presorted_keys {
                    Some(k) if k.len() == orig_writes.len() => k,
                    _ => {
                        let mut k: Vec<(i32, i32, u32)> = orig_writes
                            .par_iter()
                            .enumerate()
                            .map(|(i, w)| (w.tick, w.entity_id, i as u32))
                            .collect();
                        k.par_sort_unstable();
                        k
                    }
                };

                let mut prefix_bytes = Vec::with_capacity(n + 1);
                let mut acc_b = 0u64;
                prefix_bytes.push(0u64);
                for f in &idx.frames {
                    let byte_w = if compress_all_uncompressed
                        && !f.compressed
                        && matches!(f.cmd, frame::CMD_PACKET | frame::CMD_FULL_PACKET)
                    {
                        (f.bytes(demo).len() as u64) * 3
                    } else {
                        f.bytes(demo).len() as u64
                    };
                    acc_b += byte_w + 16;
                    prefix_bytes.push(acc_b);
                }
                let work_at_split = |sp: usize| -> u64 {
                    let sched_before =
                        keys.partition_point(|&(wt, _, _)| wt < idx.frames[sp].tick()) as u64;
                    prefix_bytes[sp] + sched_before * 96
                };
                let total_w = (acc_b + (keys.len() as u64) * 96).max(1);
                let mut bounds = Vec::with_capacity(target_chunks + 1);
                bounds.push(0usize);
                for c in 1..target_chunks {
                    let target_w = (total_w.saturating_mul(c as u64)) / (target_chunks as u64);
                    let pos = safe_splits
                        .partition_point(|&sp| work_at_split(sp) < target_w)
                        .min(safe_splits.len() - 1);
                    let candidate = safe_splits[pos];
                    if candidate > *bounds.last().unwrap() {
                        bounds.push(candidate);
                    }
                }
                bounds.push(n);
                if bounds.len() >= 3 {
                    let num_chunks = bounds.len() - 1;
                    let chunk_ranges: Vec<(usize, usize, i32, i32)> = (0..num_chunks)
                        .map(|k| {
                            let s = bounds[k];
                            let e = bounds[k + 1];
                            let mut min_t = i32::MAX;
                            let mut max_t = i32::MIN;
                            for f in &idx.frames[s..e] {
                                if matches!(
                                    f.cmd,
                                    frame::CMD_PACKET
                                        | frame::CMD_FULL_PACKET
                                        | frame::CMD_SIGNON_PACKET
                                ) {
                                    let t = f.tick();
                                    min_t = min_t.min(t);
                                    max_t = max_t.max(t);
                                }
                            }
                            (s, e, min_t, max_t)
                        })
                        .collect();

                    let mut all_assigned = true;
                    let mut key_ranges: Vec<(usize, usize)> = vec![(0, 0); num_chunks];
                    let mut prev_max_t = i32::MIN;
                    let mut seen_any_tick = false;
                    let mut key_cursor = 0usize;
                    let mut assigned_total = 0usize;
                    for (k, &(_, _, min_t, max_t)) in chunk_ranges.iter().enumerate() {
                        if min_t > max_t {
                            continue;
                        }
                        if seen_any_tick && prev_max_t >= min_t {
                            all_assigned = false;
                            break;
                        }
                        let lo = keys[key_cursor..].partition_point(|&(t, _, _)| t < min_t)
                            + key_cursor;
                        if lo != key_cursor {
                            all_assigned = false;
                            break;
                        }
                        let hi = keys[lo..].partition_point(|&(t, _, _)| t <= max_t) + lo;
                        key_ranges[k] = (lo, hi);
                        assigned_total += hi - lo;
                        key_cursor = hi;
                        prev_max_t = max_t;
                        seen_any_tick = true;
                    }
                    if assigned_total != keys.len() {
                        all_assigned = false;
                    }

                    if all_assigned {
                        let base_flags = clone_pure_scheduled_edit_flags(&edit);

                        let mut live = ahash::AHashMap::<i32, (u32, u32)>::new();
                        let mut ev_idx = 0usize;
                        let mut seeds: Vec<Vec<(i32, u32, u32)>> = Vec::with_capacity(num_chunks);
                        let mut chunk_ev_starts: Vec<usize> = Vec::with_capacity(num_chunks);
                        for &(s, _, _, _) in &chunk_ranges {
                            while ev_idx < events.len() && events[ev_idx].frame_ordinal < s {
                                let ev = &events[ev_idx];
                                if ev.kind == "create" {
                                    live.insert(ev.entity, (ev.class_id, ev.serial));
                                } else {
                                    live.remove(&ev.entity);
                                }
                                ev_idx += 1;
                            }
                            chunk_ev_starts.push(ev_idx);
                            seeds.push(live.iter().map(|(&id, &(c, ser))| (id, c, ser)).collect());
                        }

                        let work_items: Vec<_> = chunk_ranges
                            .into_iter()
                            .zip(key_ranges)
                            .zip(seeds)
                            .zip(chunk_ev_starts)
                            .map(|(((r, kr), seed), ev_start)| (r, kr, seed, ev_start))
                            .collect();

                        let hooks_max_t = hooks.max_tick();
                        let orig_writes_ref = &orig_writes;
                        let orig_is_create_ref = &orig_is_create;
                        let keys_ref = &keys;
                        let per_chunk: anyhow::Result<
                            Vec<(Vec<u8>, Option<usize>, Option<usize>, boundary::EntityEditStats)>,
                        > = work_items
                            .into_par_iter()
                            .map(|((s, e, _, _), (klo, khi), seed, mut ev_cur)| {
                                let chunk_edit = clone_pure_scheduled_edit_flags(&base_flags);
                                let mut editor = boundary::EntityEditor::new_shared_scheduled(
                                    builder,
                                    chunk_edit,
                                    orig_writes_ref,
                                    orig_is_create_ref,
                                    &keys_ref[klo..khi],
                                );
                                editor.seed_entities(&seed);
                                let stop_after = match (editor.max_work_tick(), hooks_max_t) {
                                    (Some(a), Some(b)) => Some(a.max(b)),
                                    (a, b) => a.or(b),
                                };
                                let approx_bytes: usize =
                                    idx.frames[s..e].iter().map(|f| f.bytes(demo).len()).sum();
                                let init_cap = if compress_all_uncompressed {
                                    approx_bytes / 2 + 4096
                                } else {
                                    approx_bytes + 4096
                                };
                                let mut chunk_out = Vec::with_capacity(init_cap);
                                let mut rel_hdr8: Option<usize> = None;
                                let mut rel_hdr12: Option<usize> = None;
                                let mut encoder = snap::raw::Encoder::new();
                                let mut snap_buf = Vec::new();
                                let mut decoder = snap::raw::Decoder::new();
                                let mut dec_buf = Vec::new();
                                let mut scratch = Stage6Scratch::default();
                                for frame in &idx.frames[s..e] {
                                    let off = frame.frame_offset as u32;
                                    if old_hdr8 != 0 && off == old_hdr8 {
                                        rel_hdr8 = Some(chunk_out.len());
                                    }
                                    if old_hdr12 != 0 && off == old_hdr12 {
                                        rel_hdr12 = Some(chunk_out.len());
                                    }
                                    process_pure_scheduled_frame_into(
                                        &mut chunk_out,
                                        demo,
                                        frame,
                                        &mut editor,
                                        events,
                                        &mut ev_cur,
                                        &mut decoder,
                                        &mut dec_buf,
                                        &mut encoder,
                                        &mut snap_buf,
                                        hooks,
                                        &mut scratch,
                                        stop_after,
                                        compress_rewritten,
                                        compress_all_uncompressed,
                                    )?;
                                }
                                Ok((chunk_out, rel_hdr8, rel_hdr12, editor.stats))
                            })
                            .collect();

                        let chunk_results = per_chunk?;
                        let mut total_len = 16usize;
                        let mut hdr8_pos: Option<usize> = None;
                        let mut hdr12_pos: Option<usize> = None;
                        let mut agg_stats = boundary::EntityEditStats::default();
                        for (c_bytes, rel8, rel12, c_stats) in &chunk_results {
                            if let Some(r8) = *rel8 {
                                hdr8_pos = Some(total_len + r8);
                            }
                            if let Some(r12) = *rel12 {
                                hdr12_pos = Some(total_len + r12);
                            }
                            total_len += c_bytes.len();
                            agg_stats.scheduled_writes += c_stats.scheduled_writes;
                            agg_stats.identity_checks += c_stats.identity_checks;
                            agg_stats.identity_failures += c_stats.identity_failures;
                            agg_stats.checkpoints_crossed += c_stats.checkpoints_crossed;
                            agg_stats.packets_rewritten += c_stats.packets_rewritten;
                        }
                        if agg_stats.identity_failures != 0 {
                            bail!(
                                "{} entity packet rewrites failed readback",
                                agg_stats.identity_failures
                            );
                        }
                        ensure!(
                            total_len <= u32::MAX as usize,
                            "rewritten demo exceeds short-header offset range"
                        );
                        let mut header: [u8; 16] = demo[..16].try_into()?;
                        if old_hdr8 != 0 {
                            let new8 = hdr8_pos.context("header target was not a frame")?;
                            header[8..12].copy_from_slice(&(new8 as u32).to_le_bytes());
                        }
                        if old_hdr12 != 0 {
                            let new12 = hdr12_pos.context("header target was not a frame")?;
                            header[12..16].copy_from_slice(&(new12 as u32).to_le_bytes());
                        }
                        let chunks: Vec<Vec<u8>> = chunk_results
                            .into_iter()
                            .map(|(c_bytes, ..)| c_bytes)
                            .collect();
                        return Ok((
                            Stage6ChunkedOutput {
                                header,
                                chunks,
                                total_len,
                            },
                            agg_stats,
                        ));
                    }
                }
                edit.scheduled_writes = orig_writes;
                edit.scheduled_write_is_create = orig_is_create;
            }
        }
    }

    let pure_scheduled = edit.is_pure_scheduled_writes() && !network_tables;
    let skip_events = if pure_scheduled { precomputed_events } else { None };
    let mut ev_cur = 0usize;
    let mut editor = boundary::EntityEditor::new(&builder, edit);
    let mut table_state = boundary::Tables::default();
    let hooks_max_t = hooks.max_tick();
    let stop_after = if editor.is_pure_scheduled_writes() {
        match (editor.max_work_tick(), hooks_max_t) {
            (Some(a), Some(b)) => Some(a.max(b)),
            (a, b) => a.or(b),
        }
    } else if editor.is_read_only_audit() {
        editor.max_audit_tick()
    } else {
        None
    };
    let init_cap = if compress_all_uncompressed {
        demo.len() / 2 + 4096
    } else {
        demo.len() + 4096
    };
    let mut out = Vec::with_capacity(init_cap);
    out.extend_from_slice(&demo[..16]);
    let mut hdr8_pos: Option<usize> = None;
    let mut hdr12_pos: Option<usize> = None;
    let mut encoder = snap::raw::Encoder::new();
    let mut snap_buf = Vec::new();
    let mut decoder = snap::raw::Decoder::new();
    let mut dec_buf = Vec::new();
    let mut scratch = Stage6Scratch::default();
    for frame in &idx.frames {
        let off = frame.frame_offset as u32;
        if old_hdr8 != 0 && off == old_hdr8 {
            hdr8_pos = Some(out.len());
        }
        if old_hdr12 != 0 && off == old_hdr12 {
            hdr12_pos = Some(out.len());
        }
        if let Some(events) = skip_events {
            process_pure_scheduled_frame_into(
                &mut out,
                demo,
                frame,
                &mut editor,
                events,
                &mut ev_cur,
                &mut decoder,
                &mut dec_buf,
                &mut encoder,
                &mut snap_buf,
                hooks,
                &mut scratch,
                stop_after,
                compress_rewritten,
                compress_all_uncompressed,
            )?;
            continue;
        }
        let needs_hook_patch = hooks.frame_needs_patch(frame);
        let needs_pkt_hook = frame.cmd == frame::CMD_PACKET
            && (hooks.fire_bullets_patch_ticks.contains(&frame.tick())
                || hooks
                    .extra_net_messages_by_tick
                    .contains_key(&frame.tick()));

        if stop_after.is_none_or(|max_t| frame.tick() > max_t)
            && !needs_hook_patch
            && !needs_pkt_hook
            && matches!(
                frame.cmd,
                frame::CMD_PACKET
                    | frame::CMD_FULL_PACKET
                    | frame::CMD_STRING_TABLES
                    | frame::CMD_SPAWN_GROUPS
            )
        {
            if frame.cmd == frame::CMD_FULL_PACKET {
                editor.note_checkpoint(frame.tick());
            }
            emit_rewritten_frame(
                &mut out,
                frame,
                None,
                compress_rewritten,
                compress_all_uncompressed,
                demo,
                &mut encoder,
                &mut snap_buf,
            );
            continue;
        }
        let replacement = replay_restore_entity_frame_with_hooks(
            demo,
            frame,
            &mut editor,
            network_tables.then_some(&mut table_state),
            &mut decoder,
            &mut dec_buf,
            hooks,
        )?;
        emit_rewritten_frame(
            &mut out,
            frame,
            replacement,
            compress_rewritten,
            compress_all_uncompressed,
            demo,
            &mut encoder,
            &mut snap_buf,
        );
    }
    if editor.stats.identity_failures != 0 {
        bail!(
            "{} entity packet rewrites failed readback",
            editor.stats.identity_failures
        );
    }
    ensure!(
        out.len() <= u32::MAX as usize,
        "rewritten demo exceeds short-header offset range"
    );
    if old_hdr8 != 0 {
        let new8 = hdr8_pos.context("header target was not a frame")?;
        out[8..12].copy_from_slice(&(new8 as u32).to_le_bytes());
    }
    if old_hdr12 != 0 {
        let new12 = hdr12_pos.context("header target was not a frame")?;
        out[12..16].copy_from_slice(&(new12 as u32).to_le_bytes());
    }
    let total_len = out.len();
    let header: [u8; 16] = out[..16].try_into()?;
    let body = out.split_off(16);
    Ok((
        Stage6ChunkedOutput {
            header,
            chunks: vec![body],
            total_len,
        },
        editor.stats,
    ))
}

/// Insert entities that are live in the sequential stream but missing from a DEM_FullPacket
/// checkpoint (see `BoundaryBuilder::insert_checkpoint_entities`).
pub fn insert_checkpoint_entities(
    demo: &[u8],
    checkpoint_tick: i32,
    ids: &[i32],
) -> anyhow::Result<(Vec<u8>, Vec<(i32, u32, u32)>)> {
    let idx = index::DemoIndex::build(demo)?;
    let builder = boundary::BoundaryBuilder::new_schema_only(demo)?;
    builder.insert_checkpoint_entities(demo, &idx, checkpoint_tick, ids)
}

/// Materialise the first ordinary DEM_Packet at `tick` (a full, non-delta entity update) over
/// the sequential state, keeping entities it omits alive (see `insert_checkpoint_entities`).
pub fn materialise_packet_entities(
    demo: &[u8],
    tick: i32,
    ids: &[i32],
) -> anyhow::Result<(Vec<u8>, Vec<(i32, u32, u32)>)> {
    let idx = index::DemoIndex::build(demo)?;
    let builder = boundary::BoundaryBuilder::new_schema_only(demo)?;
    builder.materialise_packet_entities(demo, &idx, tick, ids)
}
