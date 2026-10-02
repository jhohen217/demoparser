//! Read-only audit executable; does not rewrite demos or invoke native CS2.
use anyhow::{Context, Result};
use sha2::{Digest, Sha256};
use std::path::PathBuf;
fn sha(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}
fn main() -> Result<()> {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    anyhow::ensure!(
        args.len() == 2,
        "usage: audit-ag2-cached-bounds DEMO OUTPUT.json"
    );
    let demo = PathBuf::from(&args[0]);
    let output = PathBuf::from(&args[1]);
    anyhow::ensure!(!output.exists(), "output exists; preserving prior report");
    let bytes = std::fs::read(&demo).context("read demo")?;
    let mut report = demo_writer::audit_restore_cached_ag2_bounds(
        &bytes,
        &[95, 143, 152, 177, 211, 213, 298, 302, 326, 381],
    )?;
    report["demo"] = serde_json::json!(demo);
    report["demo_sha256"] = serde_json::json!(sha(&bytes));
    report["audit_executable_sha256"] =
        serde_json::json!(sha(&std::fs::read(std::env::current_exe()?)?));
    let pass = report["all_packet_children_proven"]
        .as_bool()
        .unwrap_or(false);
    std::fs::write(&output, serde_json::to_string_pretty(&report)? + "\n")?;
    println!(
        "{}",
        serde_json::json!({"output":output,"all_packet_children_proven":pass,"counts":report["counts"],"issues":report["issues"].as_array().map(Vec::len)})
    );
    Ok(())
}
