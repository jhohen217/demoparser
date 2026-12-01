//! Pure-Rust 7-stage CS2 demo upgrader pipeline and Rayon batch runner.

use crate::ag2_synth::{
    collect_ag2_create_audit_paths_with_cache, plan_ag2_body_writes_from_scan, ActiveHoldsOutput,
    SynthProfiles, SynthReport, WeaponActionEvent, WeaponActionKind, AG2_WANTED_FIELD_NAMES,
};
use crate::bitwriter;
use crate::boundary::{
    scan_unified_upgrader_data_using_builder, BoundaryBuilder, EntityEvent, OrderedEntry,
    UnifiedCreateSnapshot, UnifiedScanRequest, UnifiedScanResult,
};
use crate::frame::{
    CMD_ANIMATION_DATA, CMD_ANIMATION_HEADER, CMD_FULL_PACKET, CMD_PACKET, CMD_SIGNON_PACKET,
};
use crate::index::DemoIndex;
use crate::recorded_command_minima::{
    inspect_recorded_command_minima_fast, FastStage5SourceScan, FoldedUserCmdScan,
};
use crate::upgrader::assets::{
    compute_agent_manifest_mapping, compute_phase2_weapon_manifest_mapping,
    extract_control_anim_tables, load_nuke_windows_profile, load_nuke_windows_profile_from_bytes,
    load_secondary_skeletons, load_secondary_skeletons_from_slice, manifest_paths_before_playback,
    merge_secondary_skeletons_into_control_anim, nuke_ids_to_old, patch_stage6_frame,
    patch_string_tables_append_anim, plan_agent_model_repairs_from_scan,
    plan_nuke_window_repairs_from_scan, plan_phase2_weapon_repairs_from_scan, upgrader_cache_dir,
    BaselineRemapper, ControlAnimTables, NukeWindowsProfile, Stage6FramePatcherConfig,
    NUKE_SIG_FIELDS,
};
use crate::upgrader::effects::{build_effect_messages, WEAPON_ATTACH_HASH};
use crate::upgrader::embedded;
#[cfg(all(test, feature = "fixture-tests"))]
use crate::upgrader::schema::resolve_class_field_paths;
use crate::upgrader::schema::{
    bodygroup_vector_paths, discover_weapon_classes_from_flat, extend_weapon_body_schema,
    extract_sendtable, graft_ag2_body_dynamic, graft_movement_fields, graft_pawn_compat_fields,
    graft_weapon_state, graft_weapon_timing, rename_legacy_schema_symbols, rename_light_probes,
    resolve_class_field_paths_from_builder, resolve_classes_field_paths_batch_from_builder,
    validate_light_probes, validate_light_probes_flat, ExtendedWeaponClassPaths, RENDER_GATE_FIELD,
    WEAPON_FOLLOWER_NAMES, WEAPON_TIMING_FIELD,
};
use crate::upgrader::wire::{
    copy_bits_range, demo_frames, derive_clock_origin, encode_frame, encode_frame_with,
    encode_varint, event_rows, pb_edit_bytes, pb_edit_varint, pb_one_bytes, pb_one_varint,
    pb_opt_bytes, pb_opt_varint, read_demo_header, read_net_messages_with_spans, read_varint,
    read_vpk_directory_filtered, rewrite_frames, rewrite_parsed_frames_with_capacity, sha256_upper,
    source2_resource_id, write_net_message, VpkEntry,
};
use crate::{
    apply_scheduled_entity_writes_stage6_chunked_with_builder, ScheduledFieldWrite,
    ScheduledScalar, ScheduledWriteOptions, Stage6ChunkedOutput, Stage6FrameHooks,
};
use anyhow::{bail, ensure, Context, Result};
use csgoproto::{CDemoFullPacket, CDemoPacket};
use prost::Message as _;
use rayon::prelude::*;
use serde::{Deserialize, Serialize};
use std::borrow::Cow;
use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::fs;
use std::io::{BufWriter, Write};
use std::ops::Deref;
use std::path::{Path, PathBuf};
use std::sync::{Arc, OnceLock};
use std::time::Instant;

pub const MIN_PRE_AG2_PROTOCOL: u32 = 13948;
pub const AG2_PROTOCOL_CUTOFF: u32 = 14155;
pub const TARGET_PROTOCOL: u32 = 14201;
const RECEIPT_SCHEMA: &str = "cs2-demo-upgrade-rust.v1.receipt.v1";
const SUMMARY_SCHEMA: &str = "cs2-demo-upgrade-rust-batch-v1.summary";

const ASSET_FIELDS: [&str; 4] = [
    "m_iItemDefinitionIndex",
    "m_hModel",
    "m_nFallbackPaintKit",
    "m_MeshGroupMask",
];
const MAX_BODYGROUP_CHOICES: usize = 16;

const WEAPON_ANIM_ALG_ACTIVE: u32 = 3; // AnimationAlgorithm_t::eAnimGraph2Secondary
const WEAPON_ANIM_ALG_INACTIVE: u32 = 1; // AnimationAlgorithm_t::eSequence
const WEAPON_GAMEPLAY_STATE_DROPPED: u32 = 1; // WeaponGameplayAnimState::WPN_ANIMSTATE_DROPPED
const WEAPON_GAMEPLAY_STATE_HOLSTERED: u32 = 10; // WeaponGameplayAnimState::WPN_ANIMSTATE_HOLSTERED
const WEAPON_GAMEPLAY_STATE_DEPLOY: u32 = 11; // WeaponGameplayAnimState::WPN_ANIMSTATE_DEPLOY
const WEAPON_GAMEPLAY_STATE_IDLE: u32 = 50; // WeaponGameplayAnimState::WPN_ANIMSTATE_IDLE
const WEAPON_GAMEPLAY_STATE_SHOOT_PRIMARY: u32 = 100; // WeaponGameplayAnimState::WPN_ANIMSTATE_SHOOT_PRIMARY
const WEAPON_GAMEPLAY_STATE_SHOOT_SECONDARY: u32 = 101; // WeaponGameplayAnimState::WPN_ANIMSTATE_SHOOT_SECONDARY
const WEAPON_GAMEPLAY_STATE_GRENADE_PULL_PIN: u32 = 200; // WeaponGameplayAnimState::WPN_ANIMSTATE_GRENADE_PULL_PIN
const WEAPON_GAMEPLAY_STATE_GRENADE_READY: u32 = 201; // WeaponGameplayAnimState::WPN_ANIMSTATE_GRENADE_READY
const WEAPON_GAMEPLAY_STATE_GRENADE_THROW: u32 = 202; // WeaponGameplayAnimState::WPN_ANIMSTATE_GRENADE_THROW
const WEAPON_GAMEPLAY_STATE_C4_PLANT: u32 = 300; // WeaponGameplayAnimState::WPN_ANIMSTATE_C4_PLANT
const WEAPON_GAMEPLAY_STATE_HEALTHSHOT_INJECT: u32 = 400; // WeaponGameplayAnimState::WPN_ANIMSTATE_HEALTHSHOT_INJECT
const WEAPON_GAMEPLAY_STATE_KNIFE_PRIMARY_HIT: u32 = 500; // WeaponGameplayAnimState::WPN_ANIMSTATE_KNIFE_PRIMARY_HIT
const WEAPON_GAMEPLAY_STATE_KNIFE_PRIMARY_MISS: u32 = 501; // WeaponGameplayAnimState::WPN_ANIMSTATE_KNIFE_PRIMARY_MISS
const WEAPON_GAMEPLAY_STATE_KNIFE_SECONDARY_HIT: u32 = 502; // WeaponGameplayAnimState::WPN_ANIMSTATE_KNIFE_SECONDARY_HIT
const WEAPON_GAMEPLAY_STATE_KNIFE_SECONDARY_MISS: u32 = 503; // WeaponGameplayAnimState::WPN_ANIMSTATE_KNIFE_SECONDARY_MISS
const WEAPON_GAMEPLAY_STATE_KNIFE_SECONDARY_STAB: u32 = 505; // WeaponGameplayAnimState::WPN_ANIMSTATE_KNIFE_SECONDARY_STAB
const WEAPON_GAMEPLAY_STATE_SILENCER_APPLY: u32 = 600; // WeaponGameplayAnimState::WPN_ANIMSTATE_SILENCER_APPLY
const WEAPON_GAMEPLAY_STATE_SILENCER_REMOVE: u32 = 601; // WeaponGameplayAnimState::WPN_ANIMSTATE_SILENCER_REMOVE
const WEAPON_GAMEPLAY_STATE_RELOAD: u32 = 800; // WeaponGameplayAnimState::WPN_ANIMSTATE_RELOAD
const WEAPON_GAMEPLAY_STATE_RELOAD_OUTRO: u32 = 801; // WeaponGameplayAnimState::WPN_ANIMSTATE_RELOAD_OUTRO
const WEAPON_GAMEPLAY_STATE_INSPECT: u32 = 1000; // WeaponGameplayAnimState::WPN_ANIMSTATE_INSPECT
const WEAPON_GAMEPLAY_STATE_INSPECT_OUTRO: u32 = 1001; // WeaponGameplayAnimState::WPN_ANIMSTATE_INSPECT_OUTRO
const WEAPON_DEPLOY_TICKS: i32 = 54;
const WEAPON_FIRE_RETURN_TICKS: i32 = 28;
const WEAPON_RELOAD_FALLBACK_TICKS: i32 = 400;
const WEAPON_RELOAD_OUTRO_TICKS: i32 = 32;
const WEAPON_C4_PLANT_FALLBACK_TICKS: i32 = 256;
const WEAPON_GRENADE_READY_TICKS: i32 = 22;
const WEAPON_SILENCER_TICKS: i32 = 128;
const WEAPON_INSPECT_FALLBACK_TICKS: i32 = 320;
const WEAPON_INSPECT_OUTRO_TICKS: i32 = 20;
const WEAPON_FIRE_DEDUP_TICKS: i32 = 3;

#[derive(Deserialize)]
struct WeaponBodygroupsFile {
    calibrated_assets: Vec<WeaponBodygroupEntry>,
}

#[derive(Deserialize)]
struct WeaponBodygroupEntry {
    asset: (String, i64, u64, i64, u64),
    value: Vec<i32>,
}

pub struct UpgraderContext {
    pub target_flat: Vec<u8>,
    pub control_anim: ControlAnimTables,
    pub synth_profiles: SynthProfiles,
    pub vpk_entries: BTreeMap<String, VpkEntry>,
    pub skeletons: Vec<(String, Vec<u8>)>,
    pub bodygroups_calibration: BTreeMap<(String, i64, u64, i64, u64), Vec<i32>>,
    profiles_dir: PathBuf,
    game_dir: PathBuf,
    use_embedded_nuke: bool,
    nuke_windows: OnceLock<std::result::Result<Option<NukeWindowsProfile>, String>>,
    /// Keep legacy pre-AG2 `DEM_AnimationData (16)` / `DEM_AnimationHeader (17)` frames.
    /// Defaults to `false` (stripped in Stage 1).
    pub keep_animation_frames: bool,
}

const UPGRADER_CACHE_MAGIC: &[u8; 8] = b"CS2UPCTX";
const UPGRADER_CACHE_VERSION: u32 = 7;

struct CtxBinWriter(Vec<u8>);

impl CtxBinWriter {
    #[inline]
    fn put_u32(&mut self, v: u32) {
        self.0.extend_from_slice(&v.to_le_bytes());
    }
    #[inline]
    fn put_u64(&mut self, v: u64) {
        self.0.extend_from_slice(&v.to_le_bytes());
    }
    #[inline]
    fn put_i32(&mut self, v: i32) {
        self.0.extend_from_slice(&v.to_le_bytes());
    }
    #[inline]
    fn put_i64(&mut self, v: i64) {
        self.0.extend_from_slice(&v.to_le_bytes());
    }
    #[inline]
    fn put_bytes(&mut self, b: &[u8]) {
        self.put_u32(b.len() as u32);
        self.0.extend_from_slice(b);
    }
    #[inline]
    fn put_str(&mut self, s: &str) {
        self.put_bytes(s.as_bytes());
    }
}

struct CtxBinReader<'a> {
    data: &'a [u8],
    pos: usize,
}

impl<'a> CtxBinReader<'a> {
    fn new(data: &'a [u8]) -> Self {
        Self { data, pos: 0 }
    }
    #[inline]
    fn take_arr<const N: usize>(&mut self) -> Option<[u8; N]> {
        let end = self.pos.checked_add(N)?;
        let slice = self.data.get(self.pos..end)?;
        self.pos = end;
        slice.try_into().ok()
    }
    #[inline]
    fn take_u32(&mut self) -> Option<u32> {
        Some(u32::from_le_bytes(self.take_arr::<4>()?))
    }
    #[inline]
    fn take_u64(&mut self) -> Option<u64> {
        Some(u64::from_le_bytes(self.take_arr::<8>()?))
    }
    #[inline]
    fn take_i32(&mut self) -> Option<i32> {
        Some(i32::from_le_bytes(self.take_arr::<4>()?))
    }
    #[inline]
    fn take_i64(&mut self) -> Option<i64> {
        Some(i64::from_le_bytes(self.take_arr::<8>()?))
    }
    #[inline]
    fn take_slice(&mut self) -> Option<&'a [u8]> {
        let len = self.take_u32()? as usize;
        let end = self.pos.checked_add(len)?;
        let slice = self.data.get(self.pos..end)?;
        self.pos = end;
        Some(slice)
    }
    #[inline]
    fn take_bytes(&mut self) -> Option<Vec<u8>> {
        Some(self.take_slice()?.to_vec())
    }
    #[inline]
    fn take_str(&mut self) -> Option<String> {
        std::str::from_utf8(self.take_slice()?).ok().map(str::to_owned)
    }
}

fn encode_upgrader_context_bin(
    fingerprints: &[(String, u64, i64, u32)],
    target_flat: &[u8],
    control_anim: &ControlAnimTables,
    synth_profiles: &SynthProfiles,
    vpk_entries: &BTreeMap<String, VpkEntry>,
    skeletons: &[(String, Vec<u8>)],
    bodygroups_calibration: &BTreeMap<(String, i64, u64, i64, u64), Vec<i32>>,
) -> Option<Vec<u8>> {
    let synth_json = serde_json::to_vec(synth_profiles).ok()?;
    let mut w = CtxBinWriter(Vec::with_capacity(4 * 1024 * 1024));
    w.0.extend_from_slice(UPGRADER_CACHE_MAGIC);
    w.put_u32(UPGRADER_CACHE_VERSION);

    w.put_u32(fingerprints.len() as u32);
    for (p, len, secs, nanos) in fingerprints {
        w.put_str(p);
        w.put_u64(*len);
        w.put_i64(*secs);
        w.put_u32(*nanos);
    }

    w.put_bytes(target_flat);

    w.put_u32(control_anim.tables.len() as u32);
    for (k, v) in &control_anim.tables {
        w.put_bytes(k);
        w.put_bytes(v);
    }

    w.put_u32(control_anim.signon_create_messages.len() as u32);
    for (k, (t, v)) in &control_anim.signon_create_messages {
        w.put_bytes(k);
        w.put_u32(*t);
        w.put_bytes(v);
    }
    w.put_u64(control_anim.preclosed_additions as u64);

    w.put_bytes(&synth_json);

    w.put_u32(vpk_entries.len() as u32);
    for k in vpk_entries.keys() {
        w.put_str(k);
    }

    w.put_u32(skeletons.len() as u32);
    for (k, v) in skeletons {
        w.put_str(k);
        w.put_bytes(v);
    }

    w.put_u32(bodygroups_calibration.len() as u32);
    for ((cls, item_def, model_id, paint_kit, mesh_mask), vals) in bodygroups_calibration {
        w.put_str(cls);
        w.put_i64(*item_def);
        w.put_u64(*model_id);
        w.put_i64(*paint_kit);
        w.put_u64(*mesh_mask);
        w.put_u32(vals.len() as u32);
        for &val in vals {
            w.put_i32(val);
        }
    }
    Some(w.0)
}

fn decode_upgrader_context_bin(
    raw: &[u8],
    expected_fps: &[(String, u64, i64, u32)],
    profiles_dir: &Path,
    game_dir: &Path,
) -> Option<UpgraderContext> {
    let mut r = CtxBinReader::new(raw);
    if &r.take_arr::<8>()? != UPGRADER_CACHE_MAGIC {
        return None;
    }
    if r.take_u32()? != UPGRADER_CACHE_VERSION {
        return None;
    }
    let fp_len = r.take_u32()? as usize;
    if fp_len != expected_fps.len() {
        return None;
    }
    for exp in expected_fps {
        let p = r.take_slice()?;
        let len = r.take_u64()?;
        let secs = r.take_i64()?;
        let nanos = r.take_u32()?;
        if p != exp.0.as_bytes() || len != exp.1 || secs != exp.2 || nanos != exp.3 {
            return None;
        }
    }

    let target_flat = r.take_bytes()?;

    let tables_n = r.take_u32()? as usize;
    let mut tables = BTreeMap::new();
    for _ in 0..tables_n {
        let k = r.take_bytes()?;
        let v = r.take_bytes()?;
        tables.insert(k, v);
    }

    let signon_n = r.take_u32()? as usize;
    let mut signon_create_messages = BTreeMap::new();
    for _ in 0..signon_n {
        let k = r.take_bytes()?;
        let t = r.take_u32()?;
        let v = r.take_bytes()?;
        signon_create_messages.insert(k, (t, v));
    }
    let preclosed_additions = r.take_u64()? as usize;

    let synth_profiles: SynthProfiles = serde_json::from_slice(r.take_slice()?).ok()?;

    let vpk_n = r.take_u32()? as usize;
    let mut vpk_entries = BTreeMap::new();
    let dummy_entry = || VpkEntry {
        crc: 0,
        archive: 0,
        offset: 0,
        length: 0,
        preload: Vec::new(),
    };
    for _ in 0..vpk_n {
        vpk_entries.insert(r.take_str()?, dummy_entry());
    }

    let skel_n = r.take_u32()? as usize;
    let mut skeletons = Vec::with_capacity(skel_n);
    for _ in 0..skel_n {
        let k = r.take_str()?;
        let v = r.take_bytes()?;
        skeletons.push((k, v));
    }

    let cal_n = r.take_u32()? as usize;
    let mut bodygroups_calibration = BTreeMap::new();
    for _ in 0..cal_n {
        let cls = r.take_str()?;
        let item_def = r.take_i64()?;
        let model_id = r.take_u64()?;
        let paint_kit = r.take_i64()?;
        let mesh_mask = r.take_u64()?;
        let val_n = r.take_u32()? as usize;
        let mut vals = Vec::with_capacity(val_n);
        for _ in 0..val_n {
            vals.push(r.take_i32()?);
        }
        bodygroups_calibration.insert((cls, item_def, model_id, paint_kit, mesh_mask), vals);
    }

    Some(UpgraderContext {
        target_flat,
        control_anim: ControlAnimTables {
            tables,
            signon_create_messages,
            preclosed_additions,
        },
        synth_profiles,
        vpk_entries,
        skeletons,
        bodygroups_calibration,
        profiles_dir: profiles_dir.to_path_buf(),
        game_dir: game_dir.to_path_buf(),
        use_embedded_nuke: false,
        nuke_windows: OnceLock::new(),
        keep_animation_frames: false,
    })
}

fn stat_fingerprint(path: &Path) -> Option<(String, u64, i64, u32)> {
    let meta = fs::metadata(path).ok()?;
    let mtime = meta.modified().ok()?;
    let (secs, nanos) = match mtime.duration_since(std::time::UNIX_EPOCH) {
        Ok(d) => (d.as_secs() as i64, d.subsec_nanos()),
        Err(e) => {
            let d = e.duration();
            (-(d.as_secs() as i64), d.subsec_nanos())
        }
    };
    Some((path.to_string_lossy().into_owned(), meta.len(), secs, nanos))
}

fn collect_context_fingerprints(
    target_reference: &Path,
    profiles_dir: &Path,
    vpk_path: &Path,
) -> Option<Vec<(String, u64, i64, u32)>> {
    let mut fps = Vec::new();
    for p in [
        target_reference.to_path_buf(),
        vpk_path.to_path_buf(),
        profiles_dir.join("secondary_skeletons_2000950.json"),
        profiles_dir.join("weapon_bodygroups_2000950.json"),
        profiles_dir.join("task_resource_indices_2000947.json"),
        profiles_dir.join("aim_weapon_context_2000947_v1.json"),
        profiles_dir.join("body_mask_map_2000950.json"),
    ] {
        fps.push(stat_fingerprint(&p)?);
    }
    let mg = profiles_dir.join("agent_mesh_groups_14200.json");
    if let Some(fp) = stat_fingerprint(&mg) {
        fps.push(fp);
    }
    Some(fps)
}

impl UpgraderContext {
    pub fn load(target_reference: &Path, profiles_dir: &Path, game_dir: &Path) -> Result<Self> {
        let vpk_path = game_dir.join("csgo/pak01_dir.vpk");
        let cache_path = upgrader_cache_dir().join("upgrader-context-v4.bin");
        let fps = collect_context_fingerprints(target_reference, profiles_dir, &vpk_path);
        if let Some(ref expected_fps) = fps {
            if let Ok(raw) = fs::read(&cache_path) {
                if let Some(ctx) = decode_upgrader_context_bin(&raw, expected_fps, profiles_dir, game_dir) {
                    return Ok(ctx);
                }
            }
        }

        let control = fs::read(target_reference)
            .with_context(|| format!("read target reference {}", target_reference.display()))?;
        let hdr = read_demo_header(&control)?;
        ensure!(
            hdr.network_protocol == TARGET_PROTOCOL && hdr.build_number == Some(10955),
            "target reference must be protocol 14201 / build 10955 (got proto={}, build={:?})",
            hdr.network_protocol,
            hdr.build_number
        );
        let target_flat = extract_sendtable(&control)?;
        let mut control_anim = extract_control_anim_tables(&control)?;
        let synth_profiles = SynthProfiles::load(profiles_dir)?;
        let (vpk_entries, _) = read_vpk_directory_filtered(&vpk_path, &["vmdl_c", "vnmskel_c"])?;
        let skeletons = load_secondary_skeletons(
            &profiles_dir.join("secondary_skeletons_2000950.json"),
            &vpk_entries,
        )?;
        let _ = merge_secondary_skeletons_into_control_anim(&mut control_anim, &skeletons)?;
        let wb_doc: WeaponBodygroupsFile = serde_json::from_slice(&fs::read(
            profiles_dir.join("weapon_bodygroups_2000950.json"),
        )?)?;
        let mut bodygroups_calibration = BTreeMap::new();
        for row in wb_doc.calibrated_assets {
            bodygroups_calibration.insert(row.asset, row.value);
        }

        if let Some(fingerprints) = fps {
            if let Some(encoded) = encode_upgrader_context_bin(
                &fingerprints,
                &target_flat,
                &control_anim,
                &synth_profiles,
                &vpk_entries,
                &skeletons,
                &bodygroups_calibration,
            ) {
                if let Some(parent) = cache_path.parent() {
                    let _ = fs::create_dir_all(parent);
                }
                let tmp = cache_path.with_extension(format!("tmp.{}", std::process::id()));
                if fs::write(&tmp, encoded).is_ok() {
                    let _ = fs::rename(&tmp, &cache_path);
                }
            }
        }

        Ok(Self {
            target_flat,
            control_anim,
            synth_profiles,
            vpk_entries,
            skeletons,
            bodygroups_calibration,
            profiles_dir: profiles_dir.to_path_buf(),
            game_dir: game_dir.to_path_buf(),
            use_embedded_nuke: false,
            nuke_windows: OnceLock::new(),
            keep_animation_frames: false,
        })
    }

    pub fn load_embedded() -> Result<Self> {
        let control = embedded::target_reference_dem()?;
        let hdr = read_demo_header(&control)?;
        ensure!(
            hdr.network_protocol == TARGET_PROTOCOL && hdr.build_number == Some(10955),
            "embedded target reference must be protocol 14201 / build 10955 (got proto={}, build={:?})",
            hdr.network_protocol,
            hdr.build_number
        );
        let target_flat = extract_sendtable(&control)?;
        let mut control_anim = extract_control_anim_tables(&control)?;
        let synth_profiles = SynthProfiles::load_embedded()?;
        let vpk_entries = embedded::load_embedded_vpk_index()?;
        let skeletons = load_secondary_skeletons_from_slice(
            &embedded::secondary_skeletons_json()?,
            &vpk_entries,
        )?;
        let _ = merge_secondary_skeletons_into_control_anim(&mut control_anim, &skeletons)?;
        let wb_doc: WeaponBodygroupsFile =
            serde_json::from_slice(&embedded::weapon_bodygroups_json()?)?;
        let mut bodygroups_calibration = BTreeMap::new();
        for row in wb_doc.calibrated_assets {
            bodygroups_calibration.insert(row.asset, row.value);
        }

        Ok(Self {
            target_flat,
            control_anim,
            synth_profiles,
            vpk_entries,
            skeletons,
            bodygroups_calibration,
            profiles_dir: PathBuf::new(),
            game_dir: PathBuf::new(),
            use_embedded_nuke: true,
            nuke_windows: OnceLock::new(),
            keep_animation_frames: false,
        })
    }

    pub fn nuke_windows(&self) -> Result<Option<&NukeWindowsProfile>> {
        let res = self.nuke_windows.get_or_init(|| {
            if self.use_embedded_nuke {
                embedded::nuke_windows_json()
                    .and_then(|bytes| load_nuke_windows_profile_from_bytes(&bytes, None))
            } else {
                load_nuke_windows_profile(
                    &self.profiles_dir.join("nuke_windows_2000943.json"),
                    &self.game_dir,
                )
            }
            .map_err(|e| format!("{e:#}"))
        });
        match res {
            Ok(opt) => Ok(opt.as_ref()),
            Err(err) => bail!("{err}"),
        }
    }

    pub fn load_with_overrides(
        target_reference: Option<&Path>,
        profiles_dir: Option<&Path>,
        game_dir: Option<&Path>,
    ) -> Result<Self> {
        if target_reference.is_none() && profiles_dir.is_none() && game_dir.is_none() {
            return Self::load_embedded();
        }
        let paths = UpgraderPaths::resolve(target_reference, profiles_dir, game_dir)?;
        Self::load(&paths.target_reference, &paths.profiles_dir, &paths.game_dir)
    }
}

#[derive(Clone, Debug)]
pub struct UpgraderPaths {
    pub target_reference: PathBuf,
    pub profiles_dir: PathBuf,
    pub game_dir: PathBuf,
}

impl UpgraderPaths {
    pub fn resolve(
        target_override: Option<&Path>,
        profiles_override: Option<&Path>,
        game_dir_override: Option<&Path>,
    ) -> Result<Self> {
        let exe_dir = std::env::current_exe()
            .ok()
            .and_then(|p| p.parent().map(Path::to_path_buf));

        let profiles_dir = if let Some(p) = profiles_override {
            p.to_path_buf()
        } else {
            let mut candidates = Vec::new();
            if let Some(dir) = &exe_dir {
                candidates.push(dir.join("upgrader/profiles"));
                candidates.push(dir.join("profiles"));
                for anc in dir.ancestors() {
                    candidates.push(anc.join("DemoWriter/tools/upgrader/profiles"));
                }
            }
            candidates.push(PathBuf::from(r"D:\demoparser\DemoWriter\tools\upgrader\profiles"));
            candidates
                .into_iter()
                .find(|p| p.is_dir())
                .context("could not locate upgrader profiles directory (pass --profiles-dir)")?
        };

        let target_reference = if let Some(p) = target_override {
            p.to_path_buf()
        } else {
            let mut candidates = vec![profiles_dir.join("target-reference-14201.dem")];
            if let Some(dir) = &exe_dir {
                candidates.push(dir.join("target-reference-14201.dem"));
            }
            candidates.push(PathBuf::from(
                r"D:\demoparser\.scratch\demo-upgrader\knife-clock-evidence-14055-v2\control\source-control.dem",
            ));
            candidates
                .into_iter()
                .find(|p| p.is_file())
                .context("could not locate 14201 target-reference demo (pass --target-reference)")?
        };

        let game_dir = if let Some(p) = game_dir_override {
            p.to_path_buf()
        } else {
            let mut candidates = Vec::new();
            if let Some(env_dir) = std::env::var_os("CS2_GAME_DIR") {
                candidates.push(PathBuf::from(env_dir));
            }
            candidates.push(PathBuf::from(
                r"D:\SteamLibrary\steamapps\common\Counter-Strike Global Offensive\game",
            ));
            candidates.push(PathBuf::from(
                r"C:\Program Files (x86)\Steam\steamapps\common\Counter-Strike Global Offensive\game",
            ));
            candidates
                .into_iter()
                .find(|p| p.join("csgo/pak01_dir.vpk").is_file())
                .context("could not locate CS2 game directory containing csgo/pak01_dir.vpk (pass --game-dir or set CS2_GAME_DIR)")?
        };

        Ok(Self {
            target_reference,
            profiles_dir,
            game_dir,
        })
    }
}

