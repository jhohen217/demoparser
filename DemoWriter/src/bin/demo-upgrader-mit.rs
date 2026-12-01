//! Pure-Rust MIT standalone CS2 demo upgrader fallback binary (`demo-upgrader-mit`).

use anyhow::{bail, Context, Result};
use clap::Parser;
use demo_writer::upgrader::{
    resolve_worker_count, upgrade_batch, upgrade_single, UpgradeConfig, UpgraderContext,
};
use demo_writer::verify_demo_file;
use std::path::PathBuf;
use std::sync::Arc;

#[cfg(windows)]
#[global_allocator]
static GLOBAL: mimalloc::MiMalloc = mimalloc::MiMalloc;

#[derive(Parser, Debug)]
#[command(
    name = "demo-upgrader-mit",
    about = "Self-contained pure-Rust CS2 demo upgrader (13948..14154 -> 14201, plus 14155+ passthrough)",
    after_help = "VERIFICATION SUBCOMMAND:\n  demo-upgrader-mit verify <DEMO> [--roundtrip-limit N]\n      Verify container structure, header/ServerInfo protocol, and bitwriter roundtrip."
)]
struct Cli {
    /// Input .dem file or directory of .dem files.
    input: PathBuf,
    /// Output directory (receipt + candidate.dem or per-demo subdirs for batch).
    #[arg(long)]
    out: PathBuf,
    /// Parallel worker threads for batch upgrades (0 = auto, capped at 16).
    #[arg(long, default_value_t = 0)]
    workers: usize,
    /// Skip demos that already have OFFLINE_VERIFIED_V1 in --out.
    #[arg(long)]
    skip_existing: bool,
    /// Delete/omit candidate.dem and retain receipts + verification metadata only.
    #[arg(long)]
    audit_only: bool,
    /// Skip SHA-256 hashing of source and output files in upgrade receipts.
    #[arg(long)]
    no_hash: bool,
    /// Timing mode label (currently idle-only in pure Rust binary).
    #[arg(long, default_value = "idle-only")]
    timing_mode: String,
    /// Directory containing AG2/asset JSON profiles (auto-resolved when omitted).
    #[arg(long)]
    profiles_dir: Option<PathBuf>,
    /// Genuine protocol 14201 / build 10955 target reference demo (auto-resolved when omitted).
    #[arg(long)]
    target_reference: Option<PathBuf>,
    /// CS2 game root containing csgo/pak01_dir.vpk and csgo/maps/ (auto-resolved when omitted).
    #[arg(long)]
    game_dir: Option<PathBuf>,
}

#[derive(Debug, PartialEq, Eq)]
enum VerifyAction {
    Help,
    Run { demo: PathBuf, roundtrip_limit: usize },
}

fn parse_verify_args(args: &[String]) -> Result<VerifyAction> {
    let mut demo: Option<PathBuf> = None;
    let mut roundtrip_limit = 2000usize;
    let mut i = 0usize;
    while i < args.len() {
        match args[i].as_str() {
            "-h" | "--help" => return Ok(VerifyAction::Help),
            "--roundtrip-limit" => {
                i += 1;
                let v = args
                    .get(i)
                    .ok_or_else(|| anyhow::anyhow!("--roundtrip-limit requires an integer"))?;
                roundtrip_limit = v
                    .parse::<usize>()
                    .with_context(|| format!("invalid --roundtrip-limit value {v}"))?;
            }
            flag if flag.starts_with('-') => bail!("unknown verify option {flag}"),
            pos => {
                if demo.is_some() {
                    bail!("unexpected extra positional argument {pos}");
                }
                demo = Some(PathBuf::from(pos));
            }
        }
        i += 1;
    }
    let demo = demo.ok_or_else(|| {
        anyhow::anyhow!("usage: demo-upgrader-mit verify <DEMO> [--roundtrip-limit N]")
    })?;
    Ok(VerifyAction::Run {
        demo,
        roundtrip_limit,
    })
}

fn is_verify_subcommand(args: &[String]) -> bool {
    args.get(1).is_some_and(|a| a == "verify") && !args.iter().any(|a| a == "--out")
}

fn main() -> Result<()> {
    let raw_args: Vec<String> = std::env::args().collect();
    if is_verify_subcommand(&raw_args) {
        match parse_verify_args(&raw_args[2..])? {
            VerifyAction::Help => {
                println!(
                    "Verify CS2 demo structure, protocol, and bitwriter roundtrip.\n\nUsage: demo-upgrader-mit verify <DEMO> [--roundtrip-limit N]\n\nOptions:\n      --roundtrip-limit <N>  Packet count to roundtrip-check [default: 2000]\n  -h, --help                 Print help"
                );
                return Ok(());
            }
            VerifyAction::Run {
                demo,
                roundtrip_limit,
            } => {
                verify_demo_file(&demo, roundtrip_limit)?;
                println!("OK");
                return Ok(());
            }
        }
    }

    let cli = Cli::parse_from(&raw_args);
    let ctx = Arc::new(UpgraderContext::load_with_overrides(
        cli.target_reference.as_deref(),
        cli.profiles_dir.as_deref(),
        cli.game_dir.as_deref(),
    )?);
    let config = UpgradeConfig {
        audit_only: cli.audit_only,
        skip_hash: cli.no_hash,
        timing_mode: cli.timing_mode,
    };
    if cli.input.is_dir() {
        let workers = resolve_worker_count(cli.workers);
        let summary = upgrade_batch(
            &cli.input,
            &cli.out,
            &ctx,
            &config,
            workers,
            cli.skip_existing,
        )?;
        println!(
            "batch complete: {}/{} passed in {:.2}s -> {}",
            summary.passed,
            summary.total,
            summary.wall_sec,
            cli.out.join("batch-summary.json").display()
        );
    } else {
        let r = upgrade_single(&cli.input, &cli.out, &ctx, &config);
        println!(
            "{} -> {} ({:.2}s)",
            cli.input.display(),
            r.status,
            r.elapsed_total_sec
        );
        if r.status != "OFFLINE_VERIFIED_V1" {
            anyhow::bail!("{}", r.error.unwrap_or_else(|| "upgrade failed".to_owned()));
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_upgrade_and_verify_cli_modes() {
        assert!(is_verify_subcommand(&[
            "demo-upgrader-mit".into(),
            "verify".into(),
            "clip.dem".into()
        ]));
        assert!(!is_verify_subcommand(&[
            "demo-upgrader-mit".into(),
            "verify".into(),
            "--out".into(),
            "out".into()
        ]));
        assert_eq!(
            parse_verify_args(&["--help".into()]).unwrap(),
            VerifyAction::Help
        );
        assert_eq!(
            parse_verify_args(&[
                "clip.dem".into(),
                "--roundtrip-limit".into(),
                "500".into()
            ])
            .unwrap(),
            VerifyAction::Run {
                demo: PathBuf::from("clip.dem"),
                roundtrip_limit: 500
            }
        );
        let cli = Cli::try_parse_from([
            "demo-upgrader-mit",
            "in.dem",
            "--out",
            "out_dir",
            "--no-hash",
        ])
        .unwrap();
        assert_eq!(cli.input, PathBuf::from("in.dem"));
        assert_eq!(cli.out, PathBuf::from("out_dir"));
        assert!(cli.no_hash);
    }
}
