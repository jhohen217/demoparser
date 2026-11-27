//! Diagnostic-only 14184 default-controller packet seed.
use anyhow::{bail, Context, Result};
use std::io::Write;

fn main() -> Result<()> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    if args.len() != 7 {
        bail!("usage: restore-default-controller <schema-demo-in> <demo-out> <pawn-entity-id> <class-id> <source-path> <target-path> <expected-wire-handle>");
    }
    let demo = std::fs::read(&args[0]).context("read schema demo")?;
    let entity_id = args[2].parse::<i32>().context("pawn entity")?;
    let class_id = args[3].parse::<u32>().context("pawn class")?;
    let source_path = args[4].parse::<i32>().context("source path")?;
    let target_path = args[5].parse::<i32>().context("target path")?;
    let expected = args[6].parse::<u32>().context("expected handle")?;
    let (out, seeded) = demo_writer::seed_restore_default_controller(
        &demo,
        entity_id,
        class_id,
        source_path,
        target_path,
        expected,
    )?;
    let mut file = std::fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&args[1])
        .context("create diagnostic demo")?;
    file.write_all(&out)?;
    println!(
        "seeded {seeded} create updates; {} -> {} bytes",
        demo.len(),
        out.len()
    );
    Ok(())
}