pub fn resolve_worker_count(requested: usize) -> usize {
    if requested == 0 {
        std::thread::available_parallelism()
            .map(|n| n.get())
            .unwrap_or(4)
            .min(16)
    } else {
        requested
    }
}

pub fn read_demo_protocol_from_file(path: &Path) -> Result<u32> {
    crate::upgrader::wire::read_demo_protocol_from_file(path)
}

#[derive(Clone, Debug)]
pub struct UpgradeConfig {
    pub audit_only: bool,
    pub skip_hash: bool,
    pub timing_mode: String,
}

#[derive(Clone, Debug, Serialize)]
pub struct FilePin {
    pub path: String,
    pub bytes: usize,
    pub sha256: String,
}

#[derive(Clone, Debug, Serialize)]
pub struct StageTimings {
    pub base_sec: f64,
    pub weapon_timing_sec: f64,
    pub weapon_timing_mode: String,
    pub assets_sec: f64,
    pub body_and_aim_sec: f64,
    pub last_tick: Option<i32>,
    pub checkpoint_ticks: Vec<i32>,
    pub render_gate_sec: f64,
    pub render_gate_mode: String,
    pub render_gate_error: Option<String>,
    pub weapon_bodygroups_sec: f64,
    pub verify_sec: f64,
}

#[derive(Clone, Debug, Serialize)]
pub struct UpgradeReceipt {
    pub schema: &'static str,
    pub source: FilePin,
    pub source_protocol: u32,
    pub source_build: Option<u32>,
    pub map_name: String,
    pub preserved_events: usize,
    pub mode: String,
    pub stages: Option<StageTimings>,
    pub verification_frames: Option<usize>,
    pub verification_packets_checked: Option<usize>,
    pub output: Option<FilePin>,
    pub audit_only: bool,
    pub elapsed_total_sec: f64,
    pub status: String,
    pub error: Option<String>,
}

fn save_receipt_atomic(path: &Path, receipt: &UpgradeReceipt) -> Result<()> {
    write_output_atomic(path, &serde_json::to_vec_pretty(receipt)?)
}

// ============================================================================
// Stage 1 helpers: opening adapter
// ============================================================================

fn extract_packet_tick(pkt_bytes: &[u8]) -> Result<Option<i32>> {
    let stream = match crate::upgrader::wire::pb_opt_bytes(pkt_bytes, 3)? {
        Some(s) => s,
        None => return Ok(None),
    };
    for msg in read_net_messages_with_spans(stream)? {
        if msg.msg_type == 4 {
            if let Some(t) = pb_opt_varint(&msg.payload, 1)? {
                return Ok(Some(t as i32));
            }
        }
    }
    Ok(None)
}

fn needs_opening_adapter(demo: &[u8]) -> Result<bool> {
    let frames = demo_frames(demo)?;
    let zero: Vec<_> = frames.iter().filter(|f| f.kind() == 7 && f.tick_i32() == 0).collect();
    let ckpt1: Vec<_> = frames.iter().filter(|f| f.kind() == 13 && f.tick_i32() == 1).collect();
    let ord1 = frames.iter().any(|f| f.kind() == 7 && f.tick_i32() == 1);
    if zero.len() != 1 || ckpt1.len() != 1 || ord1 {
        return Ok(false);
    }
    let origin = derive_clock_origin(demo)?;
    let dec = zero[0].decoded_payload()?;
    Ok(extract_packet_tick(&dec)?.is_some_and(|t| t < origin))
}

fn normalize_opening(demo: &[u8]) -> Result<Vec<u8>> {
    let frames = demo_frames(demo)?;
    let start_tick = derive_clock_origin(demo)?;
    let opening = frames
        .iter()
        .find(|f| f.kind() == 7 && f.tick_i32() == 0)
        .context("missing tick-0 opening packet")?;
    let ckpt = frames
        .iter()
        .find(|f| f.kind() == 13 && f.tick_i32() == 1)
        .context("missing tick-1 checkpoint")?;
    let ckpt_dec = ckpt.decoded_payload()?;
    let ckpt_pkt = pb_one_bytes(&ckpt_dec, 2)?;
    let ckpt_stream = pb_one_bytes(ckpt_pkt, 3)?;
    let snap = read_net_messages_with_spans(ckpt_stream)?;
    let snap_types: Vec<u32> = snap.iter().map(|m| m.msg_type).collect();
    ensure!(snap_types == [4, 55], "opening snapshot must contain only tick and entities");

    let open_dec = opening.decoded_payload()?;
    let open_stream = pb_one_bytes(&open_dec, 3)?;
    let before = read_net_messages_with_spans(open_stream)?;
    let events: Vec<_> = before.iter().filter(|m| m.msg_type == 207).collect();
    ensure!(!events.is_empty(), "opening game events required");
    let old_tick = before
        .iter()
        .find(|m| m.msg_type == 4)
        .and_then(|m| pb_opt_varint(&m.payload, 1).ok().flatten())
        .map(|v| v as i32)
        .context("missing opening tick")?;
    let new_tick = pb_one_varint(&snap[0].payload, 1)? as i32;
    ensure!(
        old_tick < start_tick && new_tick == start_tick + 1,
        "expected warmup opening clock jump"
    );

    let mut w = crate::bitwriter::BitWriter::new();
    for ev in &events {
        crate::upgrader::wire::copy_bits_range(&mut w, open_stream, ev.raw_bits_start, ev.raw_bits_end);
    }
    for m in &snap {
        crate::upgrader::wire::copy_bits_range(&mut w, ckpt_stream, m.raw_bits_start, m.raw_bits_end);
    }
    let rebuilt_stream = w.finish();
    let replacement_pkt = pb_edit_bytes(&open_dec, 3, |_| Ok(rebuilt_stream.clone()))?;
    let replacement_frame = encode_frame(opening.cmd_raw, 0, &replacement_pkt)?;
    let opening_off = opening.offset;
    rewrite_frames(demo, |f| {
        if f.offset == opening_off {
            Ok(Some(replacement_frame.clone()))
        } else {
            Ok(None)
        }
    })
}

/// Synthesize a linear opening `DEM_Packet(tick=0)` before `DEM_FullPacket(tick=1)`
/// when a trimmed clip starts directly at `DEM_FullPacket(tick=0)` with no tick <= 1 `DEM_Packet`.
fn maybe_ensure_opening_linear_packet(demo: &[u8]) -> Result<Option<Vec<u8>>> {
    let frames = demo_frames(demo)?;
    let Some(first_fp) = frames.iter().find(|f| f.kind() == 13) else {
        return Ok(None);
    };
    if first_fp.tick_i32() != 0 {
        return Ok(None);
    }
    if frames.iter().any(|f| f.kind() == 7 && f.tick_i32() <= 1) {
        return Ok(None);
    }
    let dec = first_fp.decoded_payload()?;
    let pkt_bytes = pb_one_bytes(&dec, 2)?;
    if let Some(stream) = pb_opt_bytes(pkt_bytes, 3)? {
        for msg in read_net_messages_with_spans(stream)? {
            ensure!(
                msg.msg_type != 207,
                "opening DEM_FullPacket(0) unexpectedly contains game event messages"
            );
        }
    }
    let pkt0_frame = encode_frame(7 | 64, 0, pkt_bytes)?;
    let fp1_frame = encode_frame(first_fp.cmd_raw, 1, &dec)?;
    let target_off = first_fp.offset;
    let mut replacement = pkt0_frame;
    replacement.extend_from_slice(&fp1_frame);
    let rewritten = rewrite_frames(demo, |f| {
        if f.offset == target_off {
            Ok(Some(replacement.clone()))
        } else {
            Ok(None)
        }
    })?;
    Ok(Some(rewritten))
}

#[allow(dead_code)]
fn ensure_opening_linear_packet(demo: &[u8]) -> Result<Vec<u8>> {
    Ok(maybe_ensure_opening_linear_packet(demo)?.unwrap_or_else(|| demo.to_vec()))
}

// ============================================================================
// Stage 2: Rust IDLE=50 safety net planner
// ============================================================================

fn build_holds_by_weapon(active_holds: &ActiveHoldsOutput) -> HashMap<(u32, u32), Vec<[i32; 2]>> {
    let mut holds_by_wpn = HashMap::<(u32, u32), Vec<[i32; 2]>>::new();
    for h in &active_holds.active_holds {
        holds_by_wpn
            .entry((h.entity, h.serial))
            .or_default()
            .extend(h.intervals.iter().copied());
    }
    holds_by_wpn
}

fn build_drops_by_weapon(active_holds: &ActiveHoldsOutput) -> HashMap<(u32, u32), Vec<[i32; 2]>> {
    let mut drops_by_wpn = HashMap::<(u32, u32), Vec<[i32; 2]>>::new();
    for d in &active_holds.weapon_drops {
        drops_by_wpn
            .entry((d.entity, d.serial))
            .or_default()
            .extend(d.intervals.iter().copied());
    }
    drops_by_wpn
}

fn is_weapon_active_at(
    holds_by_wpn: &HashMap<(u32, u32), Vec<[i32; 2]>>,
    ent: i32,
    ser: u32,
    tick: i32,
) -> bool {
    holds_by_wpn
        .get(&(ent as u32, ser))
        .is_some_and(|ivs| ivs.iter().any(|&[s, e]| s <= tick && tick <= e))
}

fn plan_weapon_idle_safety(
    demo: &[u8],
    builder: &BoundaryBuilder,
    weapon_classes: &[String],
    events: &[EntityEvent],
    active_holds: &ActiveHoldsOutput,
    precomputed_origin: Option<i32>,
) -> Result<(
    Vec<ScheduledFieldWrite>,
    HashMap<String, (Vec<i32>, Vec<i32>, Option<Vec<i32>>)>,
    i32,
)> {
    if weapon_classes.is_empty() {
        return Ok((Vec::new(), HashMap::new(), precomputed_origin.unwrap_or(0)));
    }
    let origin = match precomputed_origin {
        Some(o) => o,
        None => derive_clock_origin(demo)?,
    };

    let mut path_by_class = HashMap::<String, (Vec<i32>, Vec<i32>, Option<Vec<i32>>)>::new();
    let cls_refs: Vec<&str> = weapon_classes.iter().map(String::as_str).collect();
    let batch_pmap = resolve_classes_field_paths_batch_from_builder(
        builder,
        &cls_refs,
        &[
            "m_iWeaponGameplayAnimState",
            "m_flWeaponGameplayAnimStateTimestamp",
            "m_nDeployTick",
        ],
    )?;
    for cls in weapon_classes {
        if let Some(pmap) = batch_pmap.get(cls) {
            if let (Some(st_p), Some(ts_p)) = (
                pmap.get("m_iWeaponGameplayAnimState"),
                pmap.get("m_flWeaponGameplayAnimStateTimestamp"),
            ) {
                path_by_class.insert(
                    cls.clone(),
                    (
                        st_p.clone(),
                        ts_p.clone(),
                        pmap.get("m_nDeployTick").cloned(),
                    ),
                );
            }
        }
    }
    if path_by_class.is_empty() {
        return Ok((Vec::new(), path_by_class, origin));
    }

    let holds_by_wpn = build_holds_by_weapon(active_holds);
    let drops_by_wpn = build_drops_by_weapon(active_holds);
    let mut reload_intervals = HashMap::<(u32, u32), Vec<[i32; 2]>>::new();
    {
        let mut active_rel = HashMap::<(u32, u32), i32>::new();
        let mut sorted_evs: Vec<&WeaponActionEvent> = active_holds
            .weapon_actions
            .iter()
            .filter(|ev| matches!(ev.kind, WeaponActionKind::ReloadStart | WeaponActionKind::ReloadEnd))
            .collect();
        sorted_evs.sort_by_key(|ev| ev.tick);
        for ev in sorted_evs {
            let key = (ev.entity, ev.serial);
            match ev.kind {
                WeaponActionKind::ReloadStart => {
                    active_rel.entry(key).or_insert(ev.tick);
                }
                WeaponActionKind::ReloadEnd => {
                    if let Some(st_t) = active_rel.remove(&key) {
                        reload_intervals.entry(key).or_default().push([st_t, ev.tick]);
                    }
                }
                _ => {}
            }
        }
        for (key, st_t) in active_rel {
            reload_intervals
                .entry(key)
                .or_default()
                .push([st_t, st_t + WEAPON_RELOAD_FALLBACK_TICKS]);
        }
    }

    let mut writes = Vec::new();
    let mut seen = HashSet::<(i32, i32, u32)>::new();
    for ev in events {
        if ev.kind != "create" {
            continue;
        }
        let Some((st_p, ts_p, dt_opt)) = path_by_class.get(&ev.class_name) else {
            continue;
        };
        if !seen.insert((ev.tick, ev.entity, ev.serial)) {
            continue;
        }
        let active = is_weapon_active_at(&holds_by_wpn, ev.entity, ev.serial, ev.tick);
        let dropped = !active && is_weapon_active_at(&drops_by_wpn, ev.entity, ev.serial, ev.tick);
        let (state, ts_tick) = if dropped {
            (WEAPON_GAMEPLAY_STATE_DROPPED, ev.tick)
        } else if !active {
            (WEAPON_GAMEPLAY_STATE_HOLSTERED, ev.tick)
        } else if !ev.checkpoint && ev.tick > 1 {
            (WEAPON_GAMEPLAY_STATE_DEPLOY, ev.tick)
        } else if let Some(rel_start) = reload_intervals
            .get(&(ev.entity as u32, ev.serial))
            .and_then(|ivs| ivs.iter().rev().find(|&&[s, e]| s <= ev.tick && ev.tick <= e).map(|&[s, _]| s))
        {
            (WEAPON_GAMEPLAY_STATE_RELOAD, rel_start)
        } else {
            (WEAPON_GAMEPLAY_STATE_IDLE, ev.tick)
        };
        let ts_v = (origin + ts_tick) as f32 / 64.0;
        writes.push(ScheduledFieldWrite {
            tick: ev.tick,
            entity_id: ev.entity,
            class_id: ev.class_id,
            serial: ev.serial,
            field_path: crate::SmallPath::from_slice(st_p),
            value: ScheduledScalar::U32(state),
        });
        writes.push(ScheduledFieldWrite {
            tick: ev.tick,
            entity_id: ev.entity,
            class_id: ev.class_id,
            serial: ev.serial,
            field_path: crate::SmallPath::from_slice(ts_p),
            value: ScheduledScalar::F32(ts_v),
        });
        if let Some(dt_p) = dt_opt {
            let deploy_t_opt = if state == WEAPON_GAMEPLAY_STATE_DEPLOY {
                Some(ev.tick)
            } else if active {
                holds_by_wpn.get(&(ev.entity as u32, ev.serial)).and_then(|ivs| {
                    ivs.iter()
                        .rev()
                        .find(|&&[s, e]| s > 1 && s <= ev.tick && ev.tick <= e)
                        .map(|&[s, _]| s)
                })
            } else {
                None
            };
            if let Some(dep_t) = deploy_t_opt {
                writes.push(ScheduledFieldWrite {
                    tick: ev.tick,
                    entity_id: ev.entity,
                    class_id: ev.class_id,
                    serial: ev.serial,
                    field_path: crate::SmallPath::from_slice(dt_p),
                    value: ScheduledScalar::I32(origin + dep_t),
                });
            }
        }
    }
    Ok((writes, path_by_class, origin))
}

// ============================================================================
// Stage 5: Movement Render Gate
// ============================================================================

fn try_derive_render_gate_writes(
    src_demo: &[u8],
    rec_demo: &[u8],
    marker_path: &[i32],
    rec_events: &[EntityEvent],
    rec_precomputed_clocks: Option<&ahash::AHashMap<i32, i32>>,
    rec_precomputed_positions: Option<(&ahash::AHashMap<(u32, i32), usize>, &ahash::AHashSet<(u32, i32)>)>,
    rec_precomputed_pawn_rows: Option<&[OrderedEntry]>,
    folded_usercmd: Option<&FoldedUserCmdScan>,
) -> Result<(Vec<ScheduledFieldWrite>, Vec<ScheduledFieldWrite>)> {
    let expected_actors: ahash::AHashSet<(i32, u32, u32)> = rec_events
        .iter()
        .filter(|ev| ev.class_name == "CCSPlayerPawn" && ev.kind == "create")
        .map(|ev| (ev.entity, ev.class_id, ev.serial))
        .collect();
    let owned_src_scan;
    let src_scan: &FastStage5SourceScan = if let (
        Some(folded),
        Some(rec_clks),
        Some((_, rec_ambig)),
        Some(rec_rows),
    ) = (
        folded_usercmd,
        rec_precomputed_clocks,
        rec_precomputed_positions,
        rec_precomputed_pawn_rows,
    ) {
        owned_src_scan = FastStage5SourceScan {
            generation_count: folded.generation_count,
            decode_failures: folded.decode_failures,
            qualified_witnesses: folded.qualified_witnesses.clone(),
            src_net_ticks: rec_clks.clone(),
            src_ambiguous_positions: rec_ambig.clone(),
            src_pawn_rows: rec_rows.to_vec(),
        };
        &owned_src_scan
    } else {
        owned_src_scan = inspect_recorded_command_minima_fast(
            src_demo,
            rec_precomputed_clocks,
            Some(&expected_actors),
        )?;
        &owned_src_scan
    };
    ensure!(
        src_scan.decode_failures == 0 && src_scan.generation_count > 0,
        "no qualified command minima witnesses"
    );
    let mut pre_witnesses = BTreeMap::<(i32, u32, u32), i32>::new();
    for w in &src_scan.qualified_witnesses {
        let actor = (w.entity, w.class_id, w.serial);
        if expected_actors.contains(&actor)
            && w.positive_semantics_qualified
            && !w.checkpoint_baseline_dependent
            && w.full_wire14 == ((w.serial << 14) | (w.entity as u32))
        {
            pre_witnesses.entry(actor).or_insert(w.packet);
        }
    }
    ensure!(
        !expected_actors.is_empty() && pre_witnesses.len() >= expected_actors.len(),
        "every converted pawn lifetime needs an original ordinary command witness"
    );

    let pre_clock_labels: HashSet<i32> = pre_witnesses
        .values()
        .flat_map(|&p| [p, p + 1])
        .collect();
    let mut labels: HashSet<i32> = rec_events
        .iter()
        .filter(|ev| ev.kind == "create" && ev.class_name == "CCSPlayerPawn")
        .map(|ev| ev.tick)
        .collect();
    labels.extend(pre_clock_labels.iter().copied());

    for &t in &labels {
        for kind in [CMD_PACKET, CMD_FULL_PACKET] {
            ensure!(
                !src_scan.src_ambiguous_positions.contains(&(kind, t)),
                "ambiguous packet at {t}"
            );
        }
    }
    let mut src_ticks = ahash::AHashMap::with_capacity(pre_clock_labels.len());
    for &t in &pre_clock_labels {
        if let Some(&nt) = src_scan.src_net_ticks.get(&t) {
            src_ticks.insert(t, nt);
        }
    }

    let (owned_rec_frames, owned_rec_ambig, owned_rec_ticks);
    let (rec_frames, rec_ambig, rec_clocks) = match (rec_precomputed_positions, rec_precomputed_clocks) {
        (Some((pos, ambig)), Some(clks)) => (pos, ambig, clks),
        _ => {
            let rec_idx = DemoIndex::build(rec_demo)?;
            let mut pos = ahash::AHashMap::new();
            let mut ambig = ahash::AHashSet::new();
            let mut ticks = ahash::AHashMap::new();
            for f in &rec_idx.frames {
                let kind = f.cmd;
                let t = f.tick();
                if (kind == CMD_PACKET || kind == CMD_FULL_PACKET) && labels.contains(&t) {
                    if pos.insert((kind, t), f.index).is_some() {
                        ambig.insert((kind, t));
                    }
                    if kind == CMD_PACKET && pre_clock_labels.contains(&t) {
                        let dec = if f.compressed {
                            snap::raw::Decoder::new().decompress_vec(f.payload(rec_demo))?
                        } else {
                            f.payload(rec_demo).to_vec()
                        };
                        if let Some(nt) = extract_packet_tick(&dec)? {
                            ticks.insert(t, nt);
                        }
                    }
                }
            }
            owned_rec_frames = pos;
            owned_rec_ambig = ambig;
            owned_rec_ticks = ticks;
            (&owned_rec_frames, &owned_rec_ambig, &owned_rec_ticks)
        }
    };
    for &t in &labels {
        for kind in [CMD_PACKET, CMD_FULL_PACKET] {
            ensure!(!rec_ambig.contains(&(kind, t)), "ambiguous packet at {t}");
        }
    }
    let mut rec_ticks = ahash::AHashMap::with_capacity(pre_clock_labels.len());
    for &t in &pre_clock_labels {
        if let Some(&nt) = rec_clocks.get(&t) {
            rec_ticks.insert(t, nt);
        }
    }
    ensure!(
        src_ticks == rec_ticks && src_ticks.len() == pre_clock_labels.len(),
        "original and converted packet clocks differ at publication"
    );

    ensure!(
        !src_scan.src_pawn_rows.is_empty(),
        "source pawn lifecycle required"
    );
    ensure!(
        !src_scan.src_pawn_rows.iter().any(|r| r.identity_conflict),
        "Unambiguous physical pawn lifetimes required"
    );

    let owned_rec_pawn_rows;
    let rec_ph_entries: &[OrderedEntry] = match rec_precomputed_pawn_rows {
        Some(rows) => rows,
        None => {
            let rec_idx = DemoIndex::build(rec_demo)?;
            let all = crate::boundary::scan_ordered_entity_lifecycle(rec_demo, &rec_idx)?;
            owned_rec_pawn_rows = crate::boundary::filter_ordered_entries_for_class(all, "CCSPlayerPawn");
            &owned_rec_pawn_rows
        }
    };
    ensure!(
        !rec_ph_entries.is_empty() && !rec_ph_entries.iter().any(|r| r.identity_conflict),
        "Unambiguous physical pawn lifetimes required"
    );

    fn pawn_creates(rows: &[OrderedEntry]) -> Vec<&OrderedEntry> {
        rows.iter()
            .filter(|r| {
                r.raw_decoder_class_name.as_deref() == Some("CCSPlayerPawn")
                    && r.kind == "create_or_reenter"
            })
            .collect()
    }
    let src_creates = pawn_creates(&src_scan.src_pawn_rows);
    let rec_creates = pawn_creates(rec_ph_entries);
    ensure!(!rec_creates.is_empty(), "no pawn creates");

    let roles = |rows: &[&OrderedEntry]| -> Vec<(i32, bool, (i32, u32, u32))> {
        rows.iter()
            .filter_map(|r| Some((r.tick, r.checkpoint, (r.entity, r.class_id?, r.serial?))))
            .collect()
    };
    ensure!(
        roles(&src_creates) == roles(&rec_creates),
        "converted demo altered pawn create/seek order"
    );

    let actors: HashSet<(i32, u32, u32)> = rec_creates
        .iter()
        .filter_map(|r| Some((r.entity, r.class_id?, r.serial?)))
        .collect();
    let src_lifetimes: HashSet<(i32, u32, u32)> = src_creates
        .iter()
        .filter(|r| !r.checkpoint)
        .filter_map(|r| Some((r.entity, r.class_id?, r.serial?)))
        .collect();
    ensure!(src_lifetimes == actors, "actors differ from original lifetimes");

    let mut witnesses = BTreeMap::<(i32, u32, u32), i32>::new();
    for w in &src_scan.qualified_witnesses {
        let actor = (w.entity, w.class_id, w.serial);
        if actors.contains(&actor) {
            ensure!(
                w.positive_semantics_qualified
                    && !w.checkpoint_baseline_dependent
                    && w.full_wire14 == ((w.serial << 14) | (w.entity as u32))
                    && !witnesses.contains_key(&actor),
                "ambiguous original command witness"
            );
            witnesses.insert(actor, w.packet);
        }
    }
    ensure!(
        witnesses.len() == actors.len(),
        "every converted pawn lifetime needs an original ordinary command witness"
    );

    let mut by_slot = HashMap::<i32, Vec<&OrderedEntry>>::new();
    for r in rec_ph_entries {
        if !r.checkpoint {
            by_slot.entry(r.entity).or_default().push(r);
        }
    }

    let mut starts = HashMap::<(i32, u32, u32), usize>::new();
    let mut ordinary_cells = BTreeSet::<(usize, i32, (i32, u32, u32))>::new();
    for (&actor, &label) in &witnesses {
        let prior = *rec_frames.get(&(CMD_PACKET, label)).context("missing prior packet")?;
        let start = *rec_frames.get(&(CMD_PACKET, label + 1)).context("missing pub packet")?;
        ensure!(prior < start, "bad prior/start packet order");
        let slot_rows = by_slot.get(&actor.0).context("missing pawn slot rows")?;
        for ord in [prior, start] {
            let last = slot_rows
                .iter()
                .rev()
                .find(|r| r.frame_ordinal <= ord)
                .copied()
                .context("missing prior lifecycle")?;
            ensure!(
                last.kind == "create_or_reenter"
                    && (last.entity, last.class_id.unwrap(), last.serial.unwrap()) == actor,
                "publication crosses pawn lifetime at {label}"
            );
        }
        starts.insert(actor, start);
        ordinary_cells.insert((start, label + 1, actor));
    }

    let mut create_cells = BTreeSet::<(usize, i32, (i32, u32, u32))>::new();
    for r in &rec_creates {
        let actor = (r.entity, r.class_id.unwrap(), r.serial.unwrap());
        let kind = if r.checkpoint { CMD_FULL_PACKET } else { CMD_PACKET };
        ensure!(
            rec_frames.get(&(kind, r.tick)) == Some(&r.frame_ordinal),
            "pawn create frame ordinal mismatch"
        );
        if r.frame_ordinal >= starts[&actor] {
            create_cells.insert((r.frame_ordinal, r.tick, actor));
            ordinary_cells.remove(&(r.frame_ordinal, r.tick, actor));
        }
    }

    let mut create_writes = Vec::with_capacity(create_cells.len());
    let marker_small = crate::SmallPath::from_slice(marker_path);
    for &(_, label, actor) in &create_cells {
        create_writes.push(ScheduledFieldWrite {
            tick: label,
            entity_id: actor.0,
            class_id: actor.1,
            serial: actor.2,
            field_path: marker_small,
            value: ScheduledScalar::Bool(true),
        });
    }
    let mut ordinary_writes = Vec::with_capacity(ordinary_cells.len());
    for &(_, label, actor) in &ordinary_cells {
        ordinary_writes.push(ScheduledFieldWrite {
            tick: label,
            entity_id: actor.0,
            class_id: actor.1,
            serial: actor.2,
            field_path: marker_small,
            value: ScheduledScalar::Bool(true),
        });
    }
    Ok((create_writes, ordinary_writes))
}

fn plan_render_gate_writes(
    source_demo: &[u8],
    receiver_demo: &[u8],
    cur_builder: &BoundaryBuilder,
    rec_events: &[EntityEvent],
    rec_precomputed_clocks: Option<&ahash::AHashMap<i32, i32>>,
    rec_precomputed_positions: Option<(&ahash::AHashMap<(u32, i32), usize>, &ahash::AHashSet<(u32, i32)>)>,
    rec_precomputed_pawn_rows: Option<&[OrderedEntry]>,
    folded_usercmd: Option<&FoldedUserCmdScan>,
) -> Result<(Vec<ScheduledFieldWrite>, Vec<ScheduledFieldWrite>, String, Option<String>)> {
    let paths = resolve_class_field_paths_from_builder(cur_builder, "CCSPlayerPawn", &[RENDER_GATE_FIELD])?;
    let marker = paths
        .get(RENDER_GATE_FIELD)
        .context("missing grafted CCSPlayerPawn movement render gate field")?
        .clone();

    match try_derive_render_gate_writes(
        source_demo,
        receiver_demo,
        &marker,
        rec_events,
        rec_precomputed_clocks,
        rec_precomputed_positions,
        rec_precomputed_pawn_rows,
        folded_usercmd,
    ) {
        Ok((create_writes, ordinary_writes)) => Ok((
            create_writes,
            ordinary_writes,
            "command_witnesses".to_owned(),
            None,
        )),
        Err(err) => {
            let mut seen = HashSet::new();
            let mut writes = Vec::new();
            for ev in rec_events {
                if ev.kind == "create"
                    && ev.class_name == "CCSPlayerPawn"
                    && seen.insert((ev.tick, ev.entity, ev.serial))
                {
                    writes.push(ScheduledFieldWrite {
                        tick: ev.tick,
                        entity_id: ev.entity,
                        class_id: ev.class_id,
                        serial: ev.serial,
                        field_path: crate::SmallPath::from_slice(&marker),
                        value: ScheduledScalar::Bool(true),
                    });
                }
            }
            Ok((
                writes,
                Vec::new(),
                "create_fallback".to_owned(),
                Some(err.to_string()),
            ))
        }
    }
}

