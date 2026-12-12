//! Self-contained CS2 context-65539 AG2 Pose + Lower-Body Yaw Synthesizer.
//!
//! Reads pawn, weapon, controller kinematics and game events directly from a receiver demo
//! (without external donor demos) and synthesizes context-65539 `CNmTaskSystem` pose recipes
//! and native lower-body `m_angRotation` updates across all `CCSPlayerPawn` lifetimes.

use crate::boundary::{
    entity_events, field_writes_matching, ordered_entity_lifecycle_data, Ag2FieldKind,
    CompactFieldWrite, CompactVal, EntityEvent, SmallPath,
};
use crate::frame::{CMD_CLASS_INFO, CMD_PACKET, CMD_SEND_TABLES};
use crate::index::DemoIndex;
use crate::suppress::{frame_payload, scan_packets_clocks_events_shots};
use crate::upgrader::effects::{remap_legacy_hit_bone, WeaponEffectEvent, WeaponEffectKind};
use crate::{
    apply_scheduled_entity_writes_combined, audit_restore_entity_fields, EntityFieldAuditQuery,
    ScheduledFieldWrite, ScheduledScalar,
};
use ahash::AHashMap;
use anyhow::{bail, ensure, Context, Result};
use csgoproto::{CDemoClassInfo, CDemoSendTables, CsvcMsgFlattenedSerializer};
use parser::first_pass::read_bits::Bitreader as DemoBitreader;
use prost::Message;
use rayon::prelude::*;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::fs;
use std::path::Path;

pub const RECIPE_VERSION_65539: i32 = 65539;
pub const ANIMATION_ALGORITHM_AG2: u32 = 2;
pub const GRAPH_RESOURCE_ID_DEFAULT: u64 = 0x87CE_5FF4_3C25_BA7D;
pub const INVALID_EHANDLE: u32 = 0x00FF_FFFF;
pub const RECIPE_PAYLOAD_BYTES: usize = 96;
pub const MAX_RECIPE_SLOTS: usize = 32;
pub const SERVER_TICK_INTERVAL: f32 = 1.0 / 64.0;

pub const TASK_CACHE_STORE: u8 = 0;
pub const TASK_SAMPLE: u8 = 1;
pub const TASK_ZERO_POSE: u8 = 3;
pub const TASK_SNAP_WEAPON: u8 = 5;
pub const TASK_CACHE_LOAD: u8 = 6;
pub const TASK_BLEND_UNMASKED: u8 = 7;
pub const TASK_BLEND: u8 = 8;
pub const TASK_BLEND_OVERLAY: u8 = 10;
pub const TASK_13: u8 = 13;
pub const TASK_AIM_CS: u8 = 14;

// ============================================================================
// 1. Context-65539 CNmTaskSystem Bit Codec
// ============================================================================

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct RecipeContext {
    pub recipe_version: i32,
    pub resource_index_bits: u8,
    pub mask_index_bits: u8,
    pub resource_count: u16,
    pub mask_count: u16,
}

impl Default for RecipeContext {
    fn default() -> Self {
        Self {
            recipe_version: RECIPE_VERSION_65539,
            resource_index_bits: 11,
            mask_index_bits: 4,
            resource_count: 1041,
            mask_count: 12,
        }
    }
}

impl RecipeContext {
    #[inline]
    pub fn high(&self) -> u16 {
        ((self.recipe_version >> 16) & 0xFFFF) as u16
    }

    pub fn validate(&self) -> Result<()> {
        ensure!(
            matches!(self.recipe_version, 2 | 65538 | 65539),
            "unsupported serialize pose recipe version {}",
            self.recipe_version
        );
        ensure!(
            (1..=16).contains(&self.resource_index_bits)
                && (1..=16).contains(&self.mask_index_bits),
            "invalid context bit widths"
        );
        ensure!(
            self.resource_count > 0
                && (self.resource_count as u32) < (1u32 << self.resource_index_bits),
            "resource_count {} out of bounds for {} bits",
            self.resource_count,
            self.resource_index_bits
        );
        ensure!(
            self.mask_count > 0 && (self.mask_count as u32) < (1u32 << self.mask_index_bits),
            "mask_count {} out of bounds for {} bits",
            self.mask_count,
            self.mask_index_bits
        );
        Ok(())
    }
}

pub fn task_dependency_count(kind: u8) -> Result<usize> {
    match kind {
        TASK_CACHE_STORE => Ok(1),
        TASK_SAMPLE | TASK_ZERO_POSE | TASK_CACHE_LOAD | TASK_13 => Ok(0),
        TASK_SNAP_WEAPON | TASK_AIM_CS => Ok(1),
        TASK_BLEND_UNMASKED | TASK_BLEND | TASK_BLEND_OVERLAY => Ok(2),
        _ => bail!("unsupported CNmTaskSystem task type {kind}"),
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct TopologyTask {
    pub type_id: u8,
    pub dependencies: Vec<u8>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum MaskOp {
    Named { mask_index: u8 },
    Constant { weight_raw8: u8 },
    Lerp { op0: u8, op1: u8, weight_raw8: u8 },
    Scale { op0: u8, weight_raw8: u8 },
    Combine { op0: u8, op1: u8 },
}

#[derive(Clone, Debug, PartialEq, Eq, Default)]
pub struct AimCsPayload {
    pub member74_raw16: u16,
    pub member78_raw16: u16,
    pub member80_raw8: u8,
    pub member84_raw8: u8,
    pub member88_raw8: u8,
    pub member7c_raw8: u8,
    pub member97_raw3: u8,
    pub member98_raw5: u8,
    pub member8c_raw8: u8,
    pub member90_raw8: u8,
    pub member95_raw3: u8,
    pub member96_raw5: u8,
    pub member70_raw6: u8,
    pub member94_raw1: u8,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum TaskPayload {
    CachedPose { cache_id_raw6: u8 },
    Sample { resource_index: u16, normalized_time_raw16: u16 },
    Blend { weight_raw8: u8, mask: Option<smallvec::SmallVec<[MaskOp; 2]>> },
    AimCs(AimCsPayload),
    SnapWeapon { raw2: u8 },
    Empty,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct RecipeTask {
    pub type_id: u8,
    pub dependencies: smallvec::SmallVec<[u8; 4]>,
    pub payload: TaskPayload,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct RecipeStream {
    pub header: u32,
    pub tasks: Vec<RecipeTask>,
    pub consumed_payload_bits: usize,
}

struct LsbBitReader<'a> {
    data: &'a [u8],
    bit_pos: usize,
}

impl<'a> LsbBitReader<'a> {
    fn new(data: &'a [u8]) -> Self {
        Self { data, bit_pos: 0 }
    }

    fn take(&mut self, width: u8) -> Result<u32> {
        ensure!(width <= 32, "bit width {width} > 32");
        let needed = self.bit_pos + usize::from(width);
        ensure!(
            needed <= self.data.len() * 8,
            "truncated recipe bit stream at bit {} (need {}, have {})",
            self.bit_pos,
            width,
            self.data.len() * 8
        );
        let mut out = 0u32;
        for i in 0..usize::from(width) {
            let bit = (self.data[(self.bit_pos + i) >> 3] >> ((self.bit_pos + i) & 7)) & 1;
            out |= u32::from(bit) << i;
        }
        self.bit_pos = needed;
        Ok(out)
    }

    fn remaining_bits(&self) -> usize {
        self.data.len() * 8 - self.bit_pos
    }
}

struct LsbBitWriter<'a> {
    bytes: &'a mut Vec<u8>,
    bit_pos: usize,
}

impl<'a> LsbBitWriter<'a> {
    fn new(bytes: &'a mut Vec<u8>) -> Self {
        bytes.clear();
        Self { bytes, bit_pos: 0 }
    }

    #[inline]
    fn put(&mut self, value: u32, width: u8) -> Result<()> {
        ensure!(width <= 32, "bit width {width} > 32");
        if width < 32 {
            ensure!(
                value < (1u32 << width),
                "value {value} exceeds {width}-bit range"
            );
        }
        let needed_bytes = (self.bit_pos + usize::from(width) + 7) >> 3;
        if self.bytes.len() < needed_bytes {
            self.bytes.resize(needed_bytes, 0);
        }
        for i in 0..usize::from(width) {
            if ((value >> i) & 1) != 0 {
                let p = self.bit_pos + i;
                self.bytes[p >> 3] |= 1u8 << (p & 7);
            }
        }
        self.bit_pos += usize::from(width);
        Ok(())
    }

    fn pad_to_min_bytes(&mut self, min_bytes: usize) {
        if self.bytes.len() < min_bytes {
            self.bytes.resize(min_bytes, 0);
        }
    }
}

#[inline]
fn bit_length_u32(v: u32) -> u8 {
    if v == 0 {
        0
    } else {
        (32 - v.leading_zeros()) as u8
    }
}

fn encode_topology_iter<'a, I>(count_usize: usize, items: I, out: &mut Vec<u8>) -> Result<()>
where
    I: Iterator<Item = (u8, &'a [u8])>,
{
    ensure!(count_usize > 0, "recipe task list cannot be empty");
    let count = u32::try_from(count_usize)?;
    let count_bits = bit_length_u32(count).max(1);
    ensure!((1..=6).contains(&count_bits), "task count {count} exceeds 6-bit width");

    let mut w = LsbBitWriter::new(out);
    w.put(u32::from(count_bits), 4)?;
    w.put(count, count_bits)?;
    for (idx, (type_id, dependencies)) in items.enumerate() {
        let expected_deps = task_dependency_count(type_id)?;
        ensure!(
            dependencies.len() == expected_deps,
            "task {idx} (type {}) expects {} dependencies, got {}",
            type_id,
            expected_deps,
            dependencies.len()
        );
        w.put(u32::from(type_id), 5)?;
        for &dep in dependencies {
            ensure!(
                usize::from(dep) < idx,
                "task {idx} dependency {dep} must precede consumer"
            );
            w.put(u32::from(dep), count_bits)?;
        }
    }
    w.pad_to_min_bytes(0);
    Ok(())
}

pub fn encode_topology(tasks: &[TopologyTask]) -> Result<Vec<u8>> {
    let mut out = Vec::new();
    encode_topology_iter(
        tasks.len(),
        tasks.iter().map(|t| (t.type_id, t.dependencies.as_slice())),
        &mut out,
    )?;
    Ok(out)
}

pub fn decode_topology(topology: &[u8]) -> Result<(u8, Vec<TopologyTask>)> {
    let mut r = LsbBitReader::new(topology);
    let count_bits = r.take(4)? as u8;
    ensure!(
        (1..=6).contains(&count_bits),
        "topology count_bits {count_bits} outside 1..=6"
    );
    let count = r.take(count_bits)? as usize;
    ensure!(count > 0, "topology task_count cannot be 0");

    let mut tasks = Vec::with_capacity(count);
    for i in 0..count {
        let type_id = r.take(5)? as u8;
        let dep_count = task_dependency_count(type_id)?;
        let mut dependencies = Vec::with_capacity(dep_count);
        for _ in 0..dep_count {
            let dep = r.take(count_bits)? as usize;
            ensure!(dep < i, "topology task {i} dependency {dep} >= {i}");
            dependencies.push(dep as u8);
        }
        tasks.push(TopologyTask {
            type_id,
            dependencies,
        });
    }
    ensure!(
        r.remaining_bits() < 8,
        "unexpected whole-byte topology suffix ({} remaining bits)",
        r.remaining_bits()
    );
    Ok((count_bits, tasks))
}

pub fn encode_payload(
    header: u32,
    tasks: &[RecipeTask],
    ctx: &RecipeContext,
    min_bytes: usize,
) -> Result<(Vec<u8>, usize)> {
    let mut bytes = Vec::with_capacity(min_bytes.max(16));
    let consumed_bits = encode_payload_into(header, tasks, ctx, min_bytes, &mut bytes)?;
    Ok((bytes, consumed_bits))
}

fn encode_payload_into(
    header: u32,
    tasks: &[RecipeTask],
    ctx: &RecipeContext,
    min_bytes: usize,
    out: &mut Vec<u8>,
) -> Result<usize> {
    ctx.validate()?;
    let mut w = LsbBitWriter::new(out);
    w.put(header, 32)?;
    let high = ctx.high();

    for (idx, task) in tasks.iter().enumerate() {
        let expected_deps = task_dependency_count(task.type_id)?;
        ensure!(
            task.dependencies.len() == expected_deps,
            "task {idx} dependency count mismatch"
        );
        match (task.type_id, &task.payload) {
            (TASK_CACHE_STORE | TASK_CACHE_LOAD, TaskPayload::CachedPose { cache_id_raw6 }) => {
                w.put(u32::from(*cache_id_raw6), 6)?;
            }
            (
                TASK_SAMPLE,
                TaskPayload::Sample {
                    resource_index,
                    normalized_time_raw16,
                },
            ) => {
                ensure!(
                    *resource_index < ctx.resource_count,
                    "sample resource index {} >= {}",
                    resource_index,
                    ctx.resource_count
                );
                w.put(u32::from(*resource_index), ctx.resource_index_bits)?;
                w.put(u32::from(*normalized_time_raw16), 16)?;
            }
            (
                TASK_BLEND_UNMASKED | TASK_BLEND | TASK_BLEND_OVERLAY,
                TaskPayload::Blend { weight_raw8, mask },
            ) => {
                w.put(u32::from(*weight_raw8), 8)?;
                match mask {
                    None => w.put(0, 1)?,
                    Some(ops) => {
                        ensure!(!ops.is_empty() && ops.len() < 32, "invalid mask op count {}", ops.len());
                        w.put(1, 1)?;
                        w.put(ops.len() as u32, 5)?;
                        let op_width = bit_length_u32(ops.len() as u32);
                        for op in ops {
                            match op {
                                MaskOp::Named { mask_index } => {
                                    ensure!(
                                        u16::from(*mask_index) < ctx.mask_count,
                                        "mask index {} >= {}",
                                        mask_index,
                                        ctx.mask_count
                                    );
                                    w.put(0, 3)?;
                                    w.put(u32::from(*mask_index), ctx.mask_index_bits)?;
                                }
                                MaskOp::Constant { weight_raw8 } => {
                                    w.put(1, 3)?;
                                    w.put(u32::from(*weight_raw8), 8)?;
                                }
                                MaskOp::Lerp {
                                    op0,
                                    op1,
                                    weight_raw8,
                                } => {
                                    w.put(2, 3)?;
                                    w.put(u32::from(*op0), op_width)?;
                                    w.put(u32::from(*op1), op_width)?;
                                    w.put(u32::from(*weight_raw8), 8)?;
                                }
                                MaskOp::Scale { op0, weight_raw8 } => {
                                    w.put(3, 3)?;
                                    w.put(u32::from(*op0), op_width)?;
                                    w.put(u32::from(*weight_raw8), 8)?;
                                }
                                MaskOp::Combine { op0, op1 } => {
                                    w.put(4, 3)?;
                                    w.put(u32::from(*op0), op_width)?;
                                    w.put(u32::from(*op1), op_width)?;
                                }
                            }
                        }
                    }
                }
            }
            (TASK_AIM_CS, TaskPayload::AimCs(aim)) => {
                w.put(u32::from(aim.member74_raw16), 16)?;
                w.put(u32::from(aim.member78_raw16), 16)?;
                w.put(u32::from(aim.member80_raw8), 8)?;
                w.put(u32::from(aim.member84_raw8), 8)?;
                w.put(u32::from(aim.member88_raw8), 8)?;
                w.put(u32::from(aim.member7c_raw8), 8)?;
                w.put(u32::from(aim.member97_raw3), 3)?;
                w.put(u32::from(aim.member98_raw5), 5)?;
                if high == 1 {
                    w.put(u32::from(aim.member8c_raw8), 8)?;
                    w.put(u32::from(aim.member90_raw8), 8)?;
                    w.put(u32::from(aim.member95_raw3), 3)?;
                    w.put(u32::from(aim.member96_raw5), 5)?;
                    w.put(u32::from(aim.member70_raw6), 6)?;
                    w.put(u32::from(aim.member94_raw1), 1)?;
                }
            }
            (TASK_SNAP_WEAPON, TaskPayload::SnapWeapon { raw2 }) => {
                w.put(u32::from(*raw2), 2)?;
            }
            (TASK_ZERO_POSE | TASK_13, TaskPayload::Empty) => {}
            _ => bail!("task {idx} type {} does not match payload variant", task.type_id),
        }
    }

    let consumed_bits = w.bit_pos;
    w.pad_to_min_bytes(min_bytes);
    Ok(consumed_bits)
}

fn encode_recipe_into(
    header: u32,
    tasks: &[RecipeTask],
    ctx: &RecipeContext,
    min_payload_bytes: usize,
    top_out: &mut Vec<u8>,
    pay_out: &mut Vec<u8>,
) -> Result<()> {
    encode_topology_iter(
        tasks.len(),
        tasks.iter().map(|t| (t.type_id, t.dependencies.as_slice())),
        top_out,
    )?;
    encode_payload_into(header, tasks, ctx, min_payload_bytes, pay_out)?;
    Ok(())
}

pub fn encode_recipe(
    header: u32,
    tasks: &[RecipeTask],
    ctx: &RecipeContext,
    min_payload_bytes: usize,
) -> Result<(Vec<u8>, Vec<u8>)> {
    let mut top = Vec::with_capacity(16);
    let mut pay = Vec::with_capacity(min_payload_bytes.max(16));
    encode_recipe_into(header, tasks, ctx, min_payload_bytes, &mut top, &mut pay)?;
    Ok((top, pay))
}

pub fn decode_recipe(topology: &[u8], payload: &[u8], ctx: &RecipeContext) -> Result<RecipeStream> {
    ctx.validate()?;
    let (_count_bits, topo_tasks) = decode_topology(topology)?;
    let mut p = LsbBitReader::new(payload);
    let header = p.take(32)?;
    let high = ctx.high();

    let mut tasks = Vec::with_capacity(topo_tasks.len());
    for topo in topo_tasks {
        let payload = match topo.type_id {
            TASK_CACHE_STORE | TASK_CACHE_LOAD => TaskPayload::CachedPose {
                cache_id_raw6: p.take(6)? as u8,
            },
            TASK_SAMPLE => {
                let resource_index = p.take(ctx.resource_index_bits)? as u16;
                ensure!(
                    resource_index < ctx.resource_count,
                    "sample resource index {} >= {}",
                    resource_index,
                    ctx.resource_count
                );
                let normalized_time_raw16 = p.take(16)? as u16;
                TaskPayload::Sample {
                    resource_index,
                    normalized_time_raw16,
                }
            }
            TASK_BLEND_UNMASKED | TASK_BLEND | TASK_BLEND_OVERLAY => {
                let weight_raw8 = p.take(8)? as u8;
                let has_mask = p.take(1)? != 0;
                let mask = if !has_mask {
                    None
                } else {
                    let n = p.take(5)? as usize;
                    ensure!(n > 0, "blend mask count cannot be 0");
                    let width = bit_length_u32(n as u32);
                    let mut ops = smallvec::SmallVec::with_capacity(n);
                    for _ in 0..n {
                        let op = p.take(3)?;
                        match op {
                            0 => {
                                let mask_index = p.take(ctx.mask_index_bits)? as u8;
                                ensure!(
                                    u16::from(mask_index) < ctx.mask_count,
                                    "mask index {} >= {}",
                                    mask_index,
                                    ctx.mask_count
                                );
                                ops.push(MaskOp::Named { mask_index });
                            }
                            1 => ops.push(MaskOp::Constant {
                                weight_raw8: p.take(8)? as u8,
                            }),
                            2 => ops.push(MaskOp::Lerp {
                                op0: p.take(width)? as u8,
                                op1: p.take(width)? as u8,
                                weight_raw8: p.take(8)? as u8,
                            }),
                            3 => ops.push(MaskOp::Scale {
                                op0: p.take(width)? as u8,
                                weight_raw8: p.take(8)? as u8,
                            }),
                            4 => ops.push(MaskOp::Combine {
                                op0: p.take(width)? as u8,
                                op1: p.take(width)? as u8,
                            }),
                            _ => bail!("unsupported mask op {op}"),
                        }
                    }
                    Some(ops)
                };
                TaskPayload::Blend {
                    weight_raw8,
                    mask: mask.map(Into::into),
                }
            }
            TASK_AIM_CS => {
                let member74_raw16 = p.take(16)? as u16;
                let member78_raw16 = p.take(16)? as u16;
                let member80_raw8 = p.take(8)? as u8;
                let member84_raw8 = p.take(8)? as u8;
                let member88_raw8 = p.take(8)? as u8;
                let member7c_raw8 = p.take(8)? as u8;
                let member97_raw3 = p.take(3)? as u8;
                let member98_raw5 = p.take(5)? as u8;
                let (
                    member8c_raw8,
                    member90_raw8,
                    member95_raw3,
                    member96_raw5,
                    member70_raw6,
                    member94_raw1,
                ) = if high == 1 {
                    (
                        p.take(8)? as u8,
                        p.take(8)? as u8,
                        p.take(3)? as u8,
                        p.take(5)? as u8,
                        p.take(6)? as u8,
                        p.take(1)? as u8,
                    )
                } else {
                    (0, 0, 0, 0, 0, 0)
                };
                TaskPayload::AimCs(AimCsPayload {
                    member74_raw16,
                    member78_raw16,
                    member80_raw8,
                    member84_raw8,
                    member88_raw8,
                    member7c_raw8,
                    member97_raw3,
                    member98_raw5,
                    member8c_raw8,
                    member90_raw8,
                    member95_raw3,
                    member96_raw5,
                    member70_raw6,
                    member94_raw1,
                })
            }
            TASK_SNAP_WEAPON => TaskPayload::SnapWeapon {
                raw2: p.take(2)? as u8,
            },
            TASK_ZERO_POSE | TASK_13 => TaskPayload::Empty,
            _ => bail!("unsupported task type {}", topo.type_id),
        };
        tasks.push(RecipeTask {
            type_id: topo.type_id,
            dependencies: smallvec::SmallVec::from_vec(topo.dependencies),
            payload,
        });
    }

    Ok(RecipeStream {
        header,
        tasks,
        consumed_payload_bits: p.bit_pos,
    })
}

// ============================================================================
// 2. Profiles, Clip Tables, and Blend2D Triangulations
// ============================================================================

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum LocomotionBank {
    Knife,
    Pistol,
    Rifle,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct AimWeaponCtx {
    pub category: u8,
    pub wpn_type: u8,
}

#[derive(Clone, Copy, Debug, Serialize, Deserialize)]
struct WeaponClipMeta {
    draw_dur: f32,
    draw_ending_frac: f32,
    reload_dur: f32,
    reload_ending_frac: f32,
    shoot_dur: f32,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
struct WeaponClips {
    idle: u16,
    idle_crouch: u16,
    draw: u16,
    draw_crouch: u16,
    draw2: Option<u16>,
    draw2_crouch: Option<u16>,
    reload: Option<u16>,
    reload_crouch: Option<u16>,
    reload_silent: Option<u16>,
    reload_crouch_silent: Option<u16>,
    reload2: Option<u16>,
    reload2_crouch: Option<u16>,
    reload2_empty: Option<u16>,
    reload2_empty_crouch: Option<u16>,
    shoot: Option<u16>,
    shoot_alt: Option<u16>,
    shoot_crouch: Option<u16>,
    shoot_backstab: Option<u16>,
    shoot_backstab_crouch: Option<u16>,
    pullpin: Option<u16>,
    pullpin_crouch: Option<u16>,
    silencer_attach: Option<u16>,
    silencer_detach: Option<u16>,
    meta: WeaponClipMeta,
    aim_ctx: AimWeaponCtx,
    bank: LocomotionBank,
}

#[derive(Clone, Copy, Debug, Serialize, Deserialize)]
struct LocomotionClips {
    idle: u16,
    idle_crouch: u16,
    walk: [u16; 8],
    run: [u16; 8],
    crouch: [u16; 8],
    planted_start: [u16; 8],
    planted_rev_run: [[u16; 2]; 4],
    planted_rev_walk: [[u16; 2]; 4],
    planted_rev_slow: [[u16; 2]; 4],
    planted_fast_twitch: Option<u16>,
    planted_fast_twitch_walk: Option<u16>,
    jump_stand: u16,
    jump_nesw: [u16; 4],
    inair_stand: u16,
    inair_nesw: [u16; 4],
    jump_crouch_stand: u16,
    jump_crouch_nesw: [u16; 4],
    inair_crouch_stand: u16,
    inair_crouch_nesw: [u16; 4],
    ladder_fast: u16,
    ladder_crouch: u16,
    ladder_back_fast: u16,
    ladder_back_crouch: u16,
    jump_add_start: u16,
    jump_add_land: u16,
    jump_add_crouch_start: u16,
    jump_add_crouch_land: u16,
    defuse_enter: u16,
    defuse_loop: u16,
    defuse_crouch_enter: u16,
    defuse_crouch_loop: u16,
    turn_left_45: u16,
    turn_right_45: u16,
    turn_left_45_crouch: u16,
    turn_right_45_crouch: u16,
    flinch_head: u16,
    flinch_chest: u16,
    flinch_stomach: u16,
    flinch_arm_left: u16,
    flinch_arm_right: u16,
    flinch_leg_left: u16,
    flinch_leg_right: u16,
    flinch_molotov: u16,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct AgentMeshGroupEntry {
    pub path: String,
    pub legacy_path: String,
    pub resource_id: u64,
    pub legacy_resource_id: u64,
    pub has_defuser_group: bool,
    pub default_mask: u64,
    pub defuser_mask: u64,
    pub default_choices: Vec<i32>,
    pub defuser_choices: Vec<i32>,
}

#[derive(Deserialize)]
struct AgentMeshGroupsJson {
    schema: String,
    entries: Vec<AgentMeshGroupEntry>,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
#[serde(from = "Vec<AgentMeshGroupEntry>", into = "Vec<AgentMeshGroupEntry>")]
pub struct AgentMeshGroupTable {
    by_id: HashMap<u64, usize>,
    entries: Vec<AgentMeshGroupEntry>,
}

impl From<Vec<AgentMeshGroupEntry>> for AgentMeshGroupTable {
    fn from(entries: Vec<AgentMeshGroupEntry>) -> Self {
        let mut by_id = HashMap::with_capacity(entries.len() * 2);
        for (i, e) in entries.iter().enumerate() {
            by_id.insert(e.resource_id, i);
            by_id.insert(e.legacy_resource_id, i);
        }
        Self { by_id, entries }
    }
}

impl From<AgentMeshGroupTable> for Vec<AgentMeshGroupEntry> {
    fn from(table: AgentMeshGroupTable) -> Self {
        table.entries
    }
}

impl AgentMeshGroupTable {
    pub fn empty() -> Self {
        Self::default()
    }

    pub fn from_json_slice(bytes: &[u8]) -> Result<Self> {
        let doc: AgentMeshGroupsJson = serde_json::from_slice(bytes)?;
        ensure!(
            doc.schema == "agent-mesh-groups-14200.v1",
            "unexpected agent mesh groups schema {}",
            doc.schema
        );
        Ok(Self::from(doc.entries))
    }

    #[inline]
    pub fn lookup(&self, model_id: u64) -> Option<&AgentMeshGroupEntry> {
        self.by_id.get(&model_id).map(|&i| &self.entries[i])
    }

    #[inline]
    pub fn resolve(&self, model_id: u64, has_defuser: bool) -> Option<(u64, &[i32])> {
        let e = self.lookup(model_id)?;
        if has_defuser && e.has_defuser_group {
            Some((e.defuser_mask, &e.defuser_choices))
        } else {
            Some((e.default_mask, &e.default_choices))
        }
    }

    pub fn len(&self) -> usize {
        self.entries.len()
    }
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct SynthProfiles {
    pub ctx: RecipeContext,
    pub graph_resource_id: u64,
    pub upper_body_mask_idx: u8,
    clips_by_basename: HashMap<String, u16>,
    aim_contexts: HashMap<String, AimWeaponCtx>,
    knife_clips: LocomotionClips,
    pistol_clips: LocomotionClips,
    rifle_clips: LocomotionClips,
    planting: u16,
    planting_crouch: u16,
    flashed: u16,
    flashed_crouch: u16,
    weapon_cache: HashMap<String, WeaponClips>,
    #[serde(default)]
    pub agent_mesh_groups: AgentMeshGroupTable,
}

#[derive(Deserialize)]
struct ResourceIndicesJson {
    graph_resource_id_hex: String,
    contexts: HashMap<String, ResourceContextJson>,
    resources: Vec<ResourceEntryJson>,
}

#[derive(Deserialize)]
struct ResourceContextJson {
    resource_count: u16,
    resource_index_bits: u8,
    mask_count: u16,
    mask_index_bits: u8,
}

#[derive(Deserialize)]
struct ResourceEntryJson {
    name: String,
    indices: HashMap<String, u16>,
}

#[derive(Deserialize)]
struct AimWeaponContextJson {
    weapons: HashMap<String, AimWeaponJsonEntry>,
}

#[derive(Deserialize)]
struct AimWeaponJsonEntry {
    category: u8,
    #[serde(rename = "type")]
    wpn_type: Option<u8>,
}

#[derive(Deserialize)]
struct BodyMaskMapJson {
    target_context: i32,
    mapping: HashMap<String, u8>,
}

impl SynthProfiles {
    pub fn load_from_slices(
        res_bytes: &[u8],
        aim_bytes: &[u8],
        mask_bytes: &[u8],
        agent_mesh_groups_bytes: Option<&[u8]>,
    ) -> Result<Self> {
        let res_doc: ResourceIndicesJson = serde_json::from_slice(res_bytes)?;
        let c65539 = res_doc
            .contexts
            .get("65539")
            .context("context 65539 absent in task_resource_indices_2000947.json")?;
        let ctx = RecipeContext {
            recipe_version: RECIPE_VERSION_65539,
            resource_index_bits: c65539.resource_index_bits,
            mask_index_bits: c65539.mask_index_bits,
            resource_count: c65539.resource_count,
            mask_count: c65539.mask_count,
        };
        ctx.validate()?;

        let graph_resource_id = u64::from_str_radix(res_doc.graph_resource_id_hex.trim(), 16)
            .unwrap_or(GRAPH_RESOURCE_ID_DEFAULT);

        let mut clips_by_basename = HashMap::new();
        for entry in &res_doc.resources {
            if let Some(&idx) = entry.indices.get("65539") {
                if let Some(bn) = entry.name.rsplit('/').next() {
                    clips_by_basename.insert(bn.to_string(), idx);
                }
                clips_by_basename.insert(entry.name.clone(), idx);
            }
        }

        let aim_doc: AimWeaponContextJson = serde_json::from_slice(aim_bytes)?;
        let mut aim_contexts = HashMap::new();
        for (name, val) in aim_doc.weapons {
            aim_contexts.insert(
                name,
                AimWeaponCtx {
                    category: val.category,
                    wpn_type: val.wpn_type.unwrap_or(0),
                },
            );
        }

        let mask_doc: BodyMaskMapJson = serde_json::from_slice(mask_bytes)?;
        ensure!(
            mask_doc.target_context == RECIPE_VERSION_65539,
            "body_mask_map target_context {} != 65539",
            mask_doc.target_context
        );
        let upper_body_mask_idx = mask_doc.mapping.get("0").copied().unwrap_or(0);
        ensure!(
            u16::from(upper_body_mask_idx) < ctx.mask_count,
            "upper body mask index out of context bounds"
        );

        let knife_clips = build_loco_bank(&clips_by_basename, "knife", "", "_knife")?;
        let pistol_clips = build_loco_bank(&clips_by_basename, "pistol", "_pistol", "_pistol")?;
        let rifle_clips = build_loco_bank(&clips_by_basename, "rifle", "_rifle", "")?;
        let planting = clips_by_basename
            .get("planting.vnmclip_c")
            .copied()
            .context("missing planting.vnmclip_c")?;
        let planting_crouch = clips_by_basename
            .get("planting_crouch.vnmclip_c")
            .copied()
            .unwrap_or(planting);
        let flashed = clips_by_basename
            .get("flashed.vnmclip_c")
            .copied()
            .context("missing flashed.vnmclip_c")?;
        let flashed_crouch = clips_by_basename
            .get("flashed_crouch.vnmclip_c")
            .copied()
            .unwrap_or(flashed);

        let agent_mesh_groups = match agent_mesh_groups_bytes {
            Some(bytes) => AgentMeshGroupTable::from_json_slice(bytes)?,
            None => AgentMeshGroupTable::empty(),
        };

        let mut profiles = Self {
            ctx,
            graph_resource_id,
            upper_body_mask_idx,
            clips_by_basename,
            aim_contexts,
            knife_clips,
            pistol_clips,
            rifle_clips,
            planting,
            planting_crouch,
            flashed,
            flashed_crouch,
            weapon_cache: HashMap::new(),
            agent_mesh_groups,
        };
        profiles.populate_known_weapons()?;
        Ok(profiles)
    }

    pub fn load(profiles_dir: &Path) -> Result<Self> {
        let res_path = profiles_dir.join("task_resource_indices_2000947.json");
        let res_bytes = fs::read(&res_path)
            .with_context(|| format!("read resource index profile {}", res_path.display()))?;
        let aim_path = profiles_dir.join("aim_weapon_context_2000947_v1.json");
        let aim_bytes = fs::read(&aim_path)
            .with_context(|| format!("read aim weapon context {}", aim_path.display()))?;
        let mask_path = profiles_dir.join("body_mask_map_2000950.json");
        let mask_bytes = fs::read(&mask_path)
            .with_context(|| format!("read body mask map {}", mask_path.display()))?;
        let mg_path = profiles_dir.join("agent_mesh_groups_14200.json");
        let mg_bytes = if mg_path.is_file() {
            Some(
                fs::read(&mg_path)
                    .with_context(|| format!("read agent mesh groups {}", mg_path.display()))?,
            )
        } else {
            None
        };
        Self::load_from_slices(&res_bytes, &aim_bytes, &mask_bytes, mg_bytes.as_deref())
    }

    pub fn load_embedded() -> Result<Self> {
        let res = crate::upgrader::embedded::task_resource_indices_json()?;
        let aim = crate::upgrader::embedded::aim_weapon_context_json()?;
        let mask = crate::upgrader::embedded::body_mask_map_json()?;
        let mg = crate::upgrader::embedded::agent_mesh_groups_json()?;
        Self::load_from_slices(&res, &aim, &mask, Some(&mg))
    }

    fn clip_opt(&self, basename: &str) -> Option<u16> {
        self.clips_by_basename.get(basename).copied()
    }

    fn loco(&self, bank: LocomotionBank) -> &LocomotionClips {
        match bank {
            LocomotionBank::Knife => &self.knife_clips,
            LocomotionBank::Pistol => &self.pistol_clips,
            LocomotionBank::Rifle => &self.rifle_clips,
        }
    }

    fn resolve_aim_ctx(&self, weapon_name: &str, category_fallback: u8) -> AimWeaponCtx {
        if let Some(&ctx) = self.aim_contexts.get(weapon_name) {
            return ctx;
        }
        if weapon_name.contains("knife") || weapon_name.contains("bayonet") {
            return self
                .aim_contexts
                .get("weapon_knife")
                .copied()
                .unwrap_or(AimWeaponCtx {
                    category: 1,
                    wpn_type: 0,
                });
        }
        AimWeaponCtx {
            category: category_fallback,
            wpn_type: 0,
        }
    }

    fn populate_known_weapons(&mut self) -> Result<()> {
        let specs: &[(&str, &str, Option<&str>, u8, LocomotionBank, WeaponClipMeta)] = &[
            ("weapon_ak47", "ak", None, 3, LocomotionBank::Rifle, meta(1.0, 0.4333, 2.4333, 0.8493, 0.7667)),
            ("weapon_aug", "aug", None, 3, LocomotionBank::Rifle, meta(1.1667, 0.3429, 3.2, 0.8125, 0.9333)),
            ("weapon_awp", "awp", None, 3, LocomotionBank::Rifle, meta(1.2667, 0.4737, 3.6667, 0.8273, 1.6)),
            ("weapon_bizon", "bizon", None, 3, LocomotionBank::Rifle, meta(1.1, 0.5455, 2.4333, 0.9315, 0.8667)),
            ("weapon_famas", "famas", None, 3, LocomotionBank::Rifle, meta(1.0, 0.4333, 3.3, 0.899, 0.8667)),
            ("weapon_g3sg1", "g3sg1", None, 3, LocomotionBank::Rifle, meta(1.0, 0.5, 4.6667, 0.8429, 0.7333)),
            ("weapon_galilar", "galilar", None, 3, LocomotionBank::Rifle, meta(1.1, 0.3939, 3.0333, 0.7802, 0.8)),
            ("weapon_m249", "m249", None, 3, LocomotionBank::Rifle, meta(1.1, 0.4848, 5.7, 0.9094, 0.8)),
            ("weapon_m4a1", "m4a4", None, 3, LocomotionBank::Rifle, meta(1.1333, 0.4118, 3.0667, 0.7826, 0.4)),
            ("weapon_m4a1_silencer", "m4a1s", None, 3, LocomotionBank::Rifle, meta(1.1333, 0.4118, 3.0667, 0.7826, 0.4)),
            ("weapon_mac10", "mac10", None, 3, LocomotionBank::Rifle, meta(1.0, 0.4, 2.5667, 0.8052, 0.8)),
            ("weapon_mag7", "mag7", None, 3, LocomotionBank::Rifle, meta(1.0, 0.4333, 2.4667, 0.6757, 1.2)),
            ("weapon_mp5sd", "mp5sd", None, 3, LocomotionBank::Rifle, meta(1.0, 0.5667, 2.9667, 0.8876, 0.4)),
            ("weapon_mp7", "mp7", None, 3, LocomotionBank::Rifle, meta(1.0, 0.6, 3.1333, 0.7979, 0.8)),
            ("weapon_mp9", "mp9", None, 3, LocomotionBank::Rifle, meta(1.1, 0.5455, 2.1667, 0.7846, 0.8333)),
            ("weapon_negev", "negev", None, 3, LocomotionBank::Rifle, meta(1.1, 0.5758, 5.7, 0.9415, 0.8667)),
            ("weapon_nova", "nova", None, 3, LocomotionBank::Rifle, meta(1.0, 0.3667, 1.6333, 0.898, 0.8)),
            ("weapon_p90", "p90", None, 3, LocomotionBank::Rifle, meta(1.0, 0.3333, 3.3667, 0.6733, 0.8333)),
            ("weapon_sawedoff", "sawedoff", None, 3, LocomotionBank::Rifle, meta(1.0, 0.5667, 1.7333, 0.7308, 0.8)),
            ("weapon_scar20", "scar20", None, 3, LocomotionBank::Rifle, meta(1.0, 0.2, 3.0667, 0.7826, 0.8333)),
            ("weapon_sg556", "sg556", None, 3, LocomotionBank::Rifle, meta(1.0, 0.4, 2.7667, 0.8193, 0.7)),
            ("weapon_ssg08", "ssg08", None, 3, LocomotionBank::Rifle, meta(1.0, 0.4, 3.7, 0.8378, 1.6667)),
            ("weapon_ump45", "ump45", None, 3, LocomotionBank::Rifle, meta(1.0, 0.3333, 3.4333, 0.7961, 1.0)),
            ("weapon_xm1014", "xm1014", None, 3, LocomotionBank::Rifle, meta(1.0, 0.3333, 1.7333, 0.75, 0.8667)),
            ("weapon_cz75a", "cz75a", Some("shoot_cz75.vnmclip_c"), 2, LocomotionBank::Pistol, meta(1.8333, 0.4, 2.7333, 0.8171, 0.4)),
            ("weapon_deagle", "deagle", None, 2, LocomotionBank::Pistol, meta(1.0, 0.6, 2.2, 0.8182, 0.7)),
            ("weapon_elite", "elite", Some("shoot_right1_elite.vnmclip_c"), 2, LocomotionBank::Pistol, meta(1.0, 0.4, 3.7667, 0.8053, 0.4666)),
            ("weapon_fiveseven", "fiveseven", None, 2, LocomotionBank::Pistol, meta(1.0, 0.4, 2.2667, 0.7647, 0.4)),
            ("weapon_glock", "glock", None, 2, LocomotionBank::Pistol, meta(1.0, 0.4, 2.2667, 0.7794, 0.4)),
            ("weapon_hkp2000", "hkp", None, 2, LocomotionBank::Pistol, meta(1.0, 0.4, 2.2667, 0.8235, 0.4)),
            ("weapon_p250", "p250", None, 2, LocomotionBank::Pistol, meta(1.0, 0.3, 2.2667, 0.8824, 0.4)),
            ("weapon_revolver", "revolver", None, 2, LocomotionBank::Pistol, meta(1.0, 0.4, 2.2667, 0.9118, 0.7)),
            ("weapon_taser", "taser", None, 2, LocomotionBank::Pistol, meta(1.0, 0.4, 2.0, 0.8, 0.4)),
            ("weapon_tec9", "tec9", None, 2, LocomotionBank::Pistol, meta(1.0, 0.4333, 2.5667, 0.8831, 0.4)),
            ("weapon_usp_silencer", "usp", None, 2, LocomotionBank::Pistol, meta(1.0, 0.3333, 2.5667, 0.7662, 0.4)),
            ("weapon_c4", "c4", None, 5, LocomotionBank::Knife, meta(1.0, 0.5667, 2.0, 0.8, 0.5)),
            ("weapon_healthshot", "healthshot", None, 5, LocomotionBank::Knife, meta(1.0, 0.3333, 2.0, 0.8, 1.9)),
            ("weapon_hegrenade", "grenade", None, 4, LocomotionBank::Knife, meta(1.0, 0.4333, 1.0, 0.8, 0.6)),
            ("weapon_flashbang", "grenade", None, 4, LocomotionBank::Knife, meta(1.0, 0.4333, 1.0, 0.8, 0.6)),
            ("weapon_smokegrenade", "grenade", None, 4, LocomotionBank::Knife, meta(1.0, 0.4333, 1.0, 0.8, 0.6)),
            ("weapon_decoy", "grenade", None, 4, LocomotionBank::Knife, meta(1.0, 0.4333, 1.0, 0.8, 0.6)),
            ("weapon_molotov", "molotov", None, 4, LocomotionBank::Knife, meta(1.0, 0.5, 1.0, 0.8, 0.6)),
            ("weapon_incgrenade", "molotov", None, 4, LocomotionBank::Knife, meta(1.0, 0.5, 1.0, 0.8, 0.6)),
            ("weapon_knife", "default_ct", Some("frontswing_knife.vnmclip_c"), 1, LocomotionBank::Knife, meta(1.0, 0.1667, 1.0, 0.8, 0.5)),
            ("weapon_knife_t", "default_t", Some("frontswing_knife.vnmclip_c"), 1, LocomotionBank::Knife, meta(1.0, 0.1667, 1.0, 0.8, 0.5)),
            ("weapon_knifegg", "default_ct", Some("frontswing_knife.vnmclip_c"), 1, LocomotionBank::Knife, meta(1.0, 0.1667, 1.0, 0.8, 0.5)),
            ("weapon_bayonet", "bayonet", Some("frontswing_knife.vnmclip_c"), 1, LocomotionBank::Knife, meta(1.0, 0.6333, 1.0, 0.8, 0.5)),
            ("weapon_knife_css", "css", Some("frontswing_knife.vnmclip_c"), 1, LocomotionBank::Knife, meta(1.0, 0.6333, 1.0, 0.8, 0.5)),
            ("weapon_knife_flip", "flip", Some("frontswing_knife.vnmclip_c"), 1, LocomotionBank::Knife, meta(1.0, 0.6667, 1.0, 0.8, 0.5)),
            ("weapon_knife_gut", "gut", Some("frontswing_knife.vnmclip_c"), 1, LocomotionBank::Knife, meta(1.0, 0.6333, 1.0, 0.8, 0.5)),
            ("weapon_knife_karambit", "karambit", Some("frontswing_knife.vnmclip_c"), 1, LocomotionBank::Knife, meta(1.0, 0.6333, 1.0, 0.8, 0.5)),
            ("weapon_knife_m9_bayonet", "m9", Some("frontswing_knife.vnmclip_c"), 1, LocomotionBank::Knife, meta(1.0, 0.7, 1.0, 0.8, 0.5)),
            ("weapon_knife_tactical", "tactical", Some("frontswing_knife.vnmclip_c"), 1, LocomotionBank::Knife, meta(1.0, 0.6, 1.0, 0.8, 0.5)),
            ("weapon_knife_falchion", "falchion", Some("frontswing_knife.vnmclip_c"), 1, LocomotionBank::Knife, meta(1.0, 0.7667, 1.0, 0.8, 0.5)),
            ("weapon_knife_survival_bowie", "bowie", Some("frontswing_knife.vnmclip_c"), 1, LocomotionBank::Knife, meta(1.1, 0.4848, 1.0, 0.8, 0.5)),
            ("weapon_knife_butterfly", "butterfly", Some("frontswing_knife.vnmclip_c"), 1, LocomotionBank::Knife, meta(1.0, 0.7333, 1.0, 0.8, 0.5)),
            ("weapon_knife_push", "push", Some("light_hit1_push.vnmclip_c"), 1, LocomotionBank::Knife, meta(1.0, 0.7333, 1.0, 0.8, 0.5)),
            ("weapon_knife_cord", "cord", Some("frontswing_knife.vnmclip_c"), 1, LocomotionBank::Knife, meta(1.0, 0.8, 1.0, 0.8, 0.5)),
            ("weapon_knife_canis", "canis", Some("frontswing_knife.vnmclip_c"), 1, LocomotionBank::Knife, meta(1.0, 0.6333, 1.0, 0.8, 0.5)),
            ("weapon_knife_ursus", "ursus", Some("frontswing_knife.vnmclip_c"), 1, LocomotionBank::Knife, meta(1.0, 0.7, 1.0, 0.8, 0.5)),
            ("weapon_knife_gypsy_jackknife", "navaja", Some("frontswing_knife.vnmclip_c"), 1, LocomotionBank::Knife, meta(1.0, 0.7, 1.0, 0.8, 0.5)),
            ("weapon_knife_outdoor", "outdoor", Some("frontswing_knife.vnmclip_c"), 1, LocomotionBank::Knife, meta(2.2667, 0.4118, 1.0, 0.8, 0.5)),
            ("weapon_knife_stiletto", "stiletto", Some("frontswing_knife.vnmclip_c"), 1, LocomotionBank::Knife, meta(1.0, 0.8333, 1.0, 0.8, 0.5)),
            ("weapon_knife_widowmaker", "talon", Some("frontswing_talon.vnmclip_c"), 1, LocomotionBank::Knife, meta(1.0, 0.8, 1.0, 0.8, 0.5)),
            ("weapon_knife_skeleton", "skeleton", Some("frontswing_knife.vnmclip_c"), 1, LocomotionBank::Knife, meta(1.0, 0.8333, 1.0, 0.8, 0.5)),
            ("weapon_knife_kukri", "kukri", Some("frontswing_knife.vnmclip_c"), 1, LocomotionBank::Knife, meta(1.0, 0.6333, 1.0, 0.8, 0.5)),
        ];

        for &(wname, family, shoot_override, cat_fallback, bank, wmeta) in specs {
            let idle = self
                .clip_opt(&format!("idle_{family}.vnmclip_c"))
                .or_else(|| self.clip_opt("idle_knife.vnmclip_c"))
                .context("missing idle clip")?;
            let idle_crouch = self
                .clip_opt(&format!("idle_crouch_{family}.vnmclip_c"))
                .unwrap_or(idle);
            let draw = self
                .clip_opt(&format!("draw_{family}.vnmclip_c"))
                .unwrap_or(idle);
            let draw_crouch = self
                .clip_opt(&format!("draw_crouch_{family}.vnmclip_c"))
                .or_else(|| self.clip_opt(&format!("draw__crouch_{family}.vnmclip_c")))
                .unwrap_or(draw);
            let draw2 = self.clip_opt(&format!("draw2_{family}.vnmclip_c"));
            let draw2_crouch = self
                .clip_opt(&format!("draw2_crouch_{family}.vnmclip_c"))
                .or(draw2);
            let reload = self.clip_opt(&format!("reload_{family}.vnmclip_c"));
            let reload_crouch = self
                .clip_opt(&format!("reload_crouch_{family}.vnmclip_c"))
                .or_else(|| self.clip_opt(&format!("reload__crouch_{family}.vnmclip_c")))
                .or(reload);
            let reload_silent = self.clip_opt(&format!("reload_{family}_silent.vnmclip_c"));
            let reload_crouch_silent = self
                .clip_opt(&format!("reload_crouch_{family}_silent.vnmclip_c"))
                .or_else(|| self.clip_opt(&format!("reload__crouch_{family}_silent.vnmclip_c")))
                .or(reload_silent);
            let reload2 = self.clip_opt(&format!("reload2_{family}.vnmclip_c"));
            let reload2_crouch = self
                .clip_opt(&format!("reload2_crouch_{family}.vnmclip_c"))
                .or(reload2);
            let reload2_empty = self.clip_opt(&format!("reload2_empty_{family}.vnmclip_c"));
            let reload2_empty_crouch = self
                .clip_opt(&format!("reload2_empty_crouch_{family}.vnmclip_c"))
                .or(reload2_empty);
            let is_grenade = matches!(
                wname,
                "weapon_hegrenade"
                    | "weapon_flashbang"
                    | "weapon_smokegrenade"
                    | "weapon_decoy"
                    | "weapon_molotov"
                    | "weapon_incgrenade"
            );
            let is_knife = matches!(bank, LocomotionBank::Knife) && !is_grenade && !matches!(wname, "weapon_c4" | "weapon_healthshot");
            let shoot = if is_grenade {
                self.clip_opt("throw_overhand_grenade.vnmclip_c")
            } else {
                shoot_override
                    .and_then(|s| self.clip_opt(s))
                    .or_else(|| self.clip_opt(&format!("shoot_{family}.vnmclip_c")))
            };
            let shoot_alt = if is_grenade {
                self.clip_opt("throw_underhand_grenade.vnmclip_c")
            } else if wname == "weapon_elite" {
                self.clip_opt("shoot_left1_elite.vnmclip_c")
            } else if wname == "weapon_knife_push" {
                self.clip_opt("heavy_miss1_push.vnmclip_c")
            } else if wname == "weapon_knife_widowmaker" {
                self.clip_opt("frontstab_talon.vnmclip_c")
                    .or_else(|| self.clip_opt("frontstab_knife.vnmclip_c"))
            } else if is_knife {
                self.clip_opt("frontstab_knife.vnmclip_c")
            } else {
                None
            };
            let shoot_crouch = if is_grenade {
                self.clip_opt("crouch_throw_far_grenade.vnmclip_c")
            } else if wname == "weapon_healthshot" {
                self.clip_opt("shoot_crouch_healthshot.vnmclip_c")
            } else if wname == "weapon_knife_push" {
                self.clip_opt("light_hit1_crouch_push.vnmclip_c")
            } else if wname == "weapon_knife_widowmaker" {
                self.clip_opt("frontswing_crouching_talon.vnmclip_c")
                    .or_else(|| self.clip_opt("frontswing_crouching_knife.vnmclip_c"))
            } else if is_knife {
                self.clip_opt("frontswing_crouching_knife.vnmclip_c")
            } else {
                None
            };
            let shoot_backstab = if wname == "weapon_knife_push" {
                self.clip_opt("heavy_backstab_push.vnmclip_c")
            } else if wname == "weapon_knife_widowmaker" {
                self.clip_opt("backstab_talon.vnmclip_c")
                    .or_else(|| self.clip_opt("backstab_knife.vnmclip_c"))
            } else if is_knife {
                self.clip_opt("backstab_knife.vnmclip_c")
            } else {
                None
            };
            let shoot_backstab_crouch = if wname == "weapon_knife_push" {
                self.clip_opt("heavy_backstab_crouch_push.vnmclip_c")
                    .or(shoot_backstab)
            } else if wname == "weapon_knife_widowmaker" {
                self.clip_opt("backstab_crouching_talon.vnmclip_c")
                    .or(shoot_backstab)
            } else if is_knife {
                self.clip_opt("backstab_crouching_knife.vnmclip_c")
                    .or(shoot_backstab)
            } else {
                None
            };
            let pullpin = if is_grenade {
                self.clip_opt(&format!("pullpin_{family}.vnmclip_c"))
                    .or_else(|| self.clip_opt("pullpin_grenade.vnmclip_c"))
            } else {
                None
            };
            let pullpin_crouch = if is_grenade {
                self.clip_opt(&format!("pullpin_crouch_{family}.vnmclip_c"))
                    .or_else(|| self.clip_opt("pullpin_crouch_grenade.vnmclip_c"))
                    .or(pullpin)
            } else {
                None
            };
            let silencer_attach = match wname {
                "weapon_m4a1_silencer" => self.clip_opt("silencer_attach_m4a1s.vnmclip_c"),
                "weapon_usp_silencer" => self.clip_opt("silencer_attach_usp.vnmclip_c"),
                _ => None,
            };
            let silencer_detach = match wname {
                "weapon_m4a1_silencer" => self.clip_opt("silencer_detach_m4a1s.vnmclip_c"),
                "weapon_usp_silencer" => self.clip_opt("silencer_detach_usp.vnmclip_c"),
                _ => None,
            };
            let aim_ctx = self.resolve_aim_ctx(wname, cat_fallback);
            self.weapon_cache.insert(
                wname.to_string(),
                WeaponClips {
                    idle,
                    idle_crouch,
                    draw,
                    draw_crouch,
                    draw2,
                    draw2_crouch,
                    reload,
                    reload_crouch,
                    reload_silent,
                    reload_crouch_silent,
                    reload2,
                    reload2_crouch,
                    reload2_empty,
                    reload2_empty_crouch,
                    shoot,
                    shoot_alt,
                    shoot_crouch,
                    shoot_backstab,
                    shoot_backstab_crouch,
                    pullpin,
                    pullpin_crouch,
                    silencer_attach,
                    silencer_detach,
                    meta: wmeta,
                    aim_ctx,
                    bank,
                },
            );
        }
        Ok(())
    }

    pub fn weapon_timings_ticks(&self, weapon_name: &str) -> (i32, i32) {
        let m = self.weapon_for(weapon_name).meta;
        let deploy = (m.draw_dur * 64.0).round().max(16.0) as i32;
        let fire = (m.shoot_dur * 64.0).round().max(16.0) as i32;
        (deploy, fire)
    }

    fn weapon_for(&self, weapon_name: &str) -> &WeaponClips {
        self.weapon_cache
            .get(weapon_name)
            .or_else(|| {
                if weapon_name.contains("knife") || weapon_name.contains("bayonet") {
                    self.weapon_cache.get("weapon_knife")
                } else {
                    None
                }
            })
            .unwrap_or_else(|| self.weapon_cache.get("weapon_knife").unwrap())
    }
}

const fn meta(
    draw_dur: f32,
    draw_ending_frac: f32,
    reload_dur: f32,
    reload_ending_frac: f32,
    shoot_dur: f32,
) -> WeaponClipMeta {
    WeaponClipMeta {
        draw_dur,
        draw_ending_frac,
        reload_dur,
        reload_ending_frac,
        shoot_dur,
    }
}

fn build_loco_bank(
    map: &HashMap<String, u16>,
    bank: &str,
    add_suffix: &str,
    flinch_suffix: &str,
) -> Result<LocomotionClips> {
    let get = |name: &str| -> Result<u16> {
        map.get(name)
            .copied()
            .with_context(|| format!("missing locomotion clip '{name}' in context 65539"))
    };
    let dirs = ["n", "ne", "e", "se", "s", "sw", "w", "nw"];
    let mut walk = [0u16; 8];
    let mut run = [0u16; 8];
    let mut crouch = [0u16; 8];
    for (i, d) in dirs.iter().enumerate() {
        walk[i] = get(&format!("walk_{d}_{bank}.vnmclip_c"))?;
        run[i] = get(&format!("run_{d}_{bank}.vnmclip_c"))?;
        crouch[i] = get(&format!("crouch_{d}_{bank}.vnmclip_c"))?;
    }
    let cardinals = ["n", "e", "s", "w"];
    let mut jump_nesw = [0u16; 4];
    let mut inair_nesw = [0u16; 4];
    let mut jump_crouch_nesw = [0u16; 4];
    let mut inair_crouch_nesw = [0u16; 4];
    for (i, d) in cardinals.iter().enumerate() {
        jump_nesw[i] = get(&format!("jump_{d}_{bank}.vnmclip_c"))?;
        inair_nesw[i] = get(&format!("inair_{d}_{bank}.vnmclip_c"))?;
        jump_crouch_nesw[i] = get(&format!("jump_crouch_{d}_{bank}.vnmclip_c"))?;
        inair_crouch_nesw[i] = get(&format!("inair_crouch_{d}_{bank}.vnmclip_c"))?;
    }
    let start_suffix = if bank == "knife" {
        String::new()
    } else {
        format!("_{bank}")
    };
    let mut planted_start = [0u16; 8];
    let n_start = get(&format!("planted_start_n{start_suffix}.vnmclip_c"))?;
    for (i, d) in dirs.iter().enumerate() {
        planted_start[i] = map
            .get(&format!("planted_start_{d}{start_suffix}.vnmclip_c"))
            .copied()
            .unwrap_or(n_start);
    }
    let axes = ["e2w", "w2e", "n2s", "s2n"];
    let mut planted_rev_run = [[0u16; 2]; 4];
    let mut planted_rev_walk = [[0u16; 2]; 4];
    let mut planted_rev_slow = [[0u16; 2]; 4];
    for (i, ax) in axes.iter().enumerate() {
        let base_run = get(&format!("planted_{ax}_{bank}.vnmclip_c"))?;
        let cross_run = map
            .get(&format!("planted_{ax}_crossleg_{bank}.vnmclip_c"))
            .copied()
            .unwrap_or(base_run);
        planted_rev_run[i] = [base_run, cross_run];

        let base_walk = get(&format!("planted_walk_{ax}_{bank}.vnmclip_c"))?;
        let cross_walk = map
            .get(&format!("planted_walk_{ax}_crossleg_{bank}.vnmclip_c"))
            .copied()
            .unwrap_or(base_walk);
        planted_rev_walk[i] = [base_walk, cross_walk];

        let base_slow = get(&format!("planted_slow_{ax}_{bank}.vnmclip_c"))?;
        let cross_slow = map
            .get(&format!("planted_slow_{ax}_crossleg_{bank}.vnmclip_c"))
            .copied()
            .unwrap_or(base_slow);
        planted_rev_slow[i] = [base_slow, cross_slow];
    }
    let planted_fast_twitch = map
        .get(&format!("planted_fast_twitch_{bank}.vnmclip_c"))
        .copied();
    let planted_fast_twitch_walk = map
        .get(&format!("planted_fast_twitch_walk_{bank}.vnmclip_c"))
        .copied();
    Ok(LocomotionClips {
        idle: get(&format!("idle_{bank}.vnmclip_c"))?,
        idle_crouch: get(&format!("idle_crouch_{bank}.vnmclip_c"))?,
        walk,
        run,
        crouch,
        planted_start,
        planted_rev_run,
        planted_rev_walk,
        planted_rev_slow,
        planted_fast_twitch,
        planted_fast_twitch_walk,
        jump_stand: get(&format!("jump_stand_{bank}.vnmclip_c"))?,
        jump_nesw,
        inair_stand: get(&format!("inair_stand_{bank}.vnmclip_c"))?,
        inair_nesw,
        jump_crouch_stand: get(&format!("jump_crouch_stand_{bank}.vnmclip_c"))?,
        jump_crouch_nesw,
        inair_crouch_stand: get(&format!("inair_crouch_stand_{bank}.vnmclip_c"))?,
        inair_crouch_nesw,
        ladder_fast: get(&format!("ladder_facing_fast_{bank}.vnmclip_c"))?,
        ladder_crouch: get(&format!("ladder_facing_crouch_{bank}.vnmclip_c"))?,
        ladder_back_fast: get(&format!("ladder_back_fast_{bank}.vnmclip_c"))?,
        ladder_back_crouch: get(&format!("ladder_back_crouch_{bank}.vnmclip_c"))?,
        jump_add_start: get(&format!("jump_additive_start{add_suffix}.vnmclip_c"))?,
        jump_add_land: get(&format!("jump_additive_land{add_suffix}.vnmclip_c"))?,
        jump_add_crouch_start: get(&format!("jump_additive_crouch_start{add_suffix}.vnmclip_c"))?,
        jump_add_crouch_land: get(&format!("jump_additive_crouch_land{add_suffix}.vnmclip_c"))?,
        defuse_enter: get(&format!("defuse_enter_{bank}.vnmclip_c"))?,
        defuse_loop: get(&format!("defuse_loop_{bank}.vnmclip_c"))?,
        defuse_crouch_enter: get(&format!("defuse_crouch_enter_{bank}.vnmclip_c"))?,
        defuse_crouch_loop: get(&format!("defuse_crouch_loop_{bank}.vnmclip_c"))?,
        turn_left_45: get(&format!("turn_left_45_{bank}.vnmclip_c"))?,
        turn_right_45: get(&format!("turn_right_45_{bank}.vnmclip_c"))?,
        turn_left_45_crouch: get(&format!("turn_left_45_crouch_{bank}.vnmclip_c"))?,
        turn_right_45_crouch: get(&format!("turn_right_45_crouch_{bank}.vnmclip_c"))?,
        flinch_head: get(&format!("flinch_head{flinch_suffix}.vnmclip_c"))?,
        flinch_chest: get(&format!("flinch_chest{flinch_suffix}.vnmclip_c"))?,
        flinch_stomach: get(&format!("flinch_stomach{flinch_suffix}.vnmclip_c"))?,
        flinch_arm_left: get(&format!("flinch_arm_left{flinch_suffix}.vnmclip_c"))?,
        flinch_arm_right: get(&format!("flinch_arm_right{flinch_suffix}.vnmclip_c"))?,
        flinch_leg_left: get(&format!("flinch_leg_left{flinch_suffix}.vnmclip_c"))?,
        flinch_leg_right: get(&format!("flinch_leg_right{flinch_suffix}.vnmclip_c"))?,
        flinch_molotov: get(&format!("flinch_molotov{flinch_suffix}.vnmclip_c"))?,
    })
}

const STANDING_POINTS: [[f32; 2]; 17] = [
    [0.0, 0.0],
    [225.0, 0.0],
    [159.0, -159.0],
    [0.0, -225.0],
    [-159.0, -159.0],
    [-225.0, 0.0],
    [-159.0, 159.0],
    [0.0, 225.0],
    [159.0, 159.0],
    [136.0, 0.0],
    [96.0, -96.0],
    [0.0, -136.0],
    [-96.0, -96.0],
    [-136.0, 0.0],
    [-96.0, 96.0],
    [0.0, 136.0],
    [96.0, 96.0],
];

const STANDING_TRIS: [[usize; 3]; 24] = [
    [4, 5, 13], [13, 5, 6], [11, 4, 12], [4, 11, 3],
    [3, 11, 2], [2, 11, 10], [11, 12, 0], [2, 10, 9],
    [11, 0, 10], [10, 0, 9], [0, 16, 9], [2, 9, 1],
    [0, 12, 13], [13, 6, 14], [12, 4, 13], [14, 6, 15],
    [0, 14, 15], [0, 13, 14], [15, 7, 8], [16, 0, 15],
    [15, 6, 7], [1, 9, 8], [9, 16, 8], [16, 15, 8],
];

const STANDING_HULL: [usize; 9] = [5, 6, 7, 8, 1, 2, 3, 4, 5];

const CROUCH_POINTS: [[f32; 2]; 9] = [
    [0.0, 0.0],
    [96.0, 0.0],
    [67.0, -67.0],
    [0.0, -96.0],
    [-67.0, -67.0],
    [-96.0, 0.0],
    [-67.0, 67.0],
    [0.0, 96.0],
    [67.0, 67.0],
];

const CROUCH_TRIS: [[usize; 3]; 8] = [
    [0, 3, 4], [0, 5, 6], [0, 4, 5], [3, 0, 2],
    [2, 0, 1], [0, 8, 1], [0, 6, 7], [8, 0, 7],
];

const CROUCH_HULL: [usize; 9] = [4, 5, 6, 7, 8, 1, 2, 3, 4];

const AIR_POINTS: [[f32; 2]; 5] = [
    [0.0, 0.0],    // 0: stand
    [225.0, 0.0],  // 1: N (+fwd)
    [0.0, -225.0], // 2: E (-left)
    [-225.0, 0.0], // 3: S (-fwd)
    [0.0, 225.0],  // 4: W (+left)
];

const AIR_TRIS: [[usize; 3]; 4] = [
    [0, 1, 2],
    [0, 2, 3],
    [0, 3, 4],
    [0, 4, 1],
];

const AIR_HULL: [usize; 5] = [1, 2, 3, 4, 1];

// Global transition directional gait entry phase offsets (N, NE, E, SE, S, SW, W, NW)
const STANDING_ENTRY_OFFSETS: [f32; 8] = [0.30, 0.93, 0.95, 0.65, 0.82, 0.00, 0.35, 0.65];

const WALK_DUR: f32 = 1.0;
const RUN_DUR: f32 = 0.7333;
const CROUCH_DUR: f32 = 0.8;
const JUMP_DUR: f32 = 0.4;
const INAIR_STAND_DUR: f32 = 2.0 / 3.0;
const INAIR_CROUCH_DUR: f32 = 4.0 / 5.0;
const JUMP_HOLD_DUR: f32 = 0.22;
const TAKEOFF_BLEND_TICKS: i32 = 6;
const LAND_BLEND_TICKS: i32 = 10;
const LADDER_DUR: f32 = 1.6;
const JUMP_ADD_START_DUR: f32 = 0.6;
const JUMP_ADD_LAND_DUR: f32 = 0.6333;

fn blend2d_weights(
    points: &[[f32; 2]],
    tris: &[[usize; 3]],
    hull: &[usize],
    vel: [f32; 2],
) -> smallvec::SmallVec<[(usize, f32); 3]> {
    let cross = |x: [f32; 2], y: [f32; 2]| x[0] * y[1] - x[1] * y[0];
    let sub = |x: [f32; 2], y: [f32; 2]| [x[0] - y[0], x[1] - y[1]];

    for &[i, j, k] in tris {
        let (a, b, c) = (points[i], points[j], points[k]);
        let (ab, ac, av) = (sub(b, a), sub(c, a), sub(vel, a));
        let det = cross(ab, ac);
        if det.abs() < 1e-9 {
            continue;
        }
        let w1 = cross(av, ac) / det;
        let w2 = cross(ab, av) / det;
        let w0 = 1.0 - w1 - w2;
        if w0 >= -1e-6 && w1 >= -1e-6 && w2 >= -1e-6 {
            return normalize_blend_terms(&[(i, w0), (j, w1), (k, w2)]);
        }
    }

    let mut best_dist = f32::INFINITY;
    let mut best_edge = (hull[0], hull[1], 0.0f32);
    for w in hull.windows(2) {
        let (i, j) = (w[0], w[1]);
        let (a, b) = (points[i], points[j]);
        let delta = sub(b, a);
        let ap = sub(vel, a);
        let len2 = delta[0] * delta[0] + delta[1] * delta[1];
        let t = if len2 > 1e-9 {
            ((ap[0] * delta[0] + ap[1] * delta[1]) / len2).clamp(0.0, 1.0)
        } else {
            0.0
        };
        let px = a[0] + t * delta[0];
        let py = a[1] + t * delta[1];
        let d2 = (px - vel[0]).powi(2) + (py - vel[1]).powi(2);
        if d2 < best_dist {
            best_dist = d2;
            best_edge = (i, j, t);
        }
    }
    let (i, j, t) = best_edge;
    normalize_blend_terms(&[(i, 1.0 - t), (j, t)])
}

fn normalize_blend_terms(raw: &[(usize, f32)]) -> smallvec::SmallVec<[(usize, f32); 3]> {
    let mut kept: smallvec::SmallVec<[(usize, f32); 3]> =
        raw.iter().copied().filter(|&(_, w)| w > 1e-4).collect();
    if kept.is_empty() {
        return smallvec::smallvec![(raw[0].0, 1.0)];
    }
    let sum: f32 = kept.iter().map(|&(_, w)| w).sum();
    for item in &mut kept {
        item.1 /= sum;
    }
    kept.sort_by(|a, b| a.1.total_cmp(&b.1).then_with(|| a.0.cmp(&b.0)));
    kept
}

fn cap_blend_terms(
    mut terms: smallvec::SmallVec<[(usize, f32); 3]>,
    max_terms: usize,
) -> smallvec::SmallVec<[(usize, f32); 3]> {
    if terms.len() <= max_terms || max_terms == 0 {
        return terms;
    }
    // normalize_blend_terms sorts ascending by weight; keep the largest max_terms.
    let drop_n = terms.len() - max_terms;
    terms.drain(..drop_n);
    let sum: f32 = terms.iter().map(|&(_, w)| w).sum();
    if sum > 1e-6 {
        for item in &mut terms {
            item.1 /= sum;
        }
    }
    terms
}

#[inline]
fn raw_unit(value: f32, max_val: u32) -> u32 {
    (value.clamp(0.0, 1.0) * (max_val as f32) + 0.5).floor() as u32
}

#[inline]
pub fn angle_raw16(degrees: f32) -> u16 {
    let clamped = degrees.clamp(-90.0, 90.0);
    let unit = (clamped + 90.0) / 180.0;
    raw_unit(unit, 65535) as u16
}

#[inline]
pub fn normalize_yaw(mut yaw: f32) -> f32 {
    if !yaw.is_finite() {
        return 0.0;
    }
    yaw %= 360.0;
    if yaw > 180.0 {
        yaw -= 360.0;
    } else if yaw <= -180.0 {
        yaw += 360.0;
    }
    yaw
}

#[inline]
pub fn angle_diff(dst: f32, src: f32) -> f32 {
    let mut d = (dst - src) % 360.0;
    if d >= 180.0 {
        d -= 360.0;
    } else if d <= -180.0 {
        d += 360.0;
    }
    d
}

fn map_item_def_to_weapon_name(item_def: u32) -> Option<&'static str> {
    Some(match item_def {
        1 => "weapon_deagle",
        2 => "weapon_elite",
        3 => "weapon_fiveseven",
        4 => "weapon_glock",
        7 => "weapon_ak47",
        8 => "weapon_aug",
        9 => "weapon_awp",
        10 => "weapon_famas",
        11 => "weapon_g3sg1",
        13 => "weapon_galilar",
        14 => "weapon_m249",
        16 => "weapon_m4a1",
        17 => "weapon_mac10",
        19 => "weapon_p90",
        23 => "weapon_mp5sd",
        24 => "weapon_ump45",
        25 => "weapon_xm1014",
        26 => "weapon_bizon",
        27 => "weapon_mag7",
        28 => "weapon_negev",
        29 => "weapon_nova",
        30 => "weapon_tec9",
        31 => "weapon_taser",
        32 => "weapon_hkp2000",
        33 => "weapon_mp7",
        34 => "weapon_mp9",
        35 => "weapon_sawedoff",
        36 => "weapon_p250",
        38 => "weapon_scar20",
        39 => "weapon_sg556",
        40 => "weapon_ssg08",
        41 => "weapon_knifegg",
        42 => "weapon_knife",
        43 => "weapon_flashbang",
        44 => "weapon_hegrenade",
        45 => "weapon_smokegrenade",
        46 => "weapon_molotov",
        47 => "weapon_decoy",
        48 => "weapon_incgrenade",
        49 => "weapon_c4",
        57 => "weapon_healthshot",
        59 => "weapon_knife_t",
        60 => "weapon_m4a1_silencer",
        61 => "weapon_usp_silencer",
        63 => "weapon_cz75a",
        64 => "weapon_revolver",
        500 => "weapon_bayonet",
        503 => "weapon_knife_css",
        505 => "weapon_knife_flip",
        506 => "weapon_knife_gut",
        507 => "weapon_knife_karambit",
        508 => "weapon_knife_m9_bayonet",
        509 => "weapon_knife_tactical",
        512 => "weapon_knife_falchion",
        514 => "weapon_knife_survival_bowie",
        515 => "weapon_knife_butterfly",
        516 => "weapon_knife_push",
        517 => "weapon_knife_cord",
        518 => "weapon_knife_canis",
        519 => "weapon_knife_ursus",
        520 => "weapon_knife_gypsy_jackknife",
        521 => "weapon_knife_outdoor",
        522 => "weapon_knife_stiletto",
        523 => "weapon_knife_widowmaker",
        525 => "weapon_knife_skeleton",
        526 => "weapon_knife_kukri",
        _ => return None,
    })
}

fn map_class_name_to_weapon_name(class_name: &str) -> &'static str {
    match class_name {
        "CAK47" => "weapon_ak47",
        "CWeaponAug" => "weapon_aug",
        "CWeaponAWP" => "weapon_awp",
        "CWeaponBizon" => "weapon_bizon",
        "CWeaponFamas" => "weapon_famas",
        "CWeaponG3SG1" => "weapon_g3sg1",
        "CWeaponGalilAR" => "weapon_galilar",
        "CWeaponM249" => "weapon_m249",
        "CWeaponM4A1" => "weapon_m4a1",
        "CWeaponM4A1Silencer" => "weapon_m4a1_silencer",
        "CWeaponMAC10" => "weapon_mac10",
        "CWeaponMag7" => "weapon_mag7",
        "CWeaponMP5SD" => "weapon_mp5sd",
        "CWeaponMP7" => "weapon_mp7",
        "CWeaponMP9" => "weapon_mp9",
        "CWeaponNegev" => "weapon_negev",
        "CWeaponNova" => "weapon_nova",
        "CWeaponP90" => "weapon_p90",
        "CWeaponSawedoff" => "weapon_sawedoff",
        "CWeaponSCAR20" => "weapon_scar20",
        "CWeaponSG556" => "weapon_sg556",
        "CWeaponSSG08" => "weapon_ssg08",
        "CWeaponUMP45" => "weapon_ump45",
        "CWeaponXM1014" => "weapon_xm1014",
        "CDEagle" => "weapon_deagle",
        "CWeaponRevolver" => "weapon_revolver",
        "CWeaponElite" => "weapon_elite",
        "CWeaponFiveSeven" => "weapon_fiveseven",
        "CWeaponGlock" => "weapon_glock",
        "CWeaponHKP2000" => "weapon_hkp2000",
        "CWeaponP250" => "weapon_p250",
        "CWeaponTaser" => "weapon_taser",
        "CWeaponTec9" => "weapon_tec9",
        "CWeaponUSP" | "CWeaponUSPSilencer" => "weapon_usp_silencer",
        "CWeaponCZ75a" => "weapon_cz75a",
        "CC4" => "weapon_c4",
        "CItem_Healthshot" => "weapon_healthshot",
        "CHEGrenade" => "weapon_hegrenade",
        "CFlashbang" => "weapon_flashbang",
        "CSmokeGrenade" => "weapon_smokegrenade",
        "CDecoyGrenade" => "weapon_decoy",
        "CMolotovGrenade" => "weapon_molotov",
        "CIncendiaryGrenade" => "weapon_incgrenade",
        "CKnife" | "CKnifeGG" => "weapon_knife",
        _ => "weapon_knife",
    }
}

fn map_subclass_id_to_weapon_name(subclass_id: u32) -> Option<&'static str> {
    Some(match subclass_id {
        4152478990 | 4200321907 => "weapon_m4a1_silencer",
        2746029779 | 2981890150 => "weapon_m4a1",
        2343690088 | 3036163080 => "weapon_usp_silencer",
        1721431921 | 3708452899 => "weapon_hkp2000",
        3464182751 | 830639639 => "weapon_cz75a",
        966714057 | 1338745490 => "weapon_revolver",
        45975715 | 1805382113 => "weapon_mp5sd",
        _ => return None,
    })
}

fn is_silencer_weapon(name: &str) -> bool {
    matches!(name, "weapon_m4a1_silencer" | "weapon_usp_silencer")
}

// ============================================================================
// 3. Lower-Body Yaw Solver & AimCS Overlay State Machine
// ============================================================================

#[derive(Clone, Debug)]
pub struct BodyYawSolver {
    body_yaw: f32,
    stationary_turn_active: bool,
    stationary_turn_start_tick: i32,
    stationary_turn_left: bool,
}

impl BodyYawSolver {
    pub fn new(initial_yaw: f32) -> Self {
        Self {
            body_yaw: normalize_yaw(initial_yaw),
            stationary_turn_active: false,
            stationary_turn_start_tick: 0,
            stationary_turn_left: false,
        }
    }

    pub fn yaw(&self) -> f32 {
        self.body_yaw
    }

    pub fn stationary_turn_info(&self) -> Option<(bool, i32)> {
        self.stationary_turn_active
            .then_some((self.stationary_turn_left, self.stationary_turn_start_tick))
    }

    pub fn reset(&mut self, yaw: f32) {
        self.body_yaw = normalize_yaw(yaw);
        self.stationary_turn_active = false;
        self.stationary_turn_start_tick = 0;
        self.stationary_turn_left = false;
    }

    /// Solve lower-body yaw for one 64Hz simulation tick.
    pub fn step(
        &mut self,
        tick: i32,
        eye_yaw: f32,
        vx: f32,
        vy: f32,
        maxspeed: f32,
        on_ground: bool,
        move_type: u32,
    ) -> f32 {
        let aim = normalize_yaw(eye_yaw);
        let speed = (vx * vx + vy * vy).sqrt();

        // Airborne or ladder copies eye yaw immediately.
        if !on_ground || move_type == 9 {
            self.body_yaw = aim;
            self.stationary_turn_active = false;
            return self.body_yaw;
        }

        if speed > 1.0 {
            self.stationary_turn_active = false;
            let delta = angle_diff(self.body_yaw, aim).clamp(-45.0, 45.0);
            let maxs = maxspeed.max(1.0);
            let rate = (speed / maxs).clamp(0.0, 1.0) * 80.0 + 55.0;
            let step = SERVER_TICK_INTERVAL * rate;
            let remaining = if delta < 0.0 {
                (delta + step).min(0.0)
            } else {
                (delta - step).max(0.0)
            };
            self.body_yaw = normalize_yaw(aim + remaining);
            return self.body_yaw;
        }

        // Stationary ground: hold within +/-58 deg, turn smoothly when exceeding +/-58 deg.
        let mut delta = angle_diff(aim, self.body_yaw);
        if delta.abs() > 70.0 {
            self.body_yaw = normalize_yaw(aim - delta.signum() * 69.0);
            delta = angle_diff(aim, self.body_yaw);
        }
        if delta.abs() > 58.0 && !self.stationary_turn_active {
            self.stationary_turn_active = true;
            self.stationary_turn_start_tick = tick;
            self.stationary_turn_left = delta >= 0.0;
        }
        if self.stationary_turn_active {
            let abs_delta = delta.abs();
            if abs_delta <= 0.5 {
                self.body_yaw = aim;
                self.stationary_turn_active = false;
            } else {
                self.stationary_turn_left = delta >= 0.0;
                let elapsed = (tick - self.stationary_turn_start_tick).max(0) as f32;
                let ramp = ((elapsed + 1.0) / 12.0).min(1.0);
                let rate = (abs_delta * 8.0 * ramp).max(16.0);
                let step = (SERVER_TICK_INTERVAL * rate).min(abs_delta);
                self.body_yaw = normalize_yaw(self.body_yaw + delta.signum() * step);
            }
        }
        self.body_yaw
    }
}

#[derive(Clone, Debug)]
struct BlendRamp {
    mode: u8, // 0=off, 1=fading out, 2=fading in, 3=on
    elapsed: f32,
    duration: f32,
    quad: bool,
}

impl BlendRamp {
    fn new(duration: f32, initial: bool, quad: bool) -> Self {
        Self {
            mode: if initial { 3 } else { 0 },
            elapsed: 0.0,
            duration: duration.max(1e-4),
            quad,
        }
    }

    fn set_duration(&mut self, seconds: f32) {
        let s = seconds.max(1e-4);
        if self.mode == 1 || self.mode == 2 {
            self.elapsed = (self.elapsed / self.duration) * s;
        }
        self.duration = s;
    }

    fn weight(&self) -> f32 {
        match self.mode {
            0 => 0.0,
            3 => 1.0,
            _ => {
                let mut t = (self.elapsed / self.duration).clamp(0.0, 1.0);
                if self.quad {
                    let twice = t + t;
                    if t < 0.5 {
                        t = twice * twice * 0.5;
                    } else {
                        let back = 1.0 - (twice - 1.0);
                        t = (1.0 - back * back) * 0.5 + 0.5;
                    }
                }
                if self.mode == 1 {
                    1.0 - t
                } else {
                    t
                }
            }
        }
    }

    fn update(&mut self, dt: f32, enabled: bool) -> f32 {
        if (self.mode == 0 && enabled) || (self.mode == 3 && !enabled) {
            self.mode = if enabled { 2 } else { 1 };
            self.elapsed = 0.0;
        } else if (self.mode == 1 && enabled) || (self.mode == 2 && !enabled) {
            self.mode = if enabled { 2 } else { 1 };
            self.elapsed = (self.duration - self.elapsed).max(0.0);
        }
        if self.mode == 1 || self.mode == 2 {
            self.elapsed += dt;
            if self.elapsed >= self.duration {
                self.mode = if self.mode == 2 { 3 } else { 0 };
                self.elapsed = 0.0;
            }
        }
        self.weight()
    }
}

#[derive(Clone, Debug)]
struct AimOverlayState {
    hand: BlendRamp,
    action: BlendRamp,
    grip_blend: BlendRamp,
    recovery: BlendRamp,
    steady: BlendRamp,
    current_ctx: AimWeaponCtx,
    previous_ctx: AimWeaponCtx,
}

impl AimOverlayState {
    fn new(initial_ctx: AimWeaponCtx) -> Self {
        Self {
            hand: BlendRamp::new(0.3, true, false),
            action: BlendRamp::new(0.4, false, true),
            grip_blend: BlendRamp::new(0.3, false, false),
            recovery: BlendRamp::new(0.35, false, false),
            steady: BlendRamp::new(0.25, false, false),
            current_ctx: initial_ctx,
            previous_ctx: initial_ctx,
        }
    }

    fn step(
        &mut self,
        ctx: AimWeaponCtx,
        hand_enabled: bool,
        action_active: bool,
        action_ending: bool,
        aim_yaw: f32,
        aim_pitch: f32,
        stationary_steady: bool,
    ) -> AimCsPayload {
        let dt = SERVER_TICK_INTERVAL;
        let changed = ctx != self.current_ctx;
        if changed {
            self.previous_ctx = self.current_ctx;
            self.current_ctx = ctx;
            self.grip_blend = BlendRamp::new(0.3, false, false);
        }
        let grip_weight = self.grip_blend.update(dt, self.previous_ctx != self.current_ctx);
        if self.grip_blend.mode != 1 && self.grip_blend.mode != 2 {
            self.previous_ctx = self.current_ctx;
        }

        let hand_w = self.hand.update(dt, hand_enabled);
        let action_w = self.action.update(dt, action_active);
        let steady_w = self.steady.update(dt, stationary_steady && !action_active);

        if changed {
            self.recovery.set_duration(0.1);
            self.recovery.update(0.0, false);
        } else if self.recovery.mode == 0 && ctx.category == 3 && action_ending {
            self.recovery.set_duration(0.35);
            self.recovery.update(0.0, true);
        }
        if self.recovery.mode == 1 || self.recovery.mode == 2 {
            let target = self.recovery.mode == 2;
            self.recovery.update(dt, target);
        }
        let rec_w = self.recovery.weight();

        AimCsPayload {
            member74_raw16: angle_raw16(aim_yaw.clamp(-89.0, 89.0)),
            member78_raw16: angle_raw16(aim_pitch.clamp(-89.0, 89.0)),
            member80_raw8: raw_unit(hand_w, 255) as u8,
            member84_raw8: raw_unit(action_w, 255) as u8,
            member88_raw8: 0,
            member7c_raw8: (128 + raw_unit(steady_w, 82)) as u8,
            member97_raw3: ctx.category & 0x07,
            member98_raw5: ctx.wpn_type & 0x1F,
            member8c_raw8: raw_unit(rec_w, 255) as u8,
            member90_raw8: raw_unit(grip_weight, 255) as u8,
            member95_raw3: self.previous_ctx.category & 0x07,
            member96_raw5: self.previous_ctx.wpn_type & 0x1F,
            member70_raw6: 0,
            member94_raw1: u8::from(self.hand.mode == 2),
        }
    }
}

// ============================================================================
// 4. Schema Path Resolution and Streaming Demo Extractor
// ============================================================================

#[derive(Clone, Debug)]
struct PawnSchemaPaths {
    class_id: u32,
    eye_angles: Vec<i32>,
    health: Vec<i32>,
    life_state: Vec<i32>,
    flags: Vec<i32>,
    ground_entity: Vec<i32>,
    move_type: Vec<i32>,
    cell_x: Vec<i32>,
    cell_y: Vec<i32>,
    cell_z: Vec<i32>,
    vec_x: Vec<i32>,
    vec_y: Vec<i32>,
    vec_z: Vec<i32>,
    ang_rotation: Vec<i32>,
    anim_algorithm: Vec<i32>,
    secondary_skeletons: Vec<i32>,
    secondary_skeleton_slot_ids: Vec<i32>,
    graph_def_ag2: Vec<i32>,
    primary_graph_id: Vec<i32>,
    recipe_slots: Vec<i32>,
    recipe_slot_topology_child: i32,
    recipe_dynamic: Vec<i32>,
    recipe_active_slot: Vec<i32>,
    recipe_version: Vec<i32>,
    server_graph_iter: Vec<i32>,
    server_ctx_iter: Vec<i32>,
    active_weapon: Vec<i32>,
    duck_amount: Vec<i32>,
    desires_duck: Vec<i32>,
    maxspeed: Vec<i32>,
    controller: Vec<i32>,
    default_controller: Option<Vec<i32>>,
    client_side_ragdoll: Option<Vec<i32>>,
    ragdoll_client_side: Option<Vec<i32>>,
    vel_x: Option<Vec<i32>>,
    vel_y: Option<Vec<i32>>,
    vel_z: Option<Vec<i32>>,
    model_handle: Option<Vec<i32>>,
    mesh_group_mask: Option<Vec<i32>>,
    body_group_choices: Option<Vec<i32>>,
    has_defuser: Option<Vec<i32>>,
    duck_view_offset: Option<Vec<i32>>,
    duck_root_offset: Option<Vec<i32>>,
    bomb_plant_view_offset: Option<Vec<i32>>,
    anim_graph_update_enabled: Option<Vec<i32>>,
    force_bone: Option<Vec<i32>>,
    ragdoll_damage_bone: Option<Vec<i32>>,
    is_defusing: Option<Vec<i32>>,
    is_looking_at_weapon: Option<Vec<i32>>,
    inspect_buttons: Option<Vec<i32>>,
    is_holding_look_at_weapon: Option<Vec<i32>>,
    flash_duration: Option<Vec<i32>>,
    ladder_normal: Option<Vec<i32>>,
}

#[derive(Clone, Debug)]
struct WeaponSchemaPaths {
    item_def_index: Option<Vec<i32>>,
    subclass_id: Option<Vec<i32>>,
    in_reload: Option<Vec<i32>>,
    pin_pulled: Option<Vec<i32>>,
    throw_strength: Option<Vec<i32>>,
    started_arming: Option<Vec<i32>>,
    silencer_on: Option<Vec<i32>>,
    time_silencer_switch_complete: Option<Vec<i32>>,
    fire_attack_type: Option<Vec<i32>>,
    weapon_state: Option<Vec<i32>>,
    owner_entity: Option<Vec<i32>>,
    clip1: Option<Vec<i32>>,
    in_stealth_reload: Option<Vec<i32>>,
    magazine_removed: Option<Vec<i32>>,
}

struct FlattenedSchema {
    flat: CsvcMsgFlattenedSerializer,
    class_ids_by_name: HashMap<String, u32>,
}

impl FlattenedSchema {
    fn from_demo(
        demo: &[u8],
        index: &DemoIndex,
        class_names: &HashMap<u32, String>,
    ) -> Result<Self> {
        let send_frame = index
            .frames
            .iter()
            .find(|f| f.cmd == CMD_SEND_TABLES)
            .context("DEM_SendTables absent")?;
        let raw = frame_payload(demo, send_frame)?;
        let table = CDemoSendTables::decode(raw.as_slice())?;
        let mut r = DemoBitreader::new(table.data());
        let size = r.read_varint()?;
        let flat_bytes = r.read_n_bytes(size as usize)?;
        let flat = CsvcMsgFlattenedSerializer::decode(flat_bytes.as_slice())?;
        let class_ids_by_name = class_names
            .iter()
            .map(|(&id, name)| (name.clone(), id))
            .collect();
        Ok(Self {
            flat,
            class_ids_by_name,
        })
    }

    fn sym(&self, idx: Option<i32>) -> Option<&str> {
        idx.and_then(|i| self.flat.symbols.get(i as usize).map(String::as_str))
    }

    fn find_serializer(
        &self,
        name: &str,
        version: Option<i32>,
    ) -> Option<&csgoproto::ProtoFlattenedSerializerT> {
        self.flat.serializers.iter().find(|s| {
            self.sym(s.serializer_name_sym) == Some(name)
                && (version.is_none() || s.serializer_version == version)
        })
    }

    fn resolve_path(&self, class_name: &str, segments: &[&str]) -> Option<Vec<i32>> {
        let mut ser = self.find_serializer(class_name, None)?;
        let mut path = Vec::with_capacity(segments.len());
        for (depth, &seg) in segments.iter().enumerate() {
            let mut matched = None;
            for (pos, &fid) in ser.fields_index.iter().enumerate() {
                let field = self.flat.fields.get(fid as usize)?;
                let var_name = self.sym(field.var_name_sym).unwrap_or("");
                let child_ser_name = self.sym(field.field_serializer_name_sym).unwrap_or("");
                let send_node = self.sym(field.send_node_sym).unwrap_or("");
                let is_last = depth + 1 == segments.len();
                if is_last {
                    if var_name == seg {
                        matched = Some((pos as i32, field));
                        break;
                    }
                } else if var_name == seg
                    || child_ser_name == seg
                    || send_node == seg
                    || send_node.ends_with(&format!(".{seg}"))
                {
                    matched = Some((pos as i32, field));
                    break;
                }
            }
            let (idx, field) = matched?;
            path.push(idx);
            if depth + 1 < segments.len() {
                let child_name = self.sym(field.field_serializer_name_sym)?;
                ser = self.find_serializer(child_name, field.field_serializer_version)?;
            }
        }
        Some(path)
    }

    fn resolve_send_node_field(
        &self,
        class_name: &str,
        send_node_want: &str,
        var_name_want: &str,
    ) -> Option<Vec<i32>> {
        let ser = self.find_serializer(class_name, None)?;
        for (pos, &fid) in ser.fields_index.iter().enumerate() {
            let field = self.flat.fields.get(fid as usize)?;
            if self.sym(field.send_node_sym) == Some(send_node_want)
                && self.sym(field.var_name_sym) == Some(var_name_want)
            {
                return Some(vec![pos as i32]);
            }
        }
        None
    }

    fn pawn_paths(&self) -> Result<PawnSchemaPaths> {
        let class_id = *self
            .class_ids_by_name
            .get("CCSPlayerPawn")
            .context("CCSPlayerPawn absent in CDemoClassInfo")?;
        let req = |segs: &[&str]| -> Result<Vec<i32>> {
            self.resolve_path("CCSPlayerPawn", segs)
                .with_context(|| format!("missing CCSPlayerPawn field path {:?}", segs))
        };
        let body = "CBodyComponentBaseAnimGraph";
        let topo_full = req(&[
            body,
            "m_SerializePoseRecipeAG2Slots",
            "m_topology",
        ])?;
        ensure!(topo_full.len() == 3, "expected 3-element slot topology path");

        Ok(PawnSchemaPaths {
            class_id,
            eye_angles: req(&["m_angEyeAngles"])?,
            health: req(&["m_iHealth"])?,
            life_state: req(&["m_lifeState"])?,
            flags: req(&["m_fFlags"])?,
            ground_entity: req(&["m_hGroundEntity"])?,
            move_type: req(&["m_MoveType"])?,
            cell_x: req(&[body, "m_cellX"])?,
            cell_y: req(&[body, "m_cellY"])?,
            cell_z: req(&[body, "m_cellZ"])?,
            vec_x: req(&[body, "m_vecX"])?,
            vec_y: req(&[body, "m_vecY"])?,
            vec_z: req(&[body, "m_vecZ"])?,
            ang_rotation: req(&[body, "m_angRotation"])?,
            anim_algorithm: req(&[body, "m_nAnimationAlgorithm"])?,
            secondary_skeletons: req(&[body, "m_vecSecondarySkeletons"])?,
            secondary_skeleton_slot_ids: req(&[body, "m_vecSecondarySkeletonSlotIDs"])?,
            graph_def_ag2: req(&[body, "m_hGraphDefinitionAG2"])?,
            primary_graph_id: req(&[body, "m_primaryGraphId"])?,
            recipe_slots: req(&[body, "m_SerializePoseRecipeAG2Slots"])?,
            recipe_slot_topology_child: topo_full[2],
            recipe_dynamic: req(&[body, "m_SerializePoseRecipeAG2Dynamic"])?,
            recipe_active_slot: req(&[body, "m_nSerializePoseRecipeAG2ActiveSlot"])?,
            recipe_version: req(&[body, "m_nSerializePoseRecipeVersionAG2"])?,
            server_graph_iter: req(&[body, "m_nServerGraphInstanceIteration"])?,
            server_ctx_iter: req(&[body, "m_nServerSerializationContextIteration"])?,
            active_weapon: req(&["CCSPlayer_WeaponServices", "m_hActiveWeapon"])?,
            duck_amount: req(&["CCSPlayer_MovementServices", "m_flDuckAmount"])?,
            desires_duck: req(&["CCSPlayer_MovementServices", "m_bDesiresDuck"])?,
            maxspeed: req(&["CCSPlayer_MovementServices", "m_flMaxspeed"])?,
            controller: req(&["m_hController"])?,
            default_controller: self.resolve_path("CCSPlayerPawn", &["m_hDefaultController"]),
            client_side_ragdoll: self.resolve_path("CCSPlayerPawn", &["m_bClientSideRagdoll"]),
            ragdoll_client_side: self.resolve_path("CCSPlayerPawn", &["m_bRagdollClientSide"]),
            vel_x: self.resolve_send_node_field("CCSPlayerPawn", "m_vecVelocity", "m_vecX"),
            vel_y: self.resolve_send_node_field("CCSPlayerPawn", "m_vecVelocity", "m_vecY"),
            vel_z: self.resolve_send_node_field("CCSPlayerPawn", "m_vecVelocity", "m_vecZ"),
            model_handle: self.resolve_path("CCSPlayerPawn", &["CBodyComponent", "m_hModel"]),
            mesh_group_mask: self.resolve_path("CCSPlayerPawn", &["CBodyComponent", "m_MeshGroupMask"]),
            body_group_choices: self.resolve_path(
                "CCSPlayerPawn",
                &["CBodyComponent", "m_nBodyGroupChoices"],
            ),
            has_defuser: self.resolve_path("CCSPlayerPawn", &["CCSPlayer_ItemServices", "m_bHasDefuser"]),
            duck_view_offset: self.resolve_path(
                "CCSPlayerPawn",
                &["CCSPlayer_MovementServices", "m_flDuckViewOffset"],
            ),
            duck_root_offset: self.resolve_path(
                "CCSPlayerPawn",
                &["CCSPlayer_MovementServices", "m_flDuckRootOffset"],
            ),
            bomb_plant_view_offset: self.resolve_path(
                "CCSPlayerPawn",
                &["CCSPlayer_MovementServices", "m_flBombPlantViewOffset"],
            ),
            anim_graph_update_enabled: self
                .resolve_path("CCSPlayerPawn", &["m_bAnimGraphUpdateEnabled"]),
            force_bone: self.resolve_path("CCSPlayerPawn", &["m_nForceBone"]),
            ragdoll_damage_bone: self.resolve_path("CCSPlayerPawn", &["m_nRagdollDamageBone"]),
            is_defusing: self.resolve_path("CCSPlayerPawn", &["m_bIsDefusing"]),
            is_looking_at_weapon: self.resolve_path(
                "CCSPlayerPawn",
                &["CCSPlayer_WeaponServices", "m_bIsLookingAtWeapon"],
            ),
            inspect_buttons: self.resolve_path(
                "CCSPlayerPawn",
                &["CCSPlayer_MovementServices", "m_nButtonDownMaskPrev"],
            ),
            is_holding_look_at_weapon: self.resolve_path(
                "CCSPlayerPawn",
                &["CCSPlayer_WeaponServices", "m_bIsHoldingLookAtWeapon"],
            ),
            flash_duration: self.resolve_path("CCSPlayerPawn", &["m_flFlashDuration"]),
            ladder_normal: self.resolve_path(
                "CCSPlayerPawn",
                &["CCSPlayer_MovementServices", "m_vecLadderNormal"],
            ),
        })
    }

    fn weapon_paths_for(&self, class_name: &str) -> WeaponSchemaPaths {
        WeaponSchemaPaths {
            item_def_index: self.resolve_path(class_name, &["m_iItemDefinitionIndex"]),
            subclass_id: self.resolve_path(class_name, &["m_nSubclassID"]),
            in_reload: self.resolve_path(class_name, &["m_bInReload"]),
            pin_pulled: self.resolve_path(class_name, &["m_bPinPulled"]),
            throw_strength: self.resolve_path(class_name, &["m_flThrowStrength"]),
            started_arming: self.resolve_path(class_name, &["m_bStartedArming"]),
            silencer_on: self.resolve_path(class_name, &["m_bSilencerOn"]),
            time_silencer_switch_complete: self
                .resolve_path(class_name, &["m_flTimeSilencerSwitchComplete"]),
            fire_attack_type: self.resolve_path(class_name, &["m_ePlayerFireEventAttackType"]),
            weapon_state: self.resolve_path(class_name, &["m_iState"]),
            owner_entity: self.resolve_path(class_name, &["m_hOwnerEntity"]),
            clip1: self.resolve_path(class_name, &["m_iClip1"]),
            in_stealth_reload: self.resolve_path(class_name, &["m_bIsInStealthReload"]),
            magazine_removed: self.resolve_path(class_name, &["m_bMagazineRemoved"]),
        }
    }
}

fn decode_class_info(demo: &[u8], index: &DemoIndex) -> Result<HashMap<u32, String>> {
    let class_frame = index
        .frames
        .iter()
        .find(|f| f.cmd == CMD_CLASS_INFO)
        .context("DEM_ClassInfo absent")?;
    let raw = frame_payload(demo, class_frame)?;
    let info = CDemoClassInfo::decode(raw.as_slice())?;
    let mut map = HashMap::new();
    for c in info.classes {
        if let (Some(id), Some(name)) = (c.class_id, c.network_name) {
            map.insert(id as u32, name);
        }
    }
    Ok(map)
}

#[derive(Clone, Debug)]
struct PawnSnapshot {
    eye_angles: [f32; 3],
    body_rot: [f32; 3],
    cell: [u32; 3],
    vec: [f32; 3],
    health: i32,
    life_state: u32,
    flags: u32,
    ground_handle: u32,
    move_type: u32,
    active_weapon_handle: u32,
    duck_amount: f32,
    desires_duck: bool,
    maxspeed: f32,
    controller_handle: u32,
    client_side_ragdoll: bool,
    model_id: u64,
    mesh_group_mask: Option<u64>,
    has_defuser: bool,
    anim_graph_update_enabled: Option<bool>,
    is_defusing: bool,
    is_looking_at_weapon: bool,
    inspect_pressed: bool,
    is_holding_look_at_weapon: bool,
    flash_duration: f32,
    ladder_normal: [f32; 3],
    pos_written: bool,
}

impl Default for PawnSnapshot {
    fn default() -> Self {
        Self {
            eye_angles: [0.0; 3],
            body_rot: [0.0; 3],
            cell: [32, 32, 32],
            vec: [0.0; 3],
            health: 100,
            life_state: 0,
            flags: 65665,
            ground_handle: 0,
            move_type: 2,
            active_weapon_handle: INVALID_EHANDLE,
            duck_amount: 0.0,
            desires_duck: false,
            maxspeed: 250.0,
            controller_handle: INVALID_EHANDLE,
            client_side_ragdoll: false,
            model_id: 0,
            mesh_group_mask: None,
            has_defuser: false,
            anim_graph_update_enabled: None,
            is_defusing: false,
            is_looking_at_weapon: false,
            inspect_pressed: false,
            is_holding_look_at_weapon: false,
            flash_duration: 0.0,
            ladder_normal: [0.0; 3],
            pos_written: false,
        }
    }
}

// The 15 tick deploy guard matches the pre-14089 converter. Queue an
// early press only for the current hold, never across a switch or death.
struct InspectInput {
    down: bool,
    pending: Option<(u32, u32, i32)>,
}

impl InspectInput {
    fn new(down: bool) -> Self {
        Self { down, pending: None }
    }

    fn update(&mut self, tick: i32, down: bool, hold: Option<(u32, u32, i32, i32)>,
              ordinary: bool, blocked: bool) -> bool {
        let pressed = down && !self.down;
        self.down = down;
        let key = hold.map(|(entity, serial, start, _)| (entity, serial, start));
        if blocked || key != self.pending {
            self.pending = None;
        }
        if pressed && !blocked && ordinary {
            self.pending = key;
        }
        if ordinary && self.pending.is_some_and(|(_, _, start)| tick >= start.saturating_add(15)) {
            self.pending = None;
            return true;
        }
        false
    }
}

#[test]
fn inspect_requires_a_fresh_press_in_the_same_hold() {
    let mut input = InspectInput::new(false);
    let hold = Some((906, 297, 67912, 67938));
    assert!(!input.update(67913, true, hold, true, false));
    assert!(input.update(67927, false, hold, true, false));
    assert!(input.update(67938, true, hold, true, false));
    assert!(!input.update(67939, true, hold, true, false));
    assert!(!input.update(67940, false, hold, true, false));
    assert!(!input.update(67941, true, hold, true, true));
    assert!(!input.update(67942, true, hold, true, false));
    let next = Some((906, 298, 67943, 67944));
    assert!(!input.update(67943, false, next, true, false));
    assert!(!input.update(67944, true, next, true, false));
    assert!(!input.update(67959, false, hold, true, false));
}

impl PawnSnapshot {
    fn world_pos(&self) -> [f32; 3] {
        [
            self.cell[0] as f32 * 512.0 - 16384.0 + self.vec[0],
            self.cell[1] as f32 * 512.0 - 16384.0 + self.vec[1],
            self.cell[2] as f32 * 512.0 - 16384.0 + self.vec[2],
        ]
    }

    fn apply_field(&mut self, path: &[i32], value: &CompactVal, schema: &PawnSchemaPaths) {
        if *value == CompactVal::Absent {
            return;
        }
        if path == schema.eye_angles {
            if let Some(v) = value.as_vec3() {
                self.eye_angles = v;
            }
        } else if path == schema.ang_rotation {
            if let Some(v) = value.as_vec3() {
                self.body_rot = v;
            }
        } else if path == schema.cell_x {
            if let Some(v) = value.as_u32() {
                self.cell[0] = v;
                self.pos_written = true;
            }
        } else if path == schema.cell_y {
            if let Some(v) = value.as_u32() {
                self.cell[1] = v;
                self.pos_written = true;
            }
        } else if path == schema.cell_z {
            if let Some(v) = value.as_u32() {
                self.cell[2] = v;
                self.pos_written = true;
            }
        } else if path == schema.vec_x {
            if let Some(v) = value.as_f32() {
                self.vec[0] = v;
                self.pos_written = true;
            }
        } else if path == schema.vec_y {
            if let Some(v) = value.as_f32() {
                self.vec[1] = v;
                self.pos_written = true;
            }
        } else if path == schema.vec_z {
            if let Some(v) = value.as_f32() {
                self.vec[2] = v;
                self.pos_written = true;
            }
        } else if path == schema.health {
            if let Some(v) = value.as_i32() {
                self.health = v;
            }
        } else if path == schema.life_state {
            if let Some(v) = value.as_u32() {
                self.life_state = v;
            }
        } else if path == schema.flags {
            if let Some(v) = value.as_u32() {
                self.flags = v;
            }
        } else if path == schema.ground_entity {
            if let Some(v) = value.as_u32() {
                self.ground_handle = v;
            }
        } else if path == schema.move_type {
            if let Some(v) = value.as_u32() {
                self.move_type = v;
            }
        } else if path == schema.active_weapon {
            if let Some(v) = value.as_u32() {
                self.active_weapon_handle = v;
            }
        } else if path == schema.duck_amount {
            if let Some(v) = value.as_f32() {
                self.duck_amount = v;
            }
        } else if path == schema.desires_duck {
            if let Some(v) = value.as_bool() {
                self.desires_duck = v;
            }
        } else if path == schema.maxspeed {
            if let Some(v) = value.as_f32() {
                self.maxspeed = v;
            }
        } else if path == schema.controller {
            if let Some(v) = value.as_u32() {
                self.controller_handle = v;
            }
        } else if schema.client_side_ragdoll.as_deref() == Some(path) {
            if let Some(b) = value.as_bool() {
                self.client_side_ragdoll = b;
            }
        } else if schema.model_handle.as_deref() == Some(path) {
            if let Some(id) = value.as_u64() {
                self.model_id = id;
            }
        } else if schema.mesh_group_mask.as_deref() == Some(path) {
            if let Some(mask) = value.as_u64() {
                self.mesh_group_mask = Some(mask);
            }
        } else if schema.has_defuser.as_deref() == Some(path) {
            if let Some(b) = value.as_bool() {
                self.has_defuser = b;
            }
        } else if schema.anim_graph_update_enabled.as_deref() == Some(path) {
            if let Some(b) = value.as_bool() {
                self.anim_graph_update_enabled = Some(b);
            }
        } else if schema.is_defusing.as_deref() == Some(path) {
            if let Some(b) = value.as_bool() {
                self.is_defusing = b;
            }
        } else if schema.is_looking_at_weapon.as_deref() == Some(path) {
            if let Some(b) = value.as_bool() {
                self.is_looking_at_weapon = b;
            }
        } else if schema.inspect_buttons.as_deref() == Some(path) {
            if let Some(mask) = value.as_u64() {
                self.inspect_pressed = mask & (1_u64 << 35) != 0;
            }
        } else if schema.is_holding_look_at_weapon.as_deref() == Some(path) {
            if let Some(b) = value.as_bool() {
                self.is_holding_look_at_weapon = b;
            }
        } else if schema.flash_duration.as_deref() == Some(path) {
            if let Some(v) = value.as_f32() {
                self.flash_duration = v;
            }
        } else if schema.ladder_normal.as_deref() == Some(path) {
            if let Some(v) = value.as_vec3() {
                self.ladder_normal = v;
            }
        }
    }
}

#[derive(Clone, Debug)]
struct WeaponEntityState {
    serial: u32,
    class_name: String,
    item_def_index: Option<u32>,
    subclass_id: Option<u32>,
    in_reload: bool,
    pin_pulled: bool,
    throw_strength: f32,
    started_arming: bool,
    silencer_on: bool,
    silencer_switch_complete: f32,
    last_silencer_anim_tick: Option<i32>,
    fire_attack_type: i32,
    weapon_state: Option<u32>,
    owner_entity: Option<u32>,
    clip1: i32,
    stealth_reload: bool,
    magazine_removed: Option<bool>,
    reload_start_clip: i32,
    reload_count: u8,
    dropped: bool,
    end_tick: i32,
}

impl Default for WeaponEntityState {
    fn default() -> Self {
        Self {
            serial: 0,
            class_name: String::new(),
            item_def_index: None,
            subclass_id: None,
            in_reload: false,
            pin_pulled: false,
            throw_strength: 1.0,
            started_arming: false,
            silencer_on: false,
            silencer_switch_complete: 0.0,
            last_silencer_anim_tick: None,
            fire_attack_type: 0,
            weapon_state: None,
            owner_entity: None,
            clip1: -1,
            stealth_reload: false,
            magazine_removed: None,
            reload_start_clip: -1,
            reload_count: 0,
            dropped: false,
            end_tick: 0,
        }
    }
}

fn is_weapon_dropped_state(weapon_state: Option<u32>, owner_entity: Option<u32>) -> bool {
    match (weapon_state, owner_entity) {
        (Some(0), _) => true,
        (Some(_), Some(own)) => own == INVALID_EHANDLE,
        (Some(_), None) => false,
        (None, Some(own)) => own == INVALID_EHANDLE,
        (None, None) => false,
    }
}

impl WeaponEntityState {
    fn weapon_name(&self) -> &'static str {
        if let Some(def) = self.item_def_index {
            if let Some(name) = map_item_def_to_weapon_name(def) {
                return name;
            }
        }
        if let Some(sub) = self.subclass_id {
            if let Some(name) = map_subclass_id_to_weapon_name(sub) {
                return name;
            }
        }
        map_class_name_to_weapon_name(&self.class_name)
    }
}

struct DemoContext {
    pawn_paths: PawnSchemaPaths,
    ordinary_packet_ticks: BTreeSet<i32>,
    checkpoint_ticks: Vec<i32>,
    checkpoint_before_ordinary_ticks: HashSet<i32>,
    net_ticks_sorted: Vec<(i32, u32)>,
    clock_origin: u32,
    ordinary_lifecycle_ticks: HashSet<(i32, i32)>,
    pawn_lifetimes: Vec<PawnLifetime>,
    weapon_lifetimes: HashMap<(i32, u32), WeaponLifetime>,
    weapon_paths: AHashMap<String, WeaponSchemaPaths>,
    create_snapshots: AHashMap<(i32, i32, u32), Vec<(Vec<i32>, CompactVal)>>,
    all_writes: Vec<CompactFieldWrite>,
    events_by_tick: AHashMap<i32, Vec<PawnActionEvent>>,
    events_weapon_fire: usize,
    events_weapon_reload: usize,
    events_item_equip: usize,
    fire_bullets_count: usize,
}

#[derive(Clone, Debug)]
struct PawnCreateSite {
    tick: i32,
    checkpoint: bool,
}

#[derive(Clone, Debug)]
struct PawnLifetime {
    entity: i32,
    serial: u32,
    birth_tick: i32,
    end_tick: i32,
    creates: Vec<PawnCreateSite>,
}

#[derive(Clone, Debug)]
struct WeaponLifetime {
    entity: i32,
    serial: u32,
    class_name: String,
    birth_tick: i32,
    end_tick: i32,
}

#[derive(Clone, Debug)]
enum ActionKind {
    Fire { from_bullets: bool },
    Reload,
    Equip,
    Jump,
    Flinch(u8),
    KnifeHit { backstab: bool },
}

#[derive(Clone, Debug)]
struct PawnActionEvent {
    pawn_entity: i32,
    kind: ActionKind,
}

fn is_weapon_class_name(name: &str) -> bool {
    name.starts_with("CWeapon")
        || matches!(
            name,
            "CAK47"
                | "CKnife"
                | "CKnifeGG"
                | "CC4"
                | "CDEagle"
                | "CHEGrenade"
                | "CFlashbang"
                | "CSmokeGrenade"
                | "CDecoyGrenade"
                | "CMolotovGrenade"
                | "CIncendiaryGrenade"
                | "CItem_Healthshot"
        )
}

pub(crate) const AG2_WANTED_FIELD_NAMES: &[&str] = &[
    "m_angEyeAngles",
    "m_angRotation",
    "m_cellX",
    "m_cellY",
    "m_cellZ",
    "m_vecX",
    "m_vecY",
    "m_vecZ",
    "m_iHealth",
    "m_lifeState",
    "m_fFlags",
    "m_hGroundEntity",
    "m_MoveType",
    "m_hActiveWeapon",
    "m_flDuckAmount",
    "m_bDesiresDuck",
    "m_flMaxspeed",
    "m_hController",
    "m_hDefaultController",
    "m_bClientSideRagdoll",
    "m_bRagdollClientSide",
    "m_hModel",
    "m_MeshGroupMask",
    "m_nBodyGroupChoices",
    "m_bHasDefuser",
    "m_flDuckViewOffset",
    "m_flDuckRootOffset",
    "m_flBombPlantViewOffset",
    "m_bAnimGraphUpdateEnabled",
    "m_nForceBone",
    "m_nRagdollDamageBone",
    "m_hPlayerPawn",
    "m_iItemDefinitionIndex",
    "m_nSubclassID",
    "m_bInReload",
    "m_bPinPulled",
    "m_flThrowStrength",
    "m_bStartedArming",
    "m_bSilencerOn",
    "m_flTimeSilencerSwitchComplete",
    "m_ePlayerFireEventAttackType",
    "m_bIsDefusing",
    "m_bIsLookingAtWeapon",
    "m_bIsHoldingLookAtWeapon",
    "m_nButtonDownMaskPrev",
    "m_flFlashDuration",
    "m_vecLadderNormal",
    "m_iState",
    "m_hOwnerEntity",
    "m_iClip1",
    "m_bIsInStealthReload",
    "m_bMagazineRemoved",
    "m_nAnimationAlgorithm",
    "m_hGraphDefinitionAG2",
    "m_primaryGraphId",
    "m_vecSecondarySkeletons",
    "m_vecSecondarySkeletonSlotIDs",
    "m_SerializePoseRecipeAG2Slots",
    "m_topology",
    "m_SerializePoseRecipeAG2Dynamic",
    "m_nSerializePoseRecipeAG2ActiveSlot",
    "m_nSerializePoseRecipeVersionAG2",
    "m_nServerGraphInstanceIteration",
    "m_nServerSerializationContextIteration",
];

pub(crate) struct Ag2SchemaCache {
    class_names: HashMap<u32, String>,
    schema: FlattenedSchema,
    pawn_paths: PawnSchemaPaths,
}

pub(crate) fn collect_ag2_create_audit_paths_with_cache(
    demo: &[u8],
    index: &DemoIndex,
) -> Result<(AHashMap<String, Vec<Vec<i32>>>, Ag2SchemaCache)> {
    let class_names = decode_class_info(demo, index)?;
    let schema = FlattenedSchema::from_demo(demo, index, &class_names)?;
    let pawn_paths = schema.pawn_paths()?;
    let mut out = AHashMap::new();
    let mut pawn_vec = vec![
        pawn_paths.eye_angles.clone(),
        pawn_paths.ang_rotation.clone(),
        pawn_paths.cell_x.clone(),
        pawn_paths.cell_y.clone(),
        pawn_paths.cell_z.clone(),
        pawn_paths.vec_x.clone(),
        pawn_paths.vec_y.clone(),
        pawn_paths.vec_z.clone(),
        pawn_paths.health.clone(),
        pawn_paths.life_state.clone(),
        pawn_paths.flags.clone(),
        pawn_paths.ground_entity.clone(),
        pawn_paths.move_type.clone(),
        pawn_paths.active_weapon.clone(),
        pawn_paths.duck_amount.clone(),
        pawn_paths.desires_duck.clone(),
        pawn_paths.maxspeed.clone(),
        pawn_paths.controller.clone(),
    ];
    for opt in [
        &pawn_paths.default_controller,
        &pawn_paths.client_side_ragdoll,
        &pawn_paths.ragdoll_client_side,
        &pawn_paths.vel_x,
        &pawn_paths.vel_y,
        &pawn_paths.vel_z,
        &pawn_paths.model_handle,
        &pawn_paths.mesh_group_mask,
        &pawn_paths.has_defuser,
        &pawn_paths.duck_view_offset,
        &pawn_paths.duck_root_offset,
        &pawn_paths.bomb_plant_view_offset,
        &pawn_paths.anim_graph_update_enabled,
        &pawn_paths.force_bone,
        &pawn_paths.ragdoll_damage_bone,
        &pawn_paths.is_defusing,
        &pawn_paths.is_looking_at_weapon,
        &pawn_paths.is_holding_look_at_weapon,
        &pawn_paths.inspect_buttons,
        &pawn_paths.flash_duration,
        &pawn_paths.ladder_normal,
    ] {
        if let Some(p) = opt {
            pawn_vec.push(p.clone());
        }
    }
    out.insert("CCSPlayerPawn".to_owned(), pawn_vec);
    for cls in class_names.values() {
        if is_weapon_class_name(cls) {
            let wp = schema.weapon_paths_for(cls);
            let mut paths = Vec::with_capacity(14);
            for opt in [
                &wp.item_def_index,
                &wp.subclass_id,
                &wp.in_reload,
                &wp.pin_pulled,
                &wp.throw_strength,
                &wp.started_arming,
                &wp.silencer_on,
                &wp.time_silencer_switch_complete,
                &wp.fire_attack_type,
                &wp.weapon_state,
                &wp.owner_entity,
                &wp.clip1,
                &wp.in_stealth_reload,
                &wp.magazine_removed,
            ] {
                if let Some(p) = opt {
                    paths.push(p.clone());
                }
            }
            if !paths.is_empty() {
                out.insert(cls.clone(), paths);
            }
        }
    }
    Ok((
        out,
        Ag2SchemaCache {
            class_names,
            schema,
            pawn_paths,
        },
    ))
}

#[allow(dead_code)]
pub(crate) fn collect_ag2_create_audit_paths(demo: &[u8]) -> Result<AHashMap<String, Vec<Vec<i32>>>> {
    let index = DemoIndex::build(demo)?;
    Ok(collect_ag2_create_audit_paths_with_cache(demo, &index)?.0)
}

fn decode_game_event_pawn_handle(h: i64) -> Option<i32> {
    let u = h as u32;
    let idx = u & 0x3FFF;
    if h != 0 && h != -1 && u != INVALID_EHANDLE && idx > 0 && idx < 0x3FFF {
        Some(idx as i32)
    } else {
        None
    }
}

#[allow(dead_code)]
fn extract_demo_context(
    demo: &[u8],
    precomputed_events: Option<&[EntityEvent]>,
    precomputed_ordinary_lifecycle: Option<&HashSet<(i32, i32)>>,
) -> Result<DemoContext> {
    extract_demo_context_with_scan(
        demo,
        precomputed_events,
        precomputed_ordinary_lifecycle,
        None,
        None,
        None,
    )
}

fn extract_demo_context_with_scan(
    demo: &[u8],
    precomputed_events: Option<&[EntityEvent]>,
    precomputed_ordinary_lifecycle: Option<&HashSet<(i32, i32)>>,
    mut precomputed_scan: Option<&mut crate::boundary::UnifiedScanResult>,
    precomputed_index: Option<&DemoIndex>,
    precomputed_schema: Option<&Ag2SchemaCache>,
) -> Result<DemoContext> {
    let owned_index;
    let index = match precomputed_index {
        Some(idx) => idx,
        None => {
            owned_index = DemoIndex::build(demo)?;
            &owned_index
        }
    };
    let owned_schema;
    let owned_pawn_paths;
    let (schema, pawn_paths): (&FlattenedSchema, &PawnSchemaPaths) = match precomputed_schema {
        Some(cache) => {
            let _ = &cache.class_names;
            (&cache.schema, &cache.pawn_paths)
        }
        None => {
            let class_names = decode_class_info(demo, index)?;
            owned_schema = FlattenedSchema::from_demo(demo, index, &class_names)?;
            owned_pawn_paths = owned_schema.pawn_paths()?;
            (&owned_schema, &owned_pawn_paths)
        }
    };

    // Collect lifecycle chronology and ordinary lifecycle tick blocks.
    let mut ordinary_lifecycle_ticks = match precomputed_ordinary_lifecycle {
        Some(ord) => ord.clone(),
        None => HashSet::new(),
    };
    let need_ordered_scan = precomputed_ordinary_lifecycle.is_none();
    let owned_evs: Vec<EntityEvent>;
    let evs: &[EntityEvent] = match (precomputed_events, need_ordered_scan) {
        (Some(evs), false) => evs,
        (Some(evs), true) => {
            if let Ok(ordered_val) = ordered_entity_lifecycle_data(demo, &index) {
                if let Some(entries) = ordered_val.get("entries").and_then(|v| v.as_array()) {
                    for e in entries {
                        let checkpoint = e.get("checkpoint").and_then(|v| v.as_bool()).unwrap_or(false);
                        if !checkpoint {
                            if let (Some(ent), Some(tick)) = (
                                e.get("entity").and_then(|v| v.as_i64()),
                                e.get("tick").and_then(|v| v.as_i64()),
                            ) {
                                ordinary_lifecycle_ticks.insert((ent as i32, tick as i32));
                            }
                        }
                    }
                }
            }
            evs
        }
        (None, true) => {
            let (ord_res, evs_res) = crate::maybe_join(
                || ordered_entity_lifecycle_data(demo, &index),
                || entity_events(demo, &index),
            );
            owned_evs = evs_res?;
            if let Ok(ordered_val) = ord_res {
                if let Some(entries) = ordered_val.get("entries").and_then(|v| v.as_array()) {
                    for e in entries {
                        let checkpoint = e.get("checkpoint").and_then(|v| v.as_bool()).unwrap_or(false);
                        if !checkpoint {
                            if let (Some(ent), Some(tick)) = (
                                e.get("entity").and_then(|v| v.as_i64()),
                                e.get("tick").and_then(|v| v.as_i64()),
                            ) {
                                ordinary_lifecycle_ticks.insert((ent as i32, tick as i32));
                            }
                        }
                    }
                }
            }
            &owned_evs
        }
        (None, false) => {
            owned_evs = entity_events(demo, &index)?;
            &owned_evs
        }
    };
    let mut last_tick = index.last_tick();
    for frame in &index.frames {
        if frame.cmd == CMD_PACKET {
            last_tick = last_tick.max(frame.tick());
        }
    }

    let mut pawn_map: BTreeMap<(i32, u32), PawnLifetime> = BTreeMap::new();
    let mut checkpoint_pawns: BTreeMap<i32, HashSet<(i32, u32)>> = BTreeMap::new();
    let mut weapon_lifetimes: HashMap<(i32, u32), WeaponLifetime> = HashMap::new();
    let mut active_pawn_on_slot: HashMap<i32, u32> = HashMap::new();
    let mut active_weapon_on_slot: HashMap<i32, u32> = HashMap::new();
    let mut weapon_class_cache: AHashMap<String, WeaponSchemaPaths> = AHashMap::new();
    let mut create_query_map: AHashMap<(i32, i32, u32, u32), ahash::AHashSet<Vec<i32>>> =
        AHashMap::new();

    for ev in evs {
        if !ev.checkpoint {
            ordinary_lifecycle_ticks.insert((ev.entity, ev.tick));
        }
        if ev.kind == "create" {
            if let Some(&prev_serial) = active_pawn_on_slot.get(&ev.entity) {
                if !(ev.class_name == "CCSPlayerPawn" && prev_serial == ev.serial) {
                    if let Some(prev_lt) = pawn_map.get_mut(&(ev.entity, prev_serial)) {
                        prev_lt.end_tick = prev_lt.end_tick.min(ev.tick - 1);
                    }
                    active_pawn_on_slot.remove(&ev.entity);
                }
            }
            if let Some(&prev_serial) = active_weapon_on_slot.get(&ev.entity) {
                if !(is_weapon_class_name(&ev.class_name) && prev_serial == ev.serial) {
                    if let Some(prev_wlt) = weapon_lifetimes.get_mut(&(ev.entity, prev_serial)) {
                        prev_wlt.end_tick = prev_wlt.end_tick.min(ev.tick - 1);
                    }
                    active_weapon_on_slot.remove(&ev.entity);
                }
            }
        }
        if ev.class_name == "CCSPlayerPawn" {
            match ev.kind {
                "create" => {
                    active_pawn_on_slot.insert(ev.entity, ev.serial);
                    if ev.checkpoint {
                        checkpoint_pawns
                            .entry(ev.tick)
                            .or_default()
                            .insert((ev.entity, ev.serial));
                    }
                    let lt = pawn_map
                        .entry((ev.entity, ev.serial))
                        .or_insert_with(|| PawnLifetime {
                            entity: ev.entity,
                            serial: ev.serial,
                            birth_tick: ev.tick,
                            end_tick: last_tick,
                            creates: Vec::new(),
                        });
                    lt.birth_tick = lt.birth_tick.min(ev.tick);
                    lt.creates.push(PawnCreateSite {
                        tick: ev.tick,
                        checkpoint: ev.checkpoint,
                    });

                    let entry = create_query_map
                        .entry((ev.tick, ev.entity, ev.class_id, ev.serial))
                        .or_default();
                    for p in [
                        &pawn_paths.eye_angles,
                        &pawn_paths.ang_rotation,
                        &pawn_paths.cell_x,
                        &pawn_paths.cell_y,
                        &pawn_paths.cell_z,
                        &pawn_paths.vec_x,
                        &pawn_paths.vec_y,
                        &pawn_paths.vec_z,
                        &pawn_paths.health,
                        &pawn_paths.life_state,
                        &pawn_paths.flags,
                        &pawn_paths.ground_entity,
                        &pawn_paths.move_type,
                        &pawn_paths.active_weapon,
                        &pawn_paths.duck_amount,
                        &pawn_paths.desires_duck,
                        &pawn_paths.maxspeed,
                        &pawn_paths.controller,
                    ] {
                        entry.insert(p.clone());
                    }
                    for opt in [
                        &pawn_paths.default_controller,
                        &pawn_paths.client_side_ragdoll,
                        &pawn_paths.ragdoll_client_side,
                        &pawn_paths.vel_x,
                        &pawn_paths.vel_y,
                        &pawn_paths.vel_z,
                        &pawn_paths.model_handle,
                        &pawn_paths.mesh_group_mask,
                        &pawn_paths.has_defuser,
                        &pawn_paths.duck_view_offset,
                        &pawn_paths.duck_root_offset,
                        &pawn_paths.bomb_plant_view_offset,
                        &pawn_paths.anim_graph_update_enabled,
                        &pawn_paths.force_bone,
                        &pawn_paths.ragdoll_damage_bone,
                        &pawn_paths.is_defusing,
                        &pawn_paths.is_looking_at_weapon,
                        &pawn_paths.is_holding_look_at_weapon,
                        &pawn_paths.inspect_buttons,
                        &pawn_paths.flash_duration,
                        &pawn_paths.ladder_normal,
                    ] {
                        if let Some(p) = opt {
                            entry.insert(p.clone());
                        }
                    }
                }
                "delete" => {
                    if let Some(lt) = pawn_map.get_mut(&(ev.entity, ev.serial)) {
                        lt.end_tick = lt.end_tick.min(ev.tick - 1);
                    }
                    if active_pawn_on_slot.get(&ev.entity) == Some(&ev.serial) {
                        active_pawn_on_slot.remove(&ev.entity);
                    }
                }
                _ => {}
            }
        } else if is_weapon_class_name(&ev.class_name) {
            match ev.kind {
                "create" => {
                    active_weapon_on_slot.insert(ev.entity, ev.serial);
                    let wlt = weapon_lifetimes
                        .entry((ev.entity, ev.serial))
                        .or_insert_with(|| WeaponLifetime {
                            entity: ev.entity,
                            serial: ev.serial,
                            class_name: ev.class_name.clone(),
                            birth_tick: ev.tick,
                            end_tick: last_tick,
                        });
                    wlt.birth_tick = wlt.birth_tick.min(ev.tick);
                    let wpaths = weapon_class_cache
                        .entry(ev.class_name.clone())
                        .or_insert_with(|| schema.weapon_paths_for(&ev.class_name));
                    let entry = create_query_map
                        .entry((ev.tick, ev.entity, ev.class_id, ev.serial))
                        .or_default();
                    for opt in [
                        &wpaths.item_def_index,
                        &wpaths.subclass_id,
                        &wpaths.in_reload,
                        &wpaths.pin_pulled,
                        &wpaths.throw_strength,
                        &wpaths.started_arming,
                        &wpaths.silencer_on,
                        &wpaths.time_silencer_switch_complete,
                        &wpaths.fire_attack_type,
                        &wpaths.weapon_state,
                        &wpaths.owner_entity,
                        &wpaths.clip1,
                        &wpaths.in_stealth_reload,
                        &wpaths.magazine_removed,
                    ] {
                        if let Some(p) = opt {
                            entry.insert(p.clone());
                        }
                    }
                }
                "delete" => {
                    if let Some(wlt) = weapon_lifetimes.get_mut(&(ev.entity, ev.serial)) {
                        wlt.end_tick = wlt.end_tick.min(ev.tick - 1);
                    }
                    if active_weapon_on_slot.get(&ev.entity) == Some(&ev.serial) {
                        active_weapon_on_slot.remove(&ev.entity);
                    }
                }
                _ => {}
            }
        }
    }

    // Clamp pawn lifetimes across any DEM_FullPacket checkpoint where the pawn is absent
    // (e.g., tick-0 baseline pawns whose entity slot was reused before/at the checkpoint
    // without an explicit delete event).
    for lt in pawn_map.values_mut() {
        for (&cp_tick, cp_set) in &checkpoint_pawns {
            if lt.birth_tick < cp_tick
                && cp_tick <= lt.end_tick
                && !cp_set.contains(&(lt.entity, lt.serial))
            {
                lt.end_tick = lt.end_tick.min(cp_tick - 1);
            }
        }
    }

    let wanted = AG2_WANTED_FIELD_NAMES;
    let mut create_snapshots: AHashMap<(i32, i32, u32), Vec<(Vec<i32>, CompactVal)>> =
        AHashMap::new();
    let (ordinary_packet_ticks, checkpoint_ticks, checkpoint_before_ordinary_ticks, net_ticks, game_events, fire_bullets, all_writes) =
        if let Some(scan) = precomputed_scan.as_deref_mut() {
            for snap in &scan.create_snapshots {
                let r = &snap.field;
                if create_query_map
                    .get(&(r.tick, r.entity_id, r.class_id, r.serial))
                    .is_some_and(|paths| paths.contains(&r.field_path))
                {
                    create_snapshots
                        .entry((r.tick, r.entity_id, r.serial))
                        .or_default()
                        .push((r.field_path.clone(), snap.compact.clone()));
                }
            }
            (
                scan.packet_scan.ordinary_packet_ticks.clone(),
                scan.packet_scan.checkpoint_ticks.clone(),
                scan.packet_scan.checkpoint_before_ordinary_ticks.clone(),
                scan.packet_scan.net_ticks.clone(),
                std::mem::take(&mut scan.packet_scan.game_events),
                std::mem::take(&mut scan.packet_scan.shots),
                std::mem::take(&mut scan.ag2_field_writes),
            )
        } else {
            let queries: Vec<EntityFieldAuditQuery> = create_query_map
                .into_iter()
                .map(
                    |((tick, entity_id, class_id, serial), paths)| EntityFieldAuditQuery {
                        tick,
                        entity_id,
                        class_id,
                        serial,
                        field_paths: paths.into_iter().collect(),
                    },
                )
                .collect();
            let ((rows_res, all_writes_res), pkt_scan_res) = crate::maybe_join(
                || {
                    crate::maybe_join(
                        || {
                            if queries.is_empty() {
                                Ok(Vec::new())
                            } else {
                                audit_restore_entity_fields(demo, queries)
                            }
                        },
                        || field_writes_matching(demo, &index, -1, i32::MIN, i32::MAX, wanted),
                    )
                },
                || {
                    scan_packets_clocks_events_shots(
                        demo,
                        &index,
                        &["weapon_fire", "weapon_reload", "item_equip", "player_jump", "player_hurt"],
                    )
                },
            );
            for row in rows_res? {
                create_snapshots
                    .entry((row.tick, row.entity_id, row.serial))
                    .or_default()
                    .push((row.field_path, CompactVal::from_debug_str(&row.value)));
            }
            let pkt_scan = pkt_scan_res?;
            let compact_writes: Vec<CompactFieldWrite> = all_writes_res?
                .into_iter()
                .map(|w| CompactFieldWrite {
                    tick: w.tick,
                    entity: w.entity,
                    kind: Ag2FieldKind::from_full_name(&w.name),
                    value: CompactVal::from_debug_str(&w.value),
                    path: SmallPath::from_slice(&w.path),
                })
                .collect();
            (
                pkt_scan.ordinary_packet_ticks,
                pkt_scan.checkpoint_ticks,
                pkt_scan.checkpoint_before_ordinary_ticks,
                pkt_scan.net_ticks,
                pkt_scan.game_events,
                pkt_scan.shots,
                compact_writes,
            )
        };
    let clock_origin = net_ticks
        .iter()
        .filter(|(&dt, _)| dt >= 1)
        .min_by_key(|(&dt, _)| dt)
        .map(|(&dt, &nt)| nt.saturating_sub(dt as u32))
        .or_else(|| net_ticks.get(&0).map(|&nt| nt.saturating_sub(1)))
        .unwrap_or(0);

    let mut all_writes = all_writes;
    if !all_writes.windows(2).all(|w| w[0].tick <= w[1].tick) {
        all_writes.sort_by_key(|w| w.tick);
    }

    // Collect controller slot -> pawn timeline from writes for legacy userid lookup.
    let mut ctrl_pawn_timeline: AHashMap<i32, Vec<(i32, i32)>> = AHashMap::new();
    for w in &all_writes {
        if w.kind == Ag2FieldKind::PlayerPawn {
            if let Some(h) = w.value.as_u32() {
                if h != INVALID_EHANDLE {
                    ctrl_pawn_timeline
                        .entry(w.entity)
                        .or_default()
                        .push((w.tick, (h & 0x3FFF) as i32));
                }
            }
        }
    }
    let resolve_ctrl_pawn = |ctrl_ent: i32, tick: i32| -> Option<i32> {
        let tl = ctrl_pawn_timeline.get(&ctrl_ent)?;
        if tl.is_empty() {
            return None;
        }
        let idx = tl.partition_point(|&(t, _)| t <= tick);
        Some(if idx > 0 { tl[idx - 1].1 } else { tl[0].1 })
    };

    let mut events_by_tick: AHashMap<i32, Vec<PawnActionEvent>> = AHashMap::new();
    let mut events_weapon_fire = 0usize;
    let mut events_weapon_reload = 0usize;
    let mut events_item_equip = 0usize;
    for ge in game_events {
        let pawn_ent = ge
            .int("userid_pawn")
            .and_then(decode_game_event_pawn_handle)
            .or_else(|| {
                ge.int("userid")
                    .and_then(|u| resolve_ctrl_pawn((u as i32 & 0xFF) + 1, ge.tick))
            });
        let Some(pawn_entity) = pawn_ent else {
            continue;
        };
        let kind = match ge.name.as_str() {
            "weapon_fire" => {
                events_weapon_fire += 1;
                ActionKind::Fire { from_bullets: false }
            }
            "weapon_reload" => {
                events_weapon_reload += 1;
                ActionKind::Reload
            }
            "item_equip" => {
                events_item_equip += 1;
                ActionKind::Equip
            }
            "player_jump" => ActionKind::Jump,
            "player_hurt" => {
                let wpn_str = ge.key("weapon").unwrap_or("");
                if wpn_str.contains("knife") || wpn_str.contains("bayonet") {
                    let atk_ent = ge
                        .int("attacker_pawn")
                        .and_then(decode_game_event_pawn_handle)
                        .or_else(|| {
                            ge.int("attacker")
                                .and_then(|u| resolve_ctrl_pawn((u as i32 & 0xFF) + 1, ge.tick))
                        });
                    if let Some(attacker_entity) = atk_ent {
                        let backstab = ge.int("dmg_health").unwrap_or(0) >= 100;
                        events_by_tick
                            .entry(ge.tick)
                            .or_default()
                            .push(PawnActionEvent {
                                pawn_entity: attacker_entity,
                                kind: ActionKind::KnifeHit { backstab },
                            });
                    }
                }
                let code = if wpn_str.contains("inferno")
                    || wpn_str.contains("molotov")
                    || wpn_str.contains("incgrenade")
                {
                    8u8
                } else {
                    match ge.int("hitgroup").unwrap_or(2) {
                        1 => 1,
                        3 => 3,
                        4 => 4,
                        5 => 5,
                        6 => 6,
                        7 => 7,
                        _ => 2,
                    }
                };
                ActionKind::Flinch(code)
            }
            _ => continue,
        };
        events_by_tick
            .entry(ge.tick)
            .or_default()
            .push(PawnActionEvent { pawn_entity, kind });
    }

    let fire_bullets_count = fire_bullets.len();
    for s in fire_bullets {
        events_by_tick
            .entry(s.tick)
            .or_default()
            .push(PawnActionEvent {
                pawn_entity: s.entity_index,
                kind: ActionKind::Fire { from_bullets: true },
            });
    }

    let mut pawn_lifetimes: Vec<PawnLifetime> = pawn_map.into_values().collect();
    pawn_lifetimes.sort_by_key(|p| (p.birth_tick, p.entity, p.serial));
    let mut net_ticks_sorted: Vec<(i32, u32)> = net_ticks.iter().map(|(&t, &v)| (t, v)).collect();
    net_ticks_sorted.sort_unstable_by_key(|&(t, _)| t);

    Ok(DemoContext {
        pawn_paths: pawn_paths.clone(),
        ordinary_packet_ticks,
        checkpoint_ticks,
        checkpoint_before_ordinary_ticks,
        net_ticks_sorted,
        clock_origin,
        ordinary_lifecycle_ticks,
        pawn_lifetimes,
        weapon_lifetimes,
        weapon_paths: weapon_class_cache,
        create_snapshots,
        all_writes,
        events_by_tick,
        events_weapon_fire,
        events_weapon_reload,
        events_item_equip,
        fire_bullets_count,
    })
}

// ============================================================================
// 5. Kinematic Pose Recipe Synthesizer & Slot Pool State
// ============================================================================

#[derive(Clone, Debug, PartialEq, Eq)]
enum ActiveActionKind {
    Draw,
    Reload,
    Silencer,
}

#[derive(Clone, Copy, Debug)]
struct ActivePlantedTrans {
    clip: u16,
    bank: LocomotionBank,
    start_tick: i32,
    dur: f32,
    fade_in_sec: f32,
    handoff_start_sec: f32,
    handoff_dur_sec: f32,
    from_idle: bool,
}

#[derive(Clone, Debug)]
struct ActiveUpperAction {
    kind: ActiveActionKind,
    start_tick: i32,
    duration: f32,
    ending_frac: f32,
    clip_stand: u16,
    clip_crouch: u16,
}

struct SlotCache {
    slots: Vec<Option<Vec<u8>>>,
    lru_order: Vec<usize>,
    active_slot: usize,
    context_iteration: i32,
    total_evictions: usize,
}

impl SlotCache {
    fn new() -> Self {
        Self {
            slots: Vec::new(),
            lru_order: Vec::new(),
            active_slot: 0,
            context_iteration: 1,
            total_evictions: 0,
        }
    }

    fn reset_epoch(&mut self, top: Vec<u8>) {
        self.slots.clear();
        self.lru_order.clear();
        self.slots.push(Some(top));
        self.lru_order.push(0);
        self.active_slot = 0;
        self.context_iteration += 1;
    }

    /// Returns `(slot_index, topology_written, pool_grown, eviction)`.
    fn acquire(&mut self, top: &[u8]) -> (usize, bool, bool) {
        if self.slots.get(self.active_slot).and_then(|s| s.as_deref()) == Some(top) {
            if self.lru_order.last().copied() != Some(self.active_slot) {
                self.touch(self.active_slot);
            }
            return (self.active_slot, false, false);
        }
        if let Some(pos) = self.slots.iter().position(|s| s.as_deref() == Some(top)) {
            if self.lru_order.last().copied() != Some(pos) {
                self.touch(pos);
            }
            self.active_slot = pos;
            return (pos, false, false);
        }
        if self.slots.len() < MAX_RECIPE_SLOTS {
            let idx = self.slots.len();
            self.slots.push(Some(top.to_vec()));
            self.lru_order.push(idx);
            self.active_slot = idx;
            self.context_iteration += 1;
            return (idx, true, true);
        }
        // Evict least-recently used slot != current active_slot.
        let evict_idx = self
            .lru_order
            .iter()
            .copied()
            .find(|&s| s != self.active_slot)
            .unwrap_or(0);
        self.slots[evict_idx] = Some(top.to_vec());
        self.touch(evict_idx);
        self.active_slot = evict_idx;
        self.context_iteration += 1;
        self.total_evictions += 1;
        (evict_idx, true, false)
    }

    fn touch(&mut self, idx: usize) {
        if let Some(pos) = self.lru_order.iter().position(|&s| s == idx) {
            self.lru_order.remove(pos);
        }
        self.lru_order.push(idx);
    }

    fn slot_topology(&self, idx: usize) -> Option<&[u8]> {
        self.slots.get(idx).and_then(|o| o.as_deref()).or_else(|| {
            self.slots
                .get(self.active_slot)
                .and_then(|o| o.as_deref())
        })
    }
}

struct PawnSynthState {
    snap: PawnSnapshot,
    yaw_solver: BodyYawSolver,
    aim_state: AimOverlayState,
    prev_pos: Option<[f32; 3]>,
    was_moving: bool,
    gait_phase: f64,
    inair_phase: f64,
    ladder_phase: f64,
    was_on_ground: bool,
    had_ground_pose: bool,
    air_ticks: i32,
    jumped: bool,
    land_age_ticks: Option<i32>,
    landing_blend_ticks: Option<i32>,
    landing_from_jump: bool,
    landing_jump_phase: f32,
    last_weapon_handle: u32,
    drawn_weapons: ahash::AHashSet<u32>,
    upper_action: Option<ActiveUpperAction>,
    in_reload: bool,
    planted_trans: Option<ActivePlantedTrans>,
    start_armed_tick: Option<i32>,
    last_move_local: Option<(i32, f32, f32, f32)>,
    last_reversal_tick: Option<i32>,
    last_shoot_tick: Option<i32>,
    last_shoot_alt: bool,
    last_shoot_backstab: bool,
    last_shoot_wpn: Option<String>,
    elite_left_hand: bool,
    pin_pulled: bool,
    pin_pull_start_tick: Option<i32>,
    c4_planting_start_tick: Option<i32>,
    flash_start_tick: Option<i32>,
    flash_dur: f32,
    defuse_start_tick: Option<i32>,
    flinch: Option<(i32, u8)>,
    slot_cache: SlotCache,
    last_epoch: usize,
    emitted_yaw: Option<f32>,
    emitted_slot: Option<u32>,
    emitted_ctx_iter: Option<i32>,
    emitted_weapon_handle: Option<u32>,
    emitted_dynamic: Vec<u8>,
    dynamic_len: usize,
    smooth_vel: [f32; 3],
    emitted_vel: Option<[f32; 3]>,
    emitted_default_ctrl: Option<u32>,
    emitted_ragdoll_cs: Option<bool>,
    duck_view_offset: f32,
    duck_root_offset: f32,
    prev_duck_amount: f32,
    bomb_plant_view_offset: f32,
    emitted_duck_view: Option<f32>,
    emitted_duck_root: Option<f32>,
    emitted_bomb_plant_view: Option<f32>,
    emitted_anim_graph_enabled: Option<bool>,
    emitted_mesh_mask: Option<u64>,
    emitted_body_choices: Vec<i32>,
    unique_tops: ahash::AHashSet<Vec<u8>>,
}

impl PawnSynthState {
    fn new(snap: PawnSnapshot, profiles: &SynthProfiles, wpn_name: &str) -> Self {
        let init_yaw = if snap.body_rot[1].abs() > 1e-4 {
            snap.body_rot[1]
        } else {
            snap.eye_angles[1]
        };
        let init_wpn = profiles.weapon_for(wpn_name);
        let init_weapon_handle = snap.active_weapon_handle;
        let init_duck_view = -18.0 * snap.duck_amount.clamp(0.0, 1.0);
        let init_duck_amount = snap.duck_amount;
        Self {
            yaw_solver: BodyYawSolver::new(init_yaw),
            aim_state: AimOverlayState::new(init_wpn.aim_ctx),
            snap,
            prev_pos: None,
            was_moving: false,
            gait_phase: 0.0,
            inair_phase: 0.0,
            ladder_phase: 0.0,
            was_on_ground: true,
            had_ground_pose: false,
            air_ticks: 0,
            jumped: false,
            land_age_ticks: None,
            landing_blend_ticks: None,
            landing_from_jump: false,
            landing_jump_phase: 0.0,
            last_weapon_handle: init_weapon_handle,
            drawn_weapons: ahash::AHashSet::new(),
            upper_action: None,
            in_reload: false,
            planted_trans: None,
            start_armed_tick: None,
            last_move_local: None,
            last_reversal_tick: None,
            last_shoot_tick: None,
            last_shoot_alt: false,
            last_shoot_backstab: false,
            last_shoot_wpn: None,
            elite_left_hand: false,
            pin_pulled: false,
            pin_pull_start_tick: None,
            c4_planting_start_tick: None,
            flash_start_tick: None,
            flash_dur: 0.0,
            defuse_start_tick: None,
            flinch: None,
            slot_cache: SlotCache::new(),
            last_epoch: usize::MAX,
            emitted_yaw: None,
            emitted_slot: None,
            emitted_ctx_iter: None,
            emitted_weapon_handle: None,
            emitted_dynamic: Vec::new(),
            dynamic_len: 0,
            smooth_vel: [0.0; 3],
            emitted_vel: None,
            emitted_default_ctrl: None,
            emitted_ragdoll_cs: None,
            duck_view_offset: init_duck_view,
            duck_root_offset: 0.0,
            prev_duck_amount: init_duck_amount,
            bomb_plant_view_offset: 0.0,
            emitted_duck_view: None,
            emitted_duck_root: None,
            emitted_bomb_plant_view: None,
            emitted_anim_graph_enabled: None,
            emitted_mesh_mask: None,
            emitted_body_choices: Vec::new(),
            unique_tops: ahash::AHashSet::new(),
        }
    }
}

#[derive(Clone, Copy, Debug)]
struct PawnTickActions {
    jump_pulse: bool,
    fire_pulse: bool,
    secondary_attack: bool,
    knife_backstab: bool,
    throw_strength: f32,
    throw_wpn_override: Option<&'static str>,
    reload_pulse: bool,
    reload_end_pulse: bool,
    reload_second_mag: bool,
    reload_empty: bool,
    reload_stealth: bool,
    reload_stealth_upgrade: bool,
    equip_pulse: bool,
    pin_pull_start: bool,
    pin_pull_end: bool,
    c4_plant_start: bool,
    c4_plant_end: bool,
    silencer_attach: bool,
    silencer_detach: bool,
    flinch_group: Option<u8>,
}

impl Default for PawnTickActions {
    fn default() -> Self {
        Self {
            jump_pulse: false,
            fire_pulse: false,
            secondary_attack: false,
            knife_backstab: false,
            throw_strength: 1.0,
            throw_wpn_override: None,
            reload_pulse: false,
            reload_end_pulse: false,
            reload_second_mag: false,
            reload_empty: false,
            reload_stealth: false,
            reload_stealth_upgrade: false,
            equip_pulse: false,
            pin_pull_start: false,
            pin_pull_end: false,
            c4_plant_start: false,
            c4_plant_end: false,
            silencer_attach: false,
            silencer_detach: false,
            flinch_group: None,
        }
    }
}

fn emit_blend_chain(
    tasks: &mut Vec<RecipeTask>,
    terms: &[(u16, u16, f32)],
) -> u8 {
    debug_assert!(!terms.is_empty());
    if terms.len() == 1 {
        let idx = tasks.len() as u8;
        tasks.push(RecipeTask {
            type_id: TASK_SAMPLE,
            dependencies: smallvec::SmallVec::new(),
            payload: TaskPayload::Sample {
                resource_index: terms[0].0,
                normalized_time_raw16: terms[0].1,
            },
        });
        return idx;
    }

    let mut cur_idx = {
        let idx = tasks.len() as u8;
        tasks.push(RecipeTask {
            type_id: TASK_SAMPLE,
            dependencies: smallvec::SmallVec::new(),
            payload: TaskPayload::Sample {
                resource_index: terms[0].0,
                normalized_time_raw16: terms[0].1,
            },
        });
        idx
    };
    let mut sum_w = terms[0].2;

    for &(res, time, w) in &terms[1..] {
        let sample_idx = tasks.len() as u8;
        tasks.push(RecipeTask {
            type_id: TASK_SAMPLE,
            dependencies: smallvec::SmallVec::new(),
            payload: TaskPayload::Sample {
                resource_index: res,
                normalized_time_raw16: time,
            },
        });
        sum_w += w;
        let alpha = (w / sum_w).clamp(0.0, 1.0);
        let blend_idx = tasks.len() as u8;
        tasks.push(RecipeTask {
            type_id: TASK_BLEND_UNMASKED,
            dependencies: smallvec::smallvec![cur_idx, sample_idx],
            payload: TaskPayload::Blend {
                weight_raw8: raw_unit(alpha, 255) as u8,
                mask: None,
            },
        });
        cur_idx = blend_idx;
    }
    cur_idx
}

fn direction_id_from_rel_deg(rel_deg: f32) -> usize {
    let wrapped = ((-rel_deg).rem_euclid(360.0) + 22.5) / 45.0;
    (wrapped.floor() as usize) % 8
}

#[inline]
fn push_unmasked_blend(tasks: &mut Vec<RecipeTask>, left_idx: u8, right_idx: u8, weight_raw8: u8) -> u8 {
    let idx = tasks.len() as u8;
    tasks.push(RecipeTask {
        type_id: TASK_BLEND_UNMASKED,
        dependencies: smallvec::smallvec![left_idx, right_idx],
        payload: TaskPayload::Blend {
            weight_raw8,
            mask: None,
        },
    });
    idx
}

fn emit_duck_clip_pair(
    tasks: &mut Vec<RecipeTask>,
    stand_clip: u16,
    crouch_clip: u16,
    t16: u16,
    duck: f32,
) -> u8 {
    if stand_clip == crouch_clip || duck <= 0.02 {
        emit_blend_chain(tasks, &[(stand_clip, t16, 1.0)])
    } else if duck >= 0.98 {
        emit_blend_chain(tasks, &[(crouch_clip, t16, 1.0)])
    } else {
        let s_id = emit_blend_chain(tasks, &[(stand_clip, t16, 1.0)]);
        let c_id = emit_blend_chain(tasks, &[(crouch_clip, t16, 1.0)]);
        push_unmasked_blend(tasks, s_id, c_id, raw_unit(duck, 255) as u8)
    }
}

#[allow(clippy::too_many_arguments)]
fn build_air_pose(
    tasks: &mut Vec<RecipeTask>,
    stand_center: u16,
    stand_nesw: [u16; 4],
    crouch_center: u16,
    crouch_nesw: [u16; 4],
    phase_u16: u16,
    duck: f32,
    local_vel: [f32; 2],
    max_terms: usize,
) -> u8 {
    let air_weights = cap_blend_terms(
        blend2d_weights(&AIR_POINTS, &AIR_TRIS, &AIR_HULL, local_vel),
        max_terms,
    );
    let build_branch = |tasks: &mut Vec<RecipeTask>, center: u16, nesw: [u16; 4]| -> u8 {
        let terms: smallvec::SmallVec<[(u16, u16, f32); 3]> = air_weights
            .iter()
            .map(|&(pt, w)| {
                let clip = match pt {
                    0 => center,
                    1..=4 => nesw[pt - 1],
                    _ => unreachable!(),
                };
                (clip, phase_u16, w)
            })
            .collect();
        emit_blend_chain(tasks, &terms)
    };
    if duck <= 0.02 {
        build_branch(tasks, stand_center, stand_nesw)
    } else if duck >= 0.98 {
        build_branch(tasks, crouch_center, crouch_nesw)
    } else {
        let s_id = build_branch(tasks, stand_center, stand_nesw);
        let c_id = build_branch(tasks, crouch_center, crouch_nesw);
        push_unmasked_blend(tasks, s_id, c_id, raw_unit(duck, 255) as u8)
    }
}

#[allow(clippy::too_many_arguments)]
fn build_ground_pose(
    tick: i32,
    tasks: &mut Vec<RecipeTask>,
    loco: &LocomotionClips,
    bank: LocomotionBank,
    state: &mut PawnSynthState,
    vel_world: [f32; 3],
    body_yaw: f32,
    local_fwd: f32,
    local_left: f32,
    h_speed: f32,
    duck: f32,
    advance_gait: bool,
    max_terms: usize,
) -> u8 {
    if state.planted_trans.is_some_and(|tr| tr.bank != bank) {
        state.planted_trans = None;
    }
    if duck > 0.25 {
        state.planted_trans = None;
        state.start_armed_tick = None;
        state.last_move_local = None;
        state.last_reversal_tick = None;
    }
    if h_speed <= 1.0 {
        if advance_gait {
            state.was_moving = false;
            state.planted_trans = None;
            state.start_armed_tick = None;
            if state
                .last_move_local
                .is_some_and(|(pt, _, _, _)| tick - pt > 14)
            {
                state.last_move_local = None;
            }
        }
        if advance_gait && state.landing_blend_ticks.is_none() {
            if let Some((turn_left, start_t)) = state.yaw_solver.stationary_turn_info() {
                let sec = ((tick - start_t).max(0) as f32) * SERVER_TICK_INTERVAL;
                let phase = (sec / 0.55).rem_euclid(1.0);
                let phase16 = raw_unit(phase, 65535) as u16;
                let w8 = raw_unit((sec / 0.12).clamp(0.0, 1.0), 255) as u8;
                let (turn_stand, turn_crouch) = if turn_left {
                    (loco.turn_left_45, loco.turn_left_45_crouch)
                } else {
                    (loco.turn_right_45, loco.turn_right_45_crouch)
                };
                if w8 >= 255 {
                    return emit_duck_clip_pair(tasks, turn_stand, turn_crouch, phase16, duck);
                } else if w8 > 0 {
                    let idle_id = emit_duck_clip_pair(tasks, loco.idle, loco.idle_crouch, 0, duck);
                    let turn_id = emit_duck_clip_pair(tasks, turn_stand, turn_crouch, phase16, duck);
                    return push_unmasked_blend(tasks, idle_id, turn_id, w8);
                }
            }
        }
        return emit_duck_clip_pair(tasks, loco.idle, loco.idle_crouch, 0, duck);
    }

    let just_started = advance_gait && !state.was_moving;
    if just_started {
        let rel_deg = angle_diff(vel_world[1].atan2(vel_world[0]).to_degrees(), body_yaw);
        let dir_idx = direction_id_from_rel_deg(rel_deg);
        state.gait_phase = f64::from(STANDING_ENTRY_OFFSETS[dir_idx]);
        state.was_moving = true;
    }

    let has_opposing_recent = state.last_move_local.is_some_and(|(pt, pf, pl, pspd)| {
        tick - pt <= 14 && pspd >= 70.0 && (pf * local_fwd + pl * local_left) < -0.35 * pspd * h_speed
    });
    let mut triggered_reversal = false;

    if advance_gait
        && duck <= 0.05
        && state.landing_blend_ticks.is_none()
        && h_speed >= 35.0
        && has_opposing_recent
    {
        if let Some((_, pf, pl, pspd)) = state.last_move_local {
            let rev_cooldown_ok = state
                .last_reversal_tick
                .map_or(true, |lt| tick - lt >= 8);
            if rev_cooldown_ok {
                let is_twitch = state
                    .last_reversal_tick
                    .is_some_and(|lt| tick - lt <= 29);
                let peak = pspd.max(h_speed);
                let axis = if pl.abs() >= pf.abs() {
                    if pl < 0.0 {
                        0 // e2w (moving E -> reversing W)
                    } else {
                        1 // w2e
                    }
                } else if pf > 0.0 {
                    2 // n2s
                } else {
                    3 // s2n
                };
                let crossleg = usize::from(state.gait_phase.rem_euclid(1.0) >= 0.5);
                let fallback_clip = if peak >= 175.0 {
                    loco.planted_rev_run[axis][crossleg]
                } else if peak >= 90.0 {
                    loco.planted_rev_walk[axis][crossleg]
                } else {
                    loco.planted_rev_slow[axis][crossleg]
                };
                let clip = if is_twitch {
                    if peak >= 155.0 {
                        loco.planted_fast_twitch.unwrap_or(fallback_clip)
                    } else {
                        loco.planted_fast_twitch_walk.unwrap_or(fallback_clip)
                    }
                } else {
                    fallback_clip
                };
                state.last_reversal_tick = Some(tick);
                let (dur, fade_in_sec, handoff_start_sec, handoff_dur_sec) = if is_twitch {
                    (0.28, 0.04, 0.08, 0.14)
                } else {
                    (0.45, 0.06, 0.10, 0.18)
                };
                state.planted_trans = Some(ActivePlantedTrans {
                    clip,
                    bank,
                    start_tick: tick,
                    dur,
                    fade_in_sec,
                    handoff_start_sec,
                    handoff_dur_sec,
                    from_idle: false,
                });
                state.start_armed_tick = None;
                triggered_reversal = true;
            }
        }
    }

    let mut trigger_start_dir: Option<usize> = None;
    if has_opposing_recent {
        state.start_armed_tick = None;
    } else if !triggered_reversal && just_started {
        if duck <= 0.05 && state.landing_blend_ticks.is_none() {
            if h_speed > 12.0 {
                let rel_deg = angle_diff(vel_world[1].atan2(vel_world[0]).to_degrees(), body_yaw);
                trigger_start_dir = Some(direction_id_from_rel_deg(rel_deg));
                state.start_armed_tick = None;
            } else {
                state.start_armed_tick = Some(tick);
            }
        }
    } else if !triggered_reversal && advance_gait {
        if let Some(armed) = state.start_armed_tick {
            if tick - armed > 3 || duck > 0.05 || state.landing_blend_ticks.is_some() {
                state.start_armed_tick = None;
            } else if h_speed > 12.0 && state.planted_trans.is_none() {
                let rel_deg = angle_diff(vel_world[1].atan2(vel_world[0]).to_degrees(), body_yaw);
                trigger_start_dir = Some(direction_id_from_rel_deg(rel_deg));
                state.start_armed_tick = None;
            }
        }
    }
    if let Some(dir_idx) = trigger_start_dir {
        state.planted_trans = Some(ActivePlantedTrans {
            clip: loco.planted_start[dir_idx],
            bank,
            start_tick: tick,
            dur: 0.5333,
            fade_in_sec: 0.10,
            handoff_start_sec: 0.11,
            handoff_dur_sec: 0.20,
            from_idle: true,
        });
    }
    if advance_gait && duck <= 0.05 {
        if h_speed >= 65.0 {
            state.last_move_local = Some((tick, local_fwd, local_left, h_speed));
        } else if state
            .last_move_local
            .is_some_and(|(pt, _, _, _)| tick - pt > 14)
        {
            state.last_move_local = None;
        }
    }

    let stand_weights_raw =
        blend2d_weights(&STANDING_POINTS, &STANDING_TRIS, &STANDING_HULL, [local_fwd, local_left]);
    if advance_gait {
        let mut avg_dur = 0.0f32;
        for &(pt, w) in &stand_weights_raw {
            let d = match pt {
                0 => 1.0,
                1..=8 => RUN_DUR,
                _ => WALK_DUR,
            };
            avg_dur += w * d;
        }
        let eff_dur = avg_dur * (1.0 - duck) + CROUCH_DUR * duck;
        state.gait_phase =
            (state.gait_phase + f64::from(SERVER_TICK_INTERVAL / eff_dur.max(0.1))).rem_euclid(1.0);
    }
    let phase_u16 = raw_unit(state.gait_phase as f32, 65535) as u16;
    let active_planted = if duck <= 0.05 && state.landing_blend_ticks.is_none() {
        state.planted_trans.and_then(|tr| {
            let age_sec = ((tick - tr.start_tick).max(0) as f32) * SERVER_TICK_INTERVAL;
            let end_sec = tr.handoff_start_sec + tr.handoff_dur_sec;
            if age_sec < end_sec && age_sec < tr.dur {
                Some((tr, age_sec))
            } else {
                None
            }
        })
    } else {
        None
    };
    if active_planted.is_none() {
        state.planted_trans = None;
    }

    if let Some((tr, age_sec)) = active_planted {
        let p16 =
            raw_unit(((age_sec + SERVER_TICK_INTERVAL) / tr.dur).clamp(0.0, 1.0), 65535) as u16;
        if age_sec < tr.handoff_start_sec {
            let w_in = raw_unit(
                ((age_sec + SERVER_TICK_INTERVAL) / tr.fade_in_sec).clamp(0.0, 1.0),
                255,
            ) as u8;
            if tr.from_idle {
                if w_in >= 255 {
                    return emit_blend_chain(tasks, &[(tr.clip, p16, 1.0)]);
                } else {
                    let idle_id = emit_blend_chain(tasks, &[(loco.idle, 0, 1.0)]);
                    let plant_id = emit_blend_chain(tasks, &[(tr.clip, p16, 1.0)]);
                    return push_unmasked_blend(tasks, idle_id, plant_id, w_in);
                }
            } else if w_in >= 255 {
                return emit_blend_chain(tasks, &[(tr.clip, p16, 1.0)]);
            } else {
                let sw = cap_blend_terms(stand_weights_raw, max_terms.min(2));
                let terms: smallvec::SmallVec<[(u16, u16, f32); 3]> = sw
                    .iter()
                    .map(|&(pt, w)| match pt {
                        0 => (loco.idle, 0, w),
                        1..=8 => (loco.run[pt - 1], phase_u16, w),
                        9..=16 => (loco.walk[pt - 9], phase_u16, w),
                        _ => unreachable!(),
                    })
                    .collect();
                let loco_id = emit_blend_chain(tasks, &terms);
                let plant_id = emit_blend_chain(tasks, &[(tr.clip, p16, 1.0)]);
                return push_unmasked_blend(tasks, loco_id, plant_id, w_in);
            }
        } else {
            let u = ((age_sec - tr.handoff_start_sec + SERVER_TICK_INTERVAL) / tr.handoff_dur_sec)
                .clamp(0.0, 1.0);
            let w_out = raw_unit(1.0 - (1.0 - u) * (1.0 - u), 255) as u8;
            if w_out >= 255 {
                state.planted_trans = None;
            } else {
                let sw = cap_blend_terms(stand_weights_raw, max_terms.min(2));
                let terms: smallvec::SmallVec<[(u16, u16, f32); 3]> = sw
                    .iter()
                    .map(|&(pt, w)| match pt {
                        0 => (loco.idle, 0, w),
                        1..=8 => (loco.run[pt - 1], phase_u16, w),
                        9..=16 => (loco.walk[pt - 9], phase_u16, w),
                        _ => unreachable!(),
                    })
                    .collect();
                let plant_id = emit_blend_chain(tasks, &[(tr.clip, p16, 1.0)]);
                let loco_id = emit_blend_chain(tasks, &terms);
                return push_unmasked_blend(tasks, plant_id, loco_id, w_out);
            }
        }
    }

    let stand_weights = cap_blend_terms(stand_weights_raw, max_terms);

    let build_stand = |tasks: &mut Vec<RecipeTask>| -> u8 {
        let terms: smallvec::SmallVec<[(u16, u16, f32); 3]> = stand_weights
            .iter()
            .map(|&(pt, w)| match pt {
                0 => (loco.idle, 0, w),
                1..=8 => (loco.run[pt - 1], phase_u16, w),
                9..=16 => (loco.walk[pt - 9], phase_u16, w),
                _ => unreachable!(),
            })
            .collect();
        emit_blend_chain(tasks, &terms)
    };
    let build_crouch = |tasks: &mut Vec<RecipeTask>| -> u8 {
        let cw = cap_blend_terms(
            blend2d_weights(&CROUCH_POINTS, &CROUCH_TRIS, &CROUCH_HULL, [local_fwd, local_left]),
            max_terms,
        );
        let terms: smallvec::SmallVec<[(u16, u16, f32); 3]> = cw
            .iter()
            .map(|&(pt, w)| match pt {
                0 => (loco.idle_crouch, 0, w),
                1..=8 => (loco.crouch[pt - 1], phase_u16, w),
                _ => unreachable!(),
            })
            .collect();
        emit_blend_chain(tasks, &terms)
    };

    if duck <= 0.02 {
        build_stand(tasks)
    } else if duck >= 0.98 {
        build_crouch(tasks)
    } else {
        let s_id = build_stand(tasks);
        let c_id = build_crouch(tasks);
        push_unmasked_blend(tasks, s_id, c_id, raw_unit(duck, 255) as u8)
    }
}

#[allow(clippy::too_many_arguments)]
fn build_pawn_recipe_into(
    tick: i32,
    clock: u32,
    body_yaw: f32,
    vel_world: [f32; 3],
    on_ground: bool,
    actions: PawnTickActions,
    state: &mut PawnSynthState,
    wpn_name: &str,
    profiles: &SynthProfiles,
    tasks: &mut Vec<RecipeTask>,
    top_out: &mut Vec<u8>,
    pay_out: &mut Vec<u8>,
) -> Result<()> {
    tasks.clear();
    let wpn = profiles.weapon_for(wpn_name);
    let loco = profiles.loco(wpn.bank);
    let duck = state.snap.duck_amount.clamp(0.0, 1.0);
    let crouched = duck >= 0.5;
    let alive = state.snap.life_state == 0 && state.snap.health > 0;

    // Weapon & combat action state updates (equip / silencer / reload / pinpull / fire / defuse / flinch)
    if alive {
        let active_h = state.snap.active_weapon_handle;
        let prev_weapon_handle = state.last_weapon_handle;
        let wpn_changed = active_h != state.last_weapon_handle && active_h != INVALID_EHANDLE;
        state.last_weapon_handle = active_h;

        if active_h != prev_weapon_handle
            && prev_weapon_handle != 0
            && prev_weapon_handle != INVALID_EHANDLE
        {
            state.drawn_weapons.insert(prev_weapon_handle);
        }

        if wpn_changed {
            state.pin_pulled = false;
            state.pin_pull_start_tick = None;
            state.c4_planting_start_tick = None;
            state.in_reload = false;
            state.elite_left_hand = false;
            if !actions.fire_pulse {
                state.last_shoot_tick = None;
                state.last_shoot_wpn = None;
            }
        }
        if actions.pin_pull_start {
            state.pin_pulled = true;
            state.pin_pull_start_tick = Some(tick);
        }
        if actions.pin_pull_end {
            state.pin_pulled = false;
            state.pin_pull_start_tick = None;
        }
        if actions.c4_plant_start && wpn_name == "weapon_c4" {
            state.c4_planting_start_tick = Some(tick);
        }
        if actions.c4_plant_end || wpn_name != "weapon_c4" {
            state.c4_planting_start_tick = None;
        }
        if state.snap.flash_duration > 0.15 {
            if state.flash_start_tick.is_none()
                || (state.snap.flash_duration - state.flash_dur).abs() > 0.15
            {
                state.flash_start_tick = Some(tick);
                state.flash_dur = state.snap.flash_duration;
            }
        } else {
            state.flash_start_tick = None;
            state.flash_dur = 0.0;
        }

        if actions.equip_pulse || wpn_changed {
            state.in_reload = false;
            let (draw_stand, draw_crouch, draw_dur) = if wpn_name == "weapon_cz75a" {
                if state.drawn_weapons.contains(&active_h) {
                    if let Some(d2) = wpn.draw2 {
                        (d2, wpn.draw2_crouch.unwrap_or(d2), 1.0f32)
                    } else {
                        (wpn.draw, wpn.draw_crouch, wpn.meta.draw_dur)
                    }
                } else {
                    (wpn.draw, wpn.draw_crouch, wpn.meta.draw_dur)
                }
            } else if let Some(d2) = wpn.draw2 {
                let rare_roll = (active_h.wrapping_mul(2_654_435_761)
                    ^ (tick as u32).wrapping_mul(2_246_822_519))
                    % 5
                    == 0;
                if rare_roll {
                    (d2, wpn.draw2_crouch.unwrap_or(d2), wpn.meta.draw_dur)
                } else {
                    (wpn.draw, wpn.draw_crouch, wpn.meta.draw_dur)
                }
            } else {
                (wpn.draw, wpn.draw_crouch, wpn.meta.draw_dur)
            };
            if active_h != INVALID_EHANDLE && active_h != 0 {
                state.drawn_weapons.insert(active_h);
            }
            state.upper_action = Some(ActiveUpperAction {
                kind: ActiveActionKind::Draw,
                start_tick: tick,
                duration: draw_dur,
                ending_frac: wpn.meta.draw_ending_frac,
                clip_stand: draw_stand,
                clip_crouch: draw_crouch,
            });
        } else if actions.silencer_attach || actions.silencer_detach {
            let clip_opt = if actions.silencer_attach {
                wpn.silencer_attach
            } else {
                wpn.silencer_detach
            };
            if let Some(clip) = clip_opt {
                state.upper_action = Some(ActiveUpperAction {
                    kind: ActiveActionKind::Silencer,
                    start_tick: tick,
                    duration: 2.0,
                    ending_frac: 0.85,
                    clip_stand: clip,
                    clip_crouch: clip,
                });
            }
        } else if actions.reload_pulse {
            let rel_pair = if actions.reload_stealth {
                wpn.reload_silent
                    .map(|rs| (rs, wpn.reload_crouch_silent.unwrap_or(rs)))
                    .or_else(|| {
                        wpn.reload
                            .map(|r| (r, wpn.reload_crouch.unwrap_or(r)))
                    })
            } else if actions.reload_second_mag {
                if actions.reload_empty {
                    wpn.reload2_empty
                        .map(|r| (r, wpn.reload2_empty_crouch.unwrap_or(r)))
                        .or_else(|| {
                            wpn.reload2
                                .map(|r| (r, wpn.reload2_crouch.unwrap_or(r)))
                        })
                        .or_else(|| {
                            wpn.reload
                                .map(|r| (r, wpn.reload_crouch.unwrap_or(r)))
                        })
                } else {
                    wpn.reload2
                        .map(|r| (r, wpn.reload2_crouch.unwrap_or(r)))
                        .or_else(|| {
                            wpn.reload
                                .map(|r| (r, wpn.reload_crouch.unwrap_or(r)))
                        })
                }
            } else {
                wpn.reload
                    .map(|r| (r, wpn.reload_crouch.unwrap_or(r)))
            };
            if let Some((rel_stand, rel_crouch)) = rel_pair {
                if state.in_reload
                    && state
                        .upper_action
                        .as_ref()
                        .is_some_and(|a| matches!(a.kind, ActiveActionKind::Reload) && tick - a.start_tick <= 4)
                {
                    if actions.reload_stealth || actions.reload_second_mag {
                        if let Some(ref mut act) = state.upper_action {
                            act.clip_stand = rel_stand;
                            act.clip_crouch = rel_crouch;
                        }
                    }
                } else {
                    state.in_reload = true;
                    state.upper_action = Some(ActiveUpperAction {
                        kind: ActiveActionKind::Reload,
                        start_tick: tick,
                        duration: wpn.meta.reload_dur,
                        ending_frac: wpn.meta.reload_ending_frac,
                        clip_stand: rel_stand,
                        clip_crouch: rel_crouch,
                    });
                }
            }
        }

        if actions.reload_stealth_upgrade && state.in_reload {
            if let Some(ref mut act) = state.upper_action {
                if matches!(act.kind, ActiveActionKind::Reload) {
                    if let Some(rs) = wpn.reload_silent {
                        act.clip_stand = rs;
                        act.clip_crouch = wpn.reload_crouch_silent.unwrap_or(rs);
                    }
                }
            }
        }

        if actions.reload_end_pulse {
            state.in_reload = false;
            if let Some(ref mut act) = state.upper_action {
                if matches!(act.kind, ActiveActionKind::Reload) {
                    let target_elapsed = act.duration * act.ending_frac.max(0.82);
                    let target_start = tick - (target_elapsed * 64.0).round() as i32;
                    act.start_tick = act.start_tick.min(target_start);
                }
            }
        }

        if actions.fire_pulse {
            state.in_reload = false;
            state.pin_pulled = false;
            state.pin_pull_start_tick = None;
            state.last_shoot_tick = Some(tick);
            let shoot_wpn_name = actions.throw_wpn_override.unwrap_or(wpn_name);
            state.last_shoot_wpn = Some(shoot_wpn_name.to_string());
            state.last_shoot_backstab = actions.knife_backstab;
            state.last_shoot_alt = if shoot_wpn_name == "weapon_elite" {
                state.elite_left_hand = !state.elite_left_hand;
                state.elite_left_hand
            } else if actions.throw_wpn_override.is_some()
                || profiles.weapon_for(shoot_wpn_name).pullpin.is_some()
            {
                actions.throw_strength < 0.35
            } else {
                actions.secondary_attack
            };
            if matches!(
                state.upper_action.as_ref().map(|a| &a.kind),
                Some(ActiveActionKind::Reload) | Some(ActiveActionKind::Silencer)
            ) {
                state.upper_action = None;
            }
        }

        if state.snap.is_defusing {
            if state.defuse_start_tick.is_none() {
                state.defuse_start_tick = Some(tick);
            }
        } else {
            state.defuse_start_tick = None;
        }
        if let Some(group) = actions.flinch_group {
            state.flinch = Some((tick, group));
        }
    } else {
        state.in_reload = false;
        state.pin_pulled = false;
        state.pin_pull_start_tick = None;
        state.c4_planting_start_tick = None;
        state.flash_start_tick = None;
        state.flash_dur = 0.0;
        state.defuse_start_tick = None;
        state.flinch = None;
        state.upper_action = None;
        state.last_shoot_tick = None;
        state.last_shoot_backstab = false;
        state.last_shoot_wpn = None;
    }

    // Track airborne / landing transitions
    if !alive || state.snap.move_type == 9 {
        if !alive {
            state.was_moving = false;
        }
        state.planted_trans = None;
        state.start_armed_tick = None;
        state.last_move_local = None;
        state.last_reversal_tick = None;
        state.air_ticks = 0;
        state.jumped = false;
        state.inair_phase = 0.0;
        state.land_age_ticks = None;
        state.landing_blend_ticks = None;
        state.landing_from_jump = false;
        state.landing_jump_phase = 0.0;
        state.had_ground_pose = false;
    } else if !on_ground {
        state.planted_trans = None;
        state.start_armed_tick = None;
        state.last_move_local = None;
        state.last_reversal_tick = None;
        if state.was_on_ground {
            state.air_ticks = 0;
            state.jumped = actions.jump_pulse || vel_world[2] > 60.0;
            state.inair_phase = 0.0;
        } else {
            state.air_ticks += 1;
        }
        state.land_age_ticks = None;
        state.landing_blend_ticks = None;
        state.landing_from_jump = false;
    } else {
        if !state.was_on_ground && state.air_ticks >= 3 {
            let prev_air_sec = (state.air_ticks as f32) * SERVER_TICK_INTERVAL;
            state.landing_from_jump = state.jumped && prev_air_sec < JUMP_HOLD_DUR;
            state.landing_jump_phase = (prev_air_sec / JUMP_DUR).clamp(0.0, 1.0);
            state.land_age_ticks = Some(0);
            state.landing_blend_ticks = Some(0);
        } else {
            if let Some(age) = state.land_age_ticks {
                let next = age + 1;
                if (next as f32) * SERVER_TICK_INTERVAL >= JUMP_ADD_LAND_DUR {
                    state.land_age_ticks = None;
                } else {
                    state.land_age_ticks = Some(next);
                }
            }
            if let Some(blend_age) = state.landing_blend_ticks {
                let next = blend_age + 1;
                if next >= LAND_BLEND_TICKS {
                    state.landing_blend_ticks = None;
                } else {
                    state.landing_blend_ticks = Some(next);
                }
            }
        }
        state.air_ticks = 0;
        state.jumped = false;
        state.had_ground_pose = true;
    }
    state.was_on_ground = on_ground;

    // Project horizontal velocity into body-local frame (+X=forward/N, +Y=left/W, -Y=right/E)
    let yaw_rad = body_yaw.to_radians();
    let (sy, cy) = yaw_rad.sin_cos();
    let local_fwd = vel_world[0] * cy + vel_world[1] * sy;
    let local_left = -vel_world[0] * sy + vel_world[1] * cy;
    let h_speed = (local_fwd * local_fwd + local_left * local_left).sqrt();

    // 1) Lower-body locomotion root
    let eff_inair_dur = INAIR_STAND_DUR * (1.0 - duck) + INAIR_CROUCH_DUR * duck;
    let mid_crouch = duck > 0.02 && duck < 0.98;
    let lower_root = if !alive {
        emit_duck_clip_pair(tasks, loco.idle, loco.idle_crouch, 0, duck)
    } else if state.snap.move_type == 9 {
        if vel_world[2].abs() > 1.0 || h_speed > 1.0 {
            let sign = if vel_world[2] >= -1.0 { 1.0 } else { -1.0 };
            state.ladder_phase =
                (state.ladder_phase + f64::from(sign * SERVER_TICK_INTERVAL / LADDER_DUR))
                    .rem_euclid(1.0);
        }
        let t16 = raw_unit(state.ladder_phase as f32, 65535) as u16;
        let eye_rad = state.snap.eye_angles[1].to_radians();
        let ln = state.snap.ladder_normal;
        let facing_away = (ln[0] * eye_rad.cos() + ln[1] * eye_rad.sin()) > 0.15;
        let (l_fast, l_crouch) = if facing_away {
            (loco.ladder_back_fast, loco.ladder_back_crouch)
        } else {
            (loco.ladder_fast, loco.ladder_crouch)
        };
        emit_duck_clip_pair(tasks, l_fast, l_crouch, t16, duck)
    } else if !on_ground {
        let air_sec = (state.air_ticks as f32) * SERVER_TICK_INTERVAL;
        let in_jump_phase = state.jumped && air_sec < JUMP_DUR;
        let in_jump_to_inair = in_jump_phase && air_sec > JUMP_HOLD_DUR;
        if !in_jump_phase || in_jump_to_inair {
            state.inair_phase = (state.inair_phase
                + f64::from(SERVER_TICK_INTERVAL / eff_inair_dur.max(0.1)))
            .rem_euclid(1.0);
        }
        let inair_t16 = raw_unit(state.inair_phase as f32, 65535) as u16;
        let takeoff_w8 = if state.had_ground_pose && state.air_ticks < TAKEOFF_BLEND_TICKS - 1 {
            let air_w =
                ((state.air_ticks + 1) as f32 / (TAKEOFF_BLEND_TICKS as f32)).clamp(0.0, 1.0);
            Some(raw_unit(air_w, 255) as u8)
        } else {
            None
        };
        let in_takeoff_blend = takeoff_w8.is_some_and(|w| w > 0 && w < 255);
        let max_terms = if (in_takeoff_blend || in_jump_to_inair) && mid_crouch {
            2
        } else {
            3
        };
        let build_target_air = |tasks: &mut Vec<RecipeTask>| -> u8 {
            if in_jump_phase {
                let jump_t16 = raw_unit((air_sec / JUMP_DUR).clamp(0.0, 1.0), 65535) as u16;
                if in_jump_to_inair {
                    let t = ((air_sec - JUMP_HOLD_DUR) / (JUMP_DUR - JUMP_HOLD_DUR)).clamp(0.0, 1.0);
                    let blend_inair = t * t * (3.0 - 2.0 * t);
                    let w8 = raw_unit(blend_inair, 255) as u8;
                    if w8 == 0 {
                        build_air_pose(
                            tasks,
                            loco.jump_stand,
                            loco.jump_nesw,
                            loco.jump_crouch_stand,
                            loco.jump_crouch_nesw,
                            jump_t16,
                            duck,
                            [local_fwd, local_left],
                            max_terms,
                        )
                    } else if w8 >= 255 {
                        build_air_pose(
                            tasks,
                            loco.inair_stand,
                            loco.inair_nesw,
                            loco.inair_crouch_stand,
                            loco.inair_crouch_nesw,
                            inair_t16,
                            duck,
                            [local_fwd, local_left],
                            max_terms,
                        )
                    } else {
                        let jump_id = build_air_pose(
                            tasks,
                            loco.jump_stand,
                            loco.jump_nesw,
                            loco.jump_crouch_stand,
                            loco.jump_crouch_nesw,
                            jump_t16,
                            duck,
                            [local_fwd, local_left],
                            max_terms,
                        );
                        let inair_id = build_air_pose(
                            tasks,
                            loco.inair_stand,
                            loco.inair_nesw,
                            loco.inair_crouch_stand,
                            loco.inair_crouch_nesw,
                            inair_t16,
                            duck,
                            [local_fwd, local_left],
                            max_terms,
                        );
                        push_unmasked_blend(tasks, jump_id, inair_id, w8)
                    }
                } else {
                    build_air_pose(
                        tasks,
                        loco.jump_stand,
                        loco.jump_nesw,
                        loco.jump_crouch_stand,
                        loco.jump_crouch_nesw,
                        jump_t16,
                        duck,
                        [local_fwd, local_left],
                        max_terms,
                    )
                }
            } else {
                build_air_pose(
                    tasks,
                    loco.inair_stand,
                    loco.inair_nesw,
                    loco.inair_crouch_stand,
                    loco.inair_crouch_nesw,
                    inair_t16,
                    duck,
                    [local_fwd, local_left],
                    max_terms,
                )
            }
        };

        match takeoff_w8 {
            Some(0) => build_ground_pose(
                tick,
                tasks,
                loco,
                wpn.bank,
                state,
                vel_world,
                body_yaw,
                local_fwd,
                local_left,
                h_speed,
                duck,
                false,
                max_terms,
            ),
            Some(w8) if w8 < 255 => {
                let ground_id = build_ground_pose(
                    tick,
                    tasks,
                    loco,
                    wpn.bank,
                    state,
                    vel_world,
                    body_yaw,
                    local_fwd,
                    local_left,
                    h_speed,
                    duck,
                    false,
                    max_terms,
                );
                let air_id = build_target_air(tasks);
                push_unmasked_blend(tasks, ground_id, air_id, w8)
            }
            _ => build_target_air(tasks),
        }
    } else if let Some(land_t) = state
        .landing_blend_ticks
        .filter(|&t| t < LAND_BLEND_TICKS - 1)
    {
        let t = ((land_t + 1) as f32 / (LAND_BLEND_TICKS as f32)).clamp(0.0, 1.0);
        let ground_w = 1.0 - (1.0 - t) * (1.0 - t);
        let w8 = raw_unit(ground_w, 255) as u8;
        let max_terms = if mid_crouch { 2 } else { 3 };
        if state.landing_from_jump {
            state.landing_jump_phase =
                (state.landing_jump_phase + SERVER_TICK_INTERVAL / JUMP_DUR).min(1.0);
        } else {
            state.inair_phase = (state.inair_phase
                + f64::from(SERVER_TICK_INTERVAL / eff_inair_dur.max(0.1)))
            .rem_euclid(1.0);
        }
        if w8 == 0 {
            let (sc, sn, cc, cn, p16) = if state.landing_from_jump {
                (
                    loco.jump_stand,
                    loco.jump_nesw,
                    loco.jump_crouch_stand,
                    loco.jump_crouch_nesw,
                    raw_unit(state.landing_jump_phase, 65535) as u16,
                )
            } else {
                (
                    loco.inair_stand,
                    loco.inair_nesw,
                    loco.inair_crouch_stand,
                    loco.inair_crouch_nesw,
                    raw_unit(state.inair_phase as f32, 65535) as u16,
                )
            };
            build_air_pose(tasks, sc, sn, cc, cn, p16, duck, [local_fwd, local_left], max_terms)
        } else if w8 >= 255 {
            build_ground_pose(
                tick,
                tasks,
                loco,
                wpn.bank,
                state,
                vel_world,
                body_yaw,
                local_fwd,
                local_left,
                h_speed,
                duck,
                true,
                3,
            )
        } else {
            let (sc, sn, cc, cn, p16) = if state.landing_from_jump {
                (
                    loco.jump_stand,
                    loco.jump_nesw,
                    loco.jump_crouch_stand,
                    loco.jump_crouch_nesw,
                    raw_unit(state.landing_jump_phase, 65535) as u16,
                )
            } else {
                (
                    loco.inair_stand,
                    loco.inair_nesw,
                    loco.inair_crouch_stand,
                    loco.inair_crouch_nesw,
                    raw_unit(state.inair_phase as f32, 65535) as u16,
                )
            };
            let air_id = build_air_pose(
                tasks,
                sc,
                sn,
                cc,
                cn,
                p16,
                duck,
                [local_fwd, local_left],
                max_terms,
            );
            let ground_id = build_ground_pose(
                tick,
                tasks,
                loco,
                wpn.bank,
                state,
                vel_world,
                body_yaw,
                local_fwd,
                local_left,
                h_speed,
                duck,
                true,
                max_terms,
            );
            push_unmasked_blend(tasks, air_id, ground_id, w8)
        }
    } else {
        build_ground_pose(
            tick,
            tasks,
            loco,
            wpn.bank,
            state,
            vel_world,
            body_yaw,
            local_fwd,
            local_left,
            h_speed,
            duck,
            true,
            3,
        )
    };

    // 2) Upper-body weapon idle (masked onto upper body, smoothly blended by duck)
    let wpn_idle_idx = emit_duck_clip_pair(tasks, wpn.idle, wpn.idle_crouch, 0, duck);
    let mut upper_root = tasks.len() as u8;
    tasks.push(RecipeTask {
        type_id: TASK_BLEND,
        dependencies: smallvec::smallvec![lower_root, wpn_idle_idx],
        payload: TaskPayload::Blend {
            weight_raw8: 255,
            mask: Some(smallvec::smallvec![MaskOp::Named {
                mask_index: profiles.upper_body_mask_idx,
            }]),
        },
    });

    // 3) Draw / Reload / Silencer / Grenade Pin-Pull / Defuse overlay (type 10 masked blend)
    let mut action_active = false;
    let mut action_ending = false;
    let mut disable_hand_ik = false;

    let mut act_opt = state.upper_action.clone();
    if let Some(ref mut act) = act_opt {
        let mut elapsed_sec = ((tick - act.start_tick).max(0) as f32) * SERVER_TICK_INTERVAL;
        if elapsed_sec >= act.duration
            && matches!(act.kind, ActiveActionKind::Reload)
            && state.in_reload
            && matches!(
                wpn_name,
                "weapon_nova" | "weapon_xm1014" | "weapon_sawedoff"
            )
        {
            act.start_tick = tick;
            if let Some(ref mut stored) = state.upper_action {
                stored.start_tick = tick;
            }
            elapsed_sec = 0.0;
        }
        if elapsed_sec < act.duration {
            let phase = (elapsed_sec / act.duration).clamp(0.0, 1.0);
            let clip = if crouched { act.clip_crouch } else { act.clip_stand };
            let sample_idx = tasks.len() as u8;
            tasks.push(RecipeTask {
                type_id: TASK_SAMPLE,
                dependencies: smallvec::SmallVec::new(),
                payload: TaskPayload::Sample {
                    resource_index: clip,
                    normalized_time_raw16: raw_unit(phase, 65535) as u16,
                },
            });
            let fade_in = ((elapsed_sec + SERVER_TICK_INTERVAL) / 0.1).clamp(0.0, 1.0);
            let fade_out = if phase >= act.ending_frac {
                let tail = ((1.0 - phase) / (1.0 - act.ending_frac).max(0.05)).clamp(0.0, 1.0);
                tail
            } else {
                1.0
            };
            let blend_w = raw_unit(fade_in.min(fade_out), 255) as u8;
            let overlay_idx = tasks.len() as u8;
            tasks.push(RecipeTask {
                type_id: TASK_BLEND_OVERLAY,
                dependencies: smallvec::smallvec![upper_root, sample_idx],
                payload: TaskPayload::Blend {
                    weight_raw8: blend_w,
                    mask: Some(smallvec::smallvec![MaskOp::Named {
                        mask_index: profiles.upper_body_mask_idx,
                    }]),
                },
            });
            upper_root = overlay_idx;

            action_ending = phase >= act.ending_frac;
            action_active = !action_ending;
            disable_hand_ik = match act.kind {
                ActiveActionKind::Draw => elapsed_sec <= 0.3,
                ActiveActionKind::Reload | ActiveActionKind::Silencer => !action_ending,
            };
        } else {
            state.upper_action = None;
        }
    } else if alive && state.pin_pulled {
        if let Some(pin_stand) = wpn.pullpin {
            let start_t = state.pin_pull_start_tick.unwrap_or(tick);
            let elapsed_sec = ((tick - start_t).max(0) as f32) * SERVER_TICK_INTERVAL;
            let phase = (elapsed_sec / 0.35).clamp(0.0, 1.0);
            let pin_crouch = wpn.pullpin_crouch.unwrap_or(pin_stand);
            let sample_idx =
                emit_duck_clip_pair(tasks, pin_stand, pin_crouch, raw_unit(phase, 65535) as u16, duck);
            let blend_w = raw_unit(((elapsed_sec + SERVER_TICK_INTERVAL) / 0.1).clamp(0.0, 1.0), 255) as u8;
            let overlay_idx = tasks.len() as u8;
            tasks.push(RecipeTask {
                type_id: TASK_BLEND_OVERLAY,
                dependencies: smallvec::smallvec![upper_root, sample_idx],
                payload: TaskPayload::Blend {
                    weight_raw8: blend_w,
                    mask: Some(smallvec::smallvec![MaskOp::Named {
                        mask_index: profiles.upper_body_mask_idx,
                    }]),
                },
            });
            upper_root = overlay_idx;
            action_active = true;
            disable_hand_ik = true;
        }
    } else if let Some(plant_start) = state.c4_planting_start_tick {
        if alive && wpn_name == "weapon_c4" {
            let elapsed_sec = ((tick - plant_start).max(0) as f32) * SERVER_TICK_INTERVAL;
            let phase = (elapsed_sec / 3.0).clamp(0.0, 1.0);
            let sample_idx = emit_duck_clip_pair(
                tasks,
                profiles.planting,
                profiles.planting_crouch,
                raw_unit(phase, 65535) as u16,
                duck,
            );
            let blend_w =
                raw_unit(((elapsed_sec + SERVER_TICK_INTERVAL) / 0.12).clamp(0.0, 1.0), 255) as u8;
            let overlay_idx = tasks.len() as u8;
            tasks.push(RecipeTask {
                type_id: TASK_BLEND_OVERLAY,
                dependencies: smallvec::smallvec![upper_root, sample_idx],
                payload: TaskPayload::Blend {
                    weight_raw8: blend_w,
                    mask: Some(smallvec::smallvec![MaskOp::Named {
                        mask_index: profiles.upper_body_mask_idx,
                    }]),
                },
            });
            upper_root = overlay_idx;
            action_active = true;
            disable_hand_ik = true;
        }
    } else if let Some(defuse_start) = state.defuse_start_tick {
        if alive {
            let elapsed_sec = ((tick - defuse_start).max(0) as f32) * SERVER_TICK_INTERVAL;
            let (clip_stand, clip_crouch, phase) = if elapsed_sec < 0.45 {
                (
                    loco.defuse_enter,
                    loco.defuse_crouch_enter,
                    (elapsed_sec / 0.45).clamp(0.0, 1.0),
                )
            } else {
                (
                    loco.defuse_loop,
                    loco.defuse_crouch_loop,
                    ((elapsed_sec - 0.45) / 1.5).rem_euclid(1.0),
                )
            };
            let sample_idx = emit_duck_clip_pair(
                tasks,
                clip_stand,
                clip_crouch,
                raw_unit(phase, 65535) as u16,
                duck,
            );
            let blend_w = raw_unit(((elapsed_sec + SERVER_TICK_INTERVAL) / 0.15).clamp(0.0, 1.0), 255) as u8;
            let overlay_idx = tasks.len() as u8;
            tasks.push(RecipeTask {
                type_id: TASK_BLEND_OVERLAY,
                dependencies: smallvec::smallvec![upper_root, sample_idx],
                payload: TaskPayload::Blend {
                    weight_raw8: blend_w,
                    mask: Some(smallvec::smallvec![MaskOp::Named {
                        mask_index: profiles.upper_body_mask_idx,
                    }]),
                },
            });
            upper_root = overlay_idx;
            action_active = true;
            disable_hand_ik = true;
        }
    } else if let Some(flash_start) = state.flash_start_tick {
        if alive && tasks.len() <= 24 {
            let elapsed_sec = ((tick - flash_start).max(0) as f32) * SERVER_TICK_INTERVAL;
            let max_dur = (state.flash_dur + 0.3).clamp(0.4, 6.0);
            if elapsed_sec < max_dur {
                let phase = (elapsed_sec / 1.5).rem_euclid(1.0);
                let sample_idx = emit_duck_clip_pair(
                    tasks,
                    profiles.flashed,
                    profiles.flashed_crouch,
                    raw_unit(phase, 65535) as u16,
                    duck,
                );
                let fade_in = ((elapsed_sec + SERVER_TICK_INTERVAL) / 0.15).clamp(0.0, 1.0);
                let fade_out = ((max_dur - elapsed_sec) / 0.4).clamp(0.0, 1.0);
                let blend_w = raw_unit(fade_in.min(fade_out), 255) as u8;
                if blend_w > 0 {
                    let overlay_idx = tasks.len() as u8;
                    tasks.push(RecipeTask {
                        type_id: TASK_BLEND_OVERLAY,
                        dependencies: smallvec::smallvec![upper_root, sample_idx],
                        payload: TaskPayload::Blend {
                            weight_raw8: blend_w,
                            mask: Some(smallvec::smallvec![MaskOp::Named {
                                mask_index: profiles.upper_body_mask_idx,
                            }]),
                        },
                    });
                    upper_root = overlay_idx;
                    disable_hand_ik = true;
                }
            } else {
                state.flash_start_tick = None;
                state.flash_dur = 0.0;
            }
        }
    }

    // 4) Firing recoil / grenade throw / knife slash overlay (type 8 masked blend)
    if let Some(shoot_tick) = state.last_shoot_tick {
        let shoot_wpn = state
            .last_shoot_wpn
            .as_deref()
            .map(|n| profiles.weapon_for(n))
            .unwrap_or(wpn);
        let shoot_clip_opt = if state.last_shoot_backstab {
            if crouched {
                shoot_wpn
                    .shoot_backstab_crouch
                    .or(shoot_wpn.shoot_backstab)
                    .or(shoot_wpn.shoot_alt)
                    .or(shoot_wpn.shoot)
            } else {
                shoot_wpn
                    .shoot_backstab
                    .or(shoot_wpn.shoot_alt)
                    .or(shoot_wpn.shoot)
            }
        } else if state.last_shoot_alt {
            shoot_wpn.shoot_alt.or(shoot_wpn.shoot)
        } else if crouched {
            shoot_wpn.shoot_crouch.or(shoot_wpn.shoot)
        } else {
            shoot_wpn.shoot
        };
        if let Some(shoot_clip) = shoot_clip_opt {
            let age_sec = ((tick - shoot_tick).max(0) as f32) * SERVER_TICK_INTERVAL;
            let dur = shoot_wpn.meta.shoot_dur.max(0.2);
            if age_sec < dur {
                let phase = (age_sec / dur).clamp(0.0, 1.0);
                let sample_idx = tasks.len() as u8;
                tasks.push(RecipeTask {
                    type_id: TASK_SAMPLE,
                    dependencies: smallvec::SmallVec::new(),
                    payload: TaskPayload::Sample {
                        resource_index: shoot_clip,
                        normalized_time_raw16: raw_unit(phase, 65535) as u16,
                    },
                });
                let fade_in = ((age_sec + SERVER_TICK_INTERVAL) / 0.04).clamp(0.0, 1.0);
                let hold_end = if dur >= 0.75 { 0.75 } else { 0.50 };
                let fade_out = if phase > hold_end {
                    (1.0 - (phase - hold_end) / (1.0 - hold_end)).clamp(0.0, 1.0)
                } else {
                    1.0
                };
                let w8 = (raw_unit(fade_in.min(fade_out), 255) as u8).max(1);
                let shoot_blend = tasks.len() as u8;
                tasks.push(RecipeTask {
                    type_id: TASK_BLEND,
                    dependencies: smallvec::smallvec![upper_root, sample_idx],
                    payload: TaskPayload::Blend {
                        weight_raw8: w8,
                        mask: Some(smallvec::smallvec![MaskOp::Named {
                            mask_index: profiles.upper_body_mask_idx,
                        }]),
                    },
                });
                upper_root = shoot_blend;
            } else {
                state.last_shoot_tick = None;
                state.last_shoot_wpn = None;
            }
        } else {
            state.last_shoot_tick = None;
            state.last_shoot_wpn = None;
        }
    }

    // 5) Jump start / Landing additive pulse (type 8 unmasked blend, ramps 0 -> 255 -> 0)
    if alive && !on_ground && state.jumped && state.snap.move_type != 9 {
        let sec = (state.air_ticks as f32) * SERVER_TICK_INTERVAL;
        if sec < JUMP_ADD_START_DUR {
            let phase = (sec / JUMP_ADD_START_DUR).clamp(0.0, 1.0);
            let fade_in = (((state.air_ticks + 1) as f32) * (5.0 / 64.0)).clamp(0.0, 1.0);
            let fade_out = if phase > 0.84 {
                ((1.0 - phase) / 0.16).clamp(0.0, 1.0)
            } else {
                1.0
            };
            let w8 = raw_unit(fade_in.min(fade_out), 255) as u8;
            if w8 > 0 {
                let add_idx = emit_duck_clip_pair(
                    tasks,
                    loco.jump_add_start,
                    loco.jump_add_crouch_start,
                    raw_unit(phase, 65535) as u16,
                    duck,
                );
                let blend_idx = tasks.len() as u8;
                tasks.push(RecipeTask {
                    type_id: TASK_BLEND,
                    dependencies: smallvec::smallvec![upper_root, add_idx],
                    payload: TaskPayload::Blend {
                        weight_raw8: w8,
                        mask: None,
                    },
                });
                upper_root = blend_idx;
            }
        }
    } else if alive && on_ground && state.snap.move_type != 9 {
        if let Some(land_age) = state.land_age_ticks {
            let sec = (land_age as f32) * SERVER_TICK_INTERVAL;
            let phase = (sec / JUMP_ADD_LAND_DUR).clamp(0.0, 1.0);
            let fade_in = ((((land_age + 1) as f32) * SERVER_TICK_INTERVAL) / 0.12).clamp(0.0, 1.0);
            let fade_out = if phase > 0.84 {
                ((1.0 - phase) / 0.16).clamp(0.0, 1.0)
            } else {
                1.0
            };
            let w8 = raw_unit(fade_in.min(fade_out), 255) as u8;
            if w8 > 0 {
                let add_idx = emit_duck_clip_pair(
                    tasks,
                    loco.jump_add_land,
                    loco.jump_add_crouch_land,
                    raw_unit(phase, 65535) as u16,
                    duck,
                );
                let blend_idx = tasks.len() as u8;
                tasks.push(RecipeTask {
                    type_id: TASK_BLEND,
                    dependencies: smallvec::smallvec![upper_root, add_idx],
                    payload: TaskPayload::Blend {
                        weight_raw8: w8,
                        mask: None,
                    },
                });
                upper_root = blend_idx;
            }
        }
    }

    // 5.5) Hit flinch additive pulse (type 8 unmasked blend, guarded for task/payload bounds)
    if alive && tasks.len() <= 26 {
        if let Some((flinch_t, group)) = state.flinch {
            let age_sec = ((tick - flinch_t).max(0) as f32) * SERVER_TICK_INTERVAL;
            let dur = 0.35f32;
            if age_sec < dur {
                let phase = (age_sec / dur).clamp(0.0, 1.0);
                let fade_in = ((age_sec + SERVER_TICK_INTERVAL) / 0.05).clamp(0.0, 1.0);
                let fade_out = if phase > 0.50 {
                    ((1.0 - phase) / 0.50).clamp(0.0, 1.0)
                } else {
                    1.0
                };
                let w8 = raw_unit(fade_in.min(fade_out) * (180.0 / 255.0), 255) as u8;
                if w8 > 0 {
                    let flinch_clip = match group {
                        1 => loco.flinch_head,
                        3 => loco.flinch_stomach,
                        4 => loco.flinch_arm_left,
                        5 => loco.flinch_arm_right,
                        6 => loco.flinch_leg_left,
                        7 => loco.flinch_leg_right,
                        8 => loco.flinch_molotov,
                        _ => loco.flinch_chest,
                    };
                    let sample_idx = tasks.len() as u8;
                    tasks.push(RecipeTask {
                        type_id: TASK_SAMPLE,
                        dependencies: smallvec::SmallVec::new(),
                        payload: TaskPayload::Sample {
                            resource_index: flinch_clip,
                            normalized_time_raw16: raw_unit(phase, 65535) as u16,
                        },
                    });
                    let blend_idx = tasks.len() as u8;
                    tasks.push(RecipeTask {
                        type_id: TASK_BLEND,
                        dependencies: smallvec::smallvec![upper_root, sample_idx],
                        payload: TaskPayload::Blend {
                            weight_raw8: w8,
                            mask: None,
                        },
                    });
                    upper_root = blend_idx;
                }
            } else {
                state.flinch = None;
            }
        }
    } else if !alive {
        state.flinch = None;
    }

    // 6) CNmAimCSTask (14) + CNmSnapWeaponTask (5)
    let hand_enabled = alive && !disable_hand_ik;
    let aim_yaw = angle_diff(state.snap.eye_angles[1], body_yaw);
    let aim_pitch = angle_diff(state.snap.eye_angles[0], 0.0);
    let stationary_steady = on_ground && h_speed <= 1.0 && !action_active;
    let aim_payload = state.aim_state.step(
        wpn.aim_ctx,
        hand_enabled,
        action_active,
        action_ending,
        aim_yaw,
        aim_pitch,
        stationary_steady,
    );

    let aim_idx = tasks.len() as u8;
    tasks.push(RecipeTask {
        type_id: TASK_AIM_CS,
        dependencies: smallvec::smallvec![upper_root],
        payload: TaskPayload::AimCs(aim_payload),
    });

    tasks.push(RecipeTask {
        type_id: TASK_SNAP_WEAPON,
        dependencies: smallvec::smallvec![aim_idx],
        payload: TaskPayload::SnapWeapon {
            raw2: u8::from(hand_enabled),
        },
    });

    encode_recipe_into(clock, tasks, &profiles.ctx, 0, top_out, pay_out)?;
    let compact_len = ((pay_out.len().max(32) + 3) & !3).min(RECIPE_PAYLOAD_BYTES);
    if pay_out.len() < compact_len {
        pay_out.resize(compact_len, 0);
    }
    Ok(())
}

#[cfg(test)]
#[allow(clippy::too_many_arguments)]
fn build_pawn_recipe_with_actions(
    tick: i32,
    clock: u32,
    body_yaw: f32,
    vel_world: [f32; 3],
    on_ground: bool,
    actions: PawnTickActions,
    state: &mut PawnSynthState,
    wpn_name: &str,
    profiles: &SynthProfiles,
) -> Result<(Vec<u8>, Vec<u8>)> {
    let mut tasks = Vec::with_capacity(24);
    let mut top = Vec::with_capacity(24);
    let mut pay = Vec::with_capacity(RECIPE_PAYLOAD_BYTES);
    build_pawn_recipe_into(
        tick,
        clock,
        body_yaw,
        vel_world,
        on_ground,
        actions,
        state,
        wpn_name,
        profiles,
        &mut tasks,
        &mut top,
        &mut pay,
    )?;
    Ok((top, pay))
}

#[cfg(test)]
#[allow(clippy::too_many_arguments)]
fn build_pawn_recipe(
    tick: i32,
    clock: u32,
    body_yaw: f32,
    vel_world: [f32; 3],
    on_ground: bool,
    jump_pulse: bool,
    fire_pulse: bool,
    reload_pulse: bool,
    equip_pulse: bool,
    state: &mut PawnSynthState,
    wpn_name: &str,
    profiles: &SynthProfiles,
) -> Result<(Vec<u8>, Vec<u8>)> {
    build_pawn_recipe_with_actions(
        tick,
        clock,
        body_yaw,
        vel_world,
        on_ground,
        PawnTickActions {
            jump_pulse,
            fire_pulse,
            reload_pulse,
            equip_pulse,
            ..Default::default()
        },
        state,
        wpn_name,
        profiles,
    )
}

// ============================================================================
// 6. Holds Tracker, Reports & Two-Pass Scheduled Demo Writer
// ============================================================================

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
pub enum WeaponActionKind {
    Fire,
    FireSecondary,
    KnifeHitPrimary,
    KnifeHitSecondary,
    KnifeBackstab,
    ReloadStart,
    ReloadEnd,
    GrenadePinPull,
    GrenadePinCancel,
    C4PlantStart,
    C4PlantEnd,
    SilencerApply,
    SilencerRemove,
    InspectStart,
    InspectEnd,
}

#[derive(Clone, Debug, Serialize)]
pub struct WeaponActionEvent {
    pub tick: i32,
    pub entity: u32,
    pub serial: u32,
    pub kind: WeaponActionKind,
}

#[derive(Clone, Debug, Serialize)]
pub struct ActiveHoldEntry {
    pub entity: u32,
    pub serial: u32,
    pub intervals: Vec<[i32; 2]>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub weapon_name: Option<String>,
}

#[derive(Clone, Debug, Serialize)]
pub struct ActiveHoldsOutput {
    pub active_holds: Vec<ActiveHoldEntry>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub weapon_actions: Vec<WeaponActionEvent>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub weapon_drops: Vec<ActiveHoldEntry>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub weapon_effects: Vec<WeaponEffectEvent>,
}

#[derive(Clone, Debug, Serialize)]
pub struct PawnReport {
    pub entity: i32,
    pub serial: u32,
    pub birth_tick: i32,
    pub end_tick: i32,
    pub unique_topologies: usize,
    pub context_iteration_final: i32,
}

#[derive(Clone, Debug, Serialize)]
pub struct SynthReport {
    pub input_bytes: usize,
    pub output_bytes: usize,
    pub last_tick: i32,
    pub checkpoint_ticks: Vec<i32>,
    pub clock_origin: u32,
    pub pawns_processed: usize,
    pub pawn_lifetimes: Vec<PawnReport>,
    pub create_writes_count: usize,
    pub ordinary_writes_count: usize,
    pub create_writes_applied: usize,
    pub ordinary_writes_applied: usize,
    pub unique_topologies: usize,
    pub slot_evictions: usize,
    pub context_iteration_max: i32,
    pub events_weapon_fire: usize,
    pub events_weapon_reload: usize,
    pub events_item_equip: usize,
    pub fire_bullets_count: usize,
    pub active_hold_count: usize,
}

struct HoldsTracker {
    active: HashMap<(i32, u32), (u32, u32, i32)>, // (pawn_ent, pawn_ser) -> (wpn_ent, wpn_ser, start_tick)
    last_tick: HashMap<(i32, u32), i32>,
    finished: BTreeMap<(u32, u32), Vec<[i32; 2]>>,
}

impl HoldsTracker {
    fn new() -> Self {
        Self {
            active: HashMap::new(),
            last_tick: HashMap::new(),
            finished: BTreeMap::new(),
        }
    }

    #[allow(dead_code)]
    fn record(&mut self, pawn_key: (i32, u32), tick: i32, held: Option<(u32, u32)>) {
        match (self.active.get(&pawn_key).copied(), held) {
            (Some((w_e, w_s, _start)), Some((nw_e, nw_s))) if w_e == nw_e && w_s == nw_s => {
                self.last_tick.insert(pawn_key, tick);
            }
            (Some((w_e, w_s, start)), new_held) => {
                let end = self.last_tick.get(&pawn_key).copied().unwrap_or(start);
                self.finished
                    .entry((w_e, w_s))
                    .or_default()
                    .push([start, end]);
                self.active.remove(&pawn_key);
                if let Some((nw_e, nw_s)) = new_held {
                    self.active.insert(pawn_key, (nw_e, nw_s, tick));
                    self.last_tick.insert(pawn_key, tick);
                }
            }
            (None, Some((nw_e, nw_s))) => {
                self.active.insert(pawn_key, (nw_e, nw_s, tick));
                self.last_tick.insert(pawn_key, tick);
            }
            (None, None) => {}
        }
    }

    fn finish(mut self) -> ActiveHoldsOutput {
        for (pawn_key, (w_e, w_s, start)) in self.active {
            let end = self.last_tick.get(&pawn_key).copied().unwrap_or(start);
            self.finished
                .entry((w_e, w_s))
                .or_default()
                .push([start, end]);
        }
        let mut active_holds = Vec::with_capacity(self.finished.len());
        for ((entity, serial), mut intervals) in self.finished {
            intervals.sort_by_key(|iv| (iv[0], iv[1]));
            let mut merged: Vec<[i32; 2]> = Vec::new();
            for iv in intervals {
                if let Some(last) = merged.last_mut() {
                    if iv[0] <= last[1] + 1 {
                        last[1] = last[1].max(iv[1]);
                        continue;
                    }
                }
                merged.push(iv);
            }
            active_holds.push(ActiveHoldEntry {
                entity,
                serial,
                intervals: merged,
                weapon_name: None,
            });
        }
        ActiveHoldsOutput {
            active_holds,
            weapon_actions: Vec::new(),
            weapon_drops: Vec::new(),
            weapon_effects: Vec::new(),
        }
    }
}

pub fn synthesize_ag2_body(
    demo: &[u8],
    profiles_dir: &Path,
) -> Result<(Vec<u8>, ActiveHoldsOutput, SynthReport)> {
    let profiles = SynthProfiles::load(profiles_dir)?;
    synthesize_ag2_body_with_profiles(demo, &profiles)
}

pub fn synthesize_ag2_body_with_profiles(
    demo: &[u8],
    profiles: &SynthProfiles,
) -> Result<(Vec<u8>, ActiveHoldsOutput, SynthReport)> {
    synthesize_ag2_body_with_profiles_and_events(demo, profiles, None, None)
}

pub(crate) fn plan_ag2_body_writes_from_scan(
    demo: &[u8],
    profiles: &SynthProfiles,
    scan: &mut crate::boundary::UnifiedScanResult,
    precomputed_index: &DemoIndex,
    precomputed_schema: &Ag2SchemaCache,
    source_protocol: u32,
) -> Result<(
    Vec<ScheduledFieldWrite>,
    Vec<ScheduledFieldWrite>,
    ActiveHoldsOutput,
    SynthReport,
)> {
    let evs = std::mem::take(&mut scan.events);
    let ord = std::mem::take(&mut scan.ordinary_lifecycle_ticks);
    let res = plan_ag2_body_writes_impl(
        demo,
        profiles,
        Some(&evs),
        Some(&ord),
        Some(scan),
        Some(precomputed_index),
        Some(precomputed_schema),
        source_protocol,
    );
    scan.events = evs;
    scan.ordinary_lifecycle_ticks = ord;
    res
}

pub fn plan_ag2_body_writes(
    demo: &[u8],
    profiles: &SynthProfiles,
    precomputed_events: Option<&[EntityEvent]>,
    precomputed_ordinary_lifecycle: Option<&HashSet<(i32, i32)>>,
) -> Result<(
    Vec<ScheduledFieldWrite>,
    Vec<ScheduledFieldWrite>,
    ActiveHoldsOutput,
    SynthReport,
)> {
    let proto = crate::upgrader::wire::read_demo_protocol_from_bytes(demo).unwrap_or(u32::MAX);
    plan_ag2_body_writes_impl(
        demo,
        profiles,
        precomputed_events,
        precomputed_ordinary_lifecycle,
        None,
        None,
        None,
        proto,
    )
}

fn plan_ag2_body_writes_impl(
    demo: &[u8],
    profiles: &SynthProfiles,
    precomputed_events: Option<&[EntityEvent]>,
    precomputed_ordinary_lifecycle: Option<&HashSet<(i32, i32)>>,
    precomputed_scan: Option<&mut crate::boundary::UnifiedScanResult>,
    precomputed_index: Option<&DemoIndex>,
    precomputed_schema: Option<&Ag2SchemaCache>,
    source_protocol: u32,
) -> Result<(
    Vec<ScheduledFieldWrite>,
    Vec<ScheduledFieldWrite>,
    ActiveHoldsOutput,
    SynthReport,
)> {
    let dctx = extract_demo_context_with_scan(
        demo,
        precomputed_events,
        precomputed_ordinary_lifecycle,
        precomputed_scan,
        precomputed_index,
        precomputed_schema,
    )?;
    let ppaths = &dctx.pawn_paths;

    let ordinary_ticks_sorted: Vec<i32> = dctx.ordinary_packet_ticks.iter().copied().collect();
    let mut checkpoint_before_ordinary_sorted: Vec<i32> =
        dctx.checkpoint_before_ordinary_ticks.iter().copied().collect();
    checkpoint_before_ordinary_sorted.sort_unstable();
    let mut lifecycle_by_ent: AHashMap<i32, Vec<i32>> = AHashMap::new();
    for &(eid, t) in &dctx.ordinary_lifecycle_ticks {
        lifecycle_by_ent.entry(eid).or_default().push(t);
    }
    for ticks in lifecycle_by_ent.values_mut() {
        ticks.sort_unstable();
    }

    let max_tick = dctx
        .ordinary_packet_ticks
        .iter()
        .next_back()
        .copied()
        .into_iter()
        .chain(dctx.checkpoint_ticks.iter().copied())
        .max()
        .unwrap_or(0);
    let min_tick = dctx
        .ordinary_packet_ticks
        .iter()
        .next()
        .copied()
        .into_iter()
        .chain(dctx.checkpoint_ticks.iter().copied())
        .min()
        .unwrap_or(0);

    // Build deterministic per-weapon timeline & partitioned per-entity writes/events sequentially.
    let mut weapons_by_birth: AHashMap<i32, Vec<&WeaponLifetime>> = AHashMap::new();
    let mut wpn_event_ticks: Vec<i32> = Vec::new();
    for w in dctx.weapon_lifetimes.values() {
        weapons_by_birth.entry(w.birth_tick).or_default().push(w);
        wpn_event_ticks.push(w.birth_tick);
        wpn_event_ticks.push(w.end_tick.saturating_add(1));
    }

    let pawn_entities: ahash::AHashSet<i32> =
        dctx.pawn_lifetimes.iter().map(|lt| lt.entity).collect();
    let mut writes_by_pawn: AHashMap<i32, Vec<&CompactFieldWrite>> = AHashMap::new();
    let mut wpn_writes_by_tick: AHashMap<i32, Vec<&CompactFieldWrite>> = AHashMap::new();
    for w in &dctx.all_writes {
        if matches!(
            w.kind,
            Ag2FieldKind::ItemDefIndex
                | Ag2FieldKind::SubclassId
                | Ag2FieldKind::InReload
                | Ag2FieldKind::PinPulled
                | Ag2FieldKind::ThrowStrength
                | Ag2FieldKind::StartedArming
                | Ag2FieldKind::SilencerOn
                | Ag2FieldKind::TimeSilencerSwitchComplete
                | Ag2FieldKind::FireAttackType
                | Ag2FieldKind::WeaponState
                | Ag2FieldKind::OwnerEntity
                | Ag2FieldKind::Clip1
                | Ag2FieldKind::InStealthReload
                | Ag2FieldKind::MagazineRemoved
        ) {
            let bucket = wpn_writes_by_tick.entry(w.tick).or_default();
            if bucket.is_empty() {
                wpn_event_ticks.push(w.tick);
            }
            bucket.push(w);
        }
        if pawn_entities.contains(&w.entity) {
            writes_by_pawn.entry(w.entity).or_default().push(w);
        }
    }
    wpn_event_ticks.sort_unstable();
    wpn_event_ticks.dedup();

    let mut live_weapons: AHashMap<i32, WeaponEntityState> = AHashMap::new();
    let mut weapon_timeline: AHashMap<i32, Vec<(i64, Option<&'static str>)>> = AHashMap::new();
    let mut weapon_silencer_timeline: AHashMap<i32, Vec<(i64, bool)>> = AHashMap::new();
    let mut weapon_reload_edges: ahash::AHashSet<(i32, i32)> = ahash::AHashSet::new();
    let mut weapon_reload_end_edges: ahash::AHashSet<(i32, i32)> = ahash::AHashSet::new();
    let mut weapon_reload_meta: AHashMap<(i32, i32), (bool, bool, bool)> = AHashMap::new();
    let mut weapon_stealth_reload_edges: ahash::AHashSet<(i32, i32)> = ahash::AHashSet::new();
    let mut reload_started_this_tick: Vec<i32> = Vec::new();
    let mut stealth_entered_this_tick: Vec<i32> = Vec::new();
    let mut weapon_pin_pull_start: ahash::AHashSet<(i32, i32)> = ahash::AHashSet::new();
    let mut weapon_pin_pull_end: ahash::AHashSet<(i32, i32)> = ahash::AHashSet::new();
    let mut weapon_c4_plant_start: ahash::AHashSet<(i32, i32)> = ahash::AHashSet::new();
    let mut weapon_c4_plant_end: ahash::AHashSet<(i32, i32)> = ahash::AHashSet::new();
    let mut weapon_silencer_attach: ahash::AHashSet<(i32, i32)> = ahash::AHashSet::new();
    let mut weapon_silencer_detach: ahash::AHashSet<(i32, i32)> = ahash::AHashSet::new();
    let mut weapon_throw_strength: AHashMap<i32, Vec<(i32, f32)>> = AHashMap::new();
    let mut weapon_attack_type: AHashMap<i32, Vec<(i32, i32)>> = AHashMap::new();
    let mut active_drop_start: AHashMap<(i32, u32), i32> = AHashMap::new();
    let mut finished_drops: AHashMap<(u32, u32), (&'static str, Vec<[i32; 2]>)> = AHashMap::new();
    let mut touched_wpn_ents: Vec<i32> = Vec::new();
    let record_tl = |timeline: &mut AHashMap<i32, Vec<(i64, Option<&'static str>)>>,
                     ent: i32,
                     phase_tick: i64,
                     val: Option<&'static str>| {
        let vec = timeline.entry(ent).or_default();
        if let Some(last) = vec.last_mut() {
            if last.0 == phase_tick {
                last.1 = val;
                return;
            }
            if last.1 == val {
                return;
            }
        } else if val.is_none() {
            return;
        }
        vec.push((phase_tick, val));
    };
    let record_sil_tl = |timeline: &mut AHashMap<i32, Vec<(i64, bool)>>,
                         ent: i32,
                         phase_tick: i64,
                         val: bool| {
        let vec = timeline.entry(ent).or_default();
        if let Some(last) = vec.last_mut() {
            if last.0 == phase_tick {
                last.1 = val;
                return;
            }
            if last.1 == val {
                return;
            }
        }
        vec.push((phase_tick, val));
    };

    for t in wpn_event_ticks {
        let phase_pre = i64::from(t) * 2;
        let cur_sec = (dctx.clock_origin as f32 + t as f32) / 64.0;
        touched_wpn_ents.clear();
        let expired: Vec<i32> = live_weapons
            .iter()
            .filter_map(|(&ent, wst)| (t > wst.end_tick).then_some(ent))
            .collect();
        for ent in expired {
            if let Some(wst) = live_weapons.remove(&ent) {
                if let Some(ds) = active_drop_start.remove(&(ent, wst.serial)) {
                    let de = wst.end_tick.min(max_tick).max(ds);
                    finished_drops
                        .entry((ent as u32, wst.serial))
                        .or_insert_with(|| (wst.weapon_name(), Vec::new()))
                        .1
                        .push([ds, de]);
                }
            }
            touched_wpn_ents.push(ent);
        }
        if let Some(wbirths) = weapons_by_birth.get(&t) {
            for w in wbirths {
                let mut wst = WeaponEntityState {
                    serial: w.serial,
                    class_name: w.class_name.clone(),
                    end_tick: w.end_tick,
                    ..Default::default()
                };
                if let (Some(fields), Some(wp)) = (
                    dctx.create_snapshots.get(&(t, w.entity, w.serial)),
                    dctx.weapon_paths.get(&w.class_name),
                ) {
                    let mut saw_silencer_on = false;
                    for (path, val) in fields {
                        if *val == CompactVal::Absent {
                            continue;
                        }
                        if wp.in_reload.as_deref() == Some(path.as_slice()) {
                            if let Some(b) = val.as_bool() {
                                wst.in_reload = b;
                            }
                        } else if wp.pin_pulled.as_deref() == Some(path.as_slice()) {
                            if let Some(b) = val.as_bool() {
                                wst.pin_pulled = b;
                            }
                        } else if wp.throw_strength.as_deref() == Some(path.as_slice()) {
                            if let Some(v) = val.as_f32() {
                                wst.throw_strength = v;
                            }
                        } else if wp.started_arming.as_deref() == Some(path.as_slice()) {
                            if let Some(b) = val.as_bool() {
                                wst.started_arming = b;
                            }
                        } else if wp.silencer_on.as_deref() == Some(path.as_slice()) {
                            if let Some(b) = val.as_bool() {
                                wst.silencer_on = b;
                                saw_silencer_on = true;
                            }
                        } else if wp.time_silencer_switch_complete.as_deref() == Some(path.as_slice())
                        {
                            if let Some(v) = val.as_f32() {
                                wst.silencer_switch_complete = v;
                            }
                        } else if wp.fire_attack_type.as_deref() == Some(path.as_slice()) {
                            if let Some(v) = val.as_i32() {
                                wst.fire_attack_type = v;
                            }
                        } else if wp.item_def_index.as_deref() == Some(path.as_slice()) {
                            if let Some(v) = val.as_u32() {
                                wst.item_def_index = Some(v);
                            }
                        } else if wp.subclass_id.as_deref() == Some(path.as_slice()) {
                            if let Some(v) = val.as_u32() {
                                wst.subclass_id = Some(v);
                            }
                        } else if wp.weapon_state.as_deref() == Some(path.as_slice()) {
                            if let Some(v) = val.as_u32() {
                                wst.weapon_state = Some(v);
                            }
                        } else if wp.owner_entity.as_deref() == Some(path.as_slice()) {
                            if let Some(v) = val.as_u32() {
                                wst.owner_entity = Some(v);
                            }
                        } else if wp.clip1.as_deref() == Some(path.as_slice()) {
                            if let Some(v) = val.as_i32() {
                                wst.clip1 = v;
                            }
                        } else if wp.in_stealth_reload.as_deref() == Some(path.as_slice()) {
                            if let Some(b) = val.as_bool() {
                                wst.stealth_reload = b;
                            }
                        } else if wp.magazine_removed.as_deref() == Some(path.as_slice()) {
                            if let Some(b) = val.as_bool() {
                                wst.magazine_removed = Some(b);
                            }
                        }
                    }
                    if !saw_silencer_on {
                        wst.silencer_on = is_silencer_weapon(wst.weapon_name());
                    }
                } else {
                    wst.silencer_on = is_silencer_weapon(wst.weapon_name());
                }
                wst.dropped = is_weapon_dropped_state(wst.weapon_state, wst.owner_entity);
                if wst.dropped {
                    active_drop_start.entry((w.entity, w.serial)).or_insert(t);
                }
                live_weapons.insert(w.entity, wst);
                touched_wpn_ents.push(w.entity);
            }
        }
        for &ent in &touched_wpn_ents {
            let w_opt = live_weapons.get(&ent);
            record_tl(
                &mut weapon_timeline,
                ent,
                phase_pre,
                w_opt.map(|w| w.weapon_name()),
            );
            if let Some(w) = w_opt {
                record_sil_tl(&mut weapon_silencer_timeline, ent, phase_pre, w.silencer_on);
            }
        }
        if let Some(ws) = wpn_writes_by_tick.get(&t) {
            let phase_post = phase_pre + 1;
            reload_started_this_tick.clear();
            stealth_entered_this_tick.clear();
            for w in ws {
                    match w.kind {
                        Ag2FieldKind::ItemDefIndex => {
                            if let Some(v) = w.value.as_u32() {
                                if let Some(wst) = live_weapons.get_mut(&w.entity) {
                                    wst.item_def_index = Some(v);
                                    record_tl(
                                        &mut weapon_timeline,
                                        w.entity,
                                        phase_post,
                                        Some(wst.weapon_name()),
                                    );
                                }
                            }
                        }
                        Ag2FieldKind::SubclassId => {
                            if let Some(v) = w.value.as_u32() {
                                if let Some(wst) = live_weapons.get_mut(&w.entity) {
                                    wst.subclass_id = Some(v);
                                    record_tl(
                                        &mut weapon_timeline,
                                        w.entity,
                                        phase_post,
                                        Some(wst.weapon_name()),
                                    );
                                }
                            }
                        }
                        Ag2FieldKind::InReload => {
                            if let Some(b) = w.value.as_bool() {
                                if let Some(wst) = live_weapons.get_mut(&w.entity) {
                                    if b && !wst.in_reload {
                                        weapon_reload_edges.insert((t, w.entity));
                                        reload_started_this_tick.push(w.entity);
                                    } else if !b && wst.in_reload {
                                        weapon_reload_end_edges.insert((t, w.entity));
                                        wst.reload_start_clip = -1;
                                    }
                                    wst.in_reload = b;
                                }
                            }
                        }
                        Ag2FieldKind::PinPulled => {
                            if let Some(b) = w.value.as_bool() {
                                if let Some(wst) = live_weapons.get_mut(&w.entity) {
                                    if b && !wst.pin_pulled {
                                        weapon_pin_pull_start.insert((t, w.entity));
                                    } else if !b && wst.pin_pulled {
                                        weapon_pin_pull_end.insert((t, w.entity));
                                    }
                                    wst.pin_pulled = b;
                                }
                            }
                        }
                        Ag2FieldKind::ThrowStrength => {
                            if let Some(v) = w.value.as_f32() {
                                if let Some(wst) = live_weapons.get_mut(&w.entity) {
                                    wst.throw_strength = v;
                                    weapon_throw_strength.entry(w.entity).or_default().push((t, v));
                                }
                            }
                        }
                        Ag2FieldKind::StartedArming => {
                            if let Some(b) = w.value.as_bool() {
                                if let Some(wst) = live_weapons.get_mut(&w.entity) {
                                    if b && !wst.started_arming {
                                        weapon_c4_plant_start.insert((t, w.entity));
                                    } else if !b && wst.started_arming {
                                        weapon_c4_plant_end.insert((t, w.entity));
                                    }
                                    wst.started_arming = b;
                                }
                            }
                        }
                        Ag2FieldKind::TimeSilencerSwitchComplete => {
                            if let Some(v) = w.value.as_f32() {
                                if let Some(wst) = live_weapons.get_mut(&w.entity) {
                                    if is_silencer_weapon(wst.weapon_name())
                                        && v > wst.silencer_switch_complete + 0.05
                                        && (v - cur_sec) >= 1.65
                                    {
                                        if wst.silencer_on {
                                            weapon_silencer_detach.insert((t, w.entity));
                                        } else {
                                            weapon_silencer_attach.insert((t, w.entity));
                                        }
                                        wst.last_silencer_anim_tick = Some(t);
                                    }
                                    wst.silencer_switch_complete = v;
                                }
                            }
                        }
                        Ag2FieldKind::SilencerOn => {
                            if let Some(b) = w.value.as_bool() {
                                if let Some(wst) = live_weapons.get_mut(&w.entity) {
                                    let recent = wst
                                        .last_silencer_anim_tick
                                        .is_some_and(|prev| t - prev < 150);
                                    if is_silencer_weapon(wst.weapon_name())
                                        && !recent
                                        && b != wst.silencer_on
                                    {
                                        if b {
                                            weapon_silencer_attach.insert((t, w.entity));
                                        } else {
                                            weapon_silencer_detach.insert((t, w.entity));
                                        }
                                        wst.last_silencer_anim_tick = Some(t);
                                    }
                                    wst.silencer_on = b;
                                }
                            }
                        }
                        Ag2FieldKind::FireAttackType => {
                            if let Some(v) = w.value.as_i32() {
                                if let Some(wst) = live_weapons.get_mut(&w.entity) {
                                    wst.fire_attack_type = v;
                                    weapon_attack_type.entry(w.entity).or_default().push((t, v));
                                }
                            }
                        }
                        Ag2FieldKind::WeaponState => {
                            if let Some(v) = w.value.as_u32() {
                                if let Some(wst) = live_weapons.get_mut(&w.entity) {
                                    wst.weapon_state = Some(v);
                                    let now_dropped = v == 0;
                                    if now_dropped && !wst.dropped {
                                        active_drop_start.entry((w.entity, wst.serial)).or_insert(t);
                                    } else if !now_dropped && wst.dropped {
                                        if let Some(ds) = active_drop_start.remove(&(w.entity, wst.serial)) {
                                            finished_drops
                                                .entry((w.entity as u32, wst.serial))
                                                .or_insert_with(|| (wst.weapon_name(), Vec::new()))
                                                .1
                                                .push([ds, (t - 1).max(ds)]);
                                        }
                                    }
                                    wst.dropped = now_dropped;
                                }
                            }
                        }
                        Ag2FieldKind::OwnerEntity => {
                            if let Some(v) = w.value.as_u32() {
                                if let Some(wst) = live_weapons.get_mut(&w.entity) {
                                    wst.owner_entity = Some(v);
                                    let now_dropped = v == INVALID_EHANDLE;
                                    if now_dropped && !wst.dropped {
                                        active_drop_start.entry((w.entity, wst.serial)).or_insert(t);
                                    } else if !now_dropped && wst.dropped {
                                        if let Some(ds) = active_drop_start.remove(&(w.entity, wst.serial)) {
                                            finished_drops
                                                .entry((w.entity as u32, wst.serial))
                                                .or_insert_with(|| (wst.weapon_name(), Vec::new()))
                                                .1
                                                .push([ds, (t - 1).max(ds)]);
                                        }
                                    }
                                    wst.dropped = now_dropped;
                                }
                            }
                        }
                        Ag2FieldKind::Clip1 => {
                            if let Some(v) = w.value.as_i32() {
                                if let Some(wst) = live_weapons.get_mut(&w.entity) {
                                    if wst.in_reload
                                        && wst.reload_start_clip >= 0
                                        && v > wst.reload_start_clip
                                    {
                                        wst.reload_count = wst.reload_count.saturating_add(1);
                                        wst.reload_start_clip = -1;
                                    }
                                    wst.clip1 = v;
                                }
                            }
                        }
                        Ag2FieldKind::InStealthReload => {
                            if let Some(b) = w.value.as_bool() {
                                if let Some(wst) = live_weapons.get_mut(&w.entity) {
                                    if b && !wst.stealth_reload {
                                        stealth_entered_this_tick.push(w.entity);
                                    }
                                    wst.stealth_reload = b;
                                }
                            }
                        }
                        Ag2FieldKind::MagazineRemoved => {
                            if let Some(b) = w.value.as_bool() {
                                if let Some(wst) = live_weapons.get_mut(&w.entity) {
                                    wst.magazine_removed = Some(b);
                                }
                            }
                        }
                        Ag2FieldKind::Other | Ag2FieldKind::PlayerPawn => {}
                    }
                }
                for w in ws {
                    if matches!(
                        w.kind,
                        Ag2FieldKind::SilencerOn
                            | Ag2FieldKind::TimeSilencerSwitchComplete
                            | Ag2FieldKind::ItemDefIndex
                            | Ag2FieldKind::SubclassId
                    ) {
                        if let Some(wst) = live_weapons.get(&w.entity) {
                            record_sil_tl(
                                &mut weapon_silencer_timeline,
                                w.entity,
                                phase_post,
                                wst.silencer_on,
                            );
                        }
                    }
                }
            for &ent in &reload_started_this_tick {
                if let Some(wst) = live_weapons.get_mut(&ent) {
                    wst.reload_start_clip = wst.clip1;
                    let use_reload2 = wst.magazine_removed.unwrap_or(wst.reload_count >= 1);
                    weapon_reload_meta.insert(
                        (t, ent),
                        (use_reload2, wst.clip1 == 0, wst.stealth_reload),
                    );
                }
            }
            for &ent in &stealth_entered_this_tick {
                if !reload_started_this_tick.contains(&ent)
                    && live_weapons.get(&ent).is_some_and(|w| w.in_reload)
                {
                    weapon_stealth_reload_edges.insert((t, ent));
                }
            }
        }
    }
    for ((ent, ser), ds) in active_drop_start.drain() {
        let de = live_weapons
            .get(&ent)
            .filter(|w| w.serial == ser)
            .map_or(max_tick, |w| w.end_tick.min(max_tick))
            .max(ds);
        let wname = live_weapons
            .get(&ent)
            .filter(|w| w.serial == ser)
            .map_or("weapon_knife", |w| w.weapon_name());
        finished_drops
            .entry((ent as u32, ser))
            .or_insert_with(|| (wname, Vec::new()))
            .1
            .push([ds, de]);
    }

    let mut event_ticks: Vec<i32> = dctx.events_by_tick.keys().copied().collect();
    event_ticks.sort_unstable();
    let mut events_by_pawn: AHashMap<i32, Vec<(i32, ActionKind)>> = AHashMap::new();
    for &t in &event_ticks {
        for ev in &dctx.events_by_tick[&t] {
            events_by_pawn.entry(ev.pawn_entity).or_default().push((t, ev.kind.clone()));
        }
    }

    let sp_ang_rotation = SmallPath::from_slice(&ppaths.ang_rotation);
    let sp_anim_algorithm = SmallPath::from_slice(&ppaths.anim_algorithm);
    let sp_secondary_skeletons = SmallPath::from_slice(&ppaths.secondary_skeletons);
    let sp_secondary_skeleton_slot_ids = SmallPath::from_slice(&ppaths.secondary_skeleton_slot_ids);
    let sp_graph_def_ag2 = SmallPath::from_slice(&ppaths.graph_def_ag2);
    let sp_primary_graph_id = SmallPath::from_slice(&ppaths.primary_graph_id);
    let sp_recipe_slots = SmallPath::from_slice(&ppaths.recipe_slots);
    let sp_recipe_dynamic = SmallPath::from_slice(&ppaths.recipe_dynamic);
    let sp_recipe_active_slot = SmallPath::from_slice(&ppaths.recipe_active_slot);
    let sp_recipe_version = SmallPath::from_slice(&ppaths.recipe_version);
    let sp_server_graph_iter = SmallPath::from_slice(&ppaths.server_graph_iter);
    let sp_server_ctx_iter = SmallPath::from_slice(&ppaths.server_ctx_iter);
    let sp_default_controller = ppaths.default_controller.as_deref().map(SmallPath::from_slice);
    let sp_ragdoll_client_side = if source_protocol < 14069 && ppaths.client_side_ragdoll.is_some() {
        ppaths.ragdoll_client_side.as_deref().map(SmallPath::from_slice)
    } else {
        None
    };
    let sp_mesh_group_mask = ppaths.mesh_group_mask.as_deref().map(SmallPath::from_slice);
    let sp_body_group_choices = ppaths.body_group_choices.as_deref().map(SmallPath::from_slice);
    let sp_duck_view = ppaths.duck_view_offset.as_deref().map(SmallPath::from_slice);
    let sp_duck_root = ppaths.duck_root_offset.as_deref().map(SmallPath::from_slice);
    let sp_bomb_plant_view = ppaths.bomb_plant_view_offset.as_deref().map(SmallPath::from_slice);
    let sp_ag_enabled = ppaths
        .anim_graph_update_enabled
        .as_deref()
        .map(SmallPath::from_slice);
    let sp_force_bone = ppaths.force_bone.as_deref().map(SmallPath::from_slice);
    let sp_ragdoll_bone = ppaths.ragdoll_damage_bone.as_deref().map(SmallPath::from_slice);
    let sp_vel_axes = if source_protocol < 14089 {
        match (
            ppaths.vel_x.as_deref(),
            ppaths.vel_y.as_deref(),
            ppaths.vel_z.as_deref(),
        ) {
            (Some(x), Some(y), Some(z)) => Some([
                SmallPath::from_slice(x),
                SmallPath::from_slice(y),
                SmallPath::from_slice(z),
            ]),
            _ => None,
        }
    } else {
        None
    };

    const BIT_RECIPE_DYNAMIC: u32 = 1 << 0;
    const BIT_RECIPE_SLOTS: u32 = 1 << 1;
    const BIT_SECONDARY_SKELETONS: u32 = 1 << 2;
    const BIT_SECONDARY_SKELETON_SLOT_IDS: u32 = 1 << 3;
    const BIT_BODY_GROUP_CHOICES: u32 = 1 << 4;
    const BIT_ANIM_ALGORITHM: u32 = 1 << 5;
    const BIT_GRAPH_DEF_AG2: u32 = 1 << 6;
    const BIT_PRIMARY_GRAPH_ID: u32 = 1 << 7;
    const BIT_RECIPE_VERSION: u32 = 1 << 8;
    const BIT_SERVER_GRAPH_ITER: u32 = 1 << 9;
    const BIT_RECIPE_ACTIVE_SLOT: u32 = 1 << 10;
    const BIT_SERVER_CTX_ITER: u32 = 1 << 11;
    const BIT_VEL_0: u32 = 1 << 12;
    const BIT_DEFAULT_CONTROLLER: u32 = 1 << 15;
    const BIT_RAGDOLL_CLIENT_SIDE: u32 = 1 << 16;
    const BIT_DUCK_VIEW: u32 = 1 << 17;
    const BIT_DUCK_ROOT: u32 = 1 << 18;
    const BIT_BOMB_PLANT_VIEW: u32 = 1 << 19;
    const BIT_AG_ENABLED: u32 = 1 << 20;
    const BIT_MESH_GROUP_MASK: u32 = 1 << 21;

    let mut exact_ag2_bits: Vec<(SmallPath, u32)> = Vec::with_capacity(22);
    exact_ag2_bits.push((sp_recipe_dynamic, BIT_RECIPE_DYNAMIC));
    exact_ag2_bits.push((sp_recipe_slots, BIT_RECIPE_SLOTS));
    exact_ag2_bits.push((sp_secondary_skeletons, BIT_SECONDARY_SKELETONS));
    exact_ag2_bits.push((
        sp_secondary_skeleton_slot_ids,
        BIT_SECONDARY_SKELETON_SLOT_IDS,
    ));
    exact_ag2_bits.push((sp_anim_algorithm, BIT_ANIM_ALGORITHM));
    exact_ag2_bits.push((sp_graph_def_ag2, BIT_GRAPH_DEF_AG2));
    exact_ag2_bits.push((sp_primary_graph_id, BIT_PRIMARY_GRAPH_ID));
    exact_ag2_bits.push((sp_recipe_version, BIT_RECIPE_VERSION));
    exact_ag2_bits.push((sp_server_graph_iter, BIT_SERVER_GRAPH_ITER));
    exact_ag2_bits.push((sp_recipe_active_slot, BIT_RECIPE_ACTIVE_SLOT));
    exact_ag2_bits.push((sp_server_ctx_iter, BIT_SERVER_CTX_ITER));
    if let Some(p) = sp_body_group_choices {
        exact_ag2_bits.push((p, BIT_BODY_GROUP_CHOICES));
    }
    if let Some(axes) = sp_vel_axes {
        for (i, p) in axes.into_iter().enumerate() {
            exact_ag2_bits.push((p, BIT_VEL_0 << i));
        }
    }
    if let Some(p) = sp_default_controller {
        exact_ag2_bits.push((p, BIT_DEFAULT_CONTROLLER));
    }
    if let Some(p) = sp_ragdoll_client_side {
        exact_ag2_bits.push((p, BIT_RAGDOLL_CLIENT_SIDE));
    }
    if let Some(p) = sp_duck_view {
        exact_ag2_bits.push((p, BIT_DUCK_VIEW));
    }
    if let Some(p) = sp_duck_root {
        exact_ag2_bits.push((p, BIT_DUCK_ROOT));
    }
    if let Some(p) = sp_bomb_plant_view {
        exact_ag2_bits.push((p, BIT_BOMB_PLANT_VIEW));
    }
    if let Some(p) = sp_ag_enabled {
        exact_ag2_bits.push((p, BIT_AG_ENABLED));
    }
    if let Some(p) = sp_mesh_group_mask {
        exact_ag2_bits.push((p, BIT_MESH_GROUP_MASK));
    }
    let mut prefix_root_mask = [false; 256];
    for p in [
        Some(&sp_recipe_dynamic),
        Some(&sp_recipe_slots),
        Some(&sp_secondary_skeletons),
        Some(&sp_secondary_skeleton_slot_ids),
        sp_body_group_choices.as_ref(),
    ]
    .into_iter()
    .flatten()
    {
        if let Some(&first) = p.as_slice().first() {
            if let Ok(idx) = usize::try_from(first) {
                if idx < prefix_root_mask.len() {
                    prefix_root_mask[idx] = true;
                }
            }
        }
    }
    let mut exact_root_mask = [false; 256];
    let mut exact_ag2_map: AHashMap<SmallPath, u32> = AHashMap::with_capacity(exact_ag2_bits.len() * 2);
    for (sp, bit) in exact_ag2_bits {
        if let Some(&first) = sp.as_slice().first() {
            if let Ok(idx) = usize::try_from(first) {
                if idx < exact_root_mask.len() {
                    exact_root_mask[idx] = true;
                }
            }
        }
        exact_ag2_map.insert(sp, bit);
    }
    let exact_ag2_bit = |path: &[i32]| -> Option<u32> {
        let &first = path.first()?;
        if let Ok(idx) = usize::try_from(first) {
            if idx < exact_root_mask.len() && !exact_root_mask[idx] {
                return None;
            }
        }
        if path.len() > 7 {
            return None;
        }
        exact_ag2_map.get(&SmallPath::from_slice(path)).copied()
    };

    struct PawnSynthOutput {
        entity: i32,
        serial: u32,
        birth_tick: i32,
        end_tick: i32,
        processed: bool,
        unique_tops: usize,
        ctx_iter: i32,
        evictions: usize,
        still_alive_at_end: bool,
        create_writes: Vec<ScheduledFieldWrite>,
        ordinary_writes: Vec<ScheduledFieldWrite>,
        hold_intervals: Vec<((u32, u32), [i32; 2])>,
        hold_names: Vec<((u32, u32), &'static str)>,
        weapon_actions: Vec<WeaponActionEvent>,
        weapon_effects: Vec<WeaponEffectEvent>,
    }

    let resolve_silencer_at = |wpn_handle: u32, phase_tick: i64| -> bool {
        if wpn_handle == 0 || wpn_handle == INVALID_EHANDLE {
            return false;
        }
        let ent = (wpn_handle & 0x3FFF) as i32;
        weapon_silencer_timeline
            .get(&ent)
            .and_then(|tl| {
                let idx = tl.partition_point(|&(pt, _)| pt <= phase_tick);
                (idx > 0).then(|| tl[idx - 1].1)
            })
            .unwrap_or(false)
    };

    let is_grenade_name = |name: &str| {
        matches!(
            name,
            "weapon_hegrenade"
                | "weapon_flashbang"
                | "weapon_smokegrenade"
                | "weapon_decoy"
                | "weapon_molotov"
                | "weapon_incgrenade"
        )
    };
    let val_at_tick_f32 = |map: &AHashMap<i32, Vec<(i32, f32)>>, ent: i32, t: i32, default: f32| -> f32 {
        map.get(&ent)
            .and_then(|v| {
                let idx = v.partition_point(|&(wt, _)| wt <= t);
                (idx > 0).then(|| v[idx - 1].1)
            })
            .unwrap_or(default)
    };
    let val_at_tick_i32 = |map: &AHashMap<i32, Vec<(i32, i32)>>, ent: i32, t: i32, default: i32| -> i32 {
        map.get(&ent)
            .and_then(|v| {
                let idx = v.partition_point(|&(wt, _)| wt <= t);
                (idx > 0).then(|| v[idx - 1].1)
            })
            .unwrap_or(default)
    };

    let run_pawn = |lt: &PawnLifetime| -> Result<PawnSynthOutput> {
        let ent = lt.entity;
        let ser = lt.serial;
        let start_t = lt.birth_tick.max(min_tick);
        let end_t = lt.end_tick.min(max_tick);
        if start_t > end_t {
            return Ok(PawnSynthOutput {
                entity: ent,
                serial: ser,
                birth_tick: lt.birth_tick,
                end_tick: lt.end_tick,
                processed: false,
                unique_tops: 0,
                ctx_iter: 1,
                evictions: 0,
                still_alive_at_end: false,
                create_writes: Vec::new(),
                ordinary_writes: Vec::new(),
                hold_intervals: Vec::new(),
                hold_names: Vec::new(),
                weapon_actions: Vec::new(),
                weapon_effects: Vec::new(),
            });
        }

        let mut creates_sorted: Vec<(i32, bool)> =
            lt.creates.iter().map(|c| (c.tick, c.checkpoint)).collect();
        creates_sorted.sort_by_key(|&(t, _)| t);

        let mut snap = PawnSnapshot::default();
        if let Some(fields) = dctx.create_snapshots.get(&(lt.birth_tick, ent, ser)) {
            for (path, val) in fields {
                snap.apply_field(path, val, ppaths);
            }
        }
        let wpn_name_init = resolve_held_weapon_name_at(
            snap.active_weapon_handle,
            i64::from(lt.birth_tick) * 2,
            &weapon_timeline,
            &dctx.weapon_lifetimes,
        );
        let mut st = PawnSynthState::new(snap, &profiles, wpn_name_init);

        let ent_writes = writes_by_pawn.get(&ent).map(Vec::as_slice).unwrap_or(&[]);
        let has_real_vel_writes = sp_vel_axes.is_some_and(|vel_paths| {
            ent_writes.iter().any(|w| {
                vel_paths.iter().any(|vp| w.path == *vp)
                    && w.value.as_f32().is_some_and(|v| v.abs() > 1e-3)
            })
        });
        let mut w_cur = ent_writes.partition_point(|w| w.tick < start_t);
        let ent_events = events_by_pawn.get(&ent).map(Vec::as_slice).unwrap_or(&[]);
        let mut ev_cur = ent_events.partition_point(|&(t, _)| t < start_t);

        let mut existing_mask: u32;
        let mut existing_slot_tops: Vec<i32> = Vec::new();
        let mut written_slots: smallvec::SmallVec<[i32; 8]> = smallvec::SmallVec::new();
        let mut recipe_tasks_buf: Vec<RecipeTask> = Vec::with_capacity(24);
        let mut top_buf: Vec<u8> = Vec::with_capacity(24);
        let mut pay_buf: Vec<u8> = Vec::with_capacity(RECIPE_PAYLOAD_BYTES);

        let mut create_writes: Vec<ScheduledFieldWrite> = Vec::new();
        let mut ordinary_writes: Vec<ScheduledFieldWrite> =
            Vec::with_capacity(((end_t - start_t).max(0) as usize).min(4096));
        let mut hold_active: Option<(u32, u32, i32, i32)> = None;
        let mut hold_intervals: Vec<((u32, u32), [i32; 2])> = Vec::new();
        let mut hold_names: AHashMap<(u32, u32), &'static str> = AHashMap::new();
        let mut weapon_actions: Vec<WeaponActionEvent> = Vec::new();
        let mut weapon_effects: Vec<WeaponEffectEvent> = Vec::new();
        let mut prev_held_info: Option<(u32, u32, &'static str, i32)> = None;
        let mut inspect_input = InspectInput::new(st.snap.inspect_pressed);
        let mut prev_inspect =
            st.snap.is_looking_at_weapon || st.snap.is_holding_look_at_weapon;
        let mut prev_alive = st.snap.life_state == 0 && st.snap.health > 0;
        let mut last_ctx_iter = st.slot_cache.context_iteration;
        let mut cp_cur = dctx.checkpoint_ticks.partition_point(|&c| c < start_t);
        let mut ord_cur = ordinary_ticks_sorted.partition_point(|&t| t < start_t);
        let mut c_cur = creates_sorted.partition_point(|&(t, _)| t < start_t);
        let mut nt_cur = dctx.net_ticks_sorted.partition_point(|&(t, _)| t < start_t);
        let ent_lc_ticks = lifecycle_by_ent.get(&ent).map(Vec::as_slice).unwrap_or(&[]);
        let mut lc_cur = ent_lc_ticks.partition_point(|&t| t < start_t);
        let mut cbo_cur = checkpoint_before_ordinary_sorted.partition_point(|&t| t < start_t);

        for tick in start_t..=end_t {
            existing_mask = 0;
            existing_slot_tops.clear();
            let mut existing_rot: Option<f32> = None;
            let mut tick_force_bone: Option<i32> = None;
            let mut tick_ragdoll_bone: Option<i32> = None;
            let mut tick_ag_enabled: Option<bool> = None;
            let mut tick_mesh_mask: Option<u64> = None;

            while w_cur < ent_writes.len() && ent_writes[w_cur].tick == tick {
                let w = ent_writes[w_cur];
                w_cur += 1;
                let path = w.path.as_slice();
                if path == sp_ang_rotation.as_slice() {
                    if let Some(v) = w.value.as_vec3() {
                        existing_rot = Some(v[1]);
                    }
                }
                if sp_force_bone.is_some_and(|p| p.as_slice() == path) {
                    if let Some(b) = w.value.as_i32() {
                        tick_force_bone = Some(b);
                    }
                } else if sp_ragdoll_bone.is_some_and(|p| p.as_slice() == path) {
                    if let Some(b) = w.value.as_i32() {
                        tick_ragdoll_bone = Some(b);
                    }
                } else if sp_ag_enabled.is_some_and(|p| p.as_slice() == path) {
                    if let Some(b) = w.value.as_bool() {
                        tick_ag_enabled = Some(b);
                    }
                } else if sp_mesh_group_mask.is_some_and(|p| p.as_slice() == path) {
                    if let Some(m) = w.value.as_u64() {
                        tick_mesh_mask = Some(m);
                    }
                }
                st.snap.apply_field(path, &w.value, ppaths);

                let has_prefix = path.first().is_some_and(|&f| {
                    usize::try_from(f)
                        .is_ok_and(|idx| idx >= prefix_root_mask.len() || prefix_root_mask[idx])
                });
                let mut matched_prefix = false;
                if has_prefix {
                    matched_prefix = true;
                    if path.starts_with(&sp_recipe_dynamic) {
                        existing_mask |= BIT_RECIPE_DYNAMIC;
                    } else if path.starts_with(&sp_recipe_slots) && path.len() >= 3 {
                        existing_mask |= BIT_RECIPE_SLOTS;
                        if path.len() >= 4 && path[3] == ppaths.recipe_slot_topology_child {
                            existing_slot_tops.push(path[2]);
                        }
                    } else if path.starts_with(&sp_secondary_skeletons) {
                        existing_mask |= BIT_SECONDARY_SKELETONS;
                    } else if path.starts_with(&sp_secondary_skeleton_slot_ids) {
                        existing_mask |= BIT_SECONDARY_SKELETON_SLOT_IDS;
                    } else if sp_body_group_choices.is_some_and(|p| path.starts_with(&p)) {
                        existing_mask |= BIT_BODY_GROUP_CHOICES;
                    } else {
                        matched_prefix = false;
                    }
                }
                if !matched_prefix {
                    if let Some(bit) = exact_ag2_bit(path) {
                        existing_mask |= bit;
                    }
                }
            }

            let mut create_kind: Option<bool> = None;
            while c_cur < creates_sorted.len() && creates_sorted[c_cur].0 < tick {
                c_cur += 1;
            }
            while c_cur < creates_sorted.len() && creates_sorted[c_cur].0 == tick {
                create_kind = Some(creates_sorted[c_cur].1);
                c_cur += 1;
            }
            let mut create_force_bone: Option<i32> = None;
            let mut create_ragdoll_bone: Option<i32> = None;
            let mut create_ag_enabled: Option<bool> = None;
            if let Some(is_cp) = create_kind {
                if let Some(fields) = dctx.create_snapshots.get(&(tick, ent, ser)) {
                    for (path, val) in fields {
                        if is_cp {
                            st.snap.apply_field(path, val, ppaths);
                        } else if ppaths.model_handle.as_deref() == Some(path.as_slice())
                            || ppaths.has_defuser.as_deref() == Some(path.as_slice())
                            || ppaths.mesh_group_mask.as_deref() == Some(path.as_slice())
                        {
                            st.snap.apply_field(path, val, ppaths);
                        }
                        if sp_force_bone.is_some_and(|p| p.as_slice() == path.as_slice()) {
                            if let Some(b) = val.as_i32() {
                                create_force_bone = Some(b);
                            }
                        } else if sp_ragdoll_bone.is_some_and(|p| p.as_slice() == path.as_slice()) {
                            if let Some(b) = val.as_i32() {
                                create_ragdoll_bone = Some(b);
                            }
                        } else if sp_ag_enabled.is_some_and(|p| p.as_slice() == path.as_slice()) {
                            if let Some(b) = val.as_bool() {
                                create_ag_enabled = Some(b);
                            }
                        }
                        if *val != CompactVal::Absent {
                            if let Some(bit) = exact_ag2_bit(path.as_slice()) {
                                existing_mask |= bit;
                            }
                        }
                    }
                }
                if is_cp && st.prev_pos.is_none() {
                    if st.snap.body_rot[1].abs() > 1e-4 {
                        st.yaw_solver.reset(st.snap.body_rot[1]);
                    }
                    st.prev_pos = Some(st.snap.world_pos());
                }
            }

            let mut fire_event_pulse = false;
            let mut fire_bullets_pulse = false;
            let mut reload_pulse = false;
            let mut equip_pulse = false;
            let mut jump_pulse = false;
            let mut flinch_group: Option<u8> = None;
            let mut knife_hit: Option<bool> = None;
            while ev_cur < ent_events.len() && ent_events[ev_cur].0 == tick {
                match ent_events[ev_cur].1 {
                    ActionKind::Fire { from_bullets: true } => fire_bullets_pulse = true,
                    ActionKind::Fire { from_bullets: false } => fire_event_pulse = true,
                    ActionKind::Reload => reload_pulse = true,
                    ActionKind::Equip => equip_pulse = true,
                    ActionKind::Jump => jump_pulse = true,
                    ActionKind::Flinch(grp) => flinch_group = Some(grp),
                    ActionKind::KnifeHit { backstab } => {
                        knife_hit = Some(knife_hit.unwrap_or(false) || backstab);
                    }
                }
                ev_cur += 1;
            }

            while cp_cur < dctx.checkpoint_ticks.len() && dctx.checkpoint_ticks[cp_cur] <= tick {
                cp_cur += 1;
            }
            let epoch = cp_cur;
            while ord_cur < ordinary_ticks_sorted.len() && ordinary_ticks_sorted[ord_cur] < tick {
                ord_cur += 1;
            }
            let is_ordinary_packet =
                ord_cur < ordinary_ticks_sorted.len() && ordinary_ticks_sorted[ord_cur] == tick;
            let is_checkpoint_tick = cp_cur > 0 && dctx.checkpoint_ticks[cp_cur - 1] == tick;
            while nt_cur < dctx.net_ticks_sorted.len() && dctx.net_ticks_sorted[nt_cur].0 < tick {
                nt_cur += 1;
            }
            let clock = if nt_cur < dctx.net_ticks_sorted.len()
                && dctx.net_ticks_sorted[nt_cur].0 == tick
            {
                dctx.net_ticks_sorted[nt_cur].1
            } else {
                dctx.clock_origin.saturating_add(tick.max(1) as u32)
            }
            .max(1);

            let cur_pos = st.snap.world_pos();
            let had_prev_pos = st.prev_pos.is_some();
            let mut teleported = false;
            let vel_world = match st.prev_pos {
                Some(prev) => {
                    let dx = cur_pos[0] - prev[0];
                    let dy = cur_pos[1] - prev[1];
                    let dz = cur_pos[2] - prev[2];
                    if dx * dx + dy * dy + dz * dz > 100.0 * 100.0 {
                        teleported = true;
                        [0.0, 0.0, 0.0]
                    } else {
                        [dx * 64.0, dy * 64.0, dz * 64.0]
                    }
                }
                None => [0.0, 0.0, 0.0],
            };
            st.prev_pos = Some(cur_pos);

            let alive_now = st.snap.life_state == 0 && st.snap.health > 0;
            let raw_vel = if alive_now && !teleported && had_prev_pos {
                vel_world
            } else {
                [0.0, 0.0, 0.0]
            };
            let mut smooth_vel = if !alive_now || teleported || !had_prev_pos {
                raw_vel
            } else {
                [
                    st.smooth_vel[0] * 0.5 + raw_vel[0] * 0.5,
                    st.smooth_vel[1] * 0.5 + raw_vel[1] * 0.5,
                    st.smooth_vel[2] * 0.5 + raw_vel[2] * 0.5,
                ]
            };
            let raw_idle = raw_vel.iter().all(|v| v.abs() < 1.0);
            for axis in &mut smooth_vel {
                if raw_idle && axis.abs() < 1.0 {
                    *axis = 0.0;
                }
                *axis = axis.clamp(-4095.0, 4095.0);
            }
            st.smooth_vel = smooth_vel;

            if alive_now && (!prev_alive || teleported) {
                let reset_yaw = if st.snap.body_rot[1].abs() > 1e-4 {
                    st.snap.body_rot[1]
                } else {
                    st.snap.eye_angles[1]
                };
                st.yaw_solver.reset(reset_yaw);
                st.was_moving = false;
                st.planted_trans = None;
                st.start_armed_tick = None;
                st.last_move_local = None;
                st.last_reversal_tick = None;
                st.air_ticks = 0;
                st.jumped = false;
                st.land_age_ticks = None;
                st.landing_blend_ticks = None;
                st.had_ground_pose = false;
                st.upper_action = None;
                st.in_reload = false;
                st.pin_pulled = false;
                st.pin_pull_start_tick = None;
                st.c4_planting_start_tick = None;
                st.flash_start_tick = None;
                st.flash_dur = 0.0;
                st.defuse_start_tick = None;
                st.flinch = None;
                st.last_shoot_tick = None;
                st.last_shoot_backstab = false;
                st.last_shoot_wpn = None;
            }
            prev_alive = alive_now;

            let on_ground = (st.snap.flags & 1) != 0 && st.snap.ground_handle != INVALID_EHANDLE;
            let body_yaw = if st.snap.life_state == 0 && st.snap.health > 0 {
                st.yaw_solver.step(
                    tick,
                    st.snap.eye_angles[1],
                    vel_world[0],
                    vel_world[1],
                    st.snap.maxspeed,
                    on_ground,
                    st.snap.move_type,
                )
            } else {
                st.yaw_solver.yaw()
            };

            let wpn_handle = st.snap.active_weapon_handle;
            let has_weapon = wpn_handle != 0 && wpn_handle != INVALID_EHANDLE;
            let held_weapon = if has_weapon && st.snap.life_state == 0 && st.snap.health > 0 {
                let w_ent = wpn_handle & 0x3FFF;
                let w_ser = wpn_handle >> 14;
                Some((w_ent, w_ser))
            } else {
                None
            };
            if is_ordinary_packet {
                match (hold_active, held_weapon) {
                    (Some((w_e, w_s, s, _)), Some((nw_e, nw_s)))
                        if w_e == nw_e && w_s == nw_s =>
                    {
                        hold_active = Some((w_e, w_s, s, tick));
                    }
                    (Some((w_e, w_s, s, end)), new_held) => {
                        hold_intervals.push(((w_e, w_s), [s, end]));
                        hold_active = new_held.map(|(nw_e, nw_s)| (nw_e, nw_s, tick, tick));
                    }
                    (None, Some((nw_e, nw_s))) => {
                        hold_active = Some((nw_e, nw_s, tick, tick));
                    }
                    (None, None) => {}
                }
            }

            let wpn_name = resolve_held_weapon_name_at(
                wpn_handle,
                i64::from(tick) * 2 + 1,
                &weapon_timeline,
                &dctx.weapon_lifetimes,
            );
            let wpn_ent = (wpn_handle & 0x3FFF) as i32;

            let same_tick_grenade_throw = if !fire_bullets_pulse && fire_event_pulse {
                prev_held_info.and_then(|(pe, ps, pname, plast_ord)| {
                    (held_weapon != Some((pe, ps)) && is_grenade_name(pname))
                        .then_some((pe, ps, pname, plast_ord))
                })
            } else {
                None
            };
            let (fire_pulse, throw_wpn_override, throw_strength, secondary_attack) =
                if let Some((pe, ps, pname, plast_ord)) = same_tick_grenade_throw {
                    if is_ordinary_packet {
                        weapon_actions.push(WeaponActionEvent {
                            tick: plast_ord,
                            entity: pe,
                            serial: ps,
                            kind: WeaponActionKind::Fire,
                        });
                    }
                    let str_val = val_at_tick_f32(&weapon_throw_strength, pe as i32, tick, 1.0);
                    (true, Some(pname), str_val, false)
                } else {
                    let fp = fire_event_pulse || fire_bullets_pulse || knife_hit.is_some();
                    let sec = has_weapon && val_at_tick_i32(&weapon_attack_type, wpn_ent, tick, 0) == 1;
                    let str_val = if has_weapon {
                        val_at_tick_f32(&weapon_throw_strength, wpn_ent, tick, 1.0)
                    } else {
                        1.0
                    };
                    (fp, None, str_val, sec)
                };
            let knife_backstab = knife_hit == Some(true);

            reload_pulse = reload_pulse || (has_weapon && weapon_reload_edges.contains(&(tick, wpn_ent)));
            let reload_end_pulse = has_weapon && weapon_reload_end_edges.contains(&(tick, wpn_ent));
            let (reload_second_mag, reload_empty, reload_stealth) = if reload_pulse && has_weapon {
                weapon_reload_meta
                    .get(&(tick, wpn_ent))
                    .or_else(|| weapon_reload_meta.get(&(tick - 1, wpn_ent)))
                    .or_else(|| weapon_reload_meta.get(&(tick + 1, wpn_ent)))
                    .or_else(|| weapon_reload_meta.get(&(tick - 2, wpn_ent)))
                    .or_else(|| weapon_reload_meta.get(&(tick + 2, wpn_ent)))
                    .copied()
                    .unwrap_or((false, false, false))
            } else {
                (false, false, false)
            };
            let reload_stealth_upgrade =
                has_weapon && weapon_stealth_reload_edges.contains(&(tick, wpn_ent));
            let pin_pull_start = has_weapon && weapon_pin_pull_start.contains(&(tick, wpn_ent));
            let pin_pull_end = has_weapon && weapon_pin_pull_end.contains(&(tick, wpn_ent));
            let c4_plant_start = has_weapon && weapon_c4_plant_start.contains(&(tick, wpn_ent));
            let c4_plant_end = has_weapon && weapon_c4_plant_end.contains(&(tick, wpn_ent));
            let wpn_just_switched = has_weapon && wpn_handle != st.last_weapon_handle;
            let silencer_attach = has_weapon
                && !equip_pulse
                && !wpn_just_switched
                && weapon_silencer_attach.contains(&(tick, wpn_ent));
            let silencer_detach = has_weapon
                && !equip_pulse
                && !wpn_just_switched
                && weapon_silencer_detach.contains(&(tick, wpn_ent));
            let inspect_now = has_weapon
                && st.snap.life_state == 0
                && st.snap.health > 0
                && (st.snap.is_looking_at_weapon || st.snap.is_holding_look_at_weapon);
            let same_held_as_prev =
                held_weapon.is_some() && held_weapon == prev_held_info.map(|(e, s, _, _)| (e, s));
            // Some GOTV recordings carry only button edges. Releasing the button
            // is not an outro: a short press can play the entire animation.
            let button_start = inspect_input.update(
                tick, st.snap.inspect_pressed, hold_active, is_ordinary_packet,
                inspect_now || prev_inspect || fire_pulse || reload_pulse,
            );
            let inspect_start = (!prev_inspect && inspect_now) || button_start;
            let inspect_end = prev_inspect && !inspect_now && same_held_as_prev;
            prev_inspect = inspect_now;

            if is_ordinary_packet {
                let silenced = resolve_silencer_at(wpn_handle, i64::from(tick) * 2 + 1);
                if let Some((w_e, w_s)) = held_weapon {
                    hold_names.insert((w_e, w_s), wpn_name);
                    if fire_pulse && throw_wpn_override.is_none() {
                        let kind = if let Some(backstab) = knife_hit {
                            if backstab {
                                WeaponActionKind::KnifeBackstab
                            } else if secondary_attack {
                                WeaponActionKind::KnifeHitSecondary
                            } else {
                                WeaponActionKind::KnifeHitPrimary
                            }
                        } else if secondary_attack {
                            WeaponActionKind::FireSecondary
                        } else {
                            WeaponActionKind::Fire
                        };
                        weapon_actions.push(WeaponActionEvent {
                            tick,
                            entity: w_e,
                            serial: w_s,
                            kind,
                        });
                        if knife_hit.is_none() {
                            weapon_effects.push(WeaponEffectEvent {
                                tick,
                                weapon_entity: w_e as i32,
                                weapon_serial: w_s,
                                weapon_name: wpn_name,
                                silenced,
                                kind: WeaponEffectKind::Fire,
                            });
                        }
                    }
                    if reload_pulse {
                        weapon_actions.push(WeaponActionEvent {
                            tick,
                            entity: w_e,
                            serial: w_s,
                            kind: WeaponActionKind::ReloadStart,
                        });
                        weapon_effects.push(WeaponEffectEvent {
                            tick,
                            weapon_entity: w_e as i32,
                            weapon_serial: w_s,
                            weapon_name: wpn_name,
                            silenced,
                            kind: WeaponEffectKind::ReloadMagDrop,
                        });
                    }
                    if reload_end_pulse {
                        weapon_actions.push(WeaponActionEvent {
                            tick,
                            entity: w_e,
                            serial: w_s,
                            kind: WeaponActionKind::ReloadEnd,
                        });
                    }
                    if pin_pull_start {
                        weapon_actions.push(WeaponActionEvent {
                            tick,
                            entity: w_e,
                            serial: w_s,
                            kind: WeaponActionKind::GrenadePinPull,
                        });
                    }
                    if pin_pull_end && !fire_pulse {
                        weapon_actions.push(WeaponActionEvent {
                            tick,
                            entity: w_e,
                            serial: w_s,
                            kind: WeaponActionKind::GrenadePinCancel,
                        });
                    }
                    if c4_plant_start {
                        weapon_actions.push(WeaponActionEvent {
                            tick,
                            entity: w_e,
                            serial: w_s,
                            kind: WeaponActionKind::C4PlantStart,
                        });
                    }
                    if c4_plant_end {
                        weapon_actions.push(WeaponActionEvent {
                            tick,
                            entity: w_e,
                            serial: w_s,
                            kind: WeaponActionKind::C4PlantEnd,
                        });
                    }
                    if silencer_attach {
                        weapon_actions.push(WeaponActionEvent {
                            tick,
                            entity: w_e,
                            serial: w_s,
                            kind: WeaponActionKind::SilencerApply,
                        });
                    }
                    if silencer_detach {
                        weapon_actions.push(WeaponActionEvent {
                            tick,
                            entity: w_e,
                            serial: w_s,
                            kind: WeaponActionKind::SilencerRemove,
                        });
                    }
                    if inspect_start {
                        weapon_actions.push(WeaponActionEvent {
                            tick,
                            entity: w_e,
                            serial: w_s,
                            kind: WeaponActionKind::InspectStart,
                        });
                    }
                    if inspect_end {
                        weapon_actions.push(WeaponActionEvent {
                            tick,
                            entity: w_e,
                            serial: w_s,
                            kind: WeaponActionKind::InspectEnd,
                        });
                    }
                }
                prev_held_info = held_weapon.map(|(e, s)| (e, s, wpn_name, tick));
            }

            build_pawn_recipe_into(
                tick,
                clock,
                body_yaw,
                vel_world,
                on_ground,
                PawnTickActions {
                    jump_pulse,
                    fire_pulse,
                    secondary_attack,
                    knife_backstab,
                    throw_strength,
                    throw_wpn_override,
                    reload_pulse,
                    reload_end_pulse,
                    reload_second_mag,
                    reload_empty,
                    reload_stealth,
                    reload_stealth_upgrade,
                    equip_pulse,
                    pin_pull_start,
                    pin_pull_end,
                    c4_plant_start,
                    c4_plant_end,
                    silencer_attach,
                    silencer_detach,
                    flinch_group,
                },
                &mut st,
                wpn_name,
                &profiles,
                &mut recipe_tasks_buf,
                &mut top_buf,
                &mut pay_buf,
            )?;
            if !st.unique_tops.contains(top_buf.as_slice()) {
                st.unique_tops.insert(top_buf.clone());
            }

            if !alive_now {
                st.duck_view_offset = 0.0;
                st.duck_root_offset = 0.0;
                st.bomb_plant_view_offset = 0.0;
                st.prev_duck_amount = st.snap.duck_amount;
            } else {
                const DUCK_VIEW_STEP: f32 = 1.40625;
                const DUCK_ROOT_STEP: f32 = 0.703125;
                const PLANT_VIEW_STEP: f32 = 0.8;

                let dv_target = -18.0 * st.snap.duck_amount.clamp(0.0, 1.0);
                if st.duck_view_offset < dv_target {
                    st.duck_view_offset = (st.duck_view_offset + DUCK_VIEW_STEP).min(dv_target);
                } else if st.duck_view_offset > dv_target {
                    st.duck_view_offset = (st.duck_view_offset - DUCK_VIEW_STEP).max(dv_target);
                }
                st.duck_view_offset = st.duck_view_offset.clamp(-18.0, 0.0);

                if !on_ground && st.snap.duck_amount > st.prev_duck_amount + 0.05 {
                    let delta = st.snap.duck_amount - st.prev_duck_amount;
                    st.duck_root_offset = (st.duck_root_offset - 9.0 * delta).clamp(-9.0, 0.0);
                } else if st.duck_root_offset < 0.0 {
                    st.duck_root_offset = (st.duck_root_offset + DUCK_ROOT_STEP).min(0.0);
                }
                st.prev_duck_amount = st.snap.duck_amount;

                if st.c4_planting_start_tick.is_some() {
                    st.bomb_plant_view_offset = (st.bomb_plant_view_offset - PLANT_VIEW_STEP).max(-8.0);
                } else if st.bomb_plant_view_offset < 0.0 {
                    st.bomb_plant_view_offset = (st.bomb_plant_view_offset + PLANT_VIEW_STEP).min(0.0);
                }
            }

            let has_create_at_tick = create_kind.is_some();
            while lc_cur < ent_lc_ticks.len() && ent_lc_ticks[lc_cur] < tick {
                lc_cur += 1;
            }
            let is_lifecycle = lc_cur < ent_lc_ticks.len() && ent_lc_ticks[lc_cur] == tick;
            while cbo_cur < checkpoint_before_ordinary_sorted.len()
                && checkpoint_before_ordinary_sorted[cbo_cur] < tick
            {
                cbo_cur += 1;
            }
            let is_cbo_tick = cbo_cur < checkpoint_before_ordinary_sorted.len()
                && checkpoint_before_ordinary_sorted[cbo_cur] == tick;

            let (slot, top_written, pool_grown) = if epoch != st.last_epoch || has_create_at_tick {
                st.last_epoch = epoch;
                st.slot_cache.reset_epoch(top_buf.clone());
                st.emitted_yaw = None;
                st.emitted_slot = None;
                st.emitted_ctx_iter = None;
                st.emitted_weapon_handle = None;
                st.emitted_dynamic.clear();
                st.dynamic_len = 0;
                st.emitted_vel = None;
                st.emitted_default_ctrl = None;
                st.emitted_ragdoll_cs = None;
                st.emitted_duck_view = None;
                st.emitted_duck_root = None;
                st.emitted_bomb_plant_view = None;
                st.emitted_anim_graph_enabled = None;
                st.emitted_mesh_mask = None;
                st.emitted_body_choices.clear();
                (0usize, true, true)
            } else {
                st.slot_cache.acquire(&top_buf)
            };
            st.dynamic_len = st.dynamic_len.max(pay_buf.len()).min(RECIPE_PAYLOAD_BYTES);
            if pay_buf.len() < st.dynamic_len {
                pay_buf.resize(st.dynamic_len, 0);
            }

            let ctx_iter = st.slot_cache.context_iteration;
            last_ctx_iter = ctx_iter;

            if has_create_at_tick {
                let mut add_create = |field_path: SmallPath, value: ScheduledScalar| {
                    create_writes.push(ScheduledFieldWrite {
                        tick,
                        entity_id: ent,
                        class_id: ppaths.class_id,
                        serial: ser,
                        field_path,
                        value,
                    });
                };

                add_create(
                    sp_ang_rotation,
                    ScheduledScalar::QAnglePres {
                        angles: [0.0, body_yaw, 0.0],
                        max_abs_error: 0.002,
                    },
                );
                add_create(
                    sp_anim_algorithm,
                    ScheduledScalar::U32(ANIMATION_ALGORITHM_AG2),
                );
                add_create(
                    sp_graph_def_ag2,
                    ScheduledScalar::U64(profiles.graph_resource_id),
                );
                add_create(
                    sp_primary_graph_id,
                    ScheduledScalar::U64(profiles.graph_resource_id),
                );
                add_create(
                    sp_recipe_version,
                    ScheduledScalar::I32(RECIPE_VERSION_65539),
                );
                add_create(sp_server_graph_iter, ScheduledScalar::I32(1));
                add_create(sp_server_ctx_iter, ScheduledScalar::I32(ctx_iter));
                add_create(sp_recipe_active_slot, ScheduledScalar::U32(slot as u32));
                add_create(
                    sp_recipe_slots,
                    ScheduledScalar::U32(st.slot_cache.slots.len() as u32),
                );
                let mut slot_topo_path = sp_recipe_slots;
                slot_topo_path.push(slot as i32);
                slot_topo_path.push(ppaths.recipe_slot_topology_child);
                add_create(slot_topo_path, ScheduledScalar::BinaryBlock(top_buf.clone()));
                add_create(sp_recipe_dynamic, ScheduledScalar::ByteVector(pay_buf.clone()));
                st.emitted_dynamic.clear();
                st.emitted_dynamic.extend_from_slice(&pay_buf);

                if has_weapon {
                    add_create(sp_secondary_skeletons, ScheduledScalar::U32(1));
                    let mut s0 = sp_secondary_skeletons;
                    s0.push(0);
                    add_create(s0, ScheduledScalar::U32(wpn_handle));

                    add_create(sp_secondary_skeleton_slot_ids, ScheduledScalar::U32(1));
                    let mut n0 = sp_secondary_skeleton_slot_ids;
                    n0.push(0);
                    add_create(n0, ScheduledScalar::String("active_weapon".to_string()));
                } else {
                    add_create(sp_secondary_skeletons, ScheduledScalar::U32(0));
                    add_create(sp_secondary_skeleton_slot_ids, ScheduledScalar::U32(0));
                }

                if let Some(vel_paths) = sp_vel_axes {
                    for (axis_i, sp_axis) in vel_paths.iter().enumerate() {
                        if !has_real_vel_writes || (existing_mask & (BIT_VEL_0 << axis_i)) == 0 {
                            add_create(
                                *sp_axis,
                                ScheduledScalar::QuantizedF32 {
                                    value: st.smooth_vel[axis_i],
                                    max_abs_error: 0.5,
                                },
                            );
                        }
                    }
                    st.emitted_vel = Some(st.smooth_vel);
                }
                if let Some(sp_dc) = sp_default_controller {
                    if (existing_mask & BIT_DEFAULT_CONTROLLER) == 0 {
                        add_create(sp_dc, ScheduledScalar::U32(st.snap.controller_handle));
                    }
                    st.emitted_default_ctrl = Some(st.snap.controller_handle);
                }
                if let Some(sp_rc) = sp_ragdoll_client_side {
                    if (existing_mask & BIT_RAGDOLL_CLIENT_SIDE) == 0 {
                        add_create(sp_rc, ScheduledScalar::Bool(st.snap.client_side_ragdoll));
                    }
                    st.emitted_ragdoll_cs = Some(st.snap.client_side_ragdoll);
                }
                if let Some(sp_dv) = sp_duck_view {
                    if (existing_mask & BIT_DUCK_VIEW) == 0 {
                        add_create(sp_dv, ScheduledScalar::F32(st.duck_view_offset));
                    }
                    st.emitted_duck_view = Some(st.duck_view_offset);
                }
                if let Some(sp_dr) = sp_duck_root {
                    if (existing_mask & BIT_DUCK_ROOT) == 0 {
                        add_create(sp_dr, ScheduledScalar::F32(st.duck_root_offset));
                    }
                    st.emitted_duck_root = Some(st.duck_root_offset);
                }
                if let Some(sp_bp) = sp_bomb_plant_view {
                    if (existing_mask & BIT_BOMB_PLANT_VIEW) == 0 {
                        add_create(sp_bp, ScheduledScalar::F32(st.bomb_plant_view_offset));
                    }
                    st.emitted_bomb_plant_view = Some(st.bomb_plant_view_offset);
                }
                if let Some(sp_ag) = sp_ag_enabled {
                    if (existing_mask & BIT_AG_ENABLED) == 0
                        || create_ag_enabled.is_some_and(|b| b != alive_now)
                    {
                        add_create(sp_ag, ScheduledScalar::Bool(alive_now));
                    }
                    st.emitted_anim_graph_enabled = Some(alive_now);
                }
                if let (Some(sp_fb), Some(b)) = (sp_force_bone, create_force_bone) {
                    let remapped = remap_legacy_hit_bone(b);
                    if remapped != b {
                        add_create(sp_fb, ScheduledScalar::I32(remapped));
                    }
                }
                if let (Some(sp_rb), Some(b)) = (sp_ragdoll_bone, create_ragdoll_bone) {
                    let remapped = remap_legacy_hit_bone(b);
                    if remapped != b {
                        add_create(sp_rb, ScheduledScalar::I32(remapped));
                    }
                }
                if let Some((mask, choices)) = profiles
                    .agent_mesh_groups
                    .resolve(st.snap.model_id, st.snap.has_defuser)
                {
                    if let Some(sp_mg) = sp_mesh_group_mask {
                        add_create(sp_mg, ScheduledScalar::U64(mask));
                        st.emitted_mesh_mask = Some(mask);
                    }
                    if let Some(sp_bg) = sp_body_group_choices {
                        add_create(sp_bg, ScheduledScalar::U32(choices.len() as u32));
                        for (i, &val) in choices.iter().enumerate() {
                            let mut ep = sp_bg;
                            ep.push(i as i32);
                            add_create(ep, ScheduledScalar::I32(val));
                        }
                        st.emitted_body_choices.clear();
                        st.emitted_body_choices.extend_from_slice(choices);
                    }
                }
            }

            if is_ordinary_packet
                && !is_lifecycle
                && !(has_create_at_tick && is_cbo_tick)
            {
                let has_existing = |bit: u32| (existing_mask & bit) != 0;
                let reset_epoch_delta = is_checkpoint_tick;

                let mut push_ord = |field_path: SmallPath, value: ScheduledScalar| {
                    ordinary_writes.push(ScheduledFieldWrite {
                        tick,
                        entity_id: ent,
                        class_id: ppaths.class_id,
                        serial: ser,
                        field_path,
                        value,
                    });
                };

                let yaw_changed = st
                    .emitted_yaw
                    .is_none_or(|prev| angle_diff(body_yaw, prev).abs() >= 0.01);
                let rec_rot_diff = existing_rot
                    .is_some_and(|ry| angle_diff(body_yaw, ry).abs() >= 0.01);
                if yaw_changed || rec_rot_diff || reset_epoch_delta {
                    push_ord(
                        sp_ang_rotation,
                        ScheduledScalar::QAnglePres {
                            angles: [0.0, body_yaw, 0.0],
                            max_abs_error: 0.002,
                        },
                    );
                    st.emitted_yaw = Some(body_yaw);
                }

                if has_existing(BIT_ANIM_ALGORITHM) || reset_epoch_delta {
                    push_ord(
                        sp_anim_algorithm,
                        ScheduledScalar::U32(ANIMATION_ALGORITHM_AG2),
                    );
                }
                if has_existing(BIT_GRAPH_DEF_AG2) || reset_epoch_delta {
                    push_ord(
                        sp_graph_def_ag2,
                        ScheduledScalar::U64(profiles.graph_resource_id),
                    );
                }
                if has_existing(BIT_PRIMARY_GRAPH_ID) || reset_epoch_delta {
                    push_ord(
                        sp_primary_graph_id,
                        ScheduledScalar::U64(profiles.graph_resource_id),
                    );
                }
                if has_existing(BIT_RECIPE_VERSION) || reset_epoch_delta {
                    push_ord(
                        sp_recipe_version,
                        ScheduledScalar::I32(RECIPE_VERSION_65539),
                    );
                }
                if has_existing(BIT_SERVER_GRAPH_ITER) || reset_epoch_delta {
                    push_ord(sp_server_graph_iter, ScheduledScalar::I32(1));
                }

                let wpn_key_val = if has_weapon { wpn_handle } else { INVALID_EHANDLE };
                let skel_changed = st.emitted_weapon_handle != Some(wpn_key_val);
                if skel_changed
                    || has_existing(BIT_SECONDARY_SKELETONS)
                    || has_existing(BIT_SECONDARY_SKELETON_SLOT_IDS)
                    || reset_epoch_delta
                {
                    if has_weapon {
                        push_ord(sp_secondary_skeletons, ScheduledScalar::U32(1));
                        let mut s0 = sp_secondary_skeletons;
                        s0.push(0);
                        push_ord(s0, ScheduledScalar::U32(wpn_handle));

                        push_ord(sp_secondary_skeleton_slot_ids, ScheduledScalar::U32(1));
                        let mut n0 = sp_secondary_skeleton_slot_ids;
                        n0.push(0);
                        push_ord(n0, ScheduledScalar::String("active_weapon".to_string()));
                    } else {
                        push_ord(sp_secondary_skeletons, ScheduledScalar::U32(0));
                        push_ord(sp_secondary_skeleton_slot_ids, ScheduledScalar::U32(0));
                    }
                    st.emitted_weapon_handle = Some(wpn_key_val);
                }

                written_slots.clear();
                if pool_grown || has_existing(BIT_RECIPE_SLOTS) || reset_epoch_delta {
                    push_ord(
                        sp_recipe_slots,
                        ScheduledScalar::U32(st.slot_cache.slots.len() as u32),
                    );
                }
                if top_written || reset_epoch_delta {
                    let mut p = sp_recipe_slots;
                    p.push(slot as i32);
                    p.push(ppaths.recipe_slot_topology_child);
                    push_ord(p, ScheduledScalar::BinaryBlock(top_buf.clone()));
                    written_slots.push(slot as i32);
                }
                for &ls in &existing_slot_tops {
                    if ls >= 0
                        && (ls as usize) < st.slot_cache.slots.len()
                        && !written_slots.contains(&ls)
                    {
                        written_slots.push(ls);
                        if let Some(valid_top) = st.slot_cache.slot_topology(ls as usize) {
                            let mut p = sp_recipe_slots;
                            p.push(ls);
                            p.push(ppaths.recipe_slot_topology_child);
                            push_ord(p, ScheduledScalar::BinaryBlock(valid_top.to_vec()));
                        }
                    }
                }

                if st.emitted_slot != Some(slot as u32)
                    || has_existing(BIT_RECIPE_ACTIVE_SLOT)
                    || reset_epoch_delta
                {
                    push_ord(sp_recipe_active_slot, ScheduledScalar::U32(slot as u32));
                    st.emitted_slot = Some(slot as u32);
                }
                if st.emitted_ctx_iter != Some(ctx_iter)
                    || has_existing(BIT_SERVER_CTX_ITER)
                    || reset_epoch_delta
                {
                    push_ord(sp_server_ctx_iter, ScheduledScalar::I32(ctx_iter));
                    st.emitted_ctx_iter = Some(ctx_iter);
                }

                if has_existing(BIT_RECIPE_DYNAMIC)
                    || reset_epoch_delta
                    || st.emitted_dynamic.len() != pay_buf.len()
                {
                    push_ord(sp_recipe_dynamic, ScheduledScalar::ByteVector(pay_buf.clone()));
                    st.emitted_dynamic.clear();
                    st.emitted_dynamic.extend_from_slice(&pay_buf);
                } else if st.emitted_dynamic.as_slice() != pay_buf.as_slice() {
                    for (byte_idx, (&new_b, &old_b)) in
                        pay_buf.iter().zip(st.emitted_dynamic.iter()).enumerate()
                    {
                        if new_b != old_b {
                            let mut p = sp_recipe_dynamic;
                            p.push(byte_idx as i32);
                            push_ord(p, ScheduledScalar::U32(u32::from(new_b)));
                        }
                    }
                    st.emitted_dynamic.clear();
                    st.emitted_dynamic.extend_from_slice(&pay_buf);
                }

                if let Some(vel_paths) = sp_vel_axes {
                    let mut next_emitted = st.emitted_vel.unwrap_or(st.smooth_vel);
                    let mut wrote_any = st.emitted_vel.is_none();
                    for (axis_i, sp_axis) in vel_paths.iter().enumerate() {
                        let v = st.smooth_vel[axis_i];
                        let changed = st
                            .emitted_vel
                            .is_none_or(|prev| (v - prev[axis_i]).abs() > 1.0);
                        if (!has_real_vel_writes || (existing_mask & (BIT_VEL_0 << axis_i)) == 0)
                            && (reset_epoch_delta || changed)
                        {
                            push_ord(
                                *sp_axis,
                                ScheduledScalar::QuantizedF32 {
                                    value: v,
                                    max_abs_error: 0.5,
                                },
                            );
                            next_emitted[axis_i] = v;
                            wrote_any = true;
                        }
                    }
                    if wrote_any {
                        st.emitted_vel = Some(next_emitted);
                    }
                }
                if let Some(sp_dc) = sp_default_controller {
                    let changed = st.emitted_default_ctrl != Some(st.snap.controller_handle);
                    if !has_existing(BIT_DEFAULT_CONTROLLER) && (reset_epoch_delta || changed) {
                        push_ord(sp_dc, ScheduledScalar::U32(st.snap.controller_handle));
                    }
                    st.emitted_default_ctrl = Some(st.snap.controller_handle);
                }
                if let Some(sp_rc) = sp_ragdoll_client_side {
                    let changed = st.emitted_ragdoll_cs != Some(st.snap.client_side_ragdoll);
                    if !has_existing(BIT_RAGDOLL_CLIENT_SIDE) && (reset_epoch_delta || changed) {
                        push_ord(sp_rc, ScheduledScalar::Bool(st.snap.client_side_ragdoll));
                    }
                    st.emitted_ragdoll_cs = Some(st.snap.client_side_ragdoll);
                }
                if let Some(sp_dv) = sp_duck_view {
                    let changed = st
                        .emitted_duck_view
                        .is_none_or(|p| (st.duck_view_offset - p).abs() > 1e-4);
                    if !has_existing(BIT_DUCK_VIEW) && (reset_epoch_delta || changed) {
                        push_ord(sp_dv, ScheduledScalar::F32(st.duck_view_offset));
                        st.emitted_duck_view = Some(st.duck_view_offset);
                    }
                }
                if let Some(sp_dr) = sp_duck_root {
                    let changed = st
                        .emitted_duck_root
                        .is_none_or(|p| (st.duck_root_offset - p).abs() > 1e-4);
                    if !has_existing(BIT_DUCK_ROOT) && (reset_epoch_delta || changed) {
                        push_ord(sp_dr, ScheduledScalar::F32(st.duck_root_offset));
                        st.emitted_duck_root = Some(st.duck_root_offset);
                    }
                }
                if let Some(sp_bp) = sp_bomb_plant_view {
                    let changed = st
                        .emitted_bomb_plant_view
                        .is_none_or(|p| (st.bomb_plant_view_offset - p).abs() > 1e-4);
                    if !has_existing(BIT_BOMB_PLANT_VIEW) && (reset_epoch_delta || changed) {
                        push_ord(sp_bp, ScheduledScalar::F32(st.bomb_plant_view_offset));
                        st.emitted_bomb_plant_view = Some(st.bomb_plant_view_offset);
                    }
                }
                if let Some(sp_ag) = sp_ag_enabled {
                    let changed = st.emitted_anim_graph_enabled != Some(alive_now);
                    if (!has_existing(BIT_AG_ENABLED) && (reset_epoch_delta || changed))
                        || tick_ag_enabled.is_some_and(|b| b != alive_now)
                    {
                        push_ord(sp_ag, ScheduledScalar::Bool(alive_now));
                    }
                    st.emitted_anim_graph_enabled = Some(alive_now);
                }
                if let (Some(sp_fb), Some(b)) = (sp_force_bone, tick_force_bone) {
                    let remapped = remap_legacy_hit_bone(b);
                    if remapped != b {
                        push_ord(sp_fb, ScheduledScalar::I32(remapped));
                    }
                }
                if let (Some(sp_rb), Some(b)) = (sp_ragdoll_bone, tick_ragdoll_bone) {
                    let remapped = remap_legacy_hit_bone(b);
                    if remapped != b {
                        push_ord(sp_rb, ScheduledScalar::I32(remapped));
                    }
                }
                if let Some((mask, choices)) = profiles
                    .agent_mesh_groups
                    .resolve(st.snap.model_id, st.snap.has_defuser)
                {
                    if let Some(sp_mg) = sp_mesh_group_mask {
                        let changed = st.emitted_mesh_mask != Some(mask);
                        if (!has_existing(BIT_MESH_GROUP_MASK) && (reset_epoch_delta || changed))
                            || tick_mesh_mask.is_some_and(|m| m != mask)
                        {
                            push_ord(sp_mg, ScheduledScalar::U64(mask));
                            st.emitted_mesh_mask = Some(mask);
                        }
                    }
                    if let Some(sp_bg) = sp_body_group_choices {
                        let changed = st.emitted_body_choices.as_slice() != choices;
                        if !has_existing(BIT_BODY_GROUP_CHOICES) && (reset_epoch_delta || changed) {
                            push_ord(sp_bg, ScheduledScalar::U32(choices.len() as u32));
                            for (i, &val) in choices.iter().enumerate() {
                                let mut ep = sp_bg;
                                ep.push(i as i32);
                                push_ord(ep, ScheduledScalar::I32(val));
                            }
                            st.emitted_body_choices.clear();
                            st.emitted_body_choices.extend_from_slice(choices);
                        }
                    }
                }
            }
        }

        if let Some((w_e, w_s, s, end)) = hold_active {
            hold_intervals.push(((w_e, w_s), [s, end]));
        }

        Ok(PawnSynthOutput {
            entity: ent,
            serial: ser,
            birth_tick: lt.birth_tick,
            end_tick: lt.end_tick,
            processed: true,
            unique_tops: st.unique_tops.len(),
            ctx_iter: last_ctx_iter,
            evictions: st.slot_cache.total_evictions,
            still_alive_at_end: max_tick < lt.end_tick,
            create_writes,
            ordinary_writes,
            hold_intervals,
            hold_names: hold_names.into_iter().collect(),
            weapon_actions,
            weapon_effects,
        })
    };

    let pawn_outputs: Vec<PawnSynthOutput> =
        if !crate::in_batch_worker() && dctx.pawn_lifetimes.len() > 1 {
            dctx.pawn_lifetimes
                .par_iter()
                .map(run_pawn)
                .collect::<Result<Vec<_>>>()?
        } else {
            dctx.pawn_lifetimes
                .iter()
                .map(run_pawn)
                .collect::<Result<Vec<_>>>()?
        };

    let total_ord: usize = pawn_outputs.iter().map(|po| po.ordinary_writes.len()).sum();
    let mut create_writes_map: BTreeMap<(i32, i32, SmallPath), ScheduledFieldWrite> = BTreeMap::new();
    let mut ordinary_writes: Vec<ScheduledFieldWrite> = Vec::with_capacity(total_ord);
    let mut holds = HoldsTracker::new();
    let mut weapon_actions: Vec<WeaponActionEvent> = Vec::new();
    let mut weapon_effects: Vec<WeaponEffectEvent> = Vec::new();
    let mut weapon_hold_names: AHashMap<(u32, u32), &'static str> = AHashMap::new();
    let mut pawn_stats: BTreeMap<(i32, u32), (i32, i32, usize, i32)> = BTreeMap::new();
    let mut total_evictions = 0usize;

    for po in pawn_outputs {
        if po.processed {
            pawn_stats.insert(
                (po.entity, po.serial),
                (po.birth_tick, po.end_tick, po.unique_tops, po.ctx_iter),
            );
        }
        if po.still_alive_at_end {
            total_evictions += po.evictions;
        }
        for cw in po.create_writes {
            create_writes_map
                .entry((cw.tick, cw.entity_id, cw.field_path))
                .or_insert(cw);
        }
        ordinary_writes.extend(po.ordinary_writes);
        for (wk, iv) in po.hold_intervals {
            holds.finished.entry(wk).or_default().push(iv);
        }
        for (wk, wname) in po.hold_names {
            weapon_hold_names.entry(wk).or_insert(wname);
        }
        weapon_actions.extend(po.weapon_actions);
        weapon_effects.extend(po.weapon_effects);
    }

    weapon_actions.sort_by_key(|ev| (ev.entity, ev.serial, ev.tick));
    weapon_effects.sort_by_key(|ev| (ev.tick, ev.weapon_entity, ev.weapon_serial));
    let mut holds_out = holds.finish();
    for h in &mut holds_out.active_holds {
        if let Some(&wname) = weapon_hold_names.get(&(h.entity, h.serial)) {
            h.weapon_name = Some(wname.to_owned());
        }
    }
    holds_out.weapon_actions = weapon_actions;
    holds_out.weapon_effects = weapon_effects;
    let mut weapon_drops: Vec<ActiveHoldEntry> = Vec::with_capacity(finished_drops.len());
    for ((entity, serial), (wname, mut ivs)) in finished_drops {
        ivs.sort_by_key(|iv| (iv[0], iv[1]));
        let mut merged: Vec<[i32; 2]> = Vec::new();
        for iv in ivs {
            if let Some(last) = merged.last_mut() {
                if iv[0] <= last[1] + 1 {
                    last[1] = last[1].max(iv[1]);
                    continue;
                }
            }
            merged.push(iv);
        }
        weapon_drops.push(ActiveHoldEntry {
            entity,
            serial,
            intervals: merged,
            weapon_name: Some(wname.to_owned()),
        });
    }
    weapon_drops.sort_by_key(|d| (d.entity, d.serial));
    holds_out.weapon_drops = weapon_drops;
    let create_writes: Vec<ScheduledFieldWrite> = create_writes_map.into_values().collect();
    let create_writes_count = create_writes.len();
    let ordinary_writes_count = ordinary_writes.len();

    let mut unique_topologies = 0usize;
    let mut context_iteration_max = 1i32;
    let mut pawn_reports = Vec::new();
    for ((entity, serial), (birth_tick, end_tick, utops, citer)) in pawn_stats {
        unique_topologies += utops;
        context_iteration_max = context_iteration_max.max(citer);
        pawn_reports.push(PawnReport {
            entity,
            serial,
            birth_tick,
            end_tick,
            unique_topologies: utops,
            context_iteration_final: citer,
        });
    }

    let report = SynthReport {
        input_bytes: demo.len(),
        output_bytes: 0,
        last_tick: max_tick,
        checkpoint_ticks: dctx.checkpoint_ticks,
        clock_origin: dctx.clock_origin,
        pawns_processed: pawn_reports.len(),
        pawn_lifetimes: pawn_reports,
        create_writes_count,
        ordinary_writes_count,
        create_writes_applied: 0,
        ordinary_writes_applied: 0,
        unique_topologies,
        slot_evictions: total_evictions,
        context_iteration_max,
        events_weapon_fire: dctx.events_weapon_fire,
        events_weapon_reload: dctx.events_weapon_reload,
        events_item_equip: dctx.events_item_equip,
        fire_bullets_count: dctx.fire_bullets_count,
        active_hold_count: holds_out.active_holds.len(),
    };

    Ok((create_writes, ordinary_writes, holds_out, report))
}

pub fn synthesize_ag2_body_with_profiles_and_events(
    demo: &[u8],
    profiles: &SynthProfiles,
    precomputed_events: Option<&[EntityEvent]>,
    precomputed_ordinary_lifecycle: Option<&HashSet<(i32, i32)>>,
) -> Result<(Vec<u8>, ActiveHoldsOutput, SynthReport)> {
    let (create_writes, ordinary_writes, holds_out, mut report) =
        plan_ag2_body_writes(demo, profiles, precomputed_events, precomputed_ordinary_lifecycle)?;
    let (out_demo, create_writes_applied, ordinary_writes_applied) =
        apply_scheduled_entity_writes_combined(demo, create_writes, ordinary_writes)
            .context("apply_scheduled_entity_writes_combined failed")?;
    report.output_bytes = out_demo.len();
    report.create_writes_applied = create_writes_applied;
    report.ordinary_writes_applied = ordinary_writes_applied;
    Ok((out_demo, holds_out, report))
}

fn resolve_held_weapon_name_at(
    wpn_handle: u32,
    phase_tick: i64,
    weapon_timeline: &AHashMap<i32, Vec<(i64, Option<&'static str>)>>,
    weapon_lifetimes: &HashMap<(i32, u32), WeaponLifetime>,
) -> &'static str {
    if wpn_handle == 0 || wpn_handle == INVALID_EHANDLE {
        return "weapon_knife";
    }
    let w_ent = (wpn_handle & 0x3FFF) as i32;
    let w_ser = wpn_handle >> 14;
    if let Some(tl) = weapon_timeline.get(&w_ent) {
        let idx = tl.partition_point(|&(pt, _)| pt <= phase_tick);
        if idx > 0 {
            if let Some(name) = tl[idx - 1].1 {
                if weapon_lifetimes.contains_key(&(w_ent, w_ser)) {
                    return name;
                }
            }
        }
    }
    if let Some(lt) = weapon_lifetimes.get(&(w_ent, w_ser)) {
        return map_class_name_to_weapon_name(&lt.class_name);
    }
    "weapon_knife"
}

pub fn synthesize_ag2_body_file(
    input: &Path,
    output: &Path,
    profiles_dir: &Path,
    holds_out: &Path,
    report_out: &Path,
) -> Result<SynthReport> {
    let demo = fs::read(input).with_context(|| format!("read input demo {}", input.display()))?;
    let (out_demo, holds, report) = synthesize_ag2_body(&demo, profiles_dir)?;

    if let Some(parent) = output.parent() {
        if !parent.as_os_str().is_empty() {
            fs::create_dir_all(parent)?;
        }
    }
    if let Some(parent) = holds_out.parent() {
        if !parent.as_os_str().is_empty() {
            fs::create_dir_all(parent)?;
        }
    }
    if let Some(parent) = report_out.parent() {
        if !parent.as_os_str().is_empty() {
            fs::create_dir_all(parent)?;
        }
    }

    fs::write(output, &out_demo)
        .with_context(|| format!("write output demo {}", output.display()))?;
    fs::write(holds_out, serde_json::to_vec_pretty(&holds)?)
        .with_context(|| format!("write holds json {}", holds_out.display()))?;
    fs::write(report_out, serde_json::to_vec_pretty(&report)?)
        .with_context(|| format!("write report json {}", report_out.display()))?;
    Ok(report)
}

// ============================================================================
// 7. Unit Tests
// ============================================================================

#[cfg(test)]
mod tests {
    use super::*;

    fn hex_to_bytes(hex: &str) -> Vec<u8> {
        (0..hex.len())
            .step_by(2)
            .map(|i| u8::from_str_radix(&hex[i..i + 2], 16).unwrap())
            .collect()
    }

    #[test]
    fn roundtrip_real_65539_source_control_recipes() {
        let ctx = RecipeContext::default();
        let fixtures: Vec<(&str, Vec<u8>, usize)> = vec![
            (
                "c310105204",
                vec![
                    121, 0, 0, 0, 91, 3, 0, 24, 20, 0, 192, 255, 0, 8, 0, 0, 9, 9, 15, 0, 221,
                    238, 255, 0, 0, 0, 0, 0, 0, 0, 0, 0,
                ],
                109,
            ),
            (
                "84211c88806402a22a06",
                vec![
                    72, 1, 0, 0, 91, 3, 0, 176, 203, 30, 85, 131, 65, 1, 0, 252, 15, 0, 98, 173,
                    26, 80, 8, 0, 0, 0, 0, 0, 0, 0, 0, 0,
                ],
                181,
            ),
            (
                "b4211c88806482a20ac8ce6149",
                vec![
                    128, 2, 0, 0, 118, 249, 255, 223, 26, 0, 0, 20, 163, 0, 0, 252, 15, 128, 88, 1,
                    16, 252, 15, 128, 197, 1, 0, 252, 251, 255, 3, 0, 148, 15, 0, 0, 108, 2, 104,
                    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 128, 63, 20, 130, 133, 75, 144, 130, 124, 66,
                    0, 0, 128, 63,
                ],
                332,
            ),
            (
                "b421841382604238658ace6149",
                vec![
                    201, 2, 0, 0, 130, 2, 0, 48, 10, 0, 192, 230, 0, 0, 40, 252, 31, 0, 128, 136,
                    34, 86, 255, 255, 247, 0, 32, 64, 209, 125, 0, 0, 34, 148, 255, 63, 0, 64, 249,
                    0, 0, 233, 61, 128, 134, 38, 0, 0, 0, 0, 128, 63, 20, 130, 133, 75, 144, 130,
                    124, 66, 0, 0, 128, 63,
                ],
                376,
            ),
            (
                "3543082788034608a718444e08e1a8751253a805e49e832502",
                vec![
                    123, 7, 0, 0, 84, 3, 0, 128, 9, 109, 49, 76, 246, 168, 198, 53, 88, 25, 0, 192,
                    230, 0, 0, 40, 252, 31, 0, 128, 136, 98, 35, 0, 92, 247, 0, 32, 184, 7, 0, 1,
                    10, 20, 255, 7, 0, 32, 66, 33, 214, 170, 1, 5, 0, 64, 115, 192, 13, 25, 0, 192,
                    61, 128, 134, 60, 0, 127, 178, 66, 73, 3, 0, 0, 23, 127, 178, 66, 73, 3, 0, 0,
                    39, 127, 178, 66, 73, 3, 0, 0, 33, 118, 178, 66, 73, 3, 0, 0,
                ],
                520,
            ),
            (
                "d4211c8810ce10920aca2e204ca76501",
                vec![
                    131, 7, 0, 0, 84, 3, 0, 128, 201, 189, 60, 158, 149, 1, 0, 108, 14, 0, 96, 214,
                    255, 1, 0, 136, 102, 239, 1, 64, 242, 63, 0, 136, 5, 192, 51, 11, 0, 208, 28,
                    16, 224, 22, 64, 122, 15, 0, 47, 15, 0, 0, 212, 242, 0, 0, 115, 64, 128, 65, 0,
                    233, 61, 0, 168, 60, 0, 127, 178, 66, 73, 3, 0, 0, 23, 127, 178, 66, 73, 3, 0,
                    0, 39, 127, 178, 66, 73, 3, 0, 0, 33, 118, 178, 66, 73, 3, 0, 0,
                ],
                390,
            ),
        ];

        for (top_hex, pay, expected_bits) in fixtures {
            let top = hex_to_bytes(top_hex);
            let decoded = decode_recipe(&top, &pay, &ctx).unwrap();
            assert_eq!(decoded.consumed_payload_bits, expected_bits);

            let (re_top, re_pay) = encode_recipe(decoded.header, &decoded.tasks, &ctx, 0).unwrap();
            assert_eq!(re_top, top, "topology mismatch for {top_hex}");
            let full_bytes = expected_bits / 8;
            assert_eq!(re_pay[..full_bytes], pay[..full_bytes]);
            let rem = expected_bits % 8;
            if rem > 0 {
                let mask = (1u8 << rem) - 1;
                assert_eq!(re_pay[full_bytes] & mask, pay[full_bytes] & mask);
            }
        }
    }

    #[test]
    fn codec_handles_cached_pose_and_all_mask_ops() {
        let ctx = RecipeContext::default();
        let tasks = vec![
            RecipeTask {
                type_id: TASK_SAMPLE,
                dependencies: smallvec::SmallVec::new(),
                payload: TaskPayload::Sample {
                    resource_index: 852,
                    normalized_time_raw16: 12345,
                },
            },
            RecipeTask {
                type_id: TASK_CACHE_STORE,
                dependencies: smallvec::smallvec![0],
                payload: TaskPayload::CachedPose { cache_id_raw6: 17 },
            },
            RecipeTask {
                type_id: TASK_CACHE_LOAD,
                dependencies: smallvec::SmallVec::new(),
                payload: TaskPayload::CachedPose { cache_id_raw6: 17 },
            },
            RecipeTask {
                type_id: TASK_BLEND,
                dependencies: smallvec::smallvec![0, 2],
                payload: TaskPayload::Blend {
                    weight_raw8: 200,
                    mask: Some(smallvec::smallvec![
                        MaskOp::Named { mask_index: 0 },
                        MaskOp::Constant { weight_raw8: 128 },
                        MaskOp::Lerp {
                            op0: 0,
                            op1: 1,
                            weight_raw8: 64,
                        },
                        MaskOp::Scale {
                            op0: 2,
                            weight_raw8: 192,
                        },
                        MaskOp::Combine { op0: 1, op1: 3 },
                    ]),
                },
            },
            RecipeTask {
                type_id: TASK_AIM_CS,
                dependencies: smallvec::smallvec![3],
                payload: TaskPayload::AimCs(AimCsPayload {
                    member74_raw16: 32768,
                    member78_raw16: 33000,
                    member80_raw8: 255,
                    member84_raw8: 0,
                    member88_raw8: 0,
                    member7c_raw8: 210,
                    member97_raw3: 3,
                    member98_raw5: 15,
                    member8c_raw8: 0,
                    member90_raw8: 45,
                    member95_raw3: 2,
                    member96_raw5: 10,
                    member70_raw6: 0,
                    member94_raw1: 1,
                }),
            },
            RecipeTask {
                type_id: TASK_SNAP_WEAPON,
                dependencies: smallvec::smallvec![4],
                payload: TaskPayload::SnapWeapon { raw2: 1 },
            },
        ];
        let (top, pay) = encode_recipe(999, &tasks, &ctx, 96).unwrap();
        assert_eq!(pay.len(), 96);
        let dec = decode_recipe(&top, &pay, &ctx).unwrap();
        assert_eq!(dec.header, 999);
        assert_eq!(dec.tasks, tasks);
    }

    #[test]
    fn body_yaw_solver_stationary_hold_and_turn_and_moving_align() {
        let mut solver = BodyYawSolver::new(0.0);
        // Stationary within +-58 deg holds exact yaw.
        assert_eq!(solver.step(10, 45.0, 0.0, 0.0, 250.0, true, 2), 0.0);
        assert_eq!(solver.step(11, -55.0, 0.5, 0.5, 250.0, true, 2), 0.0);

        // Exceeding 58 deg triggers smooth turning (does not snap instantaneously).
        let y1 = solver.step(12, 70.0, 0.0, 0.0, 250.0, true, 2);
        assert!(y1 > 0.0 && y1 < 70.0, "expected smooth partial turn, got {y1}");
        for t in 13..60 {
            solver.step(t, 70.0, 0.0, 0.0, 250.0, true, 2);
        }
        assert!(
            angle_diff(70.0, solver.yaw()).abs() <= 0.5,
            "expected convergence to 70, got {}",
            solver.yaw()
        );

        // Moving aligns smoothly toward eye yaw.
        let mut mv = BodyYawSolver::new(0.0);
        let m1 = mv.step(100, 40.0, 250.0, 0.0, 250.0, true, 2);
        assert!(m1 > 0.0 && m1 < 40.0);
        for t in 101..150 {
            mv.step(t, 40.0, 250.0, 0.0, 250.0, true, 2);
        }
        assert!(angle_diff(40.0, mv.yaw()).abs() < 0.01);

        // Airborne and ladder align immediately to eye yaw.
        assert_eq!(mv.step(200, -120.0, 100.0, 0.0, 250.0, false, 2), -120.0);
        assert_eq!(mv.step(201, 35.0, 0.0, 0.0, 250.0, true, 9), 35.0);
    }

    #[test]
    fn blend2d_grid_weights_and_hull_projection() {
        let idle = blend2d_weights(&STANDING_POINTS, &STANDING_TRIS, &STANDING_HULL, [0.0, 0.0]);
        assert_eq!(idle.len(), 1);
        assert_eq!(idle[0].0, 0);

        let run_n = blend2d_weights(&STANDING_POINTS, &STANDING_TRIS, &STANDING_HULL, [250.0, 0.0]);
        assert!((run_n.iter().map(|x| x.1).sum::<f32>() - 1.0).abs() < 1e-4);
        assert!(run_n.iter().any(|&(pt, w)| pt == 1 && w > 0.99));

        let crouch_e = blend2d_weights(&CROUCH_POINTS, &CROUCH_TRIS, &CROUCH_HULL, [0.0, -85.0]);
        assert!((crouch_e.iter().map(|x| x.1).sum::<f32>() - 1.0).abs() < 1e-4);
        assert!(crouch_e.iter().any(|&(pt, w)| pt == 3 && w > 0.8));
    }

    #[test]
    fn synthesizer_produces_decodable_65539_recipes_from_profiles() {
        let pdir = Path::new("D:/demoparser/DemoWriter/tools/upgrader/profiles");
        if !pdir.exists() {
            return;
        }
        let profiles = SynthProfiles::load(pdir).unwrap();
        let snap = PawnSnapshot {
            eye_angles: [2.0, 45.0, 0.0],
            active_weapon_handle: 0x0040_0064,
            ..Default::default()
        };
        let mut st = PawnSynthState::new(snap.clone(), &profiles, "weapon_ak47");
        for (i, &(vel, on_ground, fire)) in [
            ([0.0, 0.0, 0.0], true, false),
            ([215.0, 0.0, 0.0], true, false),
            ([215.0, 120.0, 0.0], true, true),
            ([180.0, 0.0, 150.0], false, false),
            ([0.0, 0.0, 0.0], true, false),
        ]
        .iter()
        .enumerate()
        {
            let tick = 100 + i as i32;
            let yaw = st.yaw_solver.step(tick, 45.0, vel[0], vel[1], 250.0, on_ground, 2);
            let (top, pay) = build_pawn_recipe(
                tick,
                1000 + tick as u32,
                yaw,
                vel,
                on_ground,
                !on_ground,
                fire,
                false,
                i == 0,
                &mut st,
                "weapon_ak47",
                &profiles,
            )
            .unwrap();
            assert!(
                pay.len() >= 32 && pay.len() <= RECIPE_PAYLOAD_BYTES && pay.len() % 4 == 0,
                "unexpected compact recipe length {}",
                pay.len()
            );
            let dec = decode_recipe(&top, &pay, &profiles.ctx).unwrap();
            assert_eq!(dec.header, 1000 + tick as u32);
            assert!(dec.tasks.len() >= 4);
            assert_eq!(dec.tasks[dec.tasks.len() - 2].type_id, TASK_AIM_CS);
            assert_eq!(dec.tasks[dec.tasks.len() - 1].type_id, TASK_SNAP_WEAPON);
        }
    }

    #[test]
    fn airborne_blendspace_crouch_phase_and_additive_curves() {
        let pdir = Path::new("D:/demoparser/DemoWriter/tools/upgrader/profiles");
        if !pdir.exists() {
            return;
        }
        let profiles = SynthProfiles::load(pdir).unwrap();
        let rifle = profiles.loco(LocomotionBank::Rifle);
        for d in 0..4 {
            assert_ne!(rifle.jump_crouch_nesw[d], rifle.jump_nesw[d]);
            assert_ne!(rifle.inair_crouch_nesw[d], rifle.inair_nesw[d]);
        }

        let snap = PawnSnapshot {
            eye_angles: [0.0, 0.0, 0.0],
            active_weapon_handle: 0x0040_0064,
            ..Default::default()
        };
        let mut st = PawnSynthState::new(snap.clone(), &profiles, "weapon_ak47");
        let wpn = profiles.weapon_for("weapon_ak47");

        // Warmup ground running so had_ground_pose = true.
        for t in 0..6 {
            let yaw = st.yaw_solver.step(t, 0.0, 215.0, 0.0, 250.0, true, 2);
            let (top, pay) = build_pawn_recipe(
                t,
                100 + t as u32,
                yaw,
                [215.0, 0.0, 0.0],
                true,
                false,
                false,
                false,
                t == 0,
                &mut st,
                "weapon_ak47",
                &profiles,
            )
            .unwrap();
            decode_recipe(&top, &pay, &profiles.ctx).unwrap();
        }

        // Simulate jump -> air strafe -> mid-air crouch ramp -> fire -> land -> run.
        let mut inair_t16_standing = Vec::new();
        let mut inair_t16_crouching = Vec::new();
        let mut jump_add_weights = Vec::new();
        let mut land_add_weights = Vec::new();
        let mut desires_duck_no_blend_checked = false;

        for step in 0..56 {
            let tick = 6 + step;
            let on_ground = step >= 42;
            let jump_pulse = step == 0;
            let fire_pulse = step == 20;
            if step == 0 {
                st.snap.desires_duck = true;
                st.snap.duck_amount = 0.0;
            } else if !on_ground && (16..26).contains(&step) {
                st.snap.desires_duck = true;
                st.snap.duck_amount = ((step - 15) as f32 / 10.0).clamp(0.0, 1.0);
            } else if !on_ground && step >= 26 {
                st.snap.duck_amount = 1.0;
            } else if on_ground {
                st.snap.desires_duck = false;
                st.snap.duck_amount = if step == 42 { 0.5 } else { 0.0 };
            }

            // Rotate eye yaw smoothly across 45 deg and move diagonally mid-air.
            let eye_yaw = if !on_ground { (step as f32) * 2.5 } else { 0.0 };
            st.snap.eye_angles[1] = eye_yaw;
            let vel = if !on_ground {
                let rad = (eye_yaw + 45.0).to_radians();
                [225.0 * rad.cos(), 225.0 * rad.sin(), if step == 0 { 260.0 } else { 0.0 }]
            } else {
                [215.0, 0.0, 0.0]
            };

            let yaw = st.yaw_solver.step(tick, eye_yaw, vel[0], vel[1], 250.0, on_ground, 2);
            let (top, pay) = build_pawn_recipe(
                tick,
                100 + tick as u32,
                yaw,
                vel,
                on_ground,
                jump_pulse,
                fire_pulse,
                false,
                false,
                &mut st,
                "weapon_ak47",
                &profiles,
            )
            .unwrap();
            assert!(
                pay.len() >= 32 && pay.len() <= RECIPE_PAYLOAD_BYTES && pay.len() % 4 == 0,
                "unexpected compact recipe length {}",
                pay.len()
            );
            let dec = decode_recipe(&top, &pay, &profiles.ctx).unwrap();

            let sample_res: Vec<(u16, u16)> = dec
                .tasks
                .iter()
                .filter_map(|t| match t.payload {
                    TaskPayload::Sample {
                        resource_index,
                        normalized_time_raw16,
                    } => Some((resource_index, normalized_time_raw16)),
                    _ => None,
                })
                .collect();

            // Tick 0 of takeoff: desires_duck=true with duck=0.0 must NOT snap to crouched clips,
            // and takeoff must blend ground locomotion into jump (both run/walk and jump samples present).
            if step == 0 {
                assert!(
                    sample_res.iter().any(|&(r, _)| rifle.run.contains(&r) || rifle.walk.contains(&r)),
                    "takeoff tick 0 must crossfade from ground locomotion"
                );
                assert!(
                    sample_res.iter().any(|&(r, _)| r == rifle.jump_stand || rifle.jump_nesw.contains(&r)),
                    "takeoff tick 0 must include standing jump clips"
                );
                assert!(
                    !sample_res.iter().any(|&(r, _)| r == rifle.jump_crouch_stand || rifle.jump_crouch_nesw.contains(&r)),
                    "desires_duck=true with duck=0.0 must not snap to crouch jump"
                );
                desires_duck_no_blend_checked = true;
            }

            // Pure airborne standing diagonal checks: multiple inair directional clips blended.
            if step == 28 {
                // Step 28 is full crouch + airborne diagonal
                let crouch_air_clips: Vec<u16> = sample_res
                    .iter()
                    .filter(|&&(r, _)| r == rifle.inair_crouch_stand || rifle.inair_crouch_nesw.contains(&r))
                    .map(|&(r, _)| r)
                    .collect();
                assert!(
                    crouch_air_clips.len() >= 2,
                    "crouched airborne diagonal must blend >=2 crouch clips, got {crouch_air_clips:?}"
                );
            }

            // Mid-crouch check (step == 20, duck == 0.5): blends both stand & crouch inair and weapon idle!
            if step == 20 {
                assert!(sample_res.iter().any(|&(r, _)| r == wpn.idle));
                assert!(sample_res.iter().any(|&(r, _)| r == wpn.idle_crouch));
                assert!(sample_res.iter().any(|&(r, _)| rifle.inair_nesw.contains(&r) || r == rifle.inair_stand));
                assert!(sample_res.iter().any(|&(r, _)| rifle.inair_crouch_nesw.contains(&r) || r == rifle.inair_crouch_stand));
            }

            // Record inair standing & crouched phase increments once past JUMP_DUR (~tick 26 -> step 26..36 vs reset stand)
            if (26..36).contains(&step) {
                if let Some(&(_, ph)) = sample_res.iter().find(|&&(r, _)| rifle.inair_crouch_nesw.contains(&r)) {
                    inair_t16_crouching.push(ph);
                }
            }

            // Jump additive weight curve
            for t in &dec.tasks {
                if t.type_id == TASK_BLEND {
                    if let TaskPayload::Blend { weight_raw8, mask: None } = t.payload {
                        let dep_r = t.dependencies[1] as usize;
                        let has_start = matches!(
                            dec.tasks[dep_r].payload,
                            TaskPayload::Sample { resource_index, .. }
                                if resource_index == rifle.jump_add_start || resource_index == rifle.jump_add_crouch_start
                        ) || dec.tasks[dep_r].dependencies.iter().any(|&d| matches!(
                            dec.tasks[d as usize].payload,
                            TaskPayload::Sample { resource_index, .. }
                                if resource_index == rifle.jump_add_start || resource_index == rifle.jump_add_crouch_start
                        ));
                        let has_land = matches!(
                            dec.tasks[dep_r].payload,
                            TaskPayload::Sample { resource_index, .. }
                                if resource_index == rifle.jump_add_land || resource_index == rifle.jump_add_crouch_land
                        ) || dec.tasks[dep_r].dependencies.iter().any(|&d| matches!(
                            dec.tasks[d as usize].payload,
                            TaskPayload::Sample { resource_index, .. }
                                if resource_index == rifle.jump_add_land || resource_index == rifle.jump_add_crouch_land
                        ));
                        if has_start && !on_ground {
                            jump_add_weights.push(weight_raw8);
                        }
                        if has_land && on_ground {
                            land_add_weights.push(weight_raw8);
                        }
                    }
                }
            }

            // Track landing tick 0 crossfade
            if step == 42 {
                assert!(
                    sample_res.iter().any(|&(r, _)| r == rifle.inair_crouch_stand || rifle.inair_crouch_nesw.contains(&r) || rifle.inair_nesw.contains(&r)),
                    "landing tick 0 must crossfade from airborne clips"
                );
                assert!(
                    sample_res.iter().any(|&(r, _)| rifle.run.contains(&r) || rifle.walk.contains(&r)),
                    "landing tick 0 must crossfade into ground clips"
                );
            }
        }

        // Verify standing inair phase delta in a fresh standing jump
        let mut st_stand = PawnSynthState::new(snap, &profiles, "weapon_ak47");
        for step in 0..40 {
            let yaw = st_stand.yaw_solver.step(step, 0.0, 225.0, 0.0, 250.0, false, 2);
            let (top, pay) = build_pawn_recipe(
                step,
                200 + step as u32,
                yaw,
                [225.0, 0.0, 0.0],
                false,
                step == 0,
                false,
                false,
                false,
                &mut st_stand,
                "weapon_ak47",
                &profiles,
            )
            .unwrap();
            let dec = decode_recipe(&top, &pay, &profiles.ctx).unwrap();
            if step >= 28 {
                if let Some(t) = dec.tasks.iter().find_map(|t| match t.payload {
                    TaskPayload::Sample { resource_index, normalized_time_raw16 }
                        if rifle.inair_nesw.contains(&resource_index) => Some(normalized_time_raw16),
                    _ => None,
                }) {
                    inair_t16_standing.push(t);
                }
            }
        }

        assert!(desires_duck_no_blend_checked);
        assert!(jump_add_weights.len() > 15);
        assert!(jump_add_weights[0] < 30, "jump_additive_start must ramp up from ~0, got {}", jump_add_weights[0]);
        assert!(jump_add_weights.iter().any(|&w| w == 255), "jump_additive_start must reach full 255");
        assert!(land_add_weights.len() > 8);
        assert!(land_add_weights[0] < 50, "jump_additive_land must ramp up from low weight, got {}", land_add_weights[0]);
        assert!(land_add_weights.iter().any(|&w| w == 255));

        let stand_step = (inair_t16_standing[1] as i32 - inair_t16_standing[0] as i32).rem_euclid(65536);
        let crouch_step = (inair_t16_crouching[1] as i32 - inair_t16_crouching[0] as i32).rem_euclid(65536);
        // Standing inair is 2/3s -> ~1536 raw16/tick (NOT ~3072 from 0.3333s). Crouched is 4/5s -> ~1280 raw16/tick.
        assert!((1450..=1620).contains(&stand_step), "standing inair tick delta {stand_step}");
        assert!((1200..=1360).contains(&crouch_step), "crouched inair tick delta {crouch_step}");
    }

    #[test]
    fn extended_gameplay_animations_grenade_defuse_silencer_flinch_turn_elite() {
        let pdir = Path::new("D:/demoparser/DemoWriter/tools/upgrader/profiles");
        if !pdir.exists() {
            return;
        }
        let profiles = SynthProfiles::load(pdir).unwrap();
        let knife = profiles.loco(LocomotionBank::Knife);
        let rifle = profiles.loco(LocomotionBank::Rifle);

        // Verify newly wired clips exist cleanly on grenades, dualies, silencer, knife, defuse, flinch, turn.
        let smoke = profiles.weapon_for("weapon_smokegrenade");
        assert!(smoke.pullpin.is_some() && smoke.shoot.is_some() && smoke.shoot_alt.is_some());
        let elite = profiles.weapon_for("weapon_elite");
        assert!(elite.shoot.is_some() && elite.shoot_alt.is_some() && elite.shoot != elite.shoot_alt);
        let m4s = profiles.weapon_for("weapon_m4a1_silencer");
        assert!(m4s.silencer_attach.is_some() && m4s.silencer_detach.is_some());
        let awp = profiles.weapon_for("weapon_awp");

        let snap = PawnSnapshot {
            eye_angles: [0.0, 0.0, 0.0],
            active_weapon_handle: 0x0040_0064,
            ..Default::default()
        };
        let mut st = PawnSynthState::new(snap, &profiles, "weapon_smokegrenade");

        let sample_clips = |dec: &RecipeStream| -> Vec<u16> {
            dec.tasks
                .iter()
                .filter_map(|t| match t.payload {
                    TaskPayload::Sample { resource_index, .. } => Some(resource_index),
                    _ => None,
                })
                .collect()
        };

        // 1) Tick 0 without equip_pulse must NOT spuriously draw, and hand IK starts ON (255).
        let (t0, p0) = build_pawn_recipe_with_actions(
            0,
            100,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions::default(),
            &mut st,
            "weapon_smokegrenade",
            &profiles,
        )
        .unwrap();
        let d0 = decode_recipe(&t0, &p0, &profiles.ctx).unwrap();
        assert!(!sample_clips(&d0).contains(&smoke.draw));
        let aim0 = d0
            .tasks
            .iter()
            .find_map(|t| match &t.payload {
                TaskPayload::AimCs(a) => Some(a),
                _ => None,
            })
            .unwrap();
        assert_eq!(aim0.member80_raw8, 255);
        assert!(aim0.member7c_raw8 > 128);

        // 2) Grenade pull pin -> overhand throw -> underhand throw
        let (t1, p1) = build_pawn_recipe_with_actions(
            1,
            101,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions {
                pin_pull_start: true,
                ..Default::default()
            },
            &mut st,
            "weapon_smokegrenade",
            &profiles,
        )
        .unwrap();
        let d1 = decode_recipe(&t1, &p1, &profiles.ctx).unwrap();
        assert!(sample_clips(&d1).contains(&smoke.pullpin.unwrap()));

        let (t2, p2) = build_pawn_recipe_with_actions(
            2,
            102,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions {
                fire_pulse: true,
                throw_strength: 0.2,
                ..Default::default()
            },
            &mut st,
            "weapon_smokegrenade",
            &profiles,
        )
        .unwrap();
        let d2 = decode_recipe(&t2, &p2, &profiles.ctx).unwrap();
        assert!(sample_clips(&d2).contains(&smoke.shoot_alt.unwrap()));

        // 3) Dualies alternate right -> left
        st.snap.active_weapon_handle = 0x0040_0065;
        let (t3, p3) = build_pawn_recipe_with_actions(
            3,
            103,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions {
                fire_pulse: true,
                ..Default::default()
            },
            &mut st,
            "weapon_elite",
            &profiles,
        )
        .unwrap();
        let d3 = decode_recipe(&t3, &p3, &profiles.ctx).unwrap();
        let (t4, p4) = build_pawn_recipe_with_actions(
            10,
            110,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions {
                fire_pulse: true,
                ..Default::default()
            },
            &mut st,
            "weapon_elite",
            &profiles,
        )
        .unwrap();
        let d4 = decode_recipe(&t4, &p4, &profiles.ctx).unwrap();
        let c3 = sample_clips(&d3);
        let c4 = sample_clips(&d4);
        assert!(c3.contains(&elite.shoot_alt.unwrap()) && c4.contains(&elite.shoot.unwrap()));

        // 4) Silencer detach + flinch additive + defuse + stationary turn
        st.snap.active_weapon_handle = 0x0040_0066;
        let _ = build_pawn_recipe_with_actions(
            15,
            115,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions {
                equip_pulse: true,
                ..Default::default()
            },
            &mut st,
            "weapon_m4a1_silencer",
            &profiles,
        )
        .unwrap();
        let (t5, p5) = build_pawn_recipe_with_actions(
            20,
            120,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions {
                silencer_detach: true,
                flinch_group: Some(1),
                ..Default::default()
            },
            &mut st,
            "weapon_m4a1_silencer",
            &profiles,
        )
        .unwrap();
        let d5 = decode_recipe(&t5, &p5, &profiles.ctx).unwrap();
        let c5 = sample_clips(&d5);
        assert!(c5.contains(&m4s.silencer_detach.unwrap()) && c5.contains(&rifle.flinch_head));

        // 5) Bomb defuse loop + stationary turn clip + reload early end
        st.snap.is_defusing = true;
        st.yaw_solver.step(100, 65.0, 0.0, 0.0, 250.0, true, 2);
        let mut st_def = PawnSynthState::new(st.snap.clone(), &profiles, "weapon_knife");
        st_def.yaw_solver.step(100, 65.0, 0.0, 0.0, 250.0, true, 2);
        let (td, pd) = build_pawn_recipe_with_actions(
            101,
            201,
            st_def.yaw_solver.yaw(),
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions::default(),
            &mut st_def,
            "weapon_knife",
            &profiles,
        )
        .unwrap();
        let dd = decode_recipe(&td, &pd, &profiles.ctx).unwrap();
        let cd = sample_clips(&dd);
        assert!(cd.contains(&knife.defuse_enter));
        assert!(cd.contains(&knife.turn_left_45));

        // 6) AWP recoil overlay still full weight past phase 0.35 (e.g., at 0.8s / 1.6s = phase 0.5).
        let mut st_awp = PawnSynthState::new(
            PawnSnapshot {
                active_weapon_handle: 0x0040_0067,
                ..Default::default()
            },
            &profiles,
            "weapon_awp",
        );
        build_pawn_recipe_with_actions(
            200,
            300,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions { fire_pulse: true, ..Default::default() },
            &mut st_awp,
            "weapon_awp",
            &profiles,
        )
        .unwrap();
        let (ta, pa) = build_pawn_recipe_with_actions(
            251,
            351,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions::default(),
            &mut st_awp,
            "weapon_awp",
            &profiles,
        )
        .unwrap();
        let da = decode_recipe(&ta, &pa, &profiles.ctx).unwrap();
        assert!(sample_clips(&da).contains(&awp.shoot.unwrap()));
    }

    #[test]
    fn game_event_pawn_handle_subclass_and_shotgun_shell_reload() {
        assert_eq!(decode_game_event_pawn_handle(237_174_903), Some(119));
        assert_eq!(decode_game_event_pawn_handle(-1_246_363_489), Some(159));
        assert_eq!(decode_game_event_pawn_handle(0), None);
        assert_eq!(decode_game_event_pawn_handle(-1), None);
        assert_eq!(decode_game_event_pawn_handle(INVALID_EHANDLE as i64), None);

        assert_eq!(
            map_subclass_id_to_weapon_name(4152478990),
            Some("weapon_m4a1_silencer")
        );
        assert_eq!(
            map_subclass_id_to_weapon_name(2343690088),
            Some("weapon_usp_silencer")
        );
        assert_eq!(
            map_subclass_id_to_weapon_name(3464182751),
            Some("weapon_cz75a")
        );
        let wst = WeaponEntityState {
            class_name: "CWeaponM4A1".to_owned(),
            subclass_id: Some(4152478990),
            ..Default::default()
        };
        assert_eq!(wst.weapon_name(), "weapon_m4a1_silencer");

        let pdir = Path::new("D:/demoparser/DemoWriter/tools/upgrader/profiles");
        if !pdir.exists() {
            return;
        }
        let profiles = SynthProfiles::load(pdir).unwrap();
        let xm = profiles.weapon_for("weapon_xm1014");
        let xm_reload = xm.reload.unwrap();
        let mut st = PawnSynthState::new(
            PawnSnapshot {
                active_weapon_handle: 0x0040_0088,
                ..Default::default()
            },
            &profiles,
            "weapon_xm1014",
        );

        let sample_clips = |top: &[u8], pay: &[u8]| -> Vec<u16> {
            decode_recipe(top, pay, &profiles.ctx)
                .unwrap()
                .tasks
                .iter()
                .filter_map(|t| match t.payload {
                    TaskPayload::Sample { resource_index, .. } => Some(resource_index),
                    _ => None,
                })
                .collect()
        };

        // Start XM1014 shell reload at tick 0; reload_dur is ~1.733s (~111 ticks).
        let (t0, p0) = build_pawn_recipe_with_actions(
            0,
            100,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions {
                reload_pulse: true,
                ..Default::default()
            },
            &mut st,
            "weapon_xm1014",
            &profiles,
        )
        .unwrap();
        assert!(sample_clips(&t0, &p0).contains(&xm_reload));

        // Past 1.733s (e.g. tick 120 = 1.875s) while in_reload still active -> loops shell reload clip.
        let (t_loop, p_loop) = build_pawn_recipe_with_actions(
            120,
            220,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions::default(),
            &mut st,
            "weapon_xm1014",
            &profiles,
        )
        .unwrap();
        assert!(sample_clips(&t_loop, &p_loop).contains(&xm_reload));

        // Once reload_end_pulse arrives, reload finishes and clears in_reload.
        let _ = build_pawn_recipe_with_actions(
            140,
            240,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions {
                reload_end_pulse: true,
                ..Default::default()
            },
            &mut st,
            "weapon_xm1014",
            &profiles,
        )
        .unwrap();
        let (t_done, p_done) = build_pawn_recipe_with_actions(
            260,
            360,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions::default(),
            &mut st,
            "weapon_xm1014",
            &profiles,
        )
        .unwrap();
        assert!(!sample_clips(&t_done, &p_done).contains(&xm_reload));
    }

    #[test]
    fn third_person_c4_planting_flashed_backstab_ladder_dir_and_respawn_reset() {
        let pdir = Path::new("D:/demoparser/DemoWriter/tools/upgrader/profiles");
        if !pdir.exists() {
            return;
        }
        let profiles = SynthProfiles::load(pdir).unwrap();
        let knife = profiles.loco(LocomotionBank::Knife);
        let backstab = profiles.weapon_for("weapon_knife").shoot_backstab.unwrap();

        let sample_clips = |top: &[u8], pay: &[u8]| -> Vec<u16> {
            decode_recipe(top, pay, &profiles.ctx)
                .unwrap()
                .tasks
                .iter()
                .filter_map(|t| match t.payload {
                    TaskPayload::Sample { resource_index, .. } => Some(resource_index),
                    _ => None,
                })
                .collect()
        };

        let mut st = PawnSynthState::new(
            PawnSnapshot {
                active_weapon_handle: 0x0040_0091,
                eye_angles: [0.0, 0.0, 0.0],
                ..Default::default()
            },
            &profiles,
            "weapon_c4",
        );

        // 1) C4 planting overlay (standing -> crouched)
        let (tp0, pp0) = build_pawn_recipe_with_actions(
            10,
            110,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions {
                c4_plant_start: true,
                ..Default::default()
            },
            &mut st,
            "weapon_c4",
            &profiles,
        )
        .unwrap();
        assert!(sample_clips(&tp0, &pp0).contains(&profiles.planting));

        st.snap.duck_amount = 1.0;
        let (tp1, pp1) = build_pawn_recipe_with_actions(
            20,
            120,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions::default(),
            &mut st,
            "weapon_c4",
            &profiles,
        )
        .unwrap();
        assert!(sample_clips(&tp1, &pp1).contains(&profiles.planting_crouch));

        // 2) Flashed overlay once C4 planting ends
        st.snap.duck_amount = 0.0;
        st.snap.flash_duration = 2.5;
        let (tf, pf) = build_pawn_recipe_with_actions(
            30,
            130,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions {
                c4_plant_end: true,
                ..Default::default()
            },
            &mut st,
            "weapon_c4",
            &profiles,
        )
        .unwrap();
        let cf = sample_clips(&tf, &pf);
        assert!(!cf.contains(&profiles.planting));
        assert!(cf.contains(&profiles.flashed));

        // 3) Knife backstab uses backstab_knife
        st.snap.flash_duration = 0.0;
        st.snap.active_weapon_handle = 0x0040_0092;
        let (tb, pb) = build_pawn_recipe_with_actions(
            40,
            140,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions {
                fire_pulse: true,
                knife_backstab: true,
                ..Default::default()
            },
            &mut st,
            "weapon_knife",
            &profiles,
        )
        .unwrap();
        assert!(sample_clips(&tb, &pb).contains(&backstab));

        // 4) Directional ladder: eye yaw 0 looking opposite ladder normal (-1, 0, 0) -> ladder_facing_fast;
        //    looking same direction as normal (+1, 0, 0) -> ladder_back_fast.
        st.snap.move_type = 9;
        st.snap.ladder_normal = [-1.0, 0.0, 0.0];
        let (tl_face, pl_face) = build_pawn_recipe_with_actions(
            50,
            150,
            0.0,
            [0.0, 0.0, 120.0],
            false,
            PawnTickActions::default(),
            &mut st,
            "weapon_knife",
            &profiles,
        )
        .unwrap();
        assert!(sample_clips(&tl_face, &pl_face).contains(&knife.ladder_fast));

        st.snap.ladder_normal = [1.0, 0.0, 0.0];
        let (tl_back, pl_back) = build_pawn_recipe_with_actions(
            51,
            151,
            0.0,
            [0.0, 0.0, 120.0],
            false,
            PawnTickActions::default(),
            &mut st,
            "weapon_knife",
            &profiles,
        )
        .unwrap();
        assert!(sample_clips(&tl_back, &pl_back).contains(&knife.ladder_back_fast));
    }

    #[test]
    fn secondary_weapon_variants_and_planted_locomotion_transitions() {
        let pdir = Path::new("D:/demoparser/DemoWriter/tools/upgrader/profiles");
        if !pdir.exists() {
            return;
        }
        let profiles = SynthProfiles::load(pdir).unwrap();
        let rifle = profiles.loco(LocomotionBank::Rifle);
        let cz = profiles.weapon_for("weapon_cz75a");
        let ak = profiles.weapon_for("weapon_ak47");
        let bf = profiles.weapon_for("weapon_knife_butterfly");

        assert!(cz.draw2.is_some() && cz.reload2.is_some() && cz.reload2_empty.is_some());
        assert!(ak.reload_silent.is_some());
        assert!(bf.draw2.is_some());

        let sample_clips = |top: &[u8], pay: &[u8]| -> Vec<u16> {
            decode_recipe(top, pay, &profiles.ctx)
                .unwrap()
                .tasks
                .iter()
                .filter_map(|t| match t.payload {
                    TaskPayload::Sample { resource_index, .. } => Some(resource_index),
                    _ => None,
                })
                .collect()
        };

        // 1) CZ75-Auto: 1st draw -> draw_cz75a, 2nd draw -> draw2_cz75a;
        //    1st reload -> reload_cz75a, 2nd tactical reload -> reload2_cz75a, 2nd empty -> reload2_empty_cz75a.
        let mut st_cz = PawnSynthState::new(
            PawnSnapshot {
                active_weapon_handle: 0x0040_0098,
                ..Default::default()
            },
            &profiles,
            "weapon_knife",
        );
        st_cz.snap.active_weapon_handle = 0x0040_0099;
        let (d1t, d1p) = build_pawn_recipe_with_actions(
            10,
            110,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions::default(),
            &mut st_cz,
            "weapon_cz75a",
            &profiles,
        )
        .unwrap();
        assert!(sample_clips(&d1t, &d1p).contains(&cz.draw));

        st_cz.snap.active_weapon_handle = 0x0040_0098;
        let _ = build_pawn_recipe_with_actions(
            135,
            235,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions::default(),
            &mut st_cz,
            "weapon_knife",
            &profiles,
        )
        .unwrap();
        st_cz.snap.active_weapon_handle = 0x0040_0099;
        let (d2t, d2p) = build_pawn_recipe_with_actions(
            145,
            245,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions::default(),
            &mut st_cz,
            "weapon_cz75a",
            &profiles,
        )
        .unwrap();
        assert!(sample_clips(&d2t, &d2p).contains(&cz.draw2.unwrap()));

        let (r1t, r1p) = build_pawn_recipe_with_actions(
            230,
            330,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions {
                reload_pulse: true,
                ..Default::default()
            },
            &mut st_cz,
            "weapon_cz75a",
            &profiles,
        )
        .unwrap();
        assert!(sample_clips(&r1t, &r1p).contains(&cz.reload.unwrap()));

        let (r2t, r2p) = build_pawn_recipe_with_actions(
            420,
            520,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions {
                reload_pulse: true,
                reload_second_mag: true,
                reload_empty: false,
                ..Default::default()
            },
            &mut st_cz,
            "weapon_cz75a",
            &profiles,
        )
        .unwrap();
        assert!(sample_clips(&r2t, &r2p).contains(&cz.reload2.unwrap()));

        let (r3t, r3p) = build_pawn_recipe_with_actions(
            620,
            720,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions {
                reload_pulse: true,
                reload_second_mag: true,
                reload_empty: true,
                ..Default::default()
            },
            &mut st_cz,
            "weapon_cz75a",
            &profiles,
        )
        .unwrap();
        assert!(sample_clips(&r3t, &r3p).contains(&cz.reload2_empty.unwrap()));

        // 2) Stealth reload clip + Butterfly rare draw2 roll coverage
        let (rst, rsp) = build_pawn_recipe_with_actions(
            820,
            920,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions {
                reload_pulse: true,
                reload_stealth: true,
                ..Default::default()
            },
            &mut st_cz,
            "weapon_ak47",
            &profiles,
        )
        .unwrap();
        assert!(sample_clips(&rst, &rsp).contains(&ak.reload_silent.unwrap()));

        let mut saw_draw = false;
        let mut saw_draw2 = false;
        let bf_h = 0x0040_009A;
        let mut st_bf = PawnSynthState::new(
            PawnSnapshot {
                active_weapon_handle: bf_h,
                ..Default::default()
            },
            &profiles,
            "weapon_knife_butterfly",
        );
        for tk in 0..15 {
            let (bt, bp) = build_pawn_recipe_with_actions(
                tk,
                100 + tk as u32,
                0.0,
                [0.0, 0.0, 0.0],
                true,
                PawnTickActions {
                    equip_pulse: true,
                    ..Default::default()
                },
                &mut st_bf,
                "weapon_knife_butterfly",
                &profiles,
            )
            .unwrap();
            let clips = sample_clips(&bt, &bp);
            if clips.contains(&bf.draw) {
                saw_draw = true;
            }
            if clips.contains(&bf.draw2.unwrap()) {
                saw_draw2 = true;
            }
        }
        assert!(saw_draw && saw_draw2);

        // 3) Planted start -> run -> E-to-W counter-strafe -> fast-twitch ADAD jig
        let mut st_mv = PawnSynthState::new(
            PawnSnapshot {
                active_weapon_handle: 0x0040_00A0,
                eye_angles: [0.0, 0.0, 0.0],
                ..Default::default()
            },
            &profiles,
            "weapon_ak47",
        );
        // Idle at tick 0
        let _ = build_pawn_recipe_with_actions(
            0,
            100,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions::default(),
            &mut st_mv,
            "weapon_ak47",
            &profiles,
        )
        .unwrap();

        // Start running North -> triggers planted_start[0] (North)
        let (ts0, ps0) = build_pawn_recipe_with_actions(
            1,
            101,
            0.0,
            [180.0, 0.0, 0.0],
            true,
            PawnTickActions::default(),
            &mut st_mv,
            "weapon_ak47",
            &profiles,
        )
        .unwrap();
        let cs0 = sample_clips(&ts0, &ps0);
        assert!(cs0.contains(&rifle.planted_start[0]) && cs0.contains(&rifle.idle));

        // Handoff at tick 10 (9 ticks = 0.14s into [0.11..0.31]) blends planted_start_n -> run/walk
        let (ts_ho, ps_ho) = build_pawn_recipe_with_actions(
            10,
            110,
            0.0,
            [215.0, 0.0, 0.0],
            true,
            PawnTickActions::default(),
            &mut st_mv,
            "weapon_ak47",
            &profiles,
        )
        .unwrap();
        let cs_ho = sample_clips(&ts_ho, &ps_ho);
        assert!(
            cs_ho.contains(&rifle.planted_start[0])
                && (cs_ho.contains(&rifle.run[0]) || cs_ho.contains(&rifle.walk[0]))
        );

        // Establish steady run East (local_left = -215) at ticks 30..35, then reverse West (+215) at tick 36
        for t in 30..=35 {
            let _ = build_pawn_recipe_with_actions(
                t,
                100 + t as u32,
                0.0,
                [0.0, -215.0, 0.0],
                true,
                PawnTickActions::default(),
                &mut st_mv,
                "weapon_ak47",
                &profiles,
            )
            .unwrap();
        }
        let (trev, prev) = build_pawn_recipe_with_actions(
            36,
            136,
            0.0,
            [0.0, 215.0, 0.0],
            true,
            PawnTickActions::default(),
            &mut st_mv,
            "weapon_ak47",
            &profiles,
        )
        .unwrap();
        let crev = sample_clips(&trev, &prev);
        assert!(
            crev.contains(&rifle.planted_rev_run[0][0])
                || crev.contains(&rifle.planted_rev_run[0][1]),
            "expected E->W planted reversal clip, got {:?}",
            crev
        );

        // Continue moving West for ticks 37..44 then reverse East quickly at tick 45 -> triggers fast_twitch!
        for t in 37..=44 {
            let _ = build_pawn_recipe_with_actions(
                t,
                100 + t as u32,
                0.0,
                [0.0, 215.0, 0.0],
                true,
                PawnTickActions::default(),
                &mut st_mv,
                "weapon_ak47",
                &profiles,
            )
            .unwrap();
        }
        let (ttw, ptw) = build_pawn_recipe_with_actions(
            45,
            145,
            0.0,
            [0.0, -215.0, 0.0],
            true,
            PawnTickActions::default(),
            &mut st_mv,
            "weapon_ak47",
            &profiles,
        )
        .unwrap();
        let ctw = sample_clips(&ttw, &ptw);
        assert!(
            ctw.contains(&rifle.planted_rev_run[1][0])
                || ctw.contains(&rifle.planted_rev_run[1][1])
                || rifle.planted_fast_twitch.is_some_and(|c| ctw.contains(&c)),
            "expected W->E / twitch planted clip, got {:?}",
            ctw
        );
    }

    #[test]
    fn review_fixes_reload_draw_and_planted_edge_cases() {
        let pdir = Path::new("D:/demoparser/DemoWriter/tools/upgrader/profiles");
        if !pdir.exists() {
            return;
        }
        let profiles = SynthProfiles::load(pdir).unwrap();
        let knife = profiles.loco(LocomotionBank::Knife);
        let rifle = profiles.loco(LocomotionBank::Rifle);
        let cz = profiles.weapon_for("weapon_cz75a");
        let ak = profiles.weapon_for("weapon_ak47");

        let sample_clips = |top: &[u8], pay: &[u8]| -> Vec<u16> {
            decode_recipe(top, pay, &profiles.ctx)
                .unwrap()
                .tasks
                .iter()
                .filter_map(|t| match t.payload {
                    TaskPayload::Sample { resource_index, .. } => Some(resource_index),
                    _ => None,
                })
                .collect()
        };

        // 1) Fresh spawn holding CZ75 + equip_pulse plays initial draw_cz75a (not draw2_cz75a)
        let cz_h = 0x0040_009B;
        let knife_h = 0x0040_009C;
        let mut st_spawn = PawnSynthState::new(
            PawnSnapshot {
                active_weapon_handle: cz_h,
                ..Default::default()
            },
            &profiles,
            "weapon_cz75a",
        );
        let (t0, p0) = build_pawn_recipe_with_actions(
            0,
            100,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions {
                equip_pulse: true,
                ..Default::default()
            },
            &mut st_spawn,
            "weapon_cz75a",
            &profiles,
        )
        .unwrap();
        assert!(sample_clips(&t0, &p0).contains(&cz.draw));

        // 2) Mid-round start holding CZ75 without equip_pulse, switch to knife then back -> draw2_cz75a
        let mut st_mid = PawnSynthState::new(
            PawnSnapshot {
                active_weapon_handle: cz_h,
                ..Default::default()
            },
            &profiles,
            "weapon_cz75a",
        );
        st_mid.snap.active_weapon_handle = knife_h;
        let _ = build_pawn_recipe_with_actions(
            10,
            110,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions::default(),
            &mut st_mid,
            "weapon_knife",
            &profiles,
        )
        .unwrap();
        st_mid.snap.active_weapon_handle = cz_h;
        let (t2, p2) = build_pawn_recipe_with_actions(
            20,
            120,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions::default(),
            &mut st_mid,
            "weapon_cz75a",
            &profiles,
        )
        .unwrap();
        assert!(sample_clips(&t2, &p2).contains(&cz.draw2.unwrap()));

        // 3) Adjacent-tick duplicate reload_pulse without meta must not clobber reload2_empty_cz75a or reload_ak_silent,
        //    and reload_stealth_upgrade switches active reload clip while preserving start_tick
        let (rt1, rp1) = build_pawn_recipe_with_actions(
            100,
            200,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions {
                reload_pulse: true,
                reload_second_mag: true,
                reload_empty: true,
                ..Default::default()
            },
            &mut st_mid,
            "weapon_cz75a",
            &profiles,
        )
        .unwrap();
        assert!(sample_clips(&rt1, &rp1).contains(&cz.reload2_empty.unwrap()));
        let (rt2, rp2) = build_pawn_recipe_with_actions(
            101,
            201,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions {
                reload_pulse: true,
                ..Default::default()
            },
            &mut st_mid,
            "weapon_cz75a",
            &profiles,
        )
        .unwrap();
        assert!(sample_clips(&rt2, &rp2).contains(&cz.reload2_empty.unwrap()));
        assert_eq!(st_mid.upper_action.as_ref().unwrap().start_tick, 100);

        let mut st_ak = PawnSynthState::new(
            PawnSnapshot {
                active_weapon_handle: 0x0040_009D,
                ..Default::default()
            },
            &profiles,
            "weapon_ak47",
        );
        let _ = build_pawn_recipe_with_actions(
            10,
            110,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions {
                reload_pulse: true,
                ..Default::default()
            },
            &mut st_ak,
            "weapon_ak47",
            &profiles,
        )
        .unwrap();
        let (ak_t, ak_p) = build_pawn_recipe_with_actions(
            13,
            113,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions {
                reload_stealth_upgrade: true,
                ..Default::default()
            },
            &mut st_ak,
            "weapon_ak47",
            &profiles,
        )
        .unwrap();
        assert!(sample_clips(&ak_t, &ak_p).contains(&ak.reload_silent.unwrap()));
        assert_eq!(st_ak.upper_action.as_ref().unwrap().start_tick, 10);

        // 4) Weapon bank swap clears Knife ActivePlantedTrans instead of mixing with Rifle locomotion
        let mut st_bank = PawnSynthState::new(
            PawnSnapshot {
                active_weapon_handle: knife_h,
                ..Default::default()
            },
            &profiles,
            "weapon_knife",
        );
        let _ = build_pawn_recipe_with_actions(
            0,
            100,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions::default(),
            &mut st_bank,
            "weapon_knife",
            &profiles,
        )
        .unwrap();
        let _ = build_pawn_recipe_with_actions(
            1,
            101,
            0.0,
            [180.0, 0.0, 0.0],
            true,
            PawnTickActions::default(),
            &mut st_bank,
            "weapon_knife",
            &profiles,
        )
        .unwrap();
        assert!(st_bank.planted_trans.is_some());
        st_bank.snap.active_weapon_handle = 0x0040_009E;
        let (bk_t, bk_p) = build_pawn_recipe_with_actions(
            2,
            102,
            0.0,
            [200.0, 0.0, 0.0],
            true,
            PawnTickActions::default(),
            &mut st_bank,
            "weapon_ak47",
            &profiles,
        )
        .unwrap();
        assert!(st_bank.planted_trans.is_none());
        assert!(!sample_clips(&bk_t, &bk_p).contains(&knife.planted_start[0]));

        // 5) Slow start (h_speed=8 on tick 1 -> h_speed=60 on tick 2) still triggers planted_start,
        //    and final tick of handoff (w_out == 255) skips redundant planted_start blend
        let mut st_slow = PawnSynthState::new(
            PawnSnapshot {
                active_weapon_handle: 0x0040_009F,
                ..Default::default()
            },
            &profiles,
            "weapon_ak47",
        );
        let _ = build_pawn_recipe_with_actions(
            0,
            100,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions::default(),
            &mut st_slow,
            "weapon_ak47",
            &profiles,
        )
        .unwrap();
        let _ = build_pawn_recipe_with_actions(
            1,
            101,
            0.0,
            [8.0, 0.0, 0.0],
            true,
            PawnTickActions::default(),
            &mut st_slow,
            "weapon_ak47",
            &profiles,
        )
        .unwrap();
        let (sl_t, sl_p) = build_pawn_recipe_with_actions(
            2,
            102,
            0.0,
            [60.0, 0.0, 0.0],
            true,
            PawnTickActions::default(),
            &mut st_slow,
            "weapon_ak47",
            &profiles,
        )
        .unwrap();
        assert!(sample_clips(&sl_t, &sl_p).contains(&rifle.planted_start[0]));
        // Tick 20 -> age = 18 * (1/64) = 0.28125, u = (0.28125 - 0.11 + 1/64)/0.20 = 0.9344 -> w_out=254
        // Tick 21 -> age = 19 * (1/64) = 0.296875, u = (0.296875 - 0.11 + 1/64)/0.20 >= 1.0 -> w_out=255 -> falls through!
        let (fn_t, fn_p) = build_pawn_recipe_with_actions(
            21,
            121,
            0.0,
            [215.0, 0.0, 0.0],
            true,
            PawnTickActions::default(),
            &mut st_slow,
            "weapon_ak47",
            &profiles,
        )
        .unwrap();
        assert!(st_slow.planted_trans.is_none());
        assert!(!sample_clips(&fn_t, &fn_p).contains(&rifle.planted_start[0]));

        // 6) Counter-strafe passing through a zero-velocity tick triggers planted_rev_* (E->W) instead of planted_start_w
        let mut st_cs = PawnSynthState::new(
            PawnSnapshot {
                active_weapon_handle: 0x0040_00A1,
                ..Default::default()
            },
            &profiles,
            "weapon_ak47",
        );
        for t in 0..=4 {
            let _ = build_pawn_recipe_with_actions(
                t,
                100 + t as u32,
                0.0,
                [0.0, -215.0, 0.0],
                true,
                PawnTickActions::default(),
                &mut st_cs,
                "weapon_ak47",
                &profiles,
            )
            .unwrap();
        }
        // 1 tick at 0 velocity
        let _ = build_pawn_recipe_with_actions(
            5,
            105,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions::default(),
            &mut st_cs,
            "weapon_ak47",
            &profiles,
        )
        .unwrap();
        // Low opposing speed tick (20.0 -> West) must not start planted_start_w
        let (cs1_t, cs1_p) = build_pawn_recipe_with_actions(
            6,
            106,
            0.0,
            [0.0, 20.0, 0.0],
            true,
            PawnTickActions::default(),
            &mut st_cs,
            "weapon_ak47",
            &profiles,
        )
        .unwrap();
        assert!(!sample_clips(&cs1_t, &cs1_p).contains(&rifle.planted_start[6]));
        // Full opposing speed tick (120.0 -> West) must trigger planted_rev_run E->W
        let (cs2_t, cs2_p) = build_pawn_recipe_with_actions(
            7,
            107,
            0.0,
            [0.0, 120.0, 0.0],
            true,
            PawnTickActions::default(),
            &mut st_cs,
            "weapon_ak47",
            &profiles,
        )
        .unwrap();
        let cs2_clips = sample_clips(&cs2_t, &cs2_p);
        assert!(
            cs2_clips.contains(&rifle.planted_rev_run[0][0])
                || cs2_clips.contains(&rifle.planted_rev_run[0][1]),
            "expected E->W planted reversal after 0-vel tick, got {:?}",
            cs2_clips
        );

        // 7) Mid-round start holding CZ75, drop to INVALID_EHANDLE, then re-pickup same handle -> draw2_cz75a
        let mut st_drop = PawnSynthState::new(
            PawnSnapshot {
                active_weapon_handle: cz_h,
                ..Default::default()
            },
            &profiles,
            "weapon_cz75a",
        );
        st_drop.snap.active_weapon_handle = INVALID_EHANDLE;
        let _ = build_pawn_recipe_with_actions(
            10,
            110,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions::default(),
            &mut st_drop,
            "weapon_knife",
            &profiles,
        )
        .unwrap();
        st_drop.snap.active_weapon_handle = cz_h;
        let (rep_t, rep_p) = build_pawn_recipe_with_actions(
            20,
            120,
            0.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions::default(),
            &mut st_drop,
            "weapon_cz75a",
            &profiles,
        )
        .unwrap();
        assert!(sample_clips(&rep_t, &rep_p).contains(&cz.draw2.unwrap()));
    }

    #[test]
    fn compact_dynamic_recipe_roundtrip() {
        let pdir = Path::new("D:/demoparser/DemoWriter/tools/upgrader/profiles");
        if !pdir.exists() {
            return;
        }
        let profiles = SynthProfiles::load(pdir).unwrap();
        let mut st = PawnSynthState::new(PawnSnapshot::default(), &profiles, "weapon_ak47");
        let (top, pay) = build_pawn_recipe_with_actions(
            100,
            1000,
            45.0,
            [0.0, 0.0, 0.0],
            true,
            PawnTickActions::default(),
            &mut st,
            "weapon_ak47",
            &profiles,
        )
        .unwrap();
        assert!(
            (32..RECIPE_PAYLOAD_BYTES).contains(&pay.len()) && pay.len() % 4 == 0,
            "unexpected compact recipe length {}",
            pay.len()
        );
        let dec = decode_recipe(&top, &pay, &profiles.ctx).unwrap();
        assert_eq!(dec.header, 1000);
        assert!(dec.tasks.len() >= 4);
    }

    #[test]
    fn agent_mesh_group_table_dual_key_and_profiles_serde_roundtrip() {
        let pdir = Path::new("D:/demoparser/DemoWriter/tools/upgrader/profiles");
        if !pdir.exists() {
            return;
        }
        let profiles = SynthProfiles::load(pdir).unwrap();
        assert_eq!(profiles.agent_mesh_groups.len(), 80);

        let sas_ag = crate::upgrader::wire::source2_resource_id("agents/models/ctm_sas/ctm_sas.vmdl");
        let sas_leg = crate::upgrader::wire::source2_resource_id("characters/models/ctm_sas/ctm_sas.vmdl");
        assert_eq!(profiles.agent_mesh_groups.resolve(sas_ag, false), Some((5u64, &[0, 0][..])));
        assert_eq!(profiles.agent_mesh_groups.resolve(sas_leg, true), Some((6u64, &[1, 0][..])));

        let diver_ag = crate::upgrader::wire::source2_resource_id(
            "agents/models/ctm_diver/ctm_diver_varianta.vmdl",
        );
        assert_eq!(profiles.agent_mesh_groups.resolve(diver_ag, false), Some((17u64, &[0, 0][..])));
        assert_eq!(profiles.agent_mesh_groups.resolve(diver_ag, true), Some((33u64, &[0, 1][..])));

        let rt: SynthProfiles =
            serde_json::from_slice(&serde_json::to_vec(&profiles).unwrap()).unwrap();
        assert_eq!(rt.agent_mesh_groups.len(), 80);
        assert_eq!(rt.agent_mesh_groups.resolve(sas_leg, true), Some((6u64, &[1, 0][..])));
    }
}
