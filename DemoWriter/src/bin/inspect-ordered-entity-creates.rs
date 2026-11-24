//! Emit the physical creates for a selected set of decoded classes in one scan.
use anyhow::{ensure, Context, Result};
use std::collections::BTreeSet;

fn main() -> Result<()> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    ensure!(args.len() >= 2 && args.len() <= 129, "usage: inspect-ordered-entity-creates DEMO CLASS ...");
    let classes = args[1..].iter().map(String::as_str).collect::<BTreeSet<_>>();
    ensure!(classes.len() == args.len() - 1 && classes.iter().all(|class| !class.is_empty()),
            "unique nonempty class names required");
    let demo = std::fs::read(&args[0]).context("read source demo")?;
    println!("{}", demo_writer::inspect_ordered_entity_creates_for_classes(&demo, &classes)?);
    Ok(())
}
