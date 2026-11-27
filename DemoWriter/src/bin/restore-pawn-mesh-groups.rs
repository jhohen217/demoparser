//! Apply a manifest of narrowly guarded pawn mesh-group-mask remaps.
use anyhow::{bail, Context, Result};
use demo_writer::PawnMeshGroupRemap;
use serde::Deserialize;
use std::io::Write;
use std::path::Path;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Manifest {
    schema: String,
    remaps: Vec<PawnMeshGroupRemap>,
}

fn main() -> Result<()> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    if (args.len() == 1 && (args[0] == "--help" || args[0] == "-h")) || args.len() != 3 {
        println!("usage: restore-pawn-mesh-groups <demo-in> <manifest.json> <demo-out>\n\
manifest schema: restore-pawn-mesh-groups.v1; class_name must be schema name CCSPlayerPawn.\n\
Each remap requires entity_id, model_field_path, model_handle, mask_path [12,17], old_mask and new_mask; serial and preserve_mask_bits are optional.");
        if args.len() != 3 {
            return if args.is_empty() || args.first().is_some_and(|a| a == "--help" || a == "-h") {
                Ok(())
            } else {
                bail!("expected demo-in, manifest.json and demo-out")
            };
        }
    }
    let manifest: Manifest = serde_json::from_slice(&std::fs::read(&args[1])?)
        .with_context(|| format!("parse manifest {}", args[1]))?;
    if manifest.schema != "restore-pawn-mesh-groups.v1" {
        bail!(
            "unsupported mesh-group manifest schema {:?}",
            manifest.schema
        );
    }
    let demo = std::fs::read(&args[0]).with_context(|| format!("read demo {}", args[0]))?;
    let (out, stats) = demo_writer::remap_restore_pawn_mesh_groups(&demo, manifest.remaps)?;
    let mut file = std::fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(Path::new(&args[2]))
        .with_context(|| format!("create {}", args[2]))?;
    file.write_all(&out)?;
    let rewritten = stats.rewritten.values().sum::<usize>();
    let matched = stats.matched.values().sum::<usize>();
    println!("matched {matched} explicit pawn mesh-group masks; rewrote {rewritten} across {} pawns; {} -> {} bytes",
        stats.matched.len(), demo.len(), out.len());
    for (entity, count) in stats.matched {
        let changed = stats.rewritten.get(&entity).copied().unwrap_or(0);
        println!("pawn {entity}: matched {count}, rewrote {changed}");
    }
    Ok(())
}