// ============================================================================
// Stage 6: Weapon Bodygroups + Follower State Planner
// ============================================================================

fn parse_u32_val(s: &str) -> Option<u32> {
    s.trim()
        .strip_prefix("U32(")?
        .strip_suffix(')')?
        .parse()
        .ok()
}

fn parse_u64_val(s: &str) -> Option<u64> {
    s.trim()
        .strip_prefix("U64(")?
        .strip_suffix(')')?
        .parse()
        .ok()
}

fn parse_i32_val(s: &str) -> Option<i32> {
    s.trim()
        .strip_prefix("I32(")?
        .strip_suffix(')')?
        .parse()
        .ok()
}

fn parse_u64_handle_or_default(s: &str) -> Option<i64> {
    if let Some(u) = parse_u32_val(s) {
        Some(i64::from(u))
    } else if let Some(u) = parse_u64_val(s) {
        Some(u as i64)
    } else {
        None
    }
}

struct PreparedWeaponBodygroupSchema {
    vec_paths: BTreeMap<String, Vec<i32>>,
    asset_paths: HashMap<String, [Vec<i32>; 4]>,
    alg_paths: HashMap<String, Vec<i32>>,
    mc_paths: HashMap<String, Vec<i32>>,
    attach_paths: HashMap<String, Vec<i32>>,
}

fn prepare_weapon_bodygroups_schema(
    cur_builder: &BoundaryBuilder,
    flat: &[u8],
    weapon_classes: &[String],
    stage1_weapon_ext: Option<&BTreeMap<String, ExtendedWeaponClassPaths>>,
) -> Result<PreparedWeaponBodygroupSchema> {
    let mut vec_paths = bodygroup_vector_paths(flat, weapon_classes)?;
    let mut asset_paths = HashMap::<String, [Vec<i32>; 4]>::new();
    let mut attach_paths = HashMap::<String, Vec<i32>>::new();
    let cls_refs: Vec<&str> = weapon_classes.iter().map(String::as_str).collect();
    let query_fields = [
        ASSET_FIELDS[0],
        ASSET_FIELDS[1],
        ASSET_FIELDS[2],
        ASSET_FIELDS[3],
        "m_hierarchyAttachName",
    ];
    let batch_assets =
        resolve_classes_field_paths_batch_from_builder(cur_builder, &cls_refs, &query_fields)?;
    for cls in weapon_classes {
        if let Some(m) = batch_assets.get(cls) {
            if ASSET_FIELDS.iter().all(|f| m.contains_key(*f)) {
                asset_paths.insert(
                    cls.clone(),
                    [
                        m[ASSET_FIELDS[0]].clone(),
                        m[ASSET_FIELDS[1]].clone(),
                        m[ASSET_FIELDS[2]].clone(),
                        m[ASSET_FIELDS[3]].clone(),
                    ],
                );
            }
            if let Some(ap) = m.get("m_hierarchyAttachName") {
                attach_paths.insert(cls.clone(), ap.clone());
            }
        }
    }

    let mut alg_paths = HashMap::<String, Vec<i32>>::new();
    let mut mc_paths = HashMap::<String, Vec<i32>>::new();
    if let Some(ext_map) = stage1_weapon_ext {
        for cls in weapon_classes {
            if let Some(info) = ext_map.get(cls) {
                vec_paths
                    .entry(cls.clone())
                    .or_insert_with(|| info.bodygroup_choices.clone());
                alg_paths.insert(cls.clone(), info.animation_algorithm.clone());
                mc_paths.insert(cls.clone(), info.secondary_skeleton_master_count.clone());
            }
        }
    }
    Ok(PreparedWeaponBodygroupSchema {
        vec_paths,
        asset_paths,
        alg_paths,
        mc_paths,
        attach_paths,
    })
}

fn add_weapon_bodygroup_audit_paths(
    schema: &PreparedWeaponBodygroupSchema,
    out: &mut ahash::AHashMap<String, Vec<Vec<i32>>>,
) {
    for (cls, assets) in &schema.asset_paths {
        let entry = out.entry(cls.clone()).or_default();
        for p in assets {
            entry.push(p.clone());
        }
        if let Some(base) = schema.vec_paths.get(cls) {
            entry.push(base.clone());
            for i in 0..=MAX_BODYGROUP_CHOICES {
                let mut child = base.clone();
                child.push(i as i32);
                entry.push(child);
            }
        }
    }
}

fn plan_weapon_bodygroups_writes_from_scan(
    weapon_classes: &[String],
    schema: &PreparedWeaponBodygroupSchema,
    active_holds: &ActiveHoldsOutput,
    rec_events: &[EntityEvent],
    calibration: &BTreeMap<(String, i64, u64, i64, u64), Vec<i32>>,
    create_snapshots: &[UnifiedCreateSnapshot],
    ordinary_ticks: &BTreeSet<i32>,
    anim_state_paths: &HashMap<String, (Vec<i32>, Vec<i32>, Option<Vec<i32>>)>,
    clock_origin: i32,
    synth_profiles: Option<&SynthProfiles>,
) -> Result<(Vec<ScheduledFieldWrite>, Vec<ScheduledFieldWrite>)> {
    if weapon_classes.is_empty() {
        return Ok((Vec::new(), Vec::new()));
    }
    let wanted_refs: ahash::AHashSet<&str> = weapon_classes.iter().map(String::as_str).collect();

    type Cell = (usize, u32, i32, (i32, u32, u32));
    let mut cells = BTreeMap::<Cell, String>::new();
    let mut conflicted_ids = ahash::AHashSet::<(String, i32, u32)>::new();
    let mut query_groups = ahash::AHashMap::<(i32, i32), ahash::AHashSet<(String, i32, u32)>>::new();

    for ev in rec_events {
        if ev.kind != "create" || !wanted_refs.contains(ev.class_name.as_str()) {
            continue;
        }
        let identity = (ev.class_name.clone(), ev.entity, ev.serial);
        if ev.tick < 0 || !matches!(ev.frame_command, 7 | 8 | 13) {
            conflicted_ids.insert(identity);
            continue;
        }
        let cell: Cell = (
            ev.frame_ordinal,
            ev.frame_command,
            ev.tick,
            (ev.entity, ev.class_id, ev.serial),
        );
        if cells.contains_key(&cell) {
            conflicted_ids.insert(identity.clone());
        } else {
            cells.insert(cell, ev.class_name.clone());
            query_groups
                .entry((ev.tick, ev.entity))
                .or_default()
                .insert(identity);
        }
    }
    for ids in query_groups.values() {
        if ids.len() > 1 {
            for id in ids {
                conflicted_ids.insert(id.clone());
            }
        }
    }
    cells.retain(|(_, _, _, actor), cls| !conflicted_ids.contains(&(cls.clone(), actor.0, actor.2)));
    if cells.is_empty() {
        return Ok((Vec::new(), Vec::new()));
    }

    let vec_paths = &schema.vec_paths;
    let asset_paths = &schema.asset_paths;
    let alg_paths = &schema.alg_paths;
    let mc_paths = &schema.mc_paths;
    let attach_paths = &schema.attach_paths;
    let _ = WEAPON_FOLLOWER_NAMES;

    let mut values_by_cell = ahash::AHashMap::<Cell, ahash::AHashMap<&[i32], &str>>::new();
    for snap in create_snapshots {
        let r = &snap.field;
        let cell: Cell = (
            snap.frame_index,
            snap.frame_command,
            r.tick,
            (r.entity_id, r.class_id, r.serial),
        );
        if cells.contains_key(&cell) {
            values_by_cell
                .entry(cell)
                .or_default()
                .insert(r.field_path.as_slice(), r.value.as_str());
        }
    }

    // Build holds lookup from Stage 4 active_holds_fallback
    let holds_by_wpn = build_holds_by_weapon(active_holds);
    let drops_by_wpn = build_drops_by_weapon(active_holds);
    let mut wpn_class_by_id = ahash::AHashMap::<(i32, u32), &str>::new();
    for ((_, _, _, actor), cls) in &cells {
        wpn_class_by_id.insert((actor.0, actor.2), cls.as_str());
    }

    let mut actor_by_ent_ser = ahash::AHashMap::<(i32, u32), (i32, u32, u32)>::new();
    let mut ordinary_lifecycle_ticks = ahash::AHashSet::<(i32, i32)>::new();
    let mut slot_events = ahash::AHashMap::<i32, Vec<(i32, u32, bool)>>::new();
    for ev in rec_events {
        if ev.kind == "create" {
            actor_by_ent_ser.insert((ev.entity, ev.serial), (ev.entity, ev.class_id, ev.serial));
        }
        if !ev.checkpoint {
            ordinary_lifecycle_ticks.insert((ev.entity, ev.tick));
            slot_events
                .entry(ev.entity)
                .or_default()
                .push((ev.tick, ev.serial, ev.kind == "create"));
        }
    }
    for list in slot_events.values_mut() {
        list.sort_by_key(|r| (r.0, !r.2));
    }

    let mut create_writes = Vec::new();
    let mut seen_bg = ahash::AHashSet::<(i32, (i32, u32, u32))>::new();
    let mut seen_fl = ahash::AHashSet::<(i32, (i32, u32, u32))>::new();

    for (&cell, cls) in &cells {
        let (_, _, tick, actor) = cell;
        if seen_fl.insert((tick, actor)) {
            let active = is_weapon_active_at(&holds_by_wpn, actor.0, actor.2, tick);
            if let (Some(ap), Some(mp)) = (alg_paths.get(cls), mc_paths.get(cls)) {
                create_writes.push(ScheduledFieldWrite {
                    tick,
                    entity_id: actor.0,
                    class_id: actor.1,
                    serial: actor.2,
                    field_path: crate::SmallPath::from_slice(ap),
                    value: ScheduledScalar::U32(if active {
                        WEAPON_ANIM_ALG_ACTIVE
                    } else {
                        WEAPON_ANIM_ALG_INACTIVE
                    }),
                });
                create_writes.push(ScheduledFieldWrite {
                    tick,
                    entity_id: actor.0,
                    class_id: actor.1,
                    serial: actor.2,
                    field_path: crate::SmallPath::from_slice(mp),
                    value: ScheduledScalar::I32(i32::from(active)),
                });
            }
            if let Some(atp) = attach_paths.get(cls) {
                let dropped = !active && is_weapon_active_at(&drops_by_wpn, actor.0, actor.2, tick);
                if active || dropped {
                    create_writes.push(ScheduledFieldWrite {
                        tick,
                        entity_id: actor.0,
                        class_id: actor.1,
                        serial: actor.2,
                        field_path: crate::SmallPath::from_slice(atp),
                        value: ScheduledScalar::U32(if active { WEAPON_ATTACH_HASH } else { 0 }),
                    });
                }
            }
        }
        let fmap = values_by_cell.get(&cell).context("missing weapon readback cell")?;
        let vp = vec_paths
            .get(cls)
            .with_context(|| format!("missing bodygroup vector path for {cls}"))?;
        let existing_set = fmap
            .get(vp.as_slice())
            .is_some_and(|&v| v != "<absent/default>");
        if existing_set {
            continue;
        }
        let ap = asset_paths
            .get(cls)
            .with_context(|| format!("missing asset field paths for {cls}"))?;
        let item_def = fmap.get(ap[0].as_slice()).and_then(|s| parse_u64_handle_or_default(s));
        let model_id = fmap.get(ap[1].as_slice()).and_then(|s| parse_u64_val(s));
        let paint_kit = fmap.get(ap[2].as_slice()).and_then(|s| parse_i32_val(s));
        let mesh_mask = fmap.get(ap[3].as_slice()).and_then(|s| parse_u64_val(s));
        let (Some(item_def), Some(model_id), Some(paint_kit), Some(mesh_mask)) =
            (item_def, model_id, paint_kit, mesh_mask)
        else {
            continue;
        };
        if item_def <= 0 || model_id == 0 {
            continue;
        }
        let key = (cls.clone(), item_def, model_id, i64::from(paint_kit), mesh_mask);
        let choices: &[i32] = if let Some(cal) = calibration.get(&key) {
            cal.as_slice()
        } else if cls == "CWeaponElite" {
            &[0, 0]
        } else if mesh_mask == 2 {
            &[1]
        } else {
            &[0]
        };
        if seen_bg.insert((tick, actor)) {
            let vp_small = crate::SmallPath::from_slice(vp);
            create_writes.push(ScheduledFieldWrite {
                tick,
                entity_id: actor.0,
                class_id: actor.1,
                serial: actor.2,
                field_path: vp_small,
                value: ScheduledScalar::U32(choices.len() as u32),
            });
            for (i, &val) in choices.iter().enumerate() {
                let mut ep = vp_small;
                ep.push(i as i32);
                create_writes.push(ScheduledFieldWrite {
                    tick,
                    entity_id: actor.0,
                    class_id: actor.1,
                    serial: actor.2,
                    field_path: ep,
                    value: ScheduledScalar::I32(val),
                });
            }
        }
    }

    let slot_serial_at = |ent: i32, tick: i32| -> Option<u32> {
        let rows = slot_events.get(&ent)?;
        let idx = rows.partition_point(|r| r.0 <= tick);
        if idx == 0 {
            return None;
        }
        let last = &rows[idx - 1];
        last.2.then_some(last.1)
    };

    let mut ordinary_writes = Vec::new();
    let mut seen_ord_fl = ahash::AHashSet::<(i32, (i32, u32, u32))>::new();
    let mut seen_ord_attach = ahash::AHashSet::<(i32, (i32, u32, u32))>::new();
    for (&(ent_u32, ser), intervals) in &holds_by_wpn {
        let ent = ent_u32 as i32;
        let Some(&cls) = wpn_class_by_id.get(&(ent, ser)) else { continue };
        let (Some(ap), Some(mp)) = (alg_paths.get(cls), mc_paths.get(cls)) else { continue };
        let Some(&actor) = actor_by_ent_ser.get(&(ent, ser)) else { continue };
        let mut edge_ticks = BTreeMap::<i32, bool>::new();
        for &[s, e] in intervals {
            edge_ticks.insert(s, true);
            if let Some(&next_ord) = ordinary_ticks.range((e + 1)..).next() {
                if !is_weapon_active_at(&holds_by_wpn, ent, ser, next_ord) {
                    edge_ticks.entry(next_ord).or_insert(false);
                }
            }
        }
        for (tick, active) in edge_ticks {
            if !ordinary_ticks.contains(&tick)
                || ordinary_lifecycle_ticks.contains(&(ent, tick))
                || slot_serial_at(ent, tick) != Some(ser)
                || !seen_ord_fl.insert((tick, actor))
            {
                continue;
            }
            ordinary_writes.push(ScheduledFieldWrite {
                tick,
                entity_id: actor.0,
                class_id: actor.1,
                serial: actor.2,
                field_path: crate::SmallPath::from_slice(ap),
                value: ScheduledScalar::U32(if active {
                    WEAPON_ANIM_ALG_ACTIVE
                } else {
                    WEAPON_ANIM_ALG_INACTIVE
                }),
            });
            ordinary_writes.push(ScheduledFieldWrite {
                tick,
                entity_id: actor.0,
                class_id: actor.1,
                serial: actor.2,
                field_path: crate::SmallPath::from_slice(mp),
                value: ScheduledScalar::I32(i32::from(active)),
            });
            if let Some(atp) = attach_paths.get(cls) {
                if seen_ord_attach.insert((tick, actor)) {
                    ordinary_writes.push(ScheduledFieldWrite {
                        tick,
                        entity_id: actor.0,
                        class_id: actor.1,
                        serial: actor.2,
                        field_path: crate::SmallPath::from_slice(atp),
                        value: ScheduledScalar::U32(if active { WEAPON_ATTACH_HASH } else { 0 }),
                    });
                }
            }
        }
    }
    for (&(ent_u32, ser), drop_intervals) in &drops_by_wpn {
        let ent = ent_u32 as i32;
        let Some(&cls) = wpn_class_by_id.get(&(ent, ser)) else { continue };
        let Some(atp) = attach_paths.get(cls) else { continue };
        let Some(&actor) = actor_by_ent_ser.get(&(ent, ser)) else { continue };
        for &[ds, _] in drop_intervals {
            if ds <= 1
                || !ordinary_ticks.contains(&ds)
                || ordinary_lifecycle_ticks.contains(&(ent, ds))
                || slot_serial_at(ent, ds) != Some(ser)
                || is_weapon_active_at(&holds_by_wpn, ent, ser, ds)
                || !seen_ord_attach.insert((ds, actor))
            {
                continue;
            }
            ordinary_writes.push(ScheduledFieldWrite {
                tick: ds,
                entity_id: actor.0,
                class_id: actor.1,
                serial: actor.2,
                field_path: crate::SmallPath::from_slice(atp),
                value: ScheduledScalar::U32(0),
            });
        }
    }

    plan_weapon_gameplay_state_writes(
        &holds_by_wpn,
        &drops_by_wpn,
        &active_holds.active_holds,
        &active_holds.weapon_actions,
        &wpn_class_by_id,
        &actor_by_ent_ser,
        anim_state_paths,
        ordinary_ticks,
        &ordinary_lifecycle_ticks,
        &slot_events,
        clock_origin,
        synth_profiles,
        &mut ordinary_writes,
    );

    Ok((create_writes, ordinary_writes))
}

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
enum PrimaryWpnEvent {
    Idle,
    InspectEnd,
    InspectStart,
    Silencer(u32),
    Holster,
    Drop,
    Deploy,
    GrenadePinCancel,
    GrenadePinPull,
    ReloadEnd,
    ReloadStart,
    C4PlantEnd,
    C4PlantStart,
    Fire(u32),
}

enum WeaponActionFamily {
    Gun,
    Knife,
    Grenade,
    C4,
    Healthshot,
}

fn weapon_action_family(cls: &str) -> WeaponActionFamily {
    match cls {
        "CKnife" | "CKnifeGG" => WeaponActionFamily::Knife,
        "CC4" => WeaponActionFamily::C4,
        "CItem_Healthshot" => WeaponActionFamily::Healthshot,
        "CFlashbang"
        | "CHEGrenade"
        | "CSmokeGrenade"
        | "CMolotovGrenade"
        | "CIncendiaryGrenade"
        | "CDecoyGrenade" => WeaponActionFamily::Grenade,
        _ => WeaponActionFamily::Gun,
    }
}

fn weapon_deploy_and_fire_ticks(
    cls: &str,
    wpn_name: Option<&str>,
    synth_profiles: Option<&SynthProfiles>,
) -> (i32, i32) {
    if let (Some(prof), Some(wname)) = (synth_profiles, wpn_name) {
        return prof.weapon_timings_ticks(wname);
    }
    match cls {
        "CWeaponAWP" => (81, 102),
        "CWeaponSSG08" => (64, 107),
        "CWeaponMag7" => (64, 77),
        "CWeaponNova" | "CWeaponSawedoff" | "CWeaponXM1014" => (64, 56),
        "CWeaponCZ75a" => (117, WEAPON_FIRE_RETURN_TICKS),
        "CWeaponRevolver" => (64, 45),
        "CWeaponM4A1" | "CWeaponM4A1Silencer" => (73, WEAPON_FIRE_RETURN_TICKS),
        "CItem_Healthshot" => (64, 122),
        _ => (WEAPON_DEPLOY_TICKS, WEAPON_FIRE_RETURN_TICKS),
    }
}

