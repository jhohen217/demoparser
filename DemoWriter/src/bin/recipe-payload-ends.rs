//! Read-only batch driver for the canonical AG2 topology/payload walker.
//!
//! Input JSONL: {"topology_hex":"...","dynamic_hex":"..."}
//! Output JSONL: {"task_end_bits":249}. Invalid rows fail the process.

use anyhow::{bail, Context, Result};
use serde::{Deserialize, Serialize};
use std::io::{self, BufRead, Write};

#[derive(Deserialize)]
struct Input {
    topology_hex: String,
    dynamic_hex: String,
}

#[derive(Serialize)]
struct Output {
    task_end_bits: u32,
}

fn bytes(value: &str) -> Result<Vec<u8>> {
    if value.len() % 2 != 0 {
        bail!("hex must have an even length");
    }
    (0..value.len())
        .step_by(2)
        .map(|at| u8::from_str_radix(&value[at..at + 2], 16).map_err(Into::into))
        .collect()
}

fn main() -> Result<()> {
    let stdin = io::stdin();
    let mut stdout = io::BufWriter::new(io::stdout().lock());
    for (index, line) in stdin.lock().lines().enumerate() {
        let line = line.context("read input")?;
        let input: Input = serde_json::from_str(&line)
            .with_context(|| format!("parse JSON row {}", index + 1))?;
        let topology = bytes(&input.topology_hex)
            .with_context(|| format!("decode topology at row {}", index + 1))?;
        let payload = bytes(&input.dynamic_hex)
            .with_context(|| format!("decode payload at row {}", index + 1))?;
        let sequence = demo_writer::poserecipe::topology(&topology)
            .with_context(|| format!("parse topology at row {}", index + 1))?;
        let task_end_bits = demo_writer::poserecipe::payload_end(&sequence, &payload)
            .with_context(|| format!("walk payload at row {}", index + 1))?;
        serde_json::to_writer(&mut stdout, &Output { task_end_bits })?;
        stdout.write_all(b"\n")?;
    }
    Ok(())
}
