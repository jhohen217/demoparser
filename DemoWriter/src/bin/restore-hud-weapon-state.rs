//! Isolated protocol-14184 old-AK HUD-state diagnostic.
use anyhow::{bail, Context, Result};
use std::io::Write;

fn main() -> Result<()> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    if args.len() != 2 {
        bail!("usage: restore-hud-weapon-state <schema-demo-in> <demo-out>");
    }
    let source = std::fs::read(&args[0]).context("read schema demo")?;
    let patched = demo_writer::seed_restore_hud_weapon_state(
        &source,
        demo_writer::HudWeaponStateSeed {
            entity_id: 808,
            class_id: 0,
            serial: 140,
            tick: 425,
            field_path: 137,
            value: 50,
        },
    )?;
    let mut file = std::fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&args[1])
        .context("create diagnostic output")?;
    file.write_all(&patched)?;
    println!(
        "seeded one exact AK update; {} -> {} bytes",
        source.len(),
        patched.len()
    );
    Ok(())
}