fn insert_primary_wpn_event(
    map: &mut BTreeMap<i32, PrimaryWpnEvent>,
    tick: i32,
    ev: PrimaryWpnEvent,
) {
    match map.get_mut(&tick) {
        Some(existing) if ev <= *existing => {}
        Some(existing) => *existing = ev,
        None => {
            map.insert(tick, ev);
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn plan_weapon_gameplay_state_writes(
    holds_by_wpn: &HashMap<(u32, u32), Vec<[i32; 2]>>,
    drops_by_wpn: &HashMap<(u32, u32), Vec<[i32; 2]>>,
    hold_entries: &[crate::ag2_synth::ActiveHoldEntry],
    weapon_actions: &[WeaponActionEvent],
    wpn_class_by_id: &ahash::AHashMap<(i32, u32), &str>,
    actor_by_ent_ser: &ahash::AHashMap<(i32, u32), (i32, u32, u32)>,
    anim_state_paths: &HashMap<String, (Vec<i32>, Vec<i32>, Option<Vec<i32>>)>,
    ordinary_ticks: &BTreeSet<i32>,
    ordinary_lifecycle_ticks: &ahash::AHashSet<(i32, i32)>,
    slot_events: &ahash::AHashMap<i32, Vec<(i32, u32, bool)>>,
    clock_origin: i32,
    synth_profiles: Option<&SynthProfiles>,
    ordinary_writes: &mut Vec<ScheduledFieldWrite>,
) {
    let mut actions_by_wpn = ahash::AHashMap::<(u32, u32), Vec<&WeaponActionEvent>>::new();
    for ev in weapon_actions {
        actions_by_wpn
            .entry((ev.entity, ev.serial))
            .or_default()
            .push(ev);
    }
    let mut wpn_names = ahash::AHashMap::<(u32, u32), &str>::new();
    for h in hold_entries {
        if let Some(ref wname) = h.weapon_name {
            wpn_names.insert((h.entity, h.serial), wname.as_str());
        }
    }

    let slot_serial_at = |ent: i32, tick: i32| -> Option<u32> {
        let rows = slot_events.get(&ent)?;
        let idx = rows.partition_point(|r| r.0 <= tick);
        if idx == 0 {
            return None;
        }
        let last = &rows[idx - 1];
        last.2.then_some(last.1)
    };

    let mut all_wpns = BTreeSet::<(u32, u32)>::new();
    all_wpns.extend(holds_by_wpn.keys().copied());
    all_wpns.extend(drops_by_wpn.keys().copied());

    let mut seen_ord_anim = ahash::AHashSet::<(i32, (i32, u32, u32))>::new();
    for (ent_u32, ser) in all_wpns {
        let ent = ent_u32 as i32;
        let Some(&cls) = wpn_class_by_id.get(&(ent, ser)) else { continue };
        let Some((st_p, ts_p, dt_opt)) = anim_state_paths.get(cls) else { continue };
        let Some(&actor) = actor_by_ent_ser.get(&(ent, ser)) else { continue };
        let wname_opt = wpn_names.get(&(ent_u32, ser)).copied();
        let (deploy_ticks, fire_ticks) =
            weapon_deploy_and_fire_ticks(cls, wname_opt, synth_profiles);

        let mut event_map = BTreeMap::<i32, PrimaryWpnEvent>::new();
        if let Some(intervals) = holds_by_wpn.get(&(ent_u32, ser)) {
            for &[s, e] in intervals {
                let entry_ev = if s <= 1 {
                    PrimaryWpnEvent::Idle
                } else {
                    PrimaryWpnEvent::Deploy
                };
                insert_primary_wpn_event(&mut event_map, s, entry_ev);
                if let Some(&next_ord) = ordinary_ticks.range((e + 1)..).next() {
                    if !is_weapon_active_at(holds_by_wpn, ent, ser, next_ord)
                        && !is_weapon_active_at(drops_by_wpn, ent, ser, next_ord)
                    {
                        insert_primary_wpn_event(&mut event_map, next_ord, PrimaryWpnEvent::Holster);
                    }
                }
            }
        }
        if let Some(drop_intervals) = drops_by_wpn.get(&(ent_u32, ser)) {
            for &[ds, de] in drop_intervals {
                if ds > 1 && !is_weapon_active_at(holds_by_wpn, ent, ser, ds) {
                    insert_primary_wpn_event(&mut event_map, ds, PrimaryWpnEvent::Drop);
                }
                if let Some(&next_ord) = ordinary_ticks.range((de + 1)..).next() {
                    if !is_weapon_active_at(holds_by_wpn, ent, ser, next_ord)
                        && !is_weapon_active_at(drops_by_wpn, ent, ser, next_ord)
                    {
                        insert_primary_wpn_event(&mut event_map, next_ord, PrimaryWpnEvent::Holster);
                    }
                }
            }
        }

        let family = weapon_action_family(cls);
        if let Some(evs) = actions_by_wpn.get_mut(&(ent_u32, ser)) {
            evs.sort_by_key(|ev| ev.tick);
            let mut last_fire_tick: Option<i32> = None;
            for ev in evs.iter().copied() {
                if !is_weapon_active_at(holds_by_wpn, ent, ser, ev.tick) {
                    continue;
                }
                match ev.kind {
                    WeaponActionKind::Fire
                    | WeaponActionKind::FireSecondary
                    | WeaponActionKind::KnifeHitPrimary
                    | WeaponActionKind::KnifeHitSecondary
                    | WeaponActionKind::KnifeBackstab => {
                        if matches!(family, WeaponActionFamily::C4) {
                            continue;
                        }
                        if last_fire_tick
                            .is_some_and(|prev| ev.tick - prev < WEAPON_FIRE_DEDUP_TICKS)
                        {
                            continue;
                        }
                        last_fire_tick = Some(ev.tick);
                        let fire_state = match family {
                            WeaponActionFamily::Knife => match ev.kind {
                                WeaponActionKind::KnifeBackstab => {
                                    WEAPON_GAMEPLAY_STATE_KNIFE_SECONDARY_STAB
                                }
                                WeaponActionKind::KnifeHitSecondary => {
                                    WEAPON_GAMEPLAY_STATE_KNIFE_SECONDARY_HIT
                                }
                                WeaponActionKind::KnifeHitPrimary => {
                                    WEAPON_GAMEPLAY_STATE_KNIFE_PRIMARY_HIT
                                }
                                WeaponActionKind::FireSecondary => {
                                    WEAPON_GAMEPLAY_STATE_KNIFE_SECONDARY_MISS
                                }
                                _ => WEAPON_GAMEPLAY_STATE_KNIFE_PRIMARY_MISS,
                            },
                            WeaponActionFamily::Grenade => WEAPON_GAMEPLAY_STATE_GRENADE_THROW,
                            WeaponActionFamily::Healthshot => WEAPON_GAMEPLAY_STATE_HEALTHSHOT_INJECT,
                            WeaponActionFamily::Gun => {
                                if matches!(ev.kind, WeaponActionKind::FireSecondary)
                                    && (cls == "CWeaponRevolver" || wname_opt == Some("weapon_revolver"))
                                {
                                    WEAPON_GAMEPLAY_STATE_SHOOT_SECONDARY
                                } else {
                                    WEAPON_GAMEPLAY_STATE_SHOOT_PRIMARY
                                }
                            }
                            WeaponActionFamily::C4 => unreachable!(),
                        };
                        insert_primary_wpn_event(
                            &mut event_map,
                            ev.tick,
                            PrimaryWpnEvent::Fire(fire_state),
                        );
                    }
                    WeaponActionKind::ReloadStart => {
                        if matches!(family, WeaponActionFamily::Gun) {
                            insert_primary_wpn_event(
                                &mut event_map,
                                ev.tick,
                                PrimaryWpnEvent::ReloadStart,
                            );
                        }
                    }
                    WeaponActionKind::ReloadEnd => {
                        if matches!(family, WeaponActionFamily::Gun) {
                            insert_primary_wpn_event(
                                &mut event_map,
                                ev.tick,
                                PrimaryWpnEvent::ReloadEnd,
                            );
                        }
                    }
                    WeaponActionKind::GrenadePinPull => {
                        if matches!(family, WeaponActionFamily::Grenade) {
                            insert_primary_wpn_event(
                                &mut event_map,
                                ev.tick,
                                PrimaryWpnEvent::GrenadePinPull,
                            );
                        }
                    }
                    WeaponActionKind::GrenadePinCancel => {
                        if matches!(family, WeaponActionFamily::Grenade) {
                            insert_primary_wpn_event(
                                &mut event_map,
                                ev.tick,
                                PrimaryWpnEvent::GrenadePinCancel,
                            );
                        }
                    }
                    WeaponActionKind::C4PlantStart => {
                        if matches!(family, WeaponActionFamily::C4) {
                            insert_primary_wpn_event(
                                &mut event_map,
                                ev.tick,
                                PrimaryWpnEvent::C4PlantStart,
                            );
                        }
                    }
                    WeaponActionKind::C4PlantEnd => {
                        if matches!(family, WeaponActionFamily::C4) {
                            insert_primary_wpn_event(
                                &mut event_map,
                                ev.tick,
                                PrimaryWpnEvent::C4PlantEnd,
                            );
                        }
                    }
                    WeaponActionKind::SilencerApply => {
                        if matches!(family, WeaponActionFamily::Gun) {
                            insert_primary_wpn_event(
                                &mut event_map,
                                ev.tick,
                                PrimaryWpnEvent::Silencer(WEAPON_GAMEPLAY_STATE_SILENCER_APPLY),
                            );
                        }
                    }
                    WeaponActionKind::SilencerRemove => {
                        if matches!(family, WeaponActionFamily::Gun) {
                            insert_primary_wpn_event(
                                &mut event_map,
                                ev.tick,
                                PrimaryWpnEvent::Silencer(WEAPON_GAMEPLAY_STATE_SILENCER_REMOVE),
                            );
                        }
                    }
                    WeaponActionKind::InspectStart => {
                        insert_primary_wpn_event(
                            &mut event_map,
                            ev.tick,
                            PrimaryWpnEvent::InspectStart,
                        );
                    }
                    WeaponActionKind::InspectEnd => {
                        insert_primary_wpn_event(
                            &mut event_map,
                            ev.tick,
                            PrimaryWpnEvent::InspectEnd,
                        );
                    }
                }
            }
        }

        let mut push_anim = |tick: i32, state: u32, write_deploy_tick: bool| {
            if !ordinary_ticks.contains(&tick)
                || ordinary_lifecycle_ticks.contains(&(ent, tick))
                || slot_serial_at(ent, tick) != Some(ser)
                || !seen_ord_anim.insert((tick, actor))
            {
                return;
            }
            ordinary_writes.push(ScheduledFieldWrite {
                tick,
                entity_id: actor.0,
                class_id: actor.1,
                serial: actor.2,
                field_path: crate::SmallPath::from_slice(st_p),
                value: ScheduledScalar::U32(state),
            });
            ordinary_writes.push(ScheduledFieldWrite {
                tick,
                entity_id: actor.0,
                class_id: actor.1,
                serial: actor.2,
                field_path: crate::SmallPath::from_slice(ts_p),
                value: ScheduledScalar::F32((clock_origin + tick) as f32 / 64.0),
            });
            if write_deploy_tick {
                if let Some(dt_p) = dt_opt {
                    ordinary_writes.push(ScheduledFieldWrite {
                        tick,
                        entity_id: actor.0,
                        class_id: actor.1,
                        serial: actor.2,
                        field_path: crate::SmallPath::from_slice(dt_p),
                        value: ScheduledScalar::I32(clock_origin + tick),
                    });
                }
            }
        };

        let is_tube_shotgun = matches!(
            cls,
            "CWeaponNova" | "CWeaponXM1014" | "CWeaponSawedoff"
        );
        let primary_events: Vec<(i32, PrimaryWpnEvent)> = event_map.into_iter().collect();
        for (idx, &(t_cur, ev)) in primary_events.iter().enumerate() {
            let next_t = primary_events
                .get(idx + 1)
                .map_or(i32::MAX, |&(t, _)| t);
            let is_deploy = matches!(ev, PrimaryWpnEvent::Deploy);
            let (state_val, follow_state) = match ev {
                PrimaryWpnEvent::Fire(st) => {
                    (st, Some((fire_ticks, WEAPON_GAMEPLAY_STATE_IDLE)))
                }
                PrimaryWpnEvent::Deploy => (
                    WEAPON_GAMEPLAY_STATE_DEPLOY,
                    Some((deploy_ticks, WEAPON_GAMEPLAY_STATE_IDLE)),
                ),
                PrimaryWpnEvent::ReloadStart => (
                    WEAPON_GAMEPLAY_STATE_RELOAD,
                    Some((WEAPON_RELOAD_FALLBACK_TICKS, WEAPON_GAMEPLAY_STATE_IDLE)),
                ),
                PrimaryWpnEvent::ReloadEnd => {
                    if is_tube_shotgun {
                        (
                            WEAPON_GAMEPLAY_STATE_RELOAD_OUTRO,
                            Some((WEAPON_RELOAD_OUTRO_TICKS, WEAPON_GAMEPLAY_STATE_IDLE)),
                        )
                    } else {
                        (WEAPON_GAMEPLAY_STATE_IDLE, None)
                    }
                }
                PrimaryWpnEvent::GrenadePinPull => (
                    WEAPON_GAMEPLAY_STATE_GRENADE_PULL_PIN,
                    Some((WEAPON_GRENADE_READY_TICKS, WEAPON_GAMEPLAY_STATE_GRENADE_READY)),
                ),
                PrimaryWpnEvent::C4PlantStart => (
                    WEAPON_GAMEPLAY_STATE_C4_PLANT,
                    Some((WEAPON_C4_PLANT_FALLBACK_TICKS, WEAPON_GAMEPLAY_STATE_IDLE)),
                ),
                PrimaryWpnEvent::Silencer(st) => {
                    (st, Some((WEAPON_SILENCER_TICKS, WEAPON_GAMEPLAY_STATE_IDLE)))
                }
                PrimaryWpnEvent::InspectStart => (
                    WEAPON_GAMEPLAY_STATE_INSPECT,
                    Some((WEAPON_INSPECT_FALLBACK_TICKS, WEAPON_GAMEPLAY_STATE_IDLE)),
                ),
                PrimaryWpnEvent::InspectEnd => (
                    WEAPON_GAMEPLAY_STATE_INSPECT_OUTRO,
                    Some((WEAPON_INSPECT_OUTRO_TICKS, WEAPON_GAMEPLAY_STATE_IDLE)),
                ),
                PrimaryWpnEvent::GrenadePinCancel
                | PrimaryWpnEvent::C4PlantEnd
                | PrimaryWpnEvent::Idle => (WEAPON_GAMEPLAY_STATE_IDLE, None),
                PrimaryWpnEvent::Holster => (WEAPON_GAMEPLAY_STATE_HOLSTERED, None),
                PrimaryWpnEvent::Drop => (WEAPON_GAMEPLAY_STATE_DROPPED, None),
            };
            push_anim(t_cur, state_val, is_deploy);

            if let Some((dur, next_st)) = follow_state {
                if let Some(&ret_tick) = ordinary_ticks.range((t_cur + dur)..).next() {
                    if ret_tick < next_t && is_weapon_active_at(holds_by_wpn, ent, ser, ret_tick) {
                        push_anim(ret_tick, next_st, false);
                    }
                }
            }
        }
    }
}

// ============================================================================
// Stage 7: In-process structural & packet-roundtrip verification
// ============================================================================

fn find_unique_pb_bytes_slice<'a>(data: &'a [u8], target_field: u32) -> Option<&'a [u8]> {
    let mut pos = 0usize;
    let mut found: Option<&'a [u8]> = None;
    while pos < data.len() {
        let key = crate::upgrader::wire::read_varint(data, &mut pos).ok()?;
        let field = (key >> 3) as u32;
        if field == 0 {
            return None;
        }
        let wire_type = (key & 7) as u8;
        match wire_type {
            0 => {
                crate::upgrader::wire::read_varint(data, &mut pos).ok()?;
            }
            1 => {
                pos = pos.checked_add(8)?;
                if pos > data.len() {
                    return None;
                }
            }
            2 => {
                let len = usize::try_from(crate::upgrader::wire::read_varint(data, &mut pos).ok()?).ok()?;
                let end = pos.checked_add(len)?;
                if end > data.len() {
                    return None;
                }
                if field == target_field {
                    if found.is_some() {
                        return None;
                    }
                    found = Some(&data[pos..end]);
                }
                pos = end;
            }
            5 => {
                pos = pos.checked_add(4)?;
                if pos > data.len() {
                    return None;
                }
            }
            _ => return None,
        }
    }
    found
}

fn verify_packet_frame_stream(
    cmd: u32,
    tick: i32,
    compressed: bool,
    raw: &[u8],
    decoder: &mut snap::raw::Decoder,
    dec_buf: &mut Vec<u8>,
    payload_buf: &mut Vec<u8>,
    rebuilt_buf: &mut Vec<u8>,
    evs: &mut Vec<(i32, Vec<u8>)>,
) -> Result<Option<bool>> {
    let owned_data: prost::bytes::Bytes;
    let decoded: &[u8] = if compressed {
        let Ok(need) = snap::raw::decompress_len(raw) else {
            return Ok(None);
        };
        if dec_buf.len() < need {
            dec_buf.resize(need, 0);
        }
        let Ok(n) = decoder.decompress(raw, dec_buf) else {
            return Ok(None);
        };
        &dec_buf[..n]
    } else {
        raw
    };
    let data: &[u8] = if cmd == CMD_FULL_PACKET {
        if let Some(pkt_bytes) = find_unique_pb_bytes_slice(decoded, 2)
            .and_then(|pkt| find_unique_pb_bytes_slice(pkt, 3))
        {
            pkt_bytes
        } else {
            let full = CDemoFullPacket::decode(decoded)?;
            let packet = full.packet.context("full packet missing nested packet")?;
            owned_data = packet.data.context("full packet missing packet data")?;
            &owned_data
        }
    } else if let Some(pkt_data) = find_unique_pb_bytes_slice(decoded, 3) {
        pkt_data
    } else {
        let Ok(packet) = CDemoPacket::decode(decoded) else {
            return Ok(None);
        };
        let Some(d) = packet.data else {
            return Ok(None);
        };
        owned_data = d;
        &owned_data
    };

    let want_msg = if cmd == CMD_SIGNON_PACKET || cmd == CMD_PACKET {
        207
    } else {
        u32::MAX
    };
    let ok = bitwriter::verify_message_stream_roundtrip_into(
        data,
        want_msg,
        payload_buf,
        rebuilt_buf,
        |msg_payload| evs.push((tick, msg_payload.to_vec())),
    )?;
    Ok(Some(ok))
}

fn verify_candidate_inproc(
    candidate: &[u8],
    orig_events: &[(i32, Vec<u8>)],
) -> Result<(usize, usize)> {
    let idx = DemoIndex::build(candidate)?;
    let report = idx.structural_report();
    for check in &report {
        ensure!(check.passed, "structural check failed [{}]: {}", check.name, check.detail);
    }

    let check_chunk = |frames: &[crate::frame::FrameRef]| -> Result<(usize, usize, Vec<(i32, Vec<u8>)>)> {
        let mut decoder = snap::raw::Decoder::new();
        let mut dec_buf = Vec::new();
        let mut payload_buf = Vec::new();
        let mut rebuilt_buf = Vec::new();
        let mut checked = 0usize;
        let mut identical = 0usize;
        let mut evs = Vec::new();

        for frame in frames {
            if frame.cmd != CMD_SIGNON_PACKET
                && frame.cmd != CMD_PACKET
                && frame.cmd != CMD_FULL_PACKET
            {
                continue;
            }
            if let Some(matched) = verify_packet_frame_stream(
                frame.cmd,
                frame.tick(),
                frame.compressed,
                frame.payload(candidate),
                &mut decoder,
                &mut dec_buf,
                &mut payload_buf,
                &mut rebuilt_buf,
                &mut evs,
            )? {
                checked += 1;
                identical += usize::from(matched);
            }
        }

        Ok((checked, identical, evs))
    };

    let per_chunk: Vec<(usize, usize, Vec<(i32, Vec<u8>)>)> = if crate::in_batch_worker() {
        vec![check_chunk(&idx.frames)?]
    } else {
        idx.frames
            .par_chunks(256)
            .map(check_chunk)
            .collect::<Result<_>>()?
    };

    let mut checked = 0usize;
    let mut identical = 0usize;
    let mut new_events = Vec::with_capacity(orig_events.len());
    for (c, i, evs) in per_chunk {
        checked += c;
        identical += i;
        new_events.extend(evs);
    }
    ensure!(
        identical == checked && checked > 0,
        "packet roundtrip mismatch: {identical}/{checked} identical"
    );

    ensure!(new_events == *orig_events, "candidate altered source game events");
    validate_light_probes(candidate)?;
    Ok((idx.frames.len(), checked))
}

fn verify_candidate_chunks_inproc(
    out: &Stage6ChunkedOutput,
    orig_events: &[(i32, Vec<u8>)],
) -> Result<(usize, usize)> {
    ensure!(out.total_len >= crate::frame::HEADER_LEN && &out.header[..8] == crate::frame::MAGIC, "invalid demo header");
    let hdr_file_info_offset = u32::from_le_bytes(out.header[8..12].try_into().unwrap());
    let hdr_spawn_groups_offset = u32::from_le_bytes(out.header[12..16].try_into().unwrap());

    struct ChunkVerifySummary {
        frame_count: usize,
        stop_count: usize,
        first_stop_rel: Option<usize>,
        has_full_packet: bool,
        file_info_first: Option<(usize, u64)>,
        spawn_groups: Vec<(usize, u64)>,
        last_cmd: Option<u32>,
        sendtables_flat: Option<Vec<u8>>,
        checked: usize,
        identical: usize,
        evs: Vec<(i32, Vec<u8>)>,
    }

    let mut chunk_bases = Vec::with_capacity(out.chunks.len());
    let mut off = 16u64;
    for c in &out.chunks {
        chunk_bases.push(off);
        off += c.len() as u64;
    }

    let verify_one_chunk = |(chunk_idx, chunk): (usize, &Vec<u8>)| -> Result<ChunkVerifySummary> {
        let base_off = chunk_bases[chunk_idx];
        let frames = crate::frame::scan_chunk(chunk)?;
        let mut decoder = snap::raw::Decoder::new();
        let mut dec_buf = Vec::new();
        let mut payload_buf = Vec::new();
        let mut rebuilt_buf = Vec::new();

        let mut stop_count = 0usize;
        let mut first_stop_rel = None;
        let mut has_full_packet = false;
        let mut file_info_first = None;
        let mut spawn_groups = Vec::new();
        let mut sendtables_flat = None;
        let mut checked = 0usize;
        let mut identical = 0usize;
        let mut evs = Vec::new();

        for f in &frames {
            if f.cmd == crate::frame::CMD_STOP {
                if first_stop_rel.is_none() {
                    first_stop_rel = Some(f.index);
                }
                stop_count += 1;
            } else if f.cmd == crate::frame::CMD_FILE_INFO && file_info_first.is_none() {
                file_info_first = Some((f.index, base_off + f.frame_offset));
            } else if f.cmd == crate::frame::CMD_SPAWN_GROUPS {
                spawn_groups.push((f.index, base_off + f.frame_offset));
            } else if f.cmd == crate::frame::CMD_SEND_TABLES && sendtables_flat.is_none() {
                let raw = f.payload(chunk);
                let dec: &[u8] = if f.compressed {
                    let need = snap::raw::decompress_len(raw)?;
                    if dec_buf.len() < need {
                        dec_buf.resize(need, 0);
                    }
                    let n = decoder.decompress(raw, &mut dec_buf)?;
                    &dec_buf[..n]
                } else {
                    raw
                };
                let packed = pb_one_bytes(dec, 1)?;
                let mut pos = 0usize;
                let n = read_varint(packed, &mut pos)? as usize;
                let flat = &packed[pos..];
                ensure!(flat.len() == n, "invalid flattened serializer length");
                sendtables_flat = Some(flat.to_vec());
            }

            if f.cmd == CMD_FULL_PACKET {
                has_full_packet = true;
            }
            if f.cmd == CMD_SIGNON_PACKET || f.cmd == CMD_PACKET || f.cmd == CMD_FULL_PACKET {
                if let Some(matched) = verify_packet_frame_stream(
                    f.cmd,
                    f.tick(),
                    f.compressed,
                    f.payload(chunk),
                    &mut decoder,
                    &mut dec_buf,
                    &mut payload_buf,
                    &mut rebuilt_buf,
                    &mut evs,
                )? {
                    checked += 1;
                    identical += usize::from(matched);
                }
            }
        }

        Ok(ChunkVerifySummary {
            frame_count: frames.len(),
            stop_count,
            first_stop_rel,
            has_full_packet,
            file_info_first,
            spawn_groups,
            last_cmd: frames.last().map(|f| f.cmd),
            sendtables_flat,
            checked,
            identical,
            evs,
        })
    };

    let summaries: Vec<ChunkVerifySummary> = if crate::in_batch_worker() || out.chunks.len() <= 1 {
        out.chunks
            .iter()
            .enumerate()
            .map(verify_one_chunk)
            .collect::<Result<Vec<_>>>()?
    } else {
        out.chunks
            .par_iter()
            .enumerate()
            .map(verify_one_chunk)
            .collect::<Result<Vec<_>>>()?
    };

    let mut total_frames = 0usize;
    let mut stop_count = 0usize;
    let mut stop_global: Option<usize> = None;
    let mut file_info: Option<(usize, u64)> = None;
    let mut spawn_groups_after_stop: Option<(usize, u64)> = None;
    let mut last_cmd: Option<u32> = None;
    let mut has_full_packet = false;
    let mut sendtables_flat: Option<Vec<u8>> = None;
    let mut checked = 0usize;
    let mut identical = 0usize;
    let mut new_events = Vec::with_capacity(orig_events.len());

    for s in summaries {
        if let Some(rel) = s.first_stop_rel {
            if stop_global.is_none() {
                stop_global = Some(total_frames + rel);
            }
        }
        stop_count += s.stop_count;
        has_full_packet |= s.has_full_packet;
        if let Some((rel, off)) = s.file_info_first {
            if file_info.is_none() {
                file_info = Some((total_frames + rel, off));
            }
        }
        if spawn_groups_after_stop.is_none() {
            if let Some(stop_idx) = stop_global {
                for &(rel, off) in &s.spawn_groups {
                    if total_frames + rel >= stop_idx {
                        spawn_groups_after_stop = Some((total_frames + rel, off));
                        break;
                    }
                }
            }
        }
        if let Some(lc) = s.last_cmd {
            last_cmd = Some(lc);
        }
        if sendtables_flat.is_none() {
            sendtables_flat = s.sendtables_flat;
        }
        checked += s.checked;
        identical += s.identical;
        new_events.extend(s.evs);
        total_frames += s.frame_count;
    }

    ensure!(
        file_info.map(|(_, o)| o) == Some(u64::from(hdr_file_info_offset)),
        "structural check failed [header bytes 8..12 point at DEM_FileInfo]"
    );
    ensure!(
        spawn_groups_after_stop.map(|(_, o)| o) == Some(u64::from(hdr_spawn_groups_offset)),
        "structural check failed [header bytes 12..16 point at post-stop DEM_SpawnGroups]"
    );
    ensure!(
        stop_count == 1,
        "structural check failed [exactly one DEM_Stop]: found {stop_count}"
    );
    ensure!(
        last_cmd == Some(crate::frame::CMD_FILE_INFO),
        "structural check failed [DEM_FileInfo is the last frame]"
    );
    let stop_before_trailer = match (stop_global, spawn_groups_after_stop, file_info) {
        (Some(s), Some((sg, _)), Some((fi, _))) => s < sg && sg < fi,
        (Some(s), None, Some((fi, _))) => s < fi,
        _ => false,
    };
    ensure!(
        stop_before_trailer,
        "structural check failed [order is DEM_Stop -> DEM_SpawnGroups -> DEM_FileInfo]"
    );
    ensure!(
        has_full_packet,
        "structural check failed [at least one DEM_FullPacket checkpoint]"
    );
    ensure!(
        identical == checked && checked > 0,
        "packet roundtrip mismatch: {identical}/{checked} identical"
    );
    ensure!(new_events == *orig_events, "candidate altered source game events");
    let flat = sendtables_flat.context("missing DEM_SendTables")?;
    validate_light_probes_flat(&flat)?;
    Ok((total_frames, checked))
}

// ============================================================================
// Public Single-Demo & Batch Upgrade Entry Points
// ============================================================================

#[derive(Clone, Debug)]
pub struct UpgradeProgress {
    pub stage: &'static str,
    pub step: usize,
    pub total_steps: usize,
    pub elapsed_sec: f64,
}

#[derive(Clone, Debug)]
pub struct UpgradedDemoMeta {
    pub source: FilePin,
    pub source_protocol: u32,
    pub source_build: Option<u32>,
    pub map_name: String,
    pub preserved_events: usize,
    pub mode: String,
    pub stages: Option<StageTimings>,
    pub verification_frames: usize,
    pub verification_packets_checked: usize,
    pub output: Option<FilePin>,
    pub output_bytes_len: u64,
}

pub struct UpgradedDemoData {
    pub source_protocol: u32,
    pub source_build: Option<u32>,
    pub map_name: String,
    pub preserved_events: usize,
    pub mode: String,
    pub stages: Option<StageTimings>,
    pub verification_frames: usize,
    pub verification_packets_checked: usize,
    pub output_bytes: Vec<u8>,
}

#[derive(Clone, Debug, Serialize)]
pub enum InPlaceUpgradeOutcome {
    AlreadyCurrent {
        protocol: u32,
        bytes: u64,
    },
    Upgraded {
        source_protocol: u32,
        target_protocol: u32,
        map_name: String,
        output_bytes: u64,
        sha256: String,
        elapsed_sec: f64,
    },
}

fn apply_stage1_transforms(
    demo: &[u8],
    expected_src_proto: u32,
    target_proto: u32,
    flat: &[u8],
    control_anim: &ControlAnimTables,
    strip_animation: bool,
) -> Result<Vec<u8>> {
    const ANIM_TABLE_NAMES: [&[u8]; 2] = [b"AnimTaskTypes", b"AnimAssetData"];

    let frames = demo_frames(demo)?;
    let init_ordinal = frames
        .iter()
        .find(|f| f.kind() == 6 && f.tick_raw as u32 == u32::MAX)
        .map(|f| f.ordinal)
        .context("source demo missing initial DEM_StringTables frame")?;
    let out_capacity = if strip_animation {
        frames
            .iter()
            .filter(|f| !crate::frame::is_animation(f.kind()))
            .map(|f| f.raw.len())
            .sum::<usize>()
            + 16
            + 64 * 1024
    } else {
        demo.len() + 4096
    };

    let mut framed_flat = encode_varint(flat.len() as u64);
    framed_flat.extend_from_slice(flat);

    let mut seen_protos = HashSet::new();
    let mut seen_sendtable = 0usize;
    let mut seen_header = 0usize;
    let mut saw_init = false;
    let mut signon_updated = 0usize;

    let edit_server_info_in_stream = |stream: &[u8], seen: &mut HashSet<u32>| -> Result<Vec<u8>> {
        let parsed = read_net_messages_with_spans(stream)?;
        if !parsed.iter().any(|m| m.msg_type == 40) {
            return Ok(stream.to_vec());
        }
        let mut changed = false;
        let mut w = bitwriter::BitWriter::new();
        let mut cursor = 0usize;
        for msg in &parsed {
            if msg.raw_bits_start > cursor {
                copy_bits_range(&mut w, stream, cursor, msg.raw_bits_start);
            }
            if msg.msg_type == 40 {
                let new_body = pb_edit_varint(&msg.payload, 1, |old| {
                    seen.insert(old as u32);
                    ensure!(
                        old as u32 == expected_src_proto,
                        "expected server protocol {expected_src_proto}, got {old}"
                    );
                    Ok(u64::from(target_proto))
                })?;
                if new_body != msg.payload {
                    ensure!(
                        new_body.len() == msg.payload.len(),
                        "protocol patch changed ServerInfo payload length"
                    );
                    copy_bits_range(&mut w, stream, msg.raw_bits_start, msg.header_bits_end);
                    w.write_bytes(&new_body);
                    changed = true;
                    cursor = msg.raw_bits_end;
                    continue;
                }
            }
            copy_bits_range(&mut w, stream, msg.raw_bits_start, msg.raw_bits_end);
            cursor = msg.raw_bits_end;
        }
        if !changed {
            return Ok(stream.to_vec());
        }
        let total_bits = stream.len() * 8;
        if cursor < total_bits {
            copy_bits_range(&mut w, stream, cursor, total_bits);
        }
        Ok(w.finish())
    };

    let mut snap_dec = snap::raw::Decoder::new();
    let mut dec_buf = Vec::new();
    let mut work_buf = Vec::new();
    let mut snap_enc = snap::raw::Encoder::new();
    let mut snap_enc_buf = Vec::new();

    let out = rewrite_parsed_frames_with_capacity(demo, &frames, out_capacity, |frame| {
        let kind = frame.kind();
        match kind {
            CMD_ANIMATION_DATA | CMD_ANIMATION_HEADER if strip_animation => {
                Ok(Some(Vec::new()))
            }
            1 => {
                let dec = frame.decoded_payload_into(&mut snap_dec, &mut dec_buf)?;
                let updated = pb_edit_varint(dec, 2, |_| Ok(u64::from(target_proto)))?;
                seen_header += 1;
                Ok(Some(encode_frame_with(
                    frame.cmd_raw,
                    frame.tick_raw,
                    &updated,
                    &mut snap_enc,
                    &mut snap_enc_buf,
                )?))
            }
            4 => {
                let dec = frame.decoded_payload_into(&mut snap_dec, &mut dec_buf)?;
                let updated = pb_edit_bytes(dec, 1, |_| Ok(framed_flat.clone()))?;
                seen_sendtable += 1;
                Ok(Some(encode_frame_with(
                    frame.cmd_raw,
                    frame.tick_raw,
                    &updated,
                    &mut snap_enc,
                    &mut snap_enc_buf,
                )?))
            }
            6 => {
                if frame.ordinal != init_ordinal {
                    return Ok(None);
                }
                saw_init = true;
                let dec = frame.decoded_payload_into(&mut snap_dec, &mut dec_buf)?;
                let cur_st = patch_string_tables_append_anim(dec, control_anim)?;
                if cur_st.as_slice() == dec {
                    Ok(None)
                } else {
                    Ok(Some(encode_frame_with(
                        frame.cmd_raw,
                        frame.tick_raw,
                        &cur_st,
                        &mut snap_enc,
                        &mut snap_enc_buf,
                    )?))
                }
            }
            8 => {
                let dec = frame.decoded_payload_into(&mut snap_dec, &mut dec_buf)?;
                let Some(stream) = pb_opt_bytes(dec, 3)? else {
                    return Ok(None);
                };
                let parsed = read_net_messages_with_spans(stream)?;
                let positions: Vec<(usize, Option<&[u8]>)> = parsed
                    .iter()
                    .enumerate()
                    .filter(|(_, m)| m.msg_type == 44)
                    .map(|(i, m)| Ok((i, pb_opt_bytes(&m.payload, 1)?)))
                    .collect::<Result<Vec<_>>>()?;
                for &(_, name) in &positions {
                    if let Some(n) = name {
                        ensure!(
                            !ANIM_TABLE_NAMES.contains(&n),
                            "source signon already has animation tables"
                        );
                    }
                }
                let last_create_pos = positions.last().map(|&(pos, _)| pos);
                let mut w = bitwriter::BitWriter::new();
                let mut cursor = 0usize;
                let mut changed = false;
                for (i, msg) in parsed.iter().enumerate() {
                    if msg.raw_bits_start > cursor {
                        copy_bits_range(&mut w, stream, cursor, msg.raw_bits_start);
                    }
                    if msg.msg_type == 40 {
                        let new_body = pb_edit_varint(&msg.payload, 1, |old| {
                            seen_protos.insert(old as u32);
                            ensure!(
                                old as u32 == expected_src_proto,
                                "expected server protocol {expected_src_proto}, got {old}"
                            );
                            Ok(u64::from(target_proto))
                        })?;
                        if new_body != msg.payload {
                            ensure!(
                                new_body.len() == msg.payload.len(),
                                "protocol patch changed ServerInfo payload length"
                            );
                            copy_bits_range(&mut w, stream, msg.raw_bits_start, msg.header_bits_end);
                            w.write_bytes(&new_body);
                            changed = true;
                        } else {
                            copy_bits_range(&mut w, stream, msg.raw_bits_start, msg.raw_bits_end);
                        }
                    } else {
                        copy_bits_range(&mut w, stream, msg.raw_bits_start, msg.raw_bits_end);
                    }
                    cursor = msg.raw_bits_end;
                    if Some(i) == last_create_pos {
                        for name in ANIM_TABLE_NAMES {
                            let (msg_type, payload) = &control_anim.signon_create_messages[name];
                            write_net_message(&mut w, *msg_type, payload);
                        }
                        signon_updated += 1;
                        changed = true;
                    }
                }
                if !changed {
                    return Ok(None);
                }
                let total_bits = stream.len() * 8;
                if cursor < total_bits {
                    copy_bits_range(&mut w, stream, cursor, total_bits);
                }
                let new_stream = w.finish();
                let updated = pb_edit_bytes(dec, 3, |_| Ok(new_stream.clone()))?;
                Ok(Some(encode_frame_with(
                    frame.cmd_raw,
                    frame.tick_raw,
                    &updated,
                    &mut snap_enc,
                    &mut snap_enc_buf,
                )?))
            }
            13 => {
                let dec = frame.decoded_payload_into(&mut snap_dec, &mut dec_buf)?;
                let mut modified = false;
                work_buf.clear();
                if control_anim.preclosed_additions > 0 && pb_opt_bytes(dec, 1)?.is_some() {
                    let edited = pb_edit_bytes(dec, 1, |st| {
                        patch_string_tables_append_anim(st, control_anim)
                    })?;
                    if edited.as_slice() != dec {
                        work_buf = edited;
                        modified = true;
                    }
                }
                let si_src: &[u8] = if modified { &work_buf } else { dec };
                if let Some(pkt) = pb_opt_bytes(si_src, 2)? {
                    if let Some(stream) = pb_opt_bytes(pkt, 3)? {
                        if read_net_messages_with_spans(stream)?
                            .iter()
                            .any(|m| m.msg_type == 40)
                        {
                            let edited = pb_edit_bytes(si_src, 2, |p| {
                                pb_edit_bytes(p, 3, |s| edit_server_info_in_stream(s, &mut seen_protos))
                            })?;
                            if edited.as_slice() != si_src {
                                work_buf = edited;
                                modified = true;
                            }
                        }
                    }
                }
                if !modified {
                    Ok(None)
                } else {
                    Ok(Some(encode_frame_with(
                        frame.cmd_raw,
                        frame.tick_raw,
                        &work_buf,
                        &mut snap_enc,
                        &mut snap_enc_buf,
                    )?))
                }
            }
            _ => Ok(None),
        }
    })?;
    drop(frames);

    let out = if seen_protos.is_empty() {
        rewrite_frames(&out, |frame| {
            if frame.kind() != 7 {
                return Ok(None);
            }
            let dec = frame.decoded_payload()?;
            let Some(stream) = pb_opt_bytes(&dec, 3)? else {
                return Ok(None);
            };
            if !read_net_messages_with_spans(stream)?
                .iter()
                .any(|m| m.msg_type == 40)
            {
                return Ok(None);
            }
            let updated = pb_edit_bytes(&dec, 3, |s| {
                edit_server_info_in_stream(s, &mut seen_protos)
            })?;
            if updated == dec {
                Ok(None)
            } else {
                Ok(Some(encode_frame(frame.cmd_raw, frame.tick_raw, &updated)?))
            }
        })?
    } else {
        out
    };

    ensure!(seen_sendtable == 1, "expected exactly 1 DEM_SendTables frame");
    ensure!(seen_header == 1, "expected exactly 1 DEM_FileHeader frame");
    ensure!(saw_init && signon_updated == 1, "expected 1 init stringtable and 1 signon frame");
    ensure!(
        seen_protos.contains(&expected_src_proto) && seen_protos.len() == 1,
        "unexpected ServerInfo protocols: {seen_protos:?}"
    );
    Ok(out)
}

enum SourceBytes {
    Mmap(memmap2::Mmap),
    Owned(Vec<u8>),
}

impl SourceBytes {
    fn open(path: &Path) -> Result<Self> {
        let file = fs::File::open(path).with_context(|| format!("open source {}", path.display()))?;
        let len = file
            .metadata()
            .with_context(|| format!("stat {}", path.display()))?
            .len();
        if len > 0 {
            if let Ok(map) = unsafe { memmap2::Mmap::map(&file) } {
                return Ok(Self::Mmap(map));
            }
        }
        drop(file);
        Ok(Self::Owned(
            fs::read(path).with_context(|| format!("read source {}", path.display()))?,
        ))
    }
}

impl Deref for SourceBytes {
    type Target = [u8];

    fn deref(&self) -> &[u8] {
        match self {
            Self::Mmap(m) => m,
            Self::Owned(v) => v,
        }
    }
}

fn write_output_atomic(path: &Path, bytes: &[u8]) -> Result<()> {
    let parent = path
        .parent()
        .filter(|parent| !parent.as_os_str().is_empty())
        .unwrap_or_else(|| Path::new("."));
    let mut pending = tempfile::NamedTempFile::new_in(parent)
        .with_context(|| format!("create temporary output in {}", parent.display()))?;
    let _ = pending.as_file().set_len(bytes.len() as u64);
    pending
        .write_all(bytes)
        .with_context(|| format!("write temporary output for {}", path.display()))?;
    pending
        .persist(path)
        .with_context(|| format!("commit {}", path.display()))?;
    Ok(())
}

fn sha256_upper_chunks(header: &[u8; 16], chunks: &[Vec<u8>]) -> String {
    const HEX: &[u8; 16] = b"0123456789ABCDEF";
    let mut hasher = ring::digest::Context::new(&ring::digest::SHA256);
    hasher.update(header);
    for chunk in chunks {
        hasher.update(chunk);
    }
    let digest = hasher.finish();
    let mut out = String::with_capacity(64);
    for &b in digest.as_ref() {
        out.push(HEX[(b >> 4) as usize] as char);
        out.push(HEX[(b & 0x0F) as usize] as char);
    }
    out
}

fn write_chunks_temp_and_verify(
    path: &Path,
    out: &Stage6ChunkedOutput,
    orig_events: &[(i32, Vec<u8>)],
    compute_sha: bool,
) -> Result<(String, usize, usize)> {
    const HEX: &[u8; 16] = b"0123456789ABCDEF";
    let parent = path
        .parent()
        .filter(|parent| !parent.as_os_str().is_empty())
        .unwrap_or_else(|| Path::new("."));
    fs::create_dir_all(parent)?;
    let pending = tempfile::NamedTempFile::new_in(parent)
        .with_context(|| format!("create temporary output in {}", parent.display()))?;
    let _ = pending.as_file().set_len(out.total_len as u64);

    let (write_res, verify_res) = crate::maybe_join(
        || -> Result<String> {
            let mut writer = BufWriter::with_capacity(4 * 1024 * 1024, pending.as_file());
            let mut hasher = compute_sha.then(|| ring::digest::Context::new(&ring::digest::SHA256));
            writer
                .write_all(&out.header)
                .with_context(|| format!("write temporary header for {}", path.display()))?;
            if let Some(ref mut h) = hasher {
                h.update(&out.header);
            }
            for chunk in &out.chunks {
                writer
                    .write_all(chunk)
                    .with_context(|| format!("write temporary output for {}", path.display()))?;
                if let Some(ref mut h) = hasher {
                    h.update(chunk);
                }
            }
            writer
                .flush()
                .with_context(|| format!("flush temporary output for {}", path.display()))?;
            drop(writer);
            if let Some(h) = hasher {
                let digest = h.finish();
                let mut hex = String::with_capacity(64);
                for &b in digest.as_ref() {
                    hex.push(HEX[(b >> 4) as usize] as char);
                    hex.push(HEX[(b & 0x0F) as usize] as char);
                }
                Ok(hex)
            } else {
                Ok(String::new())
            }
        },
        || verify_candidate_chunks_inproc(out, orig_events),
    );
    let out_sha = write_res?;
    let (frames_n, pkts_n) = verify_res?;
    pending
        .persist(path)
        .with_context(|| format!("commit {}", path.display()))?;
    Ok((out_sha, frames_n, pkts_n))
}

struct UpgradedDemoChunked {
    source_protocol: u32,
    source_build: Option<u32>,
    map_name: String,
    preserved_events: usize,
    orig_events: Vec<(i32, Vec<u8>)>,
    mode: String,
    stages: StageTimings,
    output: Stage6ChunkedOutput,
}

/// Convert and verify an input without writing a receipt or computing file hashes.
pub fn upgrade_demo_bytes(src_bytes: &[u8], ctx: &UpgraderContext) -> Result<UpgradedDemoData> {
    upgrade_demo_bytes_with_progress(src_bytes, ctx, |_| {})
}

/// Convert and verify an input in memory while emitting stage progress updates.
pub fn upgrade_demo_bytes_with_progress<F>(
    src_bytes: &[u8],
    ctx: &UpgraderContext,
    on_progress: F,
) -> Result<UpgradedDemoData>
where
    F: Fn(&UpgradeProgress) + Sync,
{
    Ok(upgrade_demo_slice_with_progress(src_bytes, ctx, false, &on_progress)?.1)
}

/// Upgrade a demo file on disk directly via streamed chunk writes overlapped with verification,
/// dropping the source mapping before committing the temporary file.
pub fn upgrade_demo_to_path_with_progress<F>(
    source_path: &Path,
    out_path: &Path,
    ctx: &UpgraderContext,
    audit_only: bool,
    compute_hashes: bool,
    on_progress: F,
) -> Result<UpgradedDemoMeta>
where
    F: Fn(&UpgradeProgress) + Sync,
{
    let t_start = Instant::now();
    let emit_progress = |stage: &'static str, step: usize| {
        on_progress(&UpgradeProgress {
            stage,
            step,
            total_steps: 6,
            elapsed_sec: t_start.elapsed().as_secs_f64(),
        });
    };

    let src_bytes = SourceBytes::open(source_path)?;
    let src_len = src_bytes.len();
    let hdr = read_demo_header(&src_bytes)?;
    ensure!(
        hdr.network_protocol >= MIN_PRE_AG2_PROTOCOL,
        "unsupported source protocol {}",
        hdr.network_protocol
    );

    if hdr.network_protocol >= AG2_PROTOCOL_CUTOFF {
        let (src_sha, orig_events) = if compute_hashes {
            crate::maybe_join(|| sha256_upper(&src_bytes), || event_rows(&src_bytes))
        } else {
            (String::new(), event_rows(&src_bytes))
        };
        let orig_events = orig_events?;
        let preserved_events = orig_events.len();
        let (frames_n, pkts_n) = verify_candidate_inproc(&src_bytes, &orig_events)?;
        emit_progress("stage7_verify_and_write", 6);
        let out_sha = if audit_only {
            src_sha.clone()
        } else {
            let parent = out_path
                .parent()
                .filter(|p| !p.as_os_str().is_empty())
                .unwrap_or_else(|| Path::new("."));
            fs::create_dir_all(parent)?;
            let mut pending = tempfile::NamedTempFile::new_in(parent)
                .with_context(|| format!("create temporary output in {}", parent.display()))?;
            let _ = pending.as_file().set_len(src_bytes.len() as u64);
            pending
                .write_all(&src_bytes)
                .with_context(|| format!("write temporary output for {}", out_path.display()))?;
            pending
                .flush()
                .with_context(|| format!("flush temporary output for {}", out_path.display()))?;
            // Release source mmap before committing so in-place replacement works on Windows.
            drop(src_bytes);
            pending
                .persist(out_path)
                .with_context(|| format!("commit {}", out_path.display()))?;
            src_sha.clone()
        };
        return Ok(UpgradedDemoMeta {
            source: FilePin {
                path: source_path.display().to_string(),
                bytes: src_len,
                sha256: src_sha,
            },
            source_protocol: hdr.network_protocol,
            source_build: hdr.build_number,
            map_name: hdr.map_name,
            preserved_events,
            mode: "ag2_native_passthrough".to_owned(),
            stages: None,
            verification_frames: frames_n,
            verification_packets_checked: pkts_n,
            output: Some(FilePin {
                path: out_path.display().to_string(),
                bytes: src_len,
                sha256: out_sha,
            }),
            output_bytes_len: src_len as u64,
        });
    }

    let (src_sha, mut chunked) =
        upgrade_demo_chunked_core(&src_bytes, &hdr, ctx, compute_hashes, t_start, &on_progress)?;
    drop(src_bytes);

    let out_len = chunked.output.total_len;
    let t_ver = Instant::now();
    let (out_sha, frames_n, pkts_n) = if audit_only {
        if compute_hashes {
            let (sha, ver_res) = crate::maybe_join(
                || sha256_upper_chunks(&chunked.output.header, &chunked.output.chunks),
                || verify_candidate_chunks_inproc(&chunked.output, &chunked.orig_events),
            );
            let (frames_n, pkts_n) = ver_res?;
            (sha, frames_n, pkts_n)
        } else {
            let (frames_n, pkts_n) =
                verify_candidate_chunks_inproc(&chunked.output, &chunked.orig_events)?;
            (String::new(), frames_n, pkts_n)
        }
    } else {
        write_chunks_temp_and_verify(
            out_path,
            &chunked.output,
            &chunked.orig_events,
            compute_hashes,
        )?
    };
    chunked.stages.verify_sec = (t_ver.elapsed().as_secs_f64() * 100.0).round() / 100.0;
    emit_progress("stage7_verify_and_write", 6);

    Ok(UpgradedDemoMeta {
        source: FilePin {
            path: source_path.display().to_string(),
            bytes: src_len,
            sha256: src_sha,
        },
        source_protocol: chunked.source_protocol,
        source_build: chunked.source_build,
        map_name: chunked.map_name,
        preserved_events: chunked.preserved_events,
        mode: chunked.mode,
        stages: Some(chunked.stages),
        verification_frames: frames_n,
        verification_packets_checked: pkts_n,
        output: Some(FilePin {
            path: out_path.display().to_string(),
            bytes: out_len,
            sha256: out_sha,
        }),
        output_bytes_len: out_len as u64,
    })
}

