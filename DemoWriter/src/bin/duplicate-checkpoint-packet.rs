//! Experimental sequential snapshot-anchor repair for old CS2 demos.
use anyhow::{bail, Context, Result};

fn main() -> Result<()> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    if args.len() != 3 {
        bail!("usage: duplicate-checkpoint-packet <source.dem> <checkpoint tick> <output.dem>");
    }
    let tick: i32 = args[1]
        .parse()
        .context("checkpoint tick must be an integer")?;
    let source = std::fs::read(&args[0]).context("read source demo")?;
    let patched = demo_writer::duplicate_restore_checkpoint_packet(&source, tick)?;
    if std::path::Path::new(&args[2]).exists() {
        bail!("output already exists; choose a fresh diagnostic path");
    }
    std::fs::write(&args[2], &patched).context("write diagnostic demo")?;
    println!(
        "checkpoint tick {tick}: {} -> {} bytes",
        source.len(),
        patched.len()
    );
    Ok(())
}
