//! Inspect a transplanted AG2 task recipe without changing a demo.
use anyhow::{bail, Result};

fn bytes(hex: &str) -> Result<Vec<u8>> {
    if hex.len() % 2 != 0 {
        bail!("hex must have an even number of digits");
    }
    (0..hex.len())
        .step_by(2)
        .map(|at| Ok(u8::from_str_radix(&hex[at..at + 2], 16)?))
        .collect()
}

fn main() -> Result<()> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    if args.len() != 2 {
        bail!("usage: inspect-restore-recipe <topology-hex> <dynamic-hex>");
    }
    let topology = bytes(&args[0])?;
    let dynamic = bytes(&args[1])?;
    let parsed = demo_writer::poserecipe::parse_topology(&topology)
        .ok_or_else(|| anyhow::anyhow!("invalid topology"))?;
    let sequence = parsed
        .tasks
        .iter()
        .map(|task| task.type_id)
        .collect::<Vec<_>>();
    let samplers = demo_writer::poserecipe::samplers(&sequence, &dynamic)
        .ok_or_else(|| anyhow::anyhow!("invalid dynamic task values"))?;
    let aim = demo_writer::poserecipe::aim_fields(&sequence, &dynamic)
        .ok_or_else(|| anyhow::anyhow!("invalid aim task values"))?;
    let payload_end = demo_writer::poserecipe::payload_end(&sequence, &dynamic)
        .ok_or_else(|| anyhow::anyhow!("invalid task payload"))?;
    println!("topology: {parsed:?}");
    println!("samplers: {samplers:?}");
    println!("aim_fields: {aim:?}");
    println!("task_payload_end_bits: {payload_end}");
    Ok(())
}