fn upgrade_demo_bytes_owning(
    src_bytes: Vec<u8>,
    ctx: &UpgraderContext,
    compute_src_sha: bool,
) -> Result<(String, UpgradedDemoData)> {
    let hdr = read_demo_header(&src_bytes)?;
    ensure!(
        hdr.network_protocol >= MIN_PRE_AG2_PROTOCOL,
        "unsupported source protocol {}",
        hdr.network_protocol
    );
    if hdr.network_protocol >= AG2_PROTOCOL_CUTOFF {
        let (src_sha, orig_events) = if compute_src_sha {
            crate::maybe_join(|| sha256_upper(&src_bytes), || event_rows(&src_bytes))
        } else {
            (String::new(), event_rows(&src_bytes))
        };
        let orig_events = orig_events?;
        let preserved_events = orig_events.len();
        let (frames_n, pkts_n) = verify_candidate_inproc(&src_bytes, &orig_events)?;
        return Ok((
            src_sha,
            UpgradedDemoData {
                source_protocol: hdr.network_protocol,
                source_build: hdr.build_number,
                map_name: hdr.map_name,
                preserved_events,
                mode: "ag2_native_passthrough".to_owned(),
                stages: None,
                verification_frames: frames_n,
                verification_packets_checked: pkts_n,
                output_bytes: src_bytes,
            },
        ));
    }
    upgrade_demo_slice_with_progress(&src_bytes, ctx, compute_src_sha, &|_| {})
}

fn upgrade_demo_slice_with_progress<F>(
    src_bytes: &[u8],
    ctx: &UpgraderContext,
    compute_src_sha: bool,
    on_progress: &F,
) -> Result<(String, UpgradedDemoData)>
where
    F: Fn(&UpgradeProgress) + Sync,
{
    let t_start = Instant::now();
    let hdr = read_demo_header(src_bytes)?;
    ensure!(
        hdr.network_protocol >= MIN_PRE_AG2_PROTOCOL,
        "unsupported source protocol {}",
        hdr.network_protocol
    );
    if hdr.network_protocol >= AG2_PROTOCOL_CUTOFF {
        let (src_sha, orig_events) = if compute_src_sha {
            crate::maybe_join(|| sha256_upper(src_bytes), || event_rows(src_bytes))
        } else {
            (String::new(), event_rows(src_bytes))
        };
        let orig_events = orig_events?;
        let preserved_events = orig_events.len();
        let (frames_n, pkts_n) = verify_candidate_inproc(src_bytes, &orig_events)?;
        on_progress(&UpgradeProgress {
            stage: "stage7_verify_and_write",
            step: 6,
            total_steps: 6,
            elapsed_sec: t_start.elapsed().as_secs_f64(),
        });
        return Ok((
            src_sha,
            UpgradedDemoData {
                source_protocol: hdr.network_protocol,
                source_build: hdr.build_number,
                map_name: hdr.map_name,
                preserved_events,
                mode: "ag2_native_passthrough".to_owned(),
                stages: None,
                verification_frames: frames_n,
                verification_packets_checked: pkts_n,
                output_bytes: src_bytes.to_vec(),
            },
        ));
    }

    let (src_sha, mut chunked) =
        upgrade_demo_chunked_core(src_bytes, &hdr, ctx, compute_src_sha, t_start, on_progress)?;
    let t_ver = Instant::now();
    let (frames_n, pkts_n) = verify_candidate_chunks_inproc(&chunked.output, &chunked.orig_events)?;
    let output_bytes = chunked.output.into_bytes();
    chunked.stages.verify_sec = (t_ver.elapsed().as_secs_f64() * 100.0).round() / 100.0;
    on_progress(&UpgradeProgress {
        stage: "stage7_verify_and_write",
        step: 6,
        total_steps: 6,
        elapsed_sec: t_start.elapsed().as_secs_f64(),
    });
    Ok((
        src_sha,
        UpgradedDemoData {
            source_protocol: chunked.source_protocol,
            source_build: chunked.source_build,
            map_name: chunked.map_name,
            preserved_events: chunked.preserved_events,
            mode: chunked.mode,
            stages: Some(chunked.stages),
            verification_frames: frames_n,
            verification_packets_checked: pkts_n,
            output_bytes,
        },
    ))
}

fn upgrade_demo_chunked_core<F>(
    src_bytes: &[u8],
    hdr: &crate::upgrader::wire::DemoHeaderInfo,
    ctx: &UpgraderContext,
    compute_src_sha: bool,
    t_start: Instant,
    on_progress: &F,
) -> Result<(String, UpgradedDemoChunked)>
where
    F: Fn(&UpgradeProgress) + Sync,
{
    let emit_progress = |stage: &'static str, step: usize| {
        on_progress(&UpgradeProgress {
            stage,
            step,
            total_steps: 6,
            elapsed_sec: t_start.elapsed().as_secs_f64(),
        });
    };

    struct Stages1To5Output {
        orig_events: Vec<(i32, Vec<u8>)>,
        base_sec: f64,
        weapon_timing_sec: f64,
        assets_sec: f64,
        body_and_aim_sec: f64,
        render_gate_sec: f64,
        cur: Vec<u8>,
        cur_idx: DemoIndex,
        cur_builder: BoundaryBuilder,
        stage1_weapon_classes: Vec<String>,
        wb_schema: PreparedWeaponBodygroupSchema,
        anim_state_paths: HashMap<String, (Vec<i32>, Vec<i32>, Option<Vec<i32>>)>,
        clock_origin: i32,
        manifest_batches: Vec<(BTreeMap<String, String>, Option<String>, bool)>,
        extra_append_paths: Vec<String>,
        primary_manifest_sha: Option<String>,
        effect_msgs_by_tick: ahash::AHashMap<i32, Vec<(u32, Vec<u8>)>>,
        scan: UnifiedScanResult,
        s2_creates: Vec<ScheduledFieldWrite>,
        agent_creates: Vec<ScheduledFieldWrite>,
        agent_deltas: Vec<ScheduledFieldWrite>,
        phase2_creates: Vec<ScheduledFieldWrite>,
        phase2_deltas: Vec<ScheduledFieldWrite>,
        model_id_remaps: ahash::AHashMap<u64, u64>,
        anim_timing_path: Option<Vec<i32>>,
        nuke_creates: Vec<ScheduledFieldWrite>,
        ag2_creates: Vec<ScheduledFieldWrite>,
        ag2_ordinaries: Vec<ScheduledFieldWrite>,
        active_holds: ActiveHoldsOutput,
        synth_report: SynthReport,
        gate_creates: Vec<ScheduledFieldWrite>,
        gate_ordinaries: Vec<ScheduledFieldWrite>,
        rg_mode: String,
        rg_err: Option<String>,
    }

    let run_stages_1_to_5 = || -> Result<Stages1To5Output> {
        // Stage 1: Opening normalization + schema grafts + weapon body extension + single-pass frame rewrite
        let t1 = Instant::now();
        let mut working: Cow<'_, [u8]> = if needs_opening_adapter(src_bytes)? {
            Cow::Owned(normalize_opening(src_bytes)?)
        } else {
            Cow::Borrowed(src_bytes)
        };
        if let Some(linear) = maybe_ensure_opening_linear_packet(&working)? {
            working = Cow::Owned(linear);
        }
        let capture_events_in_scan = matches!(working, Cow::Borrowed(_));
        let pre_orig_events = if capture_events_in_scan {
            None
        } else {
            Some(event_rows(src_bytes)?)
        };

        let mut flat = extract_sendtable(&working)?;
        flat = rename_legacy_schema_symbols(&flat)?;
        flat = graft_ag2_body_dynamic(&flat, &ctx.target_flat)?;
        flat = graft_weapon_state(&flat, &ctx.target_flat)?;
        if let Ok(wt) = graft_weapon_timing(&flat, &ctx.target_flat) {
            flat = wt;
        }
        if let Ok(mv) = graft_movement_fields(&flat, &ctx.target_flat) {
            flat = mv;
        }
        if let Ok(pc) = graft_pawn_compat_fields(&flat, &ctx.target_flat) {
            flat = pc;
        }
        flat = rename_light_probes(&flat)?;

        let stage1_weapon_classes = discover_weapon_classes_from_flat(&flat)?;
        let existing_vec_paths = bodygroup_vector_paths(&flat, &stage1_weapon_classes)?;
        let to_extend: BTreeSet<String> = stage1_weapon_classes
            .iter()
            .filter(|cls| !existing_vec_paths.contains_key(*cls))
            .cloned()
            .collect();
        let stage1_weapon_ext = if !to_extend.is_empty() {
            let (new_flat, ext) = extend_weapon_body_schema(&flat, &to_extend)?;
            flat = new_flat;
            Some(ext)
        } else {
            None
        };

        let cur = apply_stage1_transforms(
            &working,
            hdr.network_protocol,
            TARGET_PROTOCOL,
            &flat,
            &ctx.control_anim,
            !ctx.keep_animation_frames,
        )?;
        drop(working);
        let base_sec = (t1.elapsed().as_secs_f64() * 100.0).round() / 100.0;
        emit_progress("stage1_base", 1);

        // Single index + overlapped schema-only BoundaryBuilder / manifest / AG2 cache + unified receiver scan.
        let t2 = Instant::now();
        let cur_idx = DemoIndex::build(&cur)?;
        let (cur_builder_res, (registered_res, ag2_res)) = crate::maybe_join(
            || BoundaryBuilder::new_schema_only(&cur),
            || {
                crate::maybe_join(
                    || manifest_paths_before_playback(&cur),
                    || collect_ag2_create_audit_paths_with_cache(&cur, &cur_idx),
                )
            },
        );
        let cur_builder = cur_builder_res?;
        let registered = registered_res?;
        let (mut extra_class_create_paths, ag2_schema_cache) = ag2_res?;
        let has_agent_candidates = !compute_agent_manifest_mapping(&registered, &ctx.vpk_entries).is_empty();
        let has_phase2_candidates =
            !compute_phase2_weapon_manifest_mapping(&registered, &ctx.vpk_entries).is_empty();
        let anim_timing_path = resolve_class_field_paths_from_builder(
            &cur_builder,
            "CCSPlayerPawn",
            &[WEAPON_TIMING_FIELD],
        )
        .ok()
        .and_then(|mut m| m.remove(WEAPON_TIMING_FIELD));
        let nuke_prof_opt = if hdr.map_name == "de_nuke" {
            ctx.nuke_windows()?
        } else {
            None
        };
        let has_nuke_candidates = nuke_prof_opt
            .is_some_and(|nw_prof| !nuke_ids_to_old(&registered, nw_prof).is_empty());

        let wb_schema = prepare_weapon_bodygroups_schema(
            &cur_builder,
            &flat,
            &stage1_weapon_classes,
            stage1_weapon_ext.as_ref(),
        )?;
        add_weapon_bodygroup_audit_paths(&wb_schema, &mut extra_class_create_paths);

        let mut scan = scan_unified_upgrader_data_using_builder(
            &cur,
            &cur_idx,
            &cur_builder,
            &UnifiedScanRequest {
                include_agent_resource_audits: has_agent_candidates || has_phase2_candidates,
                include_nuke_audits: has_nuke_candidates,
                extra_class_create_paths,
                nuke_sig_fields: NUKE_SIG_FIELDS,
                ag2_wanted_fields: AG2_WANTED_FIELD_NAMES,
                wanted_game_events: &[
                    "weapon_fire",
                    "weapon_reload",
                    "item_equip",
                    "player_jump",
                    "player_hurt",
                ],
                capture_raw_game_events: capture_events_in_scan,
                collect_usercmd_minima: capture_events_in_scan,
                drop_class_name: Some("CInfoOffscreenPanoramaTexture"),
                patch_fire_bullets_sound_type: hdr.network_protocol < 14002,
                track_userinfo_scrub: true,
                anim_timing_watch_path: anim_timing_path.as_deref(),
            },
        )?;
        let orig_events = match pre_orig_events {
            Some(evs) => evs,
            None => std::mem::take(&mut scan.raw_game_events),
        };
        let scan_elapsed = t2.elapsed();
        emit_progress("stage2_unified_scan", 2);

        // Stage 3: Agent models + Phase2 weapons + Nuke windows planning (manifest rewrites deferred into Stage 6)
        let t3 = Instant::now();
        let mut model_id_remaps = ahash::AHashMap::new();
        let (agent_edits, agent_creates, agent_deltas, _) = if has_agent_candidates {
            plan_agent_model_repairs_from_scan(
                &registered,
                &ctx.vpk_entries,
                &scan.events,
                &scan.resource_writes,
                &scan.create_snapshots,
            )?
        } else {
            (BTreeMap::new(), Vec::new(), Vec::new(), Default::default())
        };
        for rep in agent_edits.values() {
            for (old_p, new_p) in rep {
                model_id_remaps.insert(source2_resource_id(old_p), source2_resource_id(new_p));
            }
        }
        let (phase2_edits, phase2_creates, phase2_deltas, phase2_id_remaps) = if has_phase2_candidates {
            plan_phase2_weapon_repairs_from_scan(
                &registered,
                &ctx.vpk_entries,
                &scan.events,
                &scan.resource_writes,
                &scan.create_snapshots,
            )?
        } else {
            (BTreeMap::new(), Vec::new(), Vec::new(), ahash::AHashMap::new())
        };
        model_id_remaps.extend(phase2_id_remaps);
        let (nuke_manifest, nuke_creates) = if has_nuke_candidates {
            if let Some(nw_prof) = nuke_prof_opt {
                plan_nuke_window_repairs_from_scan(
                    &registered,
                    nw_prof,
                    &scan.events,
                    &scan.create_snapshots,
                )?
            } else {
                (None, Vec::new())
            }
        } else {
            (None, Vec::new())
        };
        let mut manifest_batches: Vec<(BTreeMap<String, String>, Option<String>, bool)> = Vec::new();
        for (sha, rep) in agent_edits {
            manifest_batches.push((rep, Some(sha), true));
        }
        for (sha, rep) in phase2_edits {
            manifest_batches.push((rep, Some(sha), true));
        }
        if let Some((sha, rep)) = nuke_manifest {
            manifest_batches.push((rep, Some(sha), false));
        }
        let assets_sec = (t3.elapsed().as_secs_f64() * 100.0).round() / 100.0;

        // Stage 4: Context-65539 AG2 body + lower-body yaw (from unified scan)
        let t4 = Instant::now();
        let (ag2_creates, ag2_ordinaries, active_holds, synth_report): (
            Vec<ScheduledFieldWrite>,
            Vec<ScheduledFieldWrite>,
            ActiveHoldsOutput,
            SynthReport,
        ) = plan_ag2_body_writes_from_scan(
            &cur,
            &ctx.synth_profiles,
            &mut scan,
            &cur_idx,
            &ag2_schema_cache,
            hdr.network_protocol,
        )?;
        let body_and_aim_sec = (t4.elapsed().as_secs_f64() * 100.0).round() / 100.0;
        emit_progress("stage3_4_body_and_aim", 3);

        let primary_manifest_sha = registered
            .values()
            .find(|r| r.msg_type == 40)
            .or_else(|| registered.values().find(|r| r.msg_type == 8))
            .or_else(|| registered.values().next())
            .map(|r| r.manifest_sha256.clone());
        let (effect_msgs_by_tick, effect_vpcf_paths) = build_effect_messages(
            &active_holds.weapon_effects,
            scan.max_particle_index.saturating_add(16),
            &scan.packet_scan.ordinary_packet_ticks,
        );
        let extra_append_paths: Vec<String> = effect_vpcf_paths
            .into_iter()
            .filter(|p| !registered.contains_key(p.as_str()))
            .collect();

        // Stage 2: Rust IDLE=50 / HOLSTERED=10 safety net writes (depends on Stage 4 active_holds)
        let t_wt = Instant::now();
        let origin_from_scan = hdr.tag15_origin.filter(|&t| t > 0).or_else(|| {
            scan.packet_scan
                .net_ticks
                .iter()
                .filter(|(&dt, _)| dt >= 1)
                .min_by_key(|(&dt, _)| dt)
                .map(|(&dt, &nt)| (nt as i32) - dt)
        });
        let (s2_creates, anim_state_paths, clock_origin) = plan_weapon_idle_safety(
            &cur,
            &cur_builder,
            &stage1_weapon_classes,
            &scan.events,
            &active_holds,
            origin_from_scan,
        )?;
        let weapon_timing_sec =
            ((scan_elapsed + t_wt.elapsed()).as_secs_f64() * 100.0).round() / 100.0;

        // Stage 5: Movement render gate (precomputed rec clocks/positions/pawn rows)
        let t5 = Instant::now();
        let rec_clocks_i32: ahash::AHashMap<i32, i32> = scan
            .packet_scan
            .net_ticks
            .iter()
            .map(|(&dt, &nt)| (dt, nt as i32))
            .collect();
        let (gate_creates, gate_ordinaries, rg_mode, rg_err) = plan_render_gate_writes(
            src_bytes,
            &cur,
            &cur_builder,
            &scan.events,
            Some(&rec_clocks_i32),
            Some((&scan.frame_positions, &scan.ambiguous_positions)),
            Some(&scan.pawn_ordered_rows),
            if capture_events_in_scan {
                scan.usercmd_scan.as_ref()
            } else {
                None
            },
        )?;
        let render_gate_sec = (t5.elapsed().as_secs_f64() * 100.0).round() / 100.0;
        emit_progress("stage5_render_gate", 4);

        Ok(Stages1To5Output {
            orig_events,
            base_sec,
            weapon_timing_sec,
            assets_sec,
            body_and_aim_sec,
            render_gate_sec,
            cur,
            cur_idx,
            cur_builder,
            stage1_weapon_classes,
            wb_schema,
            anim_state_paths,
            clock_origin,
            manifest_batches,
            extra_append_paths,
            primary_manifest_sha,
            effect_msgs_by_tick,
            scan,
            s2_creates,
            agent_creates,
            agent_deltas,
            phase2_creates,
            phase2_deltas,
            model_id_remaps,
            anim_timing_path,
            nuke_creates,
            ag2_creates,
            ag2_ordinaries,
            active_holds,
            synth_report,
            gate_creates,
            gate_ordinaries,
            rg_mode,
            rg_err,
        })
    };

    let (src_sha, s15_res) = if compute_src_sha {
        crate::maybe_join(|| sha256_upper(src_bytes), run_stages_1_to_5)
    } else {
        (String::new(), run_stages_1_to_5())
    };

    let Stages1To5Output {
        orig_events,
        base_sec,
        weapon_timing_sec,
        assets_sec,
        body_and_aim_sec,
        render_gate_sec,
        cur,
        cur_idx,
        cur_builder,
        stage1_weapon_classes,
        wb_schema,
        anim_state_paths,
        clock_origin,
        manifest_batches,
        extra_append_paths,
        primary_manifest_sha,
        effect_msgs_by_tick,
        scan,
        s2_creates,
        agent_creates,
        agent_deltas,
        phase2_creates,
        phase2_deltas,
        model_id_remaps,
        anim_timing_path,
        nuke_creates,
        ag2_creates,
        ag2_ordinaries,
        active_holds,
        synth_report,
        gate_creates,
        gate_ordinaries,
        rg_mode,
        rg_err,
    } = s15_res?;
    let preserved_events = orig_events.len();

    // Stage 6: Weapon bodygroups + follower state planning (from unified scan), then ONE unified entity rewrite
    let t6 = Instant::now();
    let (wb_creates, wb_ordinaries) = plan_weapon_bodygroups_writes_from_scan(
        &stage1_weapon_classes,
        &wb_schema,
        &active_holds,
        &scan.events,
        &ctx.bodygroups_calibration,
        &scan.create_snapshots,
        &scan.packet_scan.ordinary_packet_ticks,
        &anim_state_paths,
        clock_origin,
        Some(&ctx.synth_profiles),
    )?;

    let mut all_creates = Vec::with_capacity(
        s2_creates.len()
            + agent_creates.len()
            + phase2_creates.len()
            + nuke_creates.len()
            + ag2_creates.len()
            + gate_creates.len()
            + wb_creates.len()
            + scan.anim_timing_oversized_writes.len(),
    );
    all_creates.extend(s2_creates);
    all_creates.extend(agent_creates);
    all_creates.extend(phase2_creates);
    all_creates.extend(nuke_creates);
    all_creates.extend(ag2_creates);
    all_creates.extend(gate_creates);
    all_creates.extend(wb_creates);

    let mut all_ordinaries = Vec::with_capacity(
        agent_deltas.len()
            + phase2_deltas.len()
            + ag2_ordinaries.len()
            + gate_ordinaries.len()
            + wb_ordinaries.len()
            + scan.anim_timing_oversized_writes.len(),
    );
    all_ordinaries.extend(agent_deltas);
    all_ordinaries.extend(phase2_deltas);
    all_ordinaries.extend(ag2_ordinaries);
    all_ordinaries.extend(gate_ordinaries);
    all_ordinaries.extend(wb_ordinaries);

    if let Some(ref timing_path) = anim_timing_path {
        if !scan.anim_timing_oversized_writes.is_empty() {
            let sp_timing = crate::SmallPath::from_slice(timing_path);
            let mut seen_clamps = HashSet::<(i32, i32, bool)>::new();
            for &(tick, entity_id, class_id, serial, is_create) in &scan.anim_timing_oversized_writes
            {
                if seen_clamps.insert((tick, entity_id, is_create)) {
                    let write = ScheduledFieldWrite {
                        tick,
                        entity_id,
                        class_id,
                        serial,
                        field_path: sp_timing,
                        value: ScheduledScalar::ByteVector(Vec::new()),
                    };
                    if is_create {
                        all_creates.push(write);
                    } else {
                        all_ordinaries.push(write);
                    }
                }
            }
        }
    }

    let expected_c = all_creates.len();
    let expected_o = all_ordinaries.len();
    let (chunked_out, applied_c, applied_o) = {
        let baseline_remap_fn = |cid: u32, baseline: &[u8]| {
            crate::boundary::remap_baseline_models_with_builder(
                &cur_builder,
                baseline,
                cid as usize,
                &model_id_remaps,
            )
        };
        let baseline_remapper = (!model_id_remaps.is_empty())
            .then_some(&baseline_remap_fn as &BaselineRemapper<'_>);
        let patcher_cfg = Stage6FramePatcherConfig::new(
            &manifest_batches,
            &extra_append_paths,
            primary_manifest_sha,
            &scan.missing_baseline_cids,
            baseline_remapper,
            &scan.server_info_packet_frames,
            &scan.manifest_packet_frames,
            hdr.network_protocol,
            TARGET_PROTOCOL,
            scan.has_legacy_userinfo_prefix,
            scan.userinfo_table_id,
            scan.userinfo_table_format,
            &scan.userinfo_packet_frames,
        )?;
        let frame_patcher_fn = |frame: &crate::frame::FrameRef, decoded: &[u8]| {
            patch_stage6_frame(frame.cmd, frame.index, decoded, &patcher_cfg)
        };
        let mut hooks = Stage6FrameHooks::default();
        if let Some(dcid) = scan.drop_class_id {
            hooks.drop_class_ids.insert(dcid);
            hooks.drop_class_ticks = scan.drop_class_ticks.clone();
        }
        hooks.fire_bullets_patch_ticks = scan.fire_bullets_patch_ticks.clone();
        hooks.extra_net_messages_by_tick = effect_msgs_by_tick;
        hooks.patch_string_and_manifest_frames = patcher_cfg.has_string_or_manifest_work();
        hooks.packet_patch_frames = patcher_cfg.packet_patch_frames();
        if patcher_cfg.has_any_work() {
            hooks.frame_patcher = Some(&frame_patcher_fn);
        }

        apply_scheduled_entity_writes_stage6_chunked_with_builder(
            &cur,
            &cur_idx,
            &cur_builder,
            all_creates,
            all_ordinaries,
            ScheduledWriteOptions {
                skip_verify_rebuilt: true,
                compress_rewritten: true,
                compress_all_uncompressed: true,
                parallel_single_clip: true,
            },
            Some(&scan.events),
            &hooks,
        )?
    };
    drop(cur_builder);
    drop(cur_idx);
    drop(cur);
    ensure!(applied_c == expected_c, "unified create write count mismatch");
    ensure!(applied_o == expected_o, "unified ordinary write count mismatch");
    let weapon_bodygroups_sec = (t6.elapsed().as_secs_f64() * 100.0).round() / 100.0;
    emit_progress("stage6_write_and_apply", 5);

    Ok((
        src_sha,
        UpgradedDemoChunked {
            source_protocol: hdr.network_protocol,
            source_build: hdr.build_number,
            map_name: hdr.map_name.clone(),
            preserved_events,
            orig_events,
            mode: "rust_self_contained_v1".to_owned(),
            stages: StageTimings {
                base_sec,
                weapon_timing_sec,
                weapon_timing_mode: "weapon_idle_safety_v1".to_owned(),
                assets_sec,
                body_and_aim_sec,
                last_tick: Some(synth_report.last_tick),
                checkpoint_ticks: synth_report.checkpoint_ticks,
                render_gate_sec,
                render_gate_mode: rg_mode,
                render_gate_error: rg_err,
                weapon_bodygroups_sec,
                verify_sec: 0.0,
            },
            output: chunked_out,
        },
    ))
}

