use std::env;
use std::fs;
use std::path::Path;

fn read_varint(buf: &[u8], pos: &mut usize) -> u64 {
    let mut val = 0u64;
    let mut shift = 0u32;
    loop {
        let b = buf[*pos];
        *pos += 1;
        val |= u64::from(b & 0x7F) << shift;
        if b & 0x80 == 0 {
            return val;
        }
        shift += 7;
    }
}

fn strip_reference_demo(raw: &[u8]) -> Vec<u8> {
    assert!(raw.len() >= 16 && &raw[..8] == b"PBDEMS2\0", "invalid PBDEMS2 reference demo");
    let mut out = Vec::with_capacity(128 * 1024);
    out.extend_from_slice(&raw[..16]);
    let mut pos = 16usize;
    while pos < raw.len() {
        let fstart = pos;
        let cmd = read_varint(raw, &mut pos) as u32;
        let _tick = read_varint(raw, &mut pos);
        let sz = read_varint(raw, &mut pos) as usize;
        let fend = pos + sz;
        assert!(fend <= raw.len(), "truncated frame in reference demo");
        pos = fend;
        let kind = cmd & !64;
        if kind == 7 || kind == 13 {
            break;
        }
        if matches!(kind, 1 | 4 | 5 | 6 | 8) {
            out.extend_from_slice(&raw[fstart..fend]);
        }
    }
    out
}

fn compress_to(out_dir: &Path, name: &str, bytes: &[u8]) {
    let compressed = zstd::bulk::compress(bytes, 15).expect("zstd compress embedded asset");
    fs::write(out_dir.join(name), compressed).expect("write compressed embedded asset");
}

fn main() {
    println!("cargo:rerun-if-changed=build.rs");
    let manifest_dir = env::var("CARGO_MANIFEST_DIR").unwrap();
    let profiles_dir = Path::new(&manifest_dir).join("tools/upgrader/profiles");
    let out_dir_str = env::var("OUT_DIR").unwrap();
    let out_dir = Path::new(&out_dir_str);

    let ref_path = profiles_dir.join("target-reference-14200.dem");
    println!("cargo:rerun-if-changed={}", ref_path.display());
    let ref_raw = fs::read(&ref_path).expect("read target-reference-14200.dem");
    let stripped = strip_reference_demo(&ref_raw);
    compress_to(out_dir, "target_reference_14200.dem.zst", &stripped);

    let json_assets = [
        "task_resource_indices_2000947.json",
        "aim_weapon_context_2000947_v1.json",
        "body_mask_map_2000950.json",
        "secondary_skeletons_2000950.json",
        "weapon_bodygroups_2000950.json",
        "nuke_windows_2000943.json",
        "agent_mesh_groups_14200.json",
        "vpk_asset_index_14200.json",
    ];
    for file in json_assets {
        let p = profiles_dir.join(file);
        println!("cargo:rerun-if-changed={}", p.display());
        let data = fs::read(&p).unwrap_or_else(|e| panic!("read {}: {e}", p.display()));
        compress_to(out_dir, &format!("{file}.zst"), &data);
    }
}
