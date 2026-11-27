//! Diagnostic-only 14184 weapon timing graft. Requires a schema-grafted input.
use anyhow::{bail, Context, Result};
use std::io::Write;

fn main() -> Result<()> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    if args.len() != 6 {
        bail!("usage: restore-weapon-timing <schema-demo-in> <demo-out> <pawn-entity-id> <class-id> <switch-tick> <exact-ak-handle>");
    }
    let input = std::fs::read(&args[0]).context("read schema-grafted demo")?;
    let tick = args[4].parse::<i32>().context("switch tick")?;
    let seed = demo_writer::WeaponTimingSeed {
        entity_id: args[2].parse().context("pawn entity")?,
        class_id: args[3].parse().context("pawn class")?,
        service_path: 88,
        active_field: 1,
        timing_field: 7,
        switch_tick: tick,
        end_tick: tick.checked_add(31).context("end tick overflow")?,
        expected_handle: args[5].parse().context("exact AK handle")?,
    };
    let (output, ticks, fields) = demo_writer::seed_restore_weapon_timing(&input, seed)?;
    let mut file = std::fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&args[1])
        .context("create diagnostic demo")?;
    file.write_all(&output)?;
    println!(
        "seeded {ticks} ticks, {fields} fields; {} -> {} bytes",
        input.len(),
        output.len()
    );
    Ok(())
}