pub fn upgrade_clip_bytes(bytes: Vec<u8>, ctx: &UpgraderContext) -> Result<(Vec<u8>, bool)> {
    let protocol = crate::upgrader::wire::read_demo_protocol_from_bytes(&bytes)?;
    if protocol >= AG2_PROTOCOL_CUTOFF {
        return Ok((bytes, false));
    }
    let (_, upgraded) = upgrade_demo_bytes_owning(bytes, ctx, false)?;
    Ok((upgraded.output_bytes, true))
}

pub fn upgrade_clip_in_place(path: &Path, ctx: &UpgraderContext) -> Result<InPlaceUpgradeOutcome> {
    let t0 = Instant::now();
    let protocol = read_demo_protocol_from_file(path)?;
    if protocol >= AG2_PROTOCOL_CUTOFF {
        let bytes = fs::metadata(path)
            .with_context(|| format!("stat {}", path.display()))?
            .len();
        return Ok(InPlaceUpgradeOutcome::AlreadyCurrent { protocol, bytes });
    }
    let meta = upgrade_demo_to_path_with_progress(path, path, ctx, false, true, |_| {})?;
    let output_sha = meta.output.map(|o| o.sha256).unwrap_or_default();
    Ok(InPlaceUpgradeOutcome::Upgraded {
        source_protocol: meta.source_protocol,
        target_protocol: TARGET_PROTOCOL,
        map_name: meta.map_name,
        output_bytes: meta.output_bytes_len,
        sha256: output_sha,
        elapsed_sec: (t0.elapsed().as_secs_f64() * 100.0).round() / 100.0,
    })
}

pub fn upgrade_single(
    source_path: &Path,
    out_dir: &Path,
    ctx: &UpgraderContext,
    config: &UpgradeConfig,
) -> UpgradeReceipt {
    let t_total = Instant::now();
    let src_meta = match fs::metadata(source_path) {
        Ok(m) => m,
        Err(e) => {
            return UpgradeReceipt {
                schema: RECEIPT_SCHEMA,
                source: FilePin {
                    path: source_path.display().to_string(),
                    bytes: 0,
                    sha256: String::new(),
                },
                source_protocol: 0,
                source_build: None,
                map_name: String::new(),
                preserved_events: 0,
                mode: "failed_io".to_owned(),
                stages: None,
                verification_frames: None,
                verification_packets_checked: None,
                output: None,
                audit_only: config.audit_only,
                elapsed_total_sec: t_total.elapsed().as_secs_f64(),
                status: "FAILED".to_owned(),
                error: Some(format!("read source failed: {e}")),
            };
        }
    };
    let src_len = src_meta.len() as usize;
    let receipt_path = out_dir.join("upgrade-receipt.json");
    let cand_path = out_dir.join("candidate.dem");

    let receipt = match upgrade_demo_to_path_with_progress(
        source_path,
        &cand_path,
        ctx,
        config.audit_only,
        !config.skip_hash,
        |_| {},
    ) {
        Ok(meta) => UpgradeReceipt {
            schema: RECEIPT_SCHEMA,
            source: meta.source,
            source_protocol: meta.source_protocol,
            source_build: meta.source_build,
            map_name: meta.map_name,
            preserved_events: meta.preserved_events,
            mode: meta.mode,
            stages: meta.stages,
            verification_frames: Some(meta.verification_frames),
            verification_packets_checked: Some(meta.verification_packets_checked),
            output: meta.output,
            audit_only: config.audit_only,
            elapsed_total_sec: (t_total.elapsed().as_secs_f64() * 100.0).round() / 100.0,
            status: "OFFLINE_VERIFIED_V1".to_owned(),
            error: None,
        },
        Err(e) => {
            let hdr_info = fs::File::open(source_path).ok().and_then(|mut f| {
                use std::io::Read;
                let mut prefix = vec![0u8; src_len.min(1024 * 1024)];
                let n = f.read(&mut prefix).ok()?;
                prefix.truncate(n);
                read_demo_header(&prefix).ok()
            });
            let hdr_proto = hdr_info.as_ref().map_or(0, |h| h.network_protocol);
            let hdr_build = hdr_info.as_ref().and_then(|h| h.build_number);
            let hdr_map = hdr_info.as_ref().map_or_else(String::new, |h| h.map_name.clone());
            UpgradeReceipt {
                schema: RECEIPT_SCHEMA,
                source: FilePin {
                    path: source_path.display().to_string(),
                    bytes: src_len,
                    sha256: String::new(),
                },
                source_protocol: hdr_proto,
                source_build: hdr_build,
                map_name: hdr_map,
                preserved_events: 0,
                mode: "rust_self_contained_v1".to_owned(),
                stages: None,
                verification_frames: None,
                verification_packets_checked: None,
                output: None,
                audit_only: config.audit_only,
                elapsed_total_sec: (t_total.elapsed().as_secs_f64() * 100.0).round() / 100.0,
                status: "FAILED".to_owned(),
                error: Some(format!("{e:#}")),
            }
        }
    };
    let _ = fs::create_dir_all(out_dir);
    let _ = save_receipt_atomic(&receipt_path, &receipt);
    receipt
}

#[derive(Clone, Debug, Serialize)]
pub struct BatchItemResult {
    pub stem: String,
    pub source: String,
    pub out_dir: String,
    pub map_name: String,
    pub source_protocol: u32,
    pub render_gate_mode: Option<String>,
    pub elapsed_sec: f64,
    pub status: String,
    pub error: Option<String>,
}

#[derive(Clone, Debug, Serialize)]
pub struct BatchSummary {
    pub schema: &'static str,
    pub input_dir: String,
    pub out_dir: String,
    pub workers: usize,
    pub audit_only: bool,
    pub total: usize,
    pub passed: usize,
    pub failed: usize,
    pub wall_sec: f64,
    pub results: Vec<BatchItemResult>,
}

pub fn discover_batch_demos(input_dir: &Path) -> Result<Vec<PathBuf>> {
    let mut demos = Vec::new();
    for entry in fs::read_dir(input_dir)? {
        let entry = entry?;
        let p = entry.path();
        if !p.is_file() {
            continue;
        }
        let Some(name) = p.file_name().and_then(|s| s.to_str()) else { continue };
        let lower = name.to_ascii_lowercase();
        if lower.ends_with(".dem") && name != "candidate.dem" && !lower.contains("upgraded") {
            demos.push(p);
        }
    }
    demos.sort();
    Ok(demos)
}

pub fn upgrade_batch(
    input_dir: &Path,
    out_dir: &Path,
    ctx: &Arc<UpgraderContext>,
    config: &UpgradeConfig,
    workers: usize,
    skip_existing: bool,
) -> Result<BatchSummary> {
    upgrade_batch_with_progress(input_dir, out_dir, ctx, config, workers, skip_existing, |_, _, _| {})
}

const LARGE_DEMO_THRESHOLD_BYTES: u64 = 20 * 1024 * 1024;
const MAX_CONCURRENT_LARGE_DEMOS: usize = 4;

fn resolve_batch_concurrency(file_sizes: &[u64], resolved_workers: usize) -> (usize, bool) {
    if file_sizes.len() <= 1 || resolved_workers <= 1 {
        return (1, false);
    }
    let large_count = file_sizes
        .iter()
        .filter(|&&sz| sz >= LARGE_DEMO_THRESHOLD_BYTES)
        .count();
    if large_count * 2 >= file_sizes.len() {
        let outer = resolved_workers
            .min(file_sizes.len())
            .min(MAX_CONCURRENT_LARGE_DEMOS);
        let suppress_inner = outer >= resolved_workers;
        (outer, suppress_inner)
    } else {
        let outer = resolved_workers.min(file_sizes.len());
        let suppress_inner = resolved_workers > 1 && file_sizes.len() * 2 >= resolved_workers;
        (outer, suppress_inner)
    }
}

fn sort_paths_by_size_desc(paths: Vec<PathBuf>) -> Vec<(PathBuf, u64)> {
    let mut with_sizes: Vec<(PathBuf, u64)> = paths
        .into_iter()
        .map(|p| {
            let len = fs::metadata(&p).map(|m| m.len()).unwrap_or(0);
            (p, len)
        })
        .collect();
    // Longest-processing-time first (size proxy) prevents tail stragglers in the worker pool.
    with_sizes.sort_by_key(|(_, len)| std::cmp::Reverse(*len));
    with_sizes
}

fn run_pooled_batch<T, F>(
    items: &[(PathBuf, u64)],
    resolved_workers: usize,
    process: F,
) -> Result<Vec<(usize, T)>>
where
    T: Send,
    F: Fn(&Path) -> T + Send + Sync,
{
    let sizes: Vec<u64> = items.iter().map(|(_, len)| *len).collect();
    let (outer_workers, suppress_inner_parallel) =
        resolve_batch_concurrency(&sizes, resolved_workers);
    let next_idx = std::sync::atomic::AtomicUsize::new(0);
    let results_buf = std::sync::Mutex::new(Vec::with_capacity(items.len()));
    let pool = rayon::ThreadPoolBuilder::new()
        .num_threads(resolved_workers)
        .build()?;
    pool.install(|| {
        (0..outer_workers).into_par_iter().for_each(|_| {
            let _batch_guard = crate::BatchWorkerGuard::enter(suppress_inner_parallel);
            loop {
                let idx = next_idx.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
                let Some((path, _)) = items.get(idx) else {
                    break;
                };
                let value = process(path);
                results_buf.lock().unwrap().push((idx, value));
            }
        });
    });
    let mut indexed = results_buf.into_inner().unwrap();
    indexed.sort_by_key(|(idx, _)| *idx);
    Ok(indexed)
}

pub fn upgrade_batch_with_progress<F>(
    input_dir: &Path,
    out_dir: &Path,
    ctx: &Arc<UpgraderContext>,
    config: &UpgradeConfig,
    workers: usize,
    skip_existing: bool,
    on_item: F,
) -> Result<BatchSummary>
where
    F: Fn(&BatchItemResult, usize, usize) + Send + Sync,
{
    let demos = discover_batch_demos(input_dir)?;
    ensure!(!demos.is_empty(), "no .dem files found in {}", input_dir.display());
    fs::create_dir_all(out_dir)?;

    let resolved_workers = resolve_worker_count(workers).max(1);
    let total = demos.len();
    let completed = std::sync::atomic::AtomicUsize::new(0);
    let ordered = sort_paths_by_size_desc(demos);

    let t_wall = Instant::now();
    let indexed = run_pooled_batch(&ordered, resolved_workers, |src| {
        let stem = src
            .file_stem()
            .and_then(|s| s.to_str())
            .unwrap_or("demo")
            .to_owned();
        let item_out = out_dir.join(&stem);
        let receipt_file = item_out.join("upgrade-receipt.json");
        let item = if skip_existing && receipt_file.is_file() {
            if let Ok(raw) = fs::read(&receipt_file) {
                if let Ok(val) = serde_json::from_slice::<serde_json::Value>(&raw) {
                    if val.get("status").and_then(|v| v.as_str()) == Some("OFFLINE_VERIFIED_V1")
                        && (config.audit_only
                            || (val["audit_only"].as_bool() == Some(false)
                                && item_out.join("candidate.dem").is_file()))
                    {
                        Some(BatchItemResult {
                            stem: stem.clone(),
                            source: src.display().to_string(),
                            out_dir: item_out.display().to_string(),
                            map_name: val["map_name"].as_str().unwrap_or("").to_owned(),
                            source_protocol: val["source_protocol"].as_u64().unwrap_or(0) as u32,
                            render_gate_mode: val["stages"]["render_gate_mode"]
                                .as_str()
                                .map(str::to_owned),
                            elapsed_sec: val["elapsed_total_sec"].as_f64().unwrap_or(0.0),
                            status: "SKIPPED_EXISTING".to_owned(),
                            error: None,
                        })
                    } else {
                        None
                    }
                } else {
                    None
                }
            } else {
                None
            }
        } else {
            None
        };
        let item = if let Some(cached) = item {
            cached
        } else {
            let r = upgrade_single(src, &item_out, ctx, config);
            eprintln!(
                "[rust-upgrade] {} | proto={} | map={} | {} ({:.1}s){}",
                stem,
                r.source_protocol,
                r.map_name,
                r.status,
                r.elapsed_total_sec,
                r.error
                    .as_deref()
                    .map(|e| format!(" err={e}"))
                    .unwrap_or_default()
            );
            BatchItemResult {
                stem,
                source: src.display().to_string(),
                out_dir: item_out.display().to_string(),
                map_name: r.map_name,
                source_protocol: r.source_protocol,
                render_gate_mode: r.stages.as_ref().map(|s| s.render_gate_mode.clone()),
                elapsed_sec: r.elapsed_total_sec,
                status: r.status,
                error: r.error,
            }
        };
        let done = completed.fetch_add(1, std::sync::atomic::Ordering::Relaxed) + 1;
        on_item(&item, done, total);
        item
    })?;
    let mut results: Vec<BatchItemResult> = indexed.into_iter().map(|(_, item)| item).collect();
    results.sort_by(|a, b| a.stem.cmp(&b.stem));

    let passed = results
        .iter()
        .filter(|r| matches!(r.status.as_str(), "OFFLINE_VERIFIED_V1" | "SKIPPED_EXISTING"))
        .count();
    let failed = results.len() - passed;
    let summary = BatchSummary {
        schema: SUMMARY_SCHEMA,
        input_dir: input_dir.display().to_string(),
        out_dir: out_dir.display().to_string(),
        workers: resolved_workers,
        audit_only: config.audit_only,
        total: results.len(),
        passed,
        failed,
        wall_sec: (t_wall.elapsed().as_secs_f64() * 100.0).round() / 100.0,
        results,
    };
    write_output_atomic(
        &out_dir.join("batch-summary.json"),
        &serde_json::to_vec_pretty(&summary)?,
    )?;
    if failed > 0 {
        bail!("batch finished with {failed}/{} failures", summary.total);
    }
    Ok(summary)
}

pub fn upgrade_paths_in_place<F>(
    paths: &[PathBuf],
    ctx: &Arc<UpgraderContext>,
    workers: usize,
    on_item: F,
) -> Result<Vec<(PathBuf, std::result::Result<InPlaceUpgradeOutcome, String>)>>
where
    F: Fn(&Path, &std::result::Result<InPlaceUpgradeOutcome, String>, usize, usize) + Send + Sync,
{
    let ordered = sort_paths_by_size_desc(paths.to_vec());
    let total = ordered.len();
    let resolved_workers = resolve_worker_count(workers).max(1);
    let completed = std::sync::atomic::AtomicUsize::new(0);
    let indexed = run_pooled_batch(&ordered, resolved_workers, |p| {
        let outcome = upgrade_clip_in_place(p, ctx).map_err(|e| format!("{e:#}"));
        let done = completed.fetch_add(1, std::sync::atomic::Ordering::Relaxed) + 1;
        on_item(p, &outcome, done, total);
        (p.to_path_buf(), outcome)
    })?;
    Ok(indexed.into_iter().map(|(_, item)| item).collect())
}

#[cfg(test)]
mod pass4_tests {
    use super::*;
    #[cfg(feature = "fixture-tests")]
    use crate::apply_scheduled_entity_writes_combined_with_opts;
    #[cfg(feature = "fixture-tests")]
    use crate::boundary::{entity_events, scan_unified_upgrader_data, EntityFieldAuditQuery};
    use crate::boundary::{ScheduledFieldWrite, ScheduledScalar};
    #[cfg(feature = "fixture-tests")]
    use crate::upgrader::wire::rewrite_frames_with_capacity;
    use crate::upgrader::wire::read_vpk_directory;

    #[test]
    fn vpk_directory_filtered_matches_full_scan() {
        let vpk_path = std::env::temp_dir().join(format!(
            "demowriter_vpk_filt_test_{}.vpk",
            std::process::id()
        ));
        let mut tree = Vec::new();
        for (ext, folder, name, payload) in [
            ("vmdl_c", "characters/models", "agent", b"abc".as_slice()),
            ("vtex_c", "materials", "tex", b"xy".as_slice()),
            ("vnmskel_c", "animation/skeletons/weapons", "ak", b"1234".as_slice()),
        ] {
            tree.extend_from_slice(ext.as_bytes());
            tree.push(0);
            tree.extend_from_slice(folder.as_bytes());
            tree.push(0);
            tree.extend_from_slice(name.as_bytes());
            tree.push(0);
            tree.extend_from_slice(&0x1234_5678u32.to_le_bytes());
            tree.extend_from_slice(&(payload.len() as u16).to_le_bytes());
            tree.extend_from_slice(&0x7FFFu16.to_le_bytes());
            tree.extend_from_slice(&0u32.to_le_bytes());
            tree.extend_from_slice(&0u32.to_le_bytes());
            tree.extend_from_slice(&0xFFFFu16.to_le_bytes());
            tree.extend_from_slice(payload);
            tree.push(0);
            tree.push(0);
        }
        tree.push(0);

        let mut vpk = Vec::new();
        vpk.extend_from_slice(&0x55AA_1234u32.to_le_bytes());
        vpk.extend_from_slice(&2u32.to_le_bytes());
        vpk.extend_from_slice(&(tree.len() as u32).to_le_bytes());
        vpk.extend_from_slice(&[0u8; 16]);
        vpk.extend_from_slice(&tree);
        fs::write(&vpk_path, &vpk).unwrap();

        let (full, full_lim) = read_vpk_directory(&vpk_path).unwrap();
        let (filtered, filt_lim) =
            read_vpk_directory_filtered(&vpk_path, &["vmdl_c", "vnmskel_c"]).unwrap();
        let _ = fs::remove_file(&vpk_path);
        assert_eq!(full_lim, filt_lim);
        assert_eq!(full.len(), 3);
        assert_eq!(filtered.len(), 2);
        assert_eq!(filtered["characters/models/agent.vmdl_c"].preload, b"abc");
        assert_eq!(
            filtered["animation/skeletons/weapons/ak.vnmskel_c"].preload,
            b"1234"
        );
        assert!(!filtered.contains_key("materials/tex.vtex_c"));
    }

