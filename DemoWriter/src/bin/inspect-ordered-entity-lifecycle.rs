//! Compact physical-order lifecycle inventory; no full field/PB export.
use anyhow::{ensure, Context, Result};
fn main()->Result<()> {
    let args=std::env::args().skip(1).collect::<Vec<_>>();
    ensure!(matches!(args.as_slice(), [_])
            || matches!(args.as_slice(), [_, option] if option == "--command-minima")
            || matches!(args.as_slice(), [_, option, name] if option == "--class" && !name.is_empty()),
        "usage: inspect-ordered-entity-lifecycle DEMO [--command-minima | --class NAME]");
    let demo=std::fs::read(&args[0]).context("read lifecycle source")?;
    let result = match args.as_slice() {
        [_, _] => demo_writer::inspect_recorded_command_minima(&demo)?,
        [_, _, name] => demo_writer::inspect_ordered_entity_lifecycle_class(&demo, name)?,
        _ => demo_writer::inspect_ordered_entity_lifecycle(&demo)?,
    };
    println!("{}",result);
    Ok(())
}
