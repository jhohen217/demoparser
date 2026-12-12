use std::env;
use std::fs;
use std::path::Path;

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

    let json_assets = [
        "task_resource_indices_2000947.json",
        "aim_weapon_context_2000947_v1.json",
        "body_mask_map_2000950.json",
        "agent_mesh_groups_14200.json",
    ];
    for file in json_assets {
        let p = profiles_dir.join(file);
        println!("cargo:rerun-if-changed={}", p.display());
        let data = fs::read(&p).unwrap_or_else(|e| panic!("read {}: {e}", p.display()));
        compress_to(out_dir, &format!("{file}.zst"), &data);
    }
}