    #[cfg(feature = "fixture-tests")]
    #[test]
    fn combined_scheduled_writes_match_two_pass_execution() {
        let base = Path::new(env!("CARGO_MANIFEST_DIR"));
        let demo_path = [
            base.join("../src/demoparser_rust/src/parser/test_demo.dem"),
            base.join("../src/parser/test_demo.dem"),
        ]
        .into_iter()
        .find(|p| p.is_file())
        .expect("test_demo.dem present in workspace");
        let demo = fs::read(&demo_path).unwrap();
        let idx = DemoIndex::build(&demo).unwrap();
        let events = entity_events(&demo, &idx).unwrap();
        let pawn_create = events
            .iter()
            .find(|e| e.kind == "create" && e.class_name == "CCSPlayerPawn")
            .unwrap();
        let paths = resolve_class_field_paths(&demo, "CCSPlayerPawn", &["m_iHealth"]).unwrap();
        let hp_path = paths["m_iHealth"].clone();

        let create_w = vec![ScheduledFieldWrite {
            tick: pawn_create.tick,
            entity_id: pawn_create.entity,
            class_id: pawn_create.class_id,
            serial: pawn_create.serial,
            field_path: crate::SmallPath::from_slice(&hp_path),
            value: ScheduledScalar::I32(77),
        }];
        let next_tick = idx
            .frames
            .iter()
            .find(|f| f.cmd == CMD_PACKET && f.tick() > pawn_create.tick)
            .unwrap()
            .tick();
        let ord_w = vec![ScheduledFieldWrite {
            tick: next_tick,
            entity_id: pawn_create.entity,
            class_id: pawn_create.class_id,
            serial: pawn_create.serial,
            field_path: crate::SmallPath::from_slice(&hp_path),
            value: ScheduledScalar::I32(88),
        }];

        let (two1, _) = crate::apply_scheduled_entity_writes_create_only(&demo, create_w.clone()).unwrap();
        let (two2, _) =
            crate::replace_scheduled_entity_writes_with_create(&two1, ord_w.clone(), false)
                .unwrap();
        let (combined, ac, ao) =
            crate::apply_scheduled_entity_writes_combined(&demo, create_w.clone(), ord_w.clone())
                .unwrap();
        assert_eq!((ac, ao), (1, 1));
        assert_eq!(combined, two2);

        let (par_seq, pac_s, pao_s) = apply_scheduled_entity_writes_combined_with_opts(
            &demo,
            create_w.clone(),
            ord_w.clone(),
            ScheduledWriteOptions {
                skip_verify_rebuilt: true,
                compress_rewritten: false,
                compress_all_uncompressed: false,
                parallel_single_clip: true,
            },
            Some(&events),
        )
        .unwrap();
        assert_eq!((pac_s, pao_s), (1, 1));
        assert_eq!(par_seq, two2);

        let (par_comp, pac, pao) = apply_scheduled_entity_writes_combined_with_opts(
            &demo,
            create_w,
            ord_w,
            ScheduledWriteOptions {
                skip_verify_rebuilt: true,
                compress_rewritten: true,
                compress_all_uncompressed: false,
                parallel_single_clip: true,
            },
            Some(&events),
        )
        .unwrap();
        assert_eq!((pac, pao), (1, 1));
        let pidx = DemoIndex::build(&par_comp).unwrap();
        for c in pidx.structural_report() {
            assert!(c.passed, "structural check {}: {}", c.name, c.detail);
        }
        assert_eq!(event_rows(&par_comp).unwrap(), event_rows(&demo).unwrap());
        let rows = crate::audit_restore_entity_fields(
            &par_comp,
            vec![EntityFieldAuditQuery {
                tick: next_tick,
                entity_id: pawn_create.entity,
                class_id: pawn_create.class_id,
                serial: pawn_create.serial,
                field_paths: vec![paths["m_iHealth"].clone()],
            }],
        )
        .unwrap();
        assert_eq!(rows[0].value, "I32(88)");
    }

    #[test]
    fn preclosed_anim_tables_match_sequential_skeleton_closure() {
        let base = Path::new(env!("CARGO_MANIFEST_DIR"));
        let pdir = base.join("tools/upgrader/profiles");
        let tref = pdir.join("target-reference-14201.dem");
        let vpk = Path::new(r"D:\SteamLibrary\steamapps\common\Counter-Strike Global Offensive\game\csgo\pak01_dir.vpk");
        if !tref.is_file() || !vpk.is_file() {
            return;
        }
        let control = fs::read(&tref).unwrap();
        let mut pre = extract_control_anim_tables(&control).unwrap();
        let (vpk_entries, _) = read_vpk_directory_filtered(vpk, &["vmdl_c", "vnmskel_c"]).unwrap();
        let skeletons =
            load_secondary_skeletons(&pdir.join("secondary_skeletons_2000950.json"), &vpk_entries)
                .unwrap();
        let added = merge_secondary_skeletons_into_control_anim(&mut pre, &skeletons).unwrap();
        assert_eq!(pre.preclosed_additions, added);
    }

    #[test]
    fn upgrader_context_cache_hits_on_second_load() {
        let base = Path::new(env!("CARGO_MANIFEST_DIR"));
        let pdir = base.join("tools/upgrader/profiles");
        let tref = pdir.join("target-reference-14201.dem");
        let game_dir = Path::new(r"D:\SteamLibrary\steamapps\common\Counter-Strike Global Offensive\game");
        let vpk = game_dir.join("csgo/pak01_dir.vpk");
        if !tref.is_file() || !vpk.is_file() {
            return;
        }
        let fps = collect_context_fingerprints(&tref, &pdir, &vpk);
        assert!(fps.is_some(), "context fingerprints must resolve every profile file");
        let ctx1 = UpgraderContext::load(&tref, &pdir, game_dir).unwrap();
        let cache_path = upgrader_cache_dir().join("upgrader-context-v4.bin");
        assert!(cache_path.is_file(), "expected persistent cache file at {}", cache_path.display());
        let ctx2 = UpgraderContext::load(&tref, &pdir, game_dir).unwrap();
        assert_eq!(ctx1.target_flat, ctx2.target_flat);
        assert_eq!(ctx1.vpk_entries.len(), ctx2.vpk_entries.len());
        assert_eq!(ctx1.control_anim.preclosed_additions, ctx2.control_anim.preclosed_additions);
    }

    #[test]
    fn embedded_upgrader_context_matches_disk_profiles() {
        let emb = UpgraderContext::load_embedded().unwrap();
        assert_eq!(emb.synth_profiles.agent_mesh_groups.len(), 80);
        assert!(emb.nuke_windows().unwrap().is_some());
        assert!(emb
            .vpk_entries
            .contains_key("weapons/models/ak47/weapon_rif_ak47.vmdl_c"));
        assert!(emb
            .vpk_entries
            .contains_key("particles/unified_weapon_fx/uweapon_muzflsh_riffle.vpcf_c"));

        let base = Path::new(env!("CARGO_MANIFEST_DIR"));
        let pdir = base.join("tools/upgrader/profiles");
        let tref = pdir.join("target-reference-14201.dem");
        let game_dir = Path::new(r"D:\SteamLibrary\steamapps\common\Counter-Strike Global Offensive\game");
        let vpk = game_dir.join("csgo/pak01_dir.vpk");
        if !tref.is_file() || !vpk.is_file() {
            return;
        }
        let disk = UpgraderContext::load(&tref, &pdir, game_dir).unwrap();
        assert_eq!(emb.target_flat, disk.target_flat);
        assert_eq!(emb.skeletons, disk.skeletons);
        assert_eq!(emb.bodygroups_calibration, disk.bodygroups_calibration);
        assert_eq!(
            emb.control_anim.preclosed_additions,
            disk.control_anim.preclosed_additions
        );
    }

    #[cfg(feature = "fixture-tests")]
    #[test]
    fn unified_scan_matches_individual_audits() {
        let base = Path::new(env!("CARGO_MANIFEST_DIR"));
        let demo_path = [
            base.join("../src/demoparser_rust/src/parser/test_demo.dem"),
            base.join("../src/parser/test_demo.dem"),
        ]
        .into_iter()
        .find(|p| p.is_file())
        .expect("test_demo.dem present in workspace");
        let demo = fs::read(&demo_path).unwrap();
        let idx = DemoIndex::build(&demo).unwrap();
        let (events, ordinary) = crate::boundary::entity_events_and_ordinary_lifecycle(&demo, &idx).unwrap();
        let res_writes = crate::inspect_restore_typed_resource_field_writes(&demo).unwrap();
        let (ag2_writes, pkt_scan) = (
            crate::boundary::field_writes_matching(&demo, &idx, -1, i32::MIN, i32::MAX, AG2_WANTED_FIELD_NAMES).unwrap(),
            crate::suppress::scan_packets_clocks_events_shots(
                &demo,
                &idx,
                &["weapon_fire", "weapon_reload", "item_equip", "player_jump", "player_hurt"],
            )
            .unwrap(),
        );

        let paths = crate::upgrader::schema::resolve_class_field_paths(&demo, "CCSPlayerPawn", &["m_iHealth"]).unwrap();
        let hp_path = paths["m_iHealth"].clone();
        let pawn_creates: Vec<_> = events
            .iter()
            .filter(|e| e.class_name == "CCSPlayerPawn" && e.kind == "create")
            .collect();
        let queries: Vec<EntityFieldAuditQuery> = pawn_creates
            .iter()
            .map(|e| EntityFieldAuditQuery {
                tick: e.tick,
                entity_id: e.entity,
                class_id: e.class_id,
                serial: e.serial,
                field_paths: vec![hp_path.clone()],
            })
            .collect();
        let ind_audits = if queries.is_empty() {
            Vec::new()
        } else {
            crate::audit_restore_entity_fields(&demo, queries).unwrap()
        };

        let mut extra = ahash::AHashMap::new();
        extra.insert("CCSPlayerPawn".to_owned(), vec![hp_path.clone()]);
        let unified = scan_unified_upgrader_data(
            &demo,
            &UnifiedScanRequest {
                include_agent_resource_audits: true,
                include_nuke_audits: true,
                extra_class_create_paths: extra,
                nuke_sig_fields: NUKE_SIG_FIELDS,
                ag2_wanted_fields: AG2_WANTED_FIELD_NAMES,
                wanted_game_events: &[
                    "weapon_fire",
                    "weapon_reload",
                    "item_equip",
                    "player_jump",
                    "player_hurt",
                ],
                capture_raw_game_events: false,
                collect_usercmd_minima: false,
                drop_class_name: None,
                patch_fire_bullets_sound_type: false,
                track_userinfo_scrub: false,
                anim_timing_watch_path: None,
            },
        )
        .unwrap();

        assert_eq!(unified.events.len(), events.len());
        assert_eq!(unified.ordinary_lifecycle_ticks, ordinary);
        assert_eq!(unified.ag2_field_writes.len(), ag2_writes.len());
        assert_eq!(unified.packet_scan.net_ticks, pkt_scan.net_ticks);
        assert_eq!(unified.packet_scan.ordinary_packet_ticks, pkt_scan.ordinary_packet_ticks);
        assert_eq!(unified.packet_scan.checkpoint_ticks, pkt_scan.checkpoint_ticks);
        assert_eq!(unified.packet_scan.game_events.len(), pkt_scan.game_events.len());
        assert_eq!(unified.packet_scan.shots.len(), pkt_scan.shots.len());

        let u_res: Vec<_> = unified
            .resource_writes
            .iter()
            .filter(|w| {
                w.schema_type.as_deref().is_some_and(|st| {
                    let o = st.trim().split(['<', '[', '*', ' ']).next().unwrap_or("");
                    o == "CStrongHandle" || o == "ResourceId_t"
                })
            })
            .map(|w| (w.tick, w.entity, w.class_id, w.serial, w.path.clone(), w.value.clone()))
            .collect();
        let i_res: Vec<_> = res_writes
            .iter()
            .map(|w| (w.tick, w.entity_id, w.class_id, w.serial, w.field_path.clone(), w.value.clone()))
            .collect();
        assert_eq!(u_res, i_res);

        for row in &ind_audits {
            assert!(
                unified.create_snapshots.iter().any(|s| {
                    s.field.tick == row.tick
                        && s.field.entity_id == row.entity_id
                        && s.field.class_id == row.class_id
                        && s.field.serial == row.serial
                        && s.field.field_path == row.field_path
                        && s.field.value == row.value
                }),
                "unified scan missing create snapshot for {:?}",
                row
            );
        }
    }

    #[cfg(feature = "fixture-tests")]
    #[test]
    fn folded_usercmd_minima_matches_legacy_fast_scan() {
        let base = Path::new(env!("CARGO_MANIFEST_DIR"));
        let demo_path = [
            base.join("../src/demoparser_rust/src/parser/test_demo.dem"),
            base.join("../src/parser/test_demo.dem"),
        ]
        .into_iter()
        .find(|p| p.is_file())
        .expect("test_demo.dem present in workspace");
        let demo = fs::read(&demo_path).unwrap();
        let legacy = inspect_recorded_command_minima_fast(&demo, None, None).unwrap();
        let unified = crate::boundary::scan_unified_upgrader_data(
            &demo,
            &UnifiedScanRequest {
                include_agent_resource_audits: false,
                include_nuke_audits: false,
                extra_class_create_paths: ahash::AHashMap::new(),
                nuke_sig_fields: &[],
                ag2_wanted_fields: &[],
                wanted_game_events: &[],
                capture_raw_game_events: false,
                collect_usercmd_minima: true,
                drop_class_name: None,
                patch_fire_bullets_sound_type: false,
                track_userinfo_scrub: false,
                anim_timing_watch_path: None,
            },
        )
        .unwrap();
        let folded = unified.usercmd_scan.expect("folded usercmd scan populated");
        assert_eq!(folded.decode_failures, legacy.decode_failures);
        assert_eq!(folded.generation_count, legacy.generation_count);
        let mut f_w: Vec<_> = folded
            .qualified_witnesses
            .iter()
            .map(|w| (w.packet, w.entity, w.class_id, w.serial, w.full_wire14))
            .collect();
        let mut l_w: Vec<_> = legacy
            .qualified_witnesses
            .iter()
            .map(|w| (w.packet, w.entity, w.class_id, w.serial, w.full_wire14))
            .collect();
        f_w.sort_unstable();
        l_w.sort_unstable();
        assert_eq!(f_w, l_w);
    }

    #[cfg(feature = "fixture-tests")]
    #[test]
    fn compress_all_uncompressed_roundtrips() {
        let base = Path::new(env!("CARGO_MANIFEST_DIR"));
        let demo_path = [
            base.join("../src/demoparser_rust/src/parser/test_demo.dem"),
            base.join("../src/parser/test_demo.dem"),
        ]
        .into_iter()
        .find(|p| p.is_file())
        .expect("test_demo.dem present in workspace");
        let demo = fs::read(&demo_path).unwrap();
        let idx = DemoIndex::build(&demo).unwrap();
        let events = entity_events(&demo, &idx).unwrap();
        let pawn = events.iter().find(|e| e.class_name == "CCSPlayerPawn" && e.kind == "create").unwrap();
        let paths = crate::upgrader::schema::resolve_class_field_paths(&demo, "CCSPlayerPawn", &["m_iHealth"]).unwrap();
        let w = ScheduledFieldWrite {
            tick: pawn.tick,
            entity_id: pawn.entity,
            class_id: pawn.class_id,
            serial: pawn.serial,
            field_path: crate::SmallPath::from_slice(&paths["m_iHealth"]),
            value: ScheduledScalar::I32(77),
        };
        let (out_plain, _, _) = apply_scheduled_entity_writes_combined_with_opts(
            &demo,
            vec![w.clone()],
            Vec::new(),
            ScheduledWriteOptions {
                skip_verify_rebuilt: true,
                compress_rewritten: true,
                compress_all_uncompressed: false,
                parallel_single_clip: false,
            },
            Some(&events),
        )
        .unwrap();
        let (out_comp, ac, ao) = apply_scheduled_entity_writes_combined_with_opts(
            &demo,
            vec![w],
            Vec::new(),
            ScheduledWriteOptions {
                skip_verify_rebuilt: true,
                compress_rewritten: true,
                compress_all_uncompressed: true,
                parallel_single_clip: false,
            },
            Some(&events),
        )
        .unwrap();
        assert_eq!((ac, ao), (1, 0));
        assert!(out_comp.len() <= out_plain.len());
        let pidx = DemoIndex::build(&out_comp).unwrap();
        for c in pidx.structural_report() {
            assert!(c.passed, "structural check {}: {}", c.name, c.detail);
        }
        assert_eq!(event_rows(&out_comp).unwrap(), event_rows(&demo).unwrap());
    }

    #[cfg(feature = "fixture-tests")]
    #[test]
    fn strip_animation_frames_preserves_structure_and_events() {
        let base = Path::new(env!("CARGO_MANIFEST_DIR"));
        let demo_path = [
            base.join("../src/demoparser_rust/src/parser/test_demo.dem"),
            base.join("../src/parser/test_demo.dem"),
        ]
        .into_iter()
        .find(|p| p.is_file())
        .expect("test_demo.dem present in workspace");
        let demo = fs::read(&demo_path).unwrap();
        let frames_before = demo_frames(&demo).unwrap();
        let non_anim_count = frames_before
            .iter()
            .filter(|f| !crate::frame::is_animation(f.kind()))
            .count();
        let cap = frames_before
            .iter()
            .filter(|f| !crate::frame::is_animation(f.kind()))
            .map(|f| f.raw.len())
            .sum::<usize>()
            + 16;
        let stripped = rewrite_frames_with_capacity(&demo, cap, |f| {
            if crate::frame::is_animation(f.kind()) {
                Ok(Some(Vec::new()))
            } else {
                Ok(None)
            }
        })
        .unwrap();
        assert!(stripped.len() <= demo.len());
        let frames_after = demo_frames(&stripped).unwrap();
        assert_eq!(frames_after.len(), non_anim_count);
        assert!(frames_after.iter().all(|f| !crate::frame::is_animation(f.kind())));
        let idx = DemoIndex::build(&stripped).unwrap();
        for c in idx.structural_report() {
            assert!(c.passed, "structural check {}: {}", c.name, c.detail);
        }
        assert_eq!(event_rows(&stripped).unwrap(), event_rows(&demo).unwrap());
    }

    #[test]
    fn weapon_follower_and_gameplay_state_transitions() {
        use crate::ag2_synth::ActiveHoldEntry;
        use crate::boundary::{AuditedEntityField, CompactVal};

        let weapon_classes = vec!["CAK47".to_owned(), "CKnife".to_owned()];
        let mut vec_paths = BTreeMap::new();
        vec_paths.insert("CAK47".to_owned(), vec![4, 51]);
        vec_paths.insert("CKnife".to_owned(), vec![4, 51]);

        let mut asset_paths = HashMap::new();
        asset_paths.insert(
            "CAK47".to_owned(),
            [vec![80], vec![4, 16], vec![81], vec![4, 17]],
        );
        asset_paths.insert(
            "CKnife".to_owned(),
            [vec![80], vec![4, 16], vec![81], vec![4, 17]],
        );

        let mut alg_paths = HashMap::new();
        alg_paths.insert("CAK47".to_owned(), vec![4, 49]);
        alg_paths.insert("CKnife".to_owned(), vec![4, 49]);

        let mut mc_paths = HashMap::new();
        mc_paths.insert("CAK47".to_owned(), vec![4, 50]);
        mc_paths.insert("CKnife".to_owned(), vec![4, 50]);

        let schema = PreparedWeaponBodygroupSchema {
            vec_paths,
            asset_paths,
            alg_paths,
            mc_paths,
            attach_paths: HashMap::new(),
        };

        let mut anim_state_paths = HashMap::new();
        anim_state_paths.insert("CAK47".to_owned(), (vec![137], vec![138], None));
        anim_state_paths.insert("CKnife".to_owned(), (vec![135], vec![136], None));

        // AK47 (ent=100, ser=1) held at [0, 100]; Knife (ent=101, ser=2) held at [102, 150].
        // Note tick 101 is missing from ordinary_ticks (gap between 100 and 102).
        let active_holds = ActiveHoldsOutput {
            active_holds: vec![
                ActiveHoldEntry {
                    entity: 100,
                    serial: 1,
                    intervals: vec![[0, 100]],
                    weapon_name: None,
                },
                ActiveHoldEntry {
                    entity: 101,
                    serial: 2,
                    intervals: vec![[102, 150]],
                    weapon_name: None,
                },
            ],
            weapon_actions: Vec::new(),
            weapon_drops: Vec::new(),
            weapon_effects: Vec::new(),
        };

        let rec_events = vec![
            EntityEvent {
                tick: 0,
                entity: 100,
                class_id: 10,
                class_name: "CAK47".to_owned(),
                serial: 1,
                kind: "create",
                checkpoint: false,
                frame_ordinal: 1,
                frame_command: 7,
            },
            EntityEvent {
                tick: 0,
                entity: 101,
                class_id: 11,
                class_name: "CKnife".to_owned(),
                serial: 2,
                kind: "create",
                checkpoint: false,
                frame_ordinal: 1,
                frame_command: 7,
            },
        ];

        let mut create_snapshots = Vec::new();
        for (ent, cid, ser, vp_val) in [(100, 10u32, 1u32, "U32(1)"), (101, 11u32, 2u32, "U32(1)")]
        {
            create_snapshots.push(UnifiedCreateSnapshot {
                frame_index: 1,
                frame_command: 7,
                field: AuditedEntityField {
                    tick: 0,
                    entity_id: ent,
                    class_id: cid,
                    serial: ser,
                    field_path: vec![4, 51],
                    field_name: "m_nBodyGroupChoices".to_owned(),
                    schema_type: None,
                    value: vp_val.to_owned(),
                },
                compact: CompactVal::U32(1),
            });
        }

        // Tick 101 intentionally absent to verify sparse-tick deactivation lands on tick 102.
        let ordinary_ticks: BTreeSet<i32> = [0, 50, 100, 102, 150, 151].into_iter().collect();
        let calibration = BTreeMap::new();

        let (creates, ordinaries) = plan_weapon_bodygroups_writes_from_scan(
            &weapon_classes,
            &schema,
            &active_holds,
            &rec_events,
            &calibration,
            &create_snapshots,
            &ordinary_ticks,
            &anim_state_paths,
            640,
            None,
        )
        .unwrap();

        let find_u32 = |writes: &[ScheduledFieldWrite], tick: i32, ent: i32, path: &[i32]| {
            writes.iter().find_map(|w| {
                if w.tick == tick && w.entity_id == ent && w.field_path.as_slice() == path {
                    match w.value {
                        ScheduledScalar::U32(v) => Some(v),
                        _ => None,
                    }
                } else {
                    None
                }
            })
        };
        let find_i32 = |writes: &[ScheduledFieldWrite], tick: i32, ent: i32, path: &[i32]| {
            writes.iter().find_map(|w| {
                if w.tick == tick && w.entity_id == ent && w.field_path.as_slice() == path {
                    match w.value {
                        ScheduledScalar::I32(v) => Some(v),
                        _ => None,
                    }
                } else {
                    None
                }
            })
        };

        // At create tick 0: AK47 is active (alg=3, mc=1), Knife is inactive (alg=1, mc=0).
        assert_eq!(find_u32(&creates, 0, 100, &[4, 49]), Some(3));
        assert_eq!(find_i32(&creates, 0, 100, &[4, 50]), Some(1));
        assert_eq!(find_u32(&creates, 0, 101, &[4, 49]), Some(1));
        assert_eq!(find_i32(&creates, 0, 101, &[4, 50]), Some(0));

        // At switch tick 102 (after gap at 101): AK47 deactivates (alg=1, mc=0, state=10),
        // and Knife activates with DEPLOY (alg=3, mc=1, state=11).
        assert_eq!(find_u32(&ordinaries, 102, 100, &[4, 49]), Some(1));
        assert_eq!(find_i32(&ordinaries, 102, 100, &[4, 50]), Some(0));
        assert_eq!(find_u32(&ordinaries, 102, 100, &[137]), Some(10));

        assert_eq!(find_u32(&ordinaries, 102, 101, &[4, 49]), Some(3));
        assert_eq!(find_i32(&ordinaries, 102, 101, &[4, 50]), Some(1));
        assert_eq!(find_u32(&ordinaries, 102, 101, &[135]), Some(11));

        // Knife deactivates at tick 151.
        assert_eq!(find_u32(&ordinaries, 151, 101, &[4, 49]), Some(1));
        assert_eq!(find_i32(&ordinaries, 151, 101, &[4, 50]), Some(0));
        assert_eq!(find_u32(&ordinaries, 151, 101, &[135]), Some(10));
    }

    #[test]
    fn weapon_fire_reload_deploy_gameplay_states() {
        use crate::ag2_synth::{ActiveHoldEntry, WeaponActionEvent, WeaponActionKind};
        use crate::boundary::{AuditedEntityField, CompactVal};

        let weapon_classes = vec!["CAK47".to_owned(), "CKnife".to_owned()];
        let mut vec_paths = BTreeMap::new();
        vec_paths.insert("CAK47".to_owned(), vec![4, 51]);
        vec_paths.insert("CKnife".to_owned(), vec![4, 51]);

        let mut asset_paths = HashMap::new();
        asset_paths.insert(
            "CAK47".to_owned(),
            [vec![80], vec![4, 16], vec![81], vec![4, 17]],
        );
        asset_paths.insert(
            "CKnife".to_owned(),
            [vec![80], vec![4, 16], vec![81], vec![4, 17]],
        );

        let mut alg_paths = HashMap::new();
        alg_paths.insert("CAK47".to_owned(), vec![4, 49]);
        alg_paths.insert("CKnife".to_owned(), vec![4, 49]);

        let mut mc_paths = HashMap::new();
        mc_paths.insert("CAK47".to_owned(), vec![4, 50]);
        mc_paths.insert("CKnife".to_owned(), vec![4, 50]);

        let schema = PreparedWeaponBodygroupSchema {
            vec_paths,
            asset_paths,
            alg_paths,
            mc_paths,
            attach_paths: HashMap::new(),
        };

        let mut anim_state_paths = HashMap::new();
        anim_state_paths.insert("CAK47".to_owned(), (vec![137], vec![138], None));
        anim_state_paths.insert("CKnife".to_owned(), (vec![135], vec![136], None));

        // AK47 held [10, 300], Knife held [301, 340], AK47 held [341, 400].
        // Note: AK47 at 341..400 tests holster suppressing return-to-idle at 360 when unheld,
        // while [10, 300] tests deploy -> idle, consecutive shots + dedup, and reload -> idle.
        let active_holds = ActiveHoldsOutput {
            active_holds: vec![
                ActiveHoldEntry {
                    entity: 100,
                    serial: 1,
                    intervals: vec![[10, 300], [341, 350]],
                    weapon_name: None,
                },
                ActiveHoldEntry {
                    entity: 101,
                    serial: 2,
                    intervals: vec![[301, 340]],
                    weapon_name: None,
                },
            ],
            weapon_actions: vec![
                // Consecutive AK47 shots at 80, 81 (1-tick dup), 86, 120.
                WeaponActionEvent {
                    tick: 80,
                    entity: 100,
                    serial: 1,
                    kind: WeaponActionKind::Fire,
                },
                WeaponActionEvent {
                    tick: 81,
                    entity: 100,
                    serial: 1,
                    kind: WeaponActionKind::Fire,
                },
                WeaponActionEvent {
                    tick: 86,
                    entity: 100,
                    serial: 1,
                    kind: WeaponActionKind::Fire,
                },
                WeaponActionEvent {
                    tick: 120,
                    entity: 100,
                    serial: 1,
                    kind: WeaponActionKind::Fire,
                },
                // Reload at 200..260.
                WeaponActionEvent {
                    tick: 200,
                    entity: 100,
                    serial: 1,
                    kind: WeaponActionKind::ReloadStart,
                },
                WeaponActionEvent {
                    tick: 260,
                    entity: 100,
                    serial: 1,
                    kind: WeaponActionKind::ReloadEnd,
                },
                // Knife slash at 310.
                WeaponActionEvent {
                    tick: 310,
                    entity: 101,
                    serial: 2,
                    kind: WeaponActionKind::Fire,
                },
            ],
            weapon_drops: Vec::new(),
            weapon_effects: Vec::new(),
        };

        let rec_events = vec![
            EntityEvent {
                tick: 0,
                entity: 100,
                class_id: 10,
                class_name: "CAK47".to_owned(),
                serial: 1,
                kind: "create",
                checkpoint: false,
                frame_ordinal: 1,
                frame_command: 7,
            },
            EntityEvent {
                tick: 0,
                entity: 101,
                class_id: 11,
                class_name: "CKnife".to_owned(),
                serial: 2,
                kind: "create",
                checkpoint: false,
                frame_ordinal: 1,
                frame_command: 7,
            },
        ];

        let mut create_snapshots = Vec::new();
        for (ent, cid, ser) in [(100, 10u32, 1u32), (101, 11u32, 2u32)] {
            create_snapshots.push(UnifiedCreateSnapshot {
                frame_index: 1,
                frame_command: 7,
                field: AuditedEntityField {
                    tick: 0,
                    entity_id: ent,
                    class_id: cid,
                    serial: ser,
                    field_path: vec![4, 51],
                    field_name: "m_nBodyGroupChoices".to_owned(),
                    schema_type: None,
                    value: "U32(1)".to_owned(),
                },
                compact: CompactVal::U32(1),
            });
        }

        let ordinary_ticks: BTreeSet<i32> = (0..=420).collect();
        let calibration = BTreeMap::new();
        let clock_origin = 640;

        let (_creates, ordinaries) = plan_weapon_bodygroups_writes_from_scan(
            &weapon_classes,
            &schema,
            &active_holds,
            &rec_events,
            &calibration,
            &create_snapshots,
            &ordinary_ticks,
            &anim_state_paths,
            clock_origin,
            None,
        )
        .unwrap();

        let find_u32 = |tick: i32, ent: i32, path: &[i32]| {
            ordinaries.iter().find_map(|w| {
                if w.tick == tick && w.entity_id == ent && w.field_path.as_slice() == path {
                    match w.value {
                        ScheduledScalar::U32(v) => Some(v),
                        _ => None,
                    }
                } else {
                    None
                }
            })
        };
        let find_f32 = |tick: i32, ent: i32, path: &[i32]| {
            ordinaries.iter().find_map(|w| {
                if w.tick == tick && w.entity_id == ent && w.field_path.as_slice() == path {
                    match w.value {
                        ScheduledScalar::F32(v) => Some(v),
                        _ => None,
                    }
                } else {
                    None
                }
            })
        };

        // Deploy at tick 10 -> idle return at tick 10 + 54 = 64.
        assert_eq!(find_u32(10, 100, &[137]), Some(11));
        assert_eq!(find_u32(64, 100, &[137]), Some(50));

        // Consecutive shots at 80 and 86 both emit SHOOT_PRIMARY (100) with advancing timestamps;
        // 1-tick duplicate at 81 is suppressed.
        assert_eq!(find_u32(80, 100, &[137]), Some(100));
        assert_eq!(find_f32(80, 100, &[138]), Some((640 + 80) as f32 / 64.0));
        assert_eq!(find_u32(81, 100, &[137]), None);
        assert_eq!(find_u32(86, 100, &[137]), Some(100));
        assert_eq!(find_f32(86, 100, &[138]), Some((640 + 86) as f32 / 64.0));

        // Fire at 120 emits 100 and returns to 50 at 120 + 28 = 148.
        assert_eq!(find_u32(120, 100, &[137]), Some(100));
        assert_eq!(find_u32(148, 100, &[137]), Some(50));

        // Reload at 200 -> 800, reload end at 260 -> 50.
        assert_eq!(find_u32(200, 100, &[137]), Some(800));
        assert_eq!(find_u32(260, 100, &[137]), Some(50));

        // Holster AK47 at 301 -> 10; Knife deploy at 301 -> 11, slash at 310 -> 501,
        // return to idle at 338, holster at 341 -> 10.
        assert_eq!(find_u32(301, 100, &[137]), Some(10));
        assert_eq!(find_u32(301, 101, &[135]), Some(11));
        assert_eq!(find_u32(310, 101, &[135]), Some(501));
        assert_eq!(find_u32(338, 101, &[135]), Some(50));
        assert_eq!(find_u32(341, 101, &[135]), Some(10));

        // AK47 re-deployed at [341, 350] holsters at 351 -> 10, suppressing any idle return at 395.
        assert_eq!(find_u32(341, 100, &[137]), Some(11));
        assert_eq!(find_u32(351, 100, &[137]), Some(10));
        assert_eq!(find_u32(395, 100, &[137]), None);
    }

