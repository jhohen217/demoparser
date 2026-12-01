//! Zstd-compressed assets embedded into the binary at build time for zero-dependency execution.

use crate::upgrader::wire::VpkEntry;
use anyhow::{ensure, Result};
use serde::Deserialize;
use std::collections::BTreeMap;

static TARGET_REF_ZST: &[u8] =
    include_bytes!(concat!(env!("OUT_DIR"), "/target_reference_14200.dem.zst"));
static TASK_RES_ZST: &[u8] = include_bytes!(concat!(
    env!("OUT_DIR"),
    "/task_resource_indices_2000947.json.zst"
));
static AIM_CTX_ZST: &[u8] = include_bytes!(concat!(
    env!("OUT_DIR"),
    "/aim_weapon_context_2000947_v1.json.zst"
));
static BODY_MASK_ZST: &[u8] =
    include_bytes!(concat!(env!("OUT_DIR"), "/body_mask_map_2000950.json.zst"));
static SECONDARY_SKEL_ZST: &[u8] = include_bytes!(concat!(
    env!("OUT_DIR"),
    "/secondary_skeletons_2000950.json.zst"
));
static WEAPON_BG_ZST: &[u8] = include_bytes!(concat!(
    env!("OUT_DIR"),
    "/weapon_bodygroups_2000950.json.zst"
));
static NUKE_WINDOWS_ZST: &[u8] =
    include_bytes!(concat!(env!("OUT_DIR"), "/nuke_windows_2000943.json.zst"));
static AGENT_MESH_GROUPS_ZST: &[u8] =
    include_bytes!(concat!(env!("OUT_DIR"), "/agent_mesh_groups_14200.json.zst"));
static VPK_INDEX_ZST: &[u8] =
    include_bytes!(concat!(env!("OUT_DIR"), "/vpk_asset_index_14200.json.zst"));

fn decompress(blob: &[u8]) -> Result<Vec<u8>> {
    Ok(zstd::stream::decode_all(blob)?)
}

pub fn target_reference_dem() -> Result<Vec<u8>> {
    decompress(TARGET_REF_ZST)
}

pub fn task_resource_indices_json() -> Result<Vec<u8>> {
    decompress(TASK_RES_ZST)
}

pub fn aim_weapon_context_json() -> Result<Vec<u8>> {
    decompress(AIM_CTX_ZST)
}

pub fn body_mask_map_json() -> Result<Vec<u8>> {
    decompress(BODY_MASK_ZST)
}

pub fn secondary_skeletons_json() -> Result<Vec<u8>> {
    decompress(SECONDARY_SKEL_ZST)
}

pub fn weapon_bodygroups_json() -> Result<Vec<u8>> {
    decompress(WEAPON_BG_ZST)
}

pub fn nuke_windows_json() -> Result<Vec<u8>> {
    decompress(NUKE_WINDOWS_ZST)
}

pub fn agent_mesh_groups_json() -> Result<Vec<u8>> {
    decompress(AGENT_MESH_GROUPS_ZST)
}

pub fn vpk_asset_index_json() -> Result<Vec<u8>> {
    decompress(VPK_INDEX_ZST)
}

#[derive(Deserialize)]
struct VpkAssetIndexDoc {
    schema: String,
    paths: Vec<String>,
}

pub fn load_embedded_vpk_index() -> Result<BTreeMap<String, VpkEntry>> {
    let raw = vpk_asset_index_json()?;
    let doc: VpkAssetIndexDoc = serde_json::from_slice(&raw)?;
    ensure!(
        doc.schema == "vpk-asset-index-14200.v1",
        "unexpected VPK asset index schema {}",
        doc.schema
    );
    let dummy = || VpkEntry {
        crc: 0,
        archive: 0,
        offset: 0,
        length: 0,
        preload: Vec::new(),
    };
    Ok(doc.paths.into_iter().map(|p| (p, dummy())).collect())
}
