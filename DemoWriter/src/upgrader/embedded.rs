//! Only the recovery command needs these legacy profiles.
use anyhow::Result;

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
static AGENT_MESH_GROUPS_ZST: &[u8] =
    include_bytes!(concat!(env!("OUT_DIR"), "/agent_mesh_groups_14200.json.zst"));
fn decompress(blob: &[u8]) -> Result<Vec<u8>> {
    Ok(zstd::stream::decode_all(blob)?)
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

pub fn agent_mesh_groups_json() -> Result<Vec<u8>> {
    decompress(AGENT_MESH_GROUPS_ZST)
}