    #[test]
    fn weapon_gameplay_states_extended_timings_c4_grenade_silencer_inspect() {
        use crate::ag2_synth::{ActiveHoldEntry, WeaponActionEvent, WeaponActionKind};
        use crate::boundary::{AuditedEntityField, CompactVal};

        let pdir = Path::new(env!("CARGO_MANIFEST_DIR")).join("tools/upgrader/profiles");
        let profiles = SynthProfiles::load(&pdir).ok();

        let weapon_classes = vec![
            "CWeaponAWP".to_owned(),
            "CWeaponCZ75a".to_owned(),
            "CC4".to_owned(),
            "CSmokeGrenade".to_owned(),
            "CKnifeGG".to_owned(),
            "CWeaponM4A1Silencer".to_owned(),
            "CItem_Healthshot".to_owned(),
        ];
        let mut vec_paths = BTreeMap::new();
        let mut asset_paths = HashMap::new();
        let mut alg_paths = HashMap::new();
        let mut mc_paths = HashMap::new();
        let mut anim_state_paths = HashMap::new();
        for cls in &weapon_classes {
            vec_paths.insert(cls.clone(), vec![4, 51]);
            asset_paths.insert(cls.clone(), [vec![80], vec![4, 16], vec![81], vec![4, 17]]);
            alg_paths.insert(cls.clone(), vec![4, 49]);
            mc_paths.insert(cls.clone(), vec![4, 50]);
            anim_state_paths.insert(cls.clone(), (vec![137], vec![138], None));
        }
        let schema = PreparedWeaponBodygroupSchema {
            vec_paths,
            asset_paths,
            alg_paths,
            mc_paths,
            attach_paths: HashMap::new(),
        };

        let active_holds = ActiveHoldsOutput {
            active_holds: vec![
                ActiveHoldEntry {
                    entity: 100,
                    serial: 1,
                    intervals: vec![[10, 200]],
                    weapon_name: Some("weapon_awp".to_owned()),
                },
                ActiveHoldEntry {
                    entity: 101,
                    serial: 1,
                    intervals: vec![[201, 400]],
                    weapon_name: Some("weapon_cz75a".to_owned()),
                },
                ActiveHoldEntry {
                    entity: 102,
                    serial: 1,
                    intervals: vec![[401, 600]],
                    weapon_name: Some("weapon_c4".to_owned()),
                },
                ActiveHoldEntry {
                    entity: 103,
                    serial: 1,
                    intervals: vec![[601, 750]],
                    weapon_name: Some("weapon_smokegrenade".to_owned()),
                },
                ActiveHoldEntry {
                    entity: 104,
                    serial: 1,
                    intervals: vec![[751, 830]],
                    weapon_name: Some("weapon_knifegg".to_owned()),
                },
                ActiveHoldEntry {
                    entity: 105,
                    serial: 1,
                    intervals: vec![[831, 1050]],
                    weapon_name: Some("weapon_m4a1_silencer".to_owned()),
                },
                ActiveHoldEntry {
                    entity: 106,
                    serial: 1,
                    intervals: vec![[1051, 1250]],
                    weapon_name: Some("weapon_healthshot".to_owned()),
                },
            ],
            weapon_actions: vec![
                // AWP shot at 95 (1.60s = 102 ticks -> idle return at 197, NOT 123).
                WeaponActionEvent { tick: 95, entity: 100, serial: 1, kind: WeaponActionKind::Fire },
                // C4 plant start at 470, end at 560.
                WeaponActionEvent { tick: 470, entity: 102, serial: 1, kind: WeaponActionKind::C4PlantStart },
                WeaponActionEvent { tick: 560, entity: 102, serial: 1, kind: WeaponActionKind::C4PlantEnd },
                // Smoke pin pull at 670 (-> ready at 692), throw at 710.
                WeaponActionEvent { tick: 670, entity: 103, serial: 1, kind: WeaponActionKind::GrenadePinPull },
                WeaponActionEvent { tick: 710, entity: 103, serial: 1, kind: WeaponActionKind::Fire },
                // CKnifeGG secondary attack at 800 -> 503.
                WeaponActionEvent { tick: 800, entity: 104, serial: 1, kind: WeaponActionKind::FireSecondary },
                // M4A1-S inspect at 910..950, silencer remove at 960.
                WeaponActionEvent { tick: 910, entity: 105, serial: 1, kind: WeaponActionKind::InspectStart },
                WeaponActionEvent { tick: 940, entity: 105, serial: 1, kind: WeaponActionKind::InspectEnd },
                WeaponActionEvent { tick: 960, entity: 105, serial: 1, kind: WeaponActionKind::SilencerRemove },
                // Healthshot inject at 1120 -> 400 (returns at 1120 + 122 = 1242).
                WeaponActionEvent { tick: 1120, entity: 106, serial: 1, kind: WeaponActionKind::Fire },
            ],
            weapon_drops: Vec::new(),
            weapon_effects: Vec::new(),
        };

        let mut rec_events = Vec::new();
        let mut create_snapshots = Vec::new();
        for (i, cls) in weapon_classes.iter().enumerate() {
            let ent = 100 + i as i32;
            let cid = 10 + i as u32;
            rec_events.push(EntityEvent {
                tick: 0,
                entity: ent,
                class_id: cid,
                class_name: cls.clone(),
                serial: 1,
                kind: "create",
                checkpoint: false,
                frame_ordinal: 1,
                frame_command: 7,
            });
            create_snapshots.push(UnifiedCreateSnapshot {
                frame_index: 1,
                frame_command: 7,
                field: AuditedEntityField {
                    tick: 0,
                    entity_id: ent,
                    class_id: cid,
                    serial: 1,
                    field_path: vec![4, 51],
                    field_name: "m_nBodyGroupChoices".to_owned(),
                    schema_type: None,
                    value: "U32(1)".to_owned(),
                },
                compact: CompactVal::U32(1),
            });
        }

        let ordinary_ticks: BTreeSet<i32> = (0..=1300).collect();
        let (_creates, ordinaries) = plan_weapon_bodygroups_writes_from_scan(
            &weapon_classes,
            &schema,
            &active_holds,
            &rec_events,
            &BTreeMap::new(),
            &create_snapshots,
            &ordinary_ticks,
            &anim_state_paths,
            640,
            profiles.as_ref(),
        )
        .unwrap();

        let find_u32 = |tick: i32, ent: i32| {
            ordinaries.iter().find_map(|w| {
                if w.tick == tick && w.entity_id == ent && w.field_path.as_slice() == [137] {
                    match w.value {
                        ScheduledScalar::U32(v) => Some(v),
                        _ => None,
                    }
                } else {
                    None
                }
            })
        };

        // AWP deploy 81 ticks (10 + 81 = 91), shot at 95 returns at 197 (NOT 123).
        assert_eq!(find_u32(10, 100), Some(11));
        assert_eq!(find_u32(91, 100), Some(50));
        assert_eq!(find_u32(95, 100), Some(100));
        assert_eq!(find_u32(123, 100), None);
        assert_eq!(find_u32(197, 100), Some(50));

        // CZ75 deploy 117 ticks (201 + 117 = 318).
        assert_eq!(find_u32(201, 101), Some(11));
        assert_eq!(find_u32(255, 101), None);
        assert_eq!(find_u32(318, 101), Some(50));

        // C4 plant 300 -> 50.
        assert_eq!(find_u32(470, 102), Some(300));
        assert_eq!(find_u32(560, 102), Some(50));

        // Smoke pull pin (200) -> ready (201 at 692) -> throw (202 at 710).
        assert_eq!(find_u32(670, 103), Some(200));
        assert_eq!(find_u32(692, 103), Some(201));
        assert_eq!(find_u32(710, 103), Some(202));

        // CKnifeGG secondary slash (503).
        assert_eq!(find_u32(800, 104), Some(503));

        // M4A1-S inspect 1000 -> outro 1001 -> silencer remove 601.
        assert_eq!(find_u32(910, 105), Some(1000));
        assert_eq!(find_u32(940, 105), Some(1001));
        assert_eq!(find_u32(960, 105), Some(601));

        // Healthshot inject 400 -> 50 at 1120 + 122 = 1242.
        assert_eq!(find_u32(1120, 106), Some(400));
        assert_eq!(find_u32(1242, 106), Some(50));
    }

    #[test]
    fn weapon_dropped_deploy_tick_revolver_alt_shotgun_outro_and_knife_hits() {
        use crate::ag2_synth::{ActiveHoldEntry, WeaponActionEvent, WeaponActionKind};
        use crate::boundary::{AuditedEntityField, CompactVal};

        let weapon_classes = vec![
            "CWeaponXM1014".to_owned(),
            "CWeaponRevolver".to_owned(),
            "CKnife".to_owned(),
        ];
        let mut vec_paths = BTreeMap::new();
        let mut asset_paths = HashMap::new();
        let mut alg_paths = HashMap::new();
        let mut mc_paths = HashMap::new();
        let mut anim_state_paths = HashMap::new();
        for cls in &weapon_classes {
            vec_paths.insert(cls.clone(), vec![4, 51]);
            asset_paths.insert(cls.clone(), [vec![80], vec![4, 16], vec![81], vec![4, 17]]);
            alg_paths.insert(cls.clone(), vec![4, 49]);
            mc_paths.insert(cls.clone(), vec![4, 50]);
            anim_state_paths.insert(cls.clone(), (vec![137], vec![138], Some(vec![139])));
        }
        let schema = PreparedWeaponBodygroupSchema {
            vec_paths,
            asset_paths,
            alg_paths,
            mc_paths,
            attach_paths: HashMap::new(),
        };

        let active_holds = ActiveHoldsOutput {
            active_holds: vec![
                ActiveHoldEntry {
                    entity: 100,
                    serial: 1,
                    intervals: vec![[10, 150], [220, 300]],
                    weapon_name: Some("weapon_xm1014".to_owned()),
                },
                ActiveHoldEntry {
                    entity: 101,
                    serial: 1,
                    intervals: vec![[301, 400]],
                    weapon_name: Some("weapon_revolver".to_owned()),
                },
                ActiveHoldEntry {
                    entity: 102,
                    serial: 1,
                    intervals: vec![[401, 500]],
                    weapon_name: Some("weapon_knife".to_owned()),
                },
            ],
            weapon_actions: vec![
                // XM1014 reload -> end -> 801 outro -> 50 idle
                WeaponActionEvent { tick: 70, entity: 100, serial: 1, kind: WeaponActionKind::ReloadStart },
                WeaponActionEvent { tick: 100, entity: 100, serial: 1, kind: WeaponActionKind::ReloadEnd },
                // Revolver alt-fire -> 101
                WeaponActionEvent { tick: 370, entity: 101, serial: 1, kind: WeaponActionKind::FireSecondary },
                // Knife primary hit (500), secondary hit (502), backstab (505)
                WeaponActionEvent { tick: 460, entity: 102, serial: 1, kind: WeaponActionKind::KnifeHitPrimary },
                WeaponActionEvent { tick: 470, entity: 102, serial: 1, kind: WeaponActionKind::KnifeHitSecondary },
                WeaponActionEvent { tick: 480, entity: 102, serial: 1, kind: WeaponActionKind::KnifeBackstab },
            ],
            weapon_drops: vec![ActiveHoldEntry {
                entity: 100,
                serial: 1,
                intervals: vec![[151, 200]],
                weapon_name: Some("weapon_xm1014".to_owned()),
            }],
            weapon_effects: Vec::new(),
        };

        let mut rec_events = Vec::new();
        let mut create_snapshots = Vec::new();
        for (i, cls) in weapon_classes.iter().enumerate() {
            let ent = 100 + i as i32;
            let cid = 10 + i as u32;
            rec_events.push(EntityEvent {
                tick: 0,
                entity: ent,
                class_id: cid,
                class_name: cls.clone(),
                serial: 1,
                kind: "create",
                checkpoint: false,
                frame_ordinal: 1,
                frame_command: 7,
            });
            create_snapshots.push(UnifiedCreateSnapshot {
                frame_index: 1,
                frame_command: 7,
                field: AuditedEntityField {
                    tick: 0,
                    entity_id: ent,
                    class_id: cid,
                    serial: 1,
                    field_path: vec![4, 51],
                    field_name: "m_nBodyGroupChoices".to_owned(),
                    schema_type: None,
                    value: "U32(1)".to_owned(),
                },
                compact: CompactVal::U32(1),
            });
        }

        let ordinary_ticks: BTreeSet<i32> = (0..=520).collect();
        let (_creates, ordinaries) = plan_weapon_bodygroups_writes_from_scan(
            &weapon_classes,
            &schema,
            &active_holds,
            &rec_events,
            &BTreeMap::new(),
            &create_snapshots,
            &ordinary_ticks,
            &anim_state_paths,
            640,
            None,
        )
        .unwrap();

        let find_u32 = |tick: i32, ent: i32| {
            ordinaries.iter().find_map(|w| {
                if w.tick == tick && w.entity_id == ent && w.field_path.as_slice() == [137] {
                    match w.value {
                        ScheduledScalar::U32(v) => Some(v),
                        _ => None,
                    }
                } else {
                    None
                }
            })
        };
        let find_i32 = |tick: i32, ent: i32, path: &[i32]| {
            ordinaries.iter().find_map(|w| {
                if w.tick == tick && w.entity_id == ent && w.field_path.as_slice() == path {
                    match w.value {
                        ScheduledScalar::I32(v) => Some(v),
                        _ => None,
                    }
                } else {
                    None
                }
            })
        };

        // Deploy writes m_nDeployTick = 640 + 10 = 650.
        assert_eq!(find_u32(10, 100), Some(11));
        assert_eq!(find_i32(10, 100, &[139]), Some(650));
        // Shotgun reload -> reload outro (801) -> idle (50 after 32 ticks).
        assert_eq!(find_u32(70, 100), Some(800));
        assert_eq!(find_u32(100, 100), Some(801));
        assert_eq!(find_u32(132, 100), Some(50));
        // Drop at 151 -> DROPPED (1); pickup into holster at 201 -> HOLSTERED (10); re-deploy at 220.
        assert_eq!(find_u32(151, 100), Some(1));
        assert_eq!(find_u32(201, 100), Some(10));
        assert_eq!(find_u32(220, 100), Some(11));
        assert_eq!(find_i32(220, 100, &[139]), Some(860));
        // Revolver alt-fire -> 101.
        assert_eq!(find_u32(370, 101), Some(101));
        // Knife hit / backstab states -> 500, 502, 505.
        assert_eq!(find_u32(460, 102), Some(500));
        assert_eq!(find_u32(470, 102), Some(502));
        assert_eq!(find_u32(480, 102), Some(505));
    }

    #[cfg(feature = "fixture-tests")]
    #[test]
    fn upgrade_test_demo_remaps_checkpoint_hit_bones_and_drops_offscreen_panorama() {
        let base = std::path::Path::new(env!("CARGO_MANIFEST_DIR"));
        let demo_path = [
            base.join("../src/demoparser_rust/src/parser/test_demo.dem"),
            base.join("../src/parser/test_demo.dem"),
        ]
        .into_iter()
        .find(|p| p.is_file())
        .expect("test_demo.dem present in workspace");

        let unique = format!(
            "demowriter_upgrader_bone_drop_{}_{:?}",
            std::process::id(),
            std::thread::current().id()
        )
        .replace(['(', ')', ' '], "_");
        let out_dir = std::env::temp_dir().join(unique);
        let _ = fs::remove_dir_all(&out_dir);

        let ctx = UpgraderContext::load_embedded().expect("load embedded context");
        let cfg = UpgradeConfig {
            audit_only: false,
            skip_hash: true,
            timing_mode: "idle-only".to_owned(),
        };
        let receipt = upgrade_single(&demo_path, &out_dir, &ctx, &cfg);
        let upgraded = fs::read(out_dir.join("candidate.dem")).ok();
        let _ = fs::remove_dir_all(&out_dir);

        assert_eq!(receipt.status, "OFFLINE_VERIFIED_V1", "upgrade error: {:?}", receipt.error);
        let upgraded = upgraded.expect("candidate.dem written");
        let idx = DemoIndex::build(&upgraded).expect("index upgraded demo");

        let events = entity_events(&upgraded, &idx).expect("decode entity events");
        assert_eq!(
            events
                .iter()
                .filter(|e| e.class_name == "CInfoOffscreenPanoramaTexture")
                .count(),
            0,
            "upgraded demo must contain no CInfoOffscreenPanoramaTexture entity events"
        );

        let bone_writes = crate::boundary::field_writes_matching(
            &upgraded,
            &idx,
            -1,
            i32::MIN,
            i32::MAX,
            &["m_nForceBone", "m_nRagdollDamageBone"],
        )
        .expect("scan hit bone writes");
        assert!(!bone_writes.is_empty(), "expected hit bone writes in test_demo");
        for w in &bone_writes {
            if !w.name.starts_with("CCSPlayerPawn.") {
                continue;
            }
            if let Some(bone) = w
                .value
                .strip_prefix("I32(")
                .and_then(|s| s.strip_suffix(')'))
                .and_then(|s| s.parse::<i32>().ok())
            {
                assert!(
                    bone != 0 && !(23..=27).contains(&bone),
                    "un-remapped legacy hit bone {bone} remained at tick {} entity {} ({})",
                    w.tick,
                    w.entity,
                    w.name
                );
            }
        }
    }

    #[cfg(feature = "fixture-tests")]
    #[test]
    fn unified_scan_parallel_decode_matches_sequential() {
        let base = Path::new(env!("CARGO_MANIFEST_DIR"));
        let demo_path = [
            base.join("../src/demoparser_rust/src/parser/test_demo.dem"),
            base.join("../src/parser/test_demo.dem"),
        ]
        .into_iter()
        .find(|p| p.is_file())
        .expect("test_demo.dem present in workspace");
        let demo = fs::read(&demo_path).unwrap();
        let idx = crate::index::DemoIndex::build(&demo).unwrap();
        assert!(
            idx.frames.len() >= 1024,
            "expected >= 1024 frames in test_demo.dem to exercise parallel decode batching"
        );
        let builder = crate::boundary::BoundaryBuilder::new_schema_only(&demo).unwrap();
        let req = UnifiedScanRequest {
            include_agent_resource_audits: true,
            include_nuke_audits: true,
            extra_class_create_paths: ahash::AHashMap::new(),
            nuke_sig_fields: &["m_hModel"],
            ag2_wanted_fields: &[
                "m_hPlayerPawn",
                "m_iItemDefinitionIndex",
                "m_iState",
                "m_bInReload",
            ],
            wanted_game_events: &["round_start", "player_death"],
            capture_raw_game_events: true,
            collect_usercmd_minima: true,
            drop_class_name: Some("C_HostageCarryingProp"),
            patch_fire_bullets_sound_type: true,
            track_userinfo_scrub: true,
            anim_timing_watch_path: None,
        };

        let par_res = {
            let _guard = crate::BatchWorkerGuard::enter(false);
            crate::boundary::scan_unified_upgrader_data_using_builder(&demo, &idx, &builder, &req)
                .unwrap()
        };
        let seq_res = {
            let _guard = crate::BatchWorkerGuard::enter(true);
            crate::boundary::scan_unified_upgrader_data_using_builder(&demo, &idx, &builder, &req)
                .unwrap()
        };

        assert_eq!(par_res.events.len(), seq_res.events.len());
        assert_eq!(par_res.ag2_field_writes.len(), seq_res.ag2_field_writes.len());
        assert_eq!(par_res.create_snapshots.len(), seq_res.create_snapshots.len());
        assert_eq!(par_res.resource_writes.len(), seq_res.resource_writes.len());
        assert_eq!(par_res.raw_game_events.len(), seq_res.raw_game_events.len());
        assert_eq!(par_res.drop_class_ticks, seq_res.drop_class_ticks);
        assert_eq!(par_res.max_particle_index, seq_res.max_particle_index);
        assert_eq!(par_res.packet_scan.shots.len(), seq_res.packet_scan.shots.len());
        assert_eq!(par_res.packet_scan.net_ticks, seq_res.packet_scan.net_ticks);
        assert_eq!(
            par_res.has_legacy_userinfo_prefix,
            seq_res.has_legacy_userinfo_prefix
        );
    }

    #[test]
    fn batch_concurrency_bounds_large_demos_and_keeps_small_clips_wide() {
        let large = 400 * 1024 * 1024u64;
        let small = 1024 * 1024u64;

        assert_eq!(resolve_batch_concurrency(&[], 16), (1, false));
        assert_eq!(resolve_batch_concurrency(&[large], 16), (1, false));
        assert_eq!(resolve_batch_concurrency(&[large; 3], 1), (1, false));
        assert_eq!(resolve_batch_concurrency(&[large; 3], 16), (3, false));
        assert_eq!(resolve_batch_concurrency(&[large; 10], 16), (4, false));
        assert_eq!(resolve_batch_concurrency(&[large; 10], 4), (4, true));
        assert_eq!(resolve_batch_concurrency(&[small; 20], 16), (16, true));
        assert_eq!(resolve_batch_concurrency(&[small; 3], 16), (3, false));
    }

    #[test]
    fn ag2_passthrough_writes_zero_copy_single_hash_and_supports_in_place() {
        let mut demo = embedded::target_reference_dem().unwrap();
        let full_pkt = CDemoFullPacket {
            packet: Some(CDemoPacket {
                data: Some(Vec::new().into()),
                ..Default::default()
            }),
            ..Default::default()
        };
        demo.extend_from_slice(
            &encode_frame(u64::from(CMD_FULL_PACKET), 0, &full_pkt.encode_to_vec()).unwrap(),
        );
        demo.extend_from_slice(&encode_frame(u64::from(crate::frame::CMD_STOP), 0, &[]).unwrap());
        let sg_off = demo.len() as u32;
        demo.extend_from_slice(
            &encode_frame(u64::from(crate::frame::CMD_SPAWN_GROUPS), 0, &[]).unwrap(),
        );
        let fi_off = demo.len() as u32;
        demo.extend_from_slice(
            &encode_frame(u64::from(crate::frame::CMD_FILE_INFO), 0, &[]).unwrap(),
        );
        demo[8..12].copy_from_slice(&fi_off.to_le_bytes());
        demo[12..16].copy_from_slice(&sg_off.to_le_bytes());

        let expected_sha = sha256_upper(&demo);
        let tmp = tempfile::tempdir().unwrap();
        let src_path = tmp.path().join("src_14201.dem");
        let dst_path = tmp.path().join("nested/dst_14201.dem");
        fs::write(&src_path, &demo).unwrap();

        let ctx = UpgraderContext::load_embedded().unwrap();
        let meta =
            upgrade_demo_to_path_with_progress(&src_path, &dst_path, &ctx, false, true, |_| {})
                .unwrap();
        assert_eq!(meta.mode, "ag2_native_passthrough");
        assert_eq!(meta.source.sha256, expected_sha);
        assert_eq!(meta.output.as_ref().unwrap().sha256, expected_sha);
        assert_eq!(fs::read(&dst_path).unwrap(), demo);

        // In-place passthrough must release source mmap before persisting over `src_path`.
        let meta_in_place =
            upgrade_demo_to_path_with_progress(&src_path, &src_path, &ctx, false, true, |_| {})
                .unwrap();
        assert_eq!(meta_in_place.mode, "ag2_native_passthrough");
        assert_eq!(meta_in_place.source.sha256, expected_sha);
        assert_eq!(meta_in_place.output.as_ref().unwrap().sha256, expected_sha);
        assert_eq!(fs::read(&src_path).unwrap(), demo);

        // Audit-only without hashing leaves no output file and emits empty hashes.
        let audit_target = tmp.path().join("should_not_exist.dem");
        let meta_audit =
            upgrade_demo_to_path_with_progress(&src_path, &audit_target, &ctx, true, false, |_| {})
                .unwrap();
        assert!(!audit_target.exists());
        assert!(meta_audit.source.sha256.is_empty());
        assert!(meta_audit.output.as_ref().unwrap().sha256.is_empty());

        // Invalid input falls back cleanly to a FAILED receipt without up-front header reads.
        let bad_path = tmp.path().join("bad.dem");
        let bad_out = tmp.path().join("bad_out");
        fs::write(&bad_path, b"not_a_demo").unwrap();
        let bad_receipt = upgrade_single(
            &bad_path,
            &bad_out,
            &ctx,
            &UpgradeConfig {
                audit_only: true,
                skip_hash: true,
                timing_mode: "idle-only".to_owned(),
            },
        );
        assert_eq!(bad_receipt.status, "FAILED");
        assert_eq!(bad_receipt.source.bytes, 10);
        assert_eq!(bad_receipt.source_protocol, 0);
    }
}
