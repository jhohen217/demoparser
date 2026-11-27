//! Experimental model-resource remapping for cross-build CS2 demo restoration.
use anyhow::{bail, Context, Result};
use std::io::Write;
use std::path::Path;

fn number(raw: &str) -> Result<u64> {
    if let Some(hex) = raw.strip_prefix("0x").or_else(|| raw.strip_prefix("0X")) {
        Ok(u64::from_str_radix(hex, 16)?)
    } else {
        Ok(raw.parse()?)
    }
}

fn new_output(path: &Path, bytes: &[u8]) -> Result<()> {
    let mut file = std::fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(path)
        .with_context(|| format!("create {}", path.display()))?;
    file.write_all(bytes)?;
    Ok(())
}

fn main() -> Result<()> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    match args.first().map(String::as_str) {
        Some("scan") if args.len() == 2 => {
            let demo = std::fs::read(&args[1])?;
            let ids = demo_writer::inventory_restore_packet_models(&demo)?;
            let rows = ids.iter().map(|(id, writes)| {
                serde_json::json!({"id": format!("0x{id:016X}"), "writes": writes})
            }).collect::<Vec<_>>();
            println!("{}", serde_json::to_string_pretty(&rows)?);
        }
        Some("baseline") if args.len() == 8 => {
            let demo = std::fs::read(&args[1])?;
            let baseline = std::fs::read(&args[2])?;
            let class_id = args[4].parse::<usize>()?;
            let path = args[5].split(',').map(str::parse::<i32>)
                .collect::<std::result::Result<Vec<_>, _>>()?;
            let old = number(&args[6])?;
            let new = number(&args[7])?;
            let out = demo_writer::replace_restore_baseline_model_id(
                &demo, &baseline, class_id, &path, old, new)?;
            new_output(Path::new(&args[3]), &out)?;
            println!("baseline model 0x{old:016X} -> 0x{new:016X}, {} -> {} bytes",
                baseline.len(), out.len());
        }
        Some("packets") if args.len() >= 4 => {
            let demo = std::fs::read(&args[1])?;
            let mappings = args[3..].iter().map(|item| {
                let (old, new) = item.split_once(':').context("mapping must be old:new")?;
                Ok((number(old)?, number(new)?))
            }).collect::<Result<Vec<_>>>()?;
            let (out, count) = demo_writer::remap_restore_model_fields(&demo, &mappings)?;
            new_output(Path::new(&args[2]), &out)?;
            println!("remapped {count} model-handle writes; {} -> {} bytes", demo.len(), out.len());
        }
        _ => bail!("usage:\n  restore-models scan <demo>\n  restore-models baseline <schema-demo> <baseline-in> <baseline-out> <class-id> <path-CSV> <old-id> <new-id>\n  restore-models packets <demo-in> <demo-out> <old-id:new-id>..."),
    }
    Ok(())
}
