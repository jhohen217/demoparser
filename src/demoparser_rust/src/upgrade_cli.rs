//! `Demoparser upgrade` and `Demoparser upgrade-catalog` entry points for hosts like S2DVR.

use anyhow::{anyhow, bail, Context, Result};
use config::AppConfig;
use demo_writer::upgrader::{
    discover_batch_demos, read_demo_protocol_from_file, resolve_worker_count, upgrade_batch_with_progress,
    upgrade_paths_in_place, upgrade_single, InPlaceUpgradeOutcome, UpgradeConfig, UpgraderContext,
    AG2_PROTOCOL_CUTOFF, MIN_PRE_AG2_PROTOCOL,
};
use serde::Serialize;
use std::collections::{BTreeMap, HashMap, HashSet};
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};
use std::time::Instant;

#[derive(Debug, Default)]
struct UpgradeArgs {
    help: bool,
    input: Option<PathBuf>,
    out: Option<PathBuf>,
    in_place: bool,
    workers: Option<usize>,
    skip_existing: bool,
    audit_only: bool,
    no_hash: bool,
    ndjson: bool,
    profiles_dir: Option<PathBuf>,
    target_reference: Option<PathBuf>,
    game_dir: Option<PathBuf>,
}

fn print_upgrade_usage() {
    println!(
        "Upgrade CS2 demos from legacy protocols ({MIN_PRE_AG2_PROTOCOL}..{}) to current playback schema.\n\n\
Usage: Demoparser upgrade <input> (--out <dir> | --in-place) [OPTIONS]\n\n\
Options:\n\
  --out <dir>              Write upgraded demo(s) and receipts to directory\n\
  --in-place               Replace target file(s) atomically after verification\n\
  --workers <N>            Worker threads for batch upgrades (0 = auto)\n\
  --skip-existing          Skip already verified demos in --out\n\
  --audit-only             Write receipts without keeping candidate.dem\n\
  --no-hash                Skip SHA-256 hashing of source/output files\n\
  --ndjson                 Emit machine-readable NDJSON progress lines\n\
  --profiles-dir <dir>     Override profile directory (embedded by default)\n\
  --target-reference <dem> Override target reference demo (embedded by default)\n\
  --game-dir <dir>         Optional CS2 game directory for external fallback\n\
  -h, --help               Print help",
        AG2_PROTOCOL_CUTOFF - 1
    );
}

fn print_catalog_upgrade_usage() {
    println!(
        "Upgrade legacy trimmed clips referenced in DuckDB tick_assets catalogs.\n\n\
Usage: Demoparser upgrade-catalog [<folder>...] [OPTIONS]\n\n\
Options:\n\
  --output-root <dir>      Override parser_output root from config.ini\n\
  --workers <N>            Worker threads for parallel upgrades\n\
  --dry-run                Scan and report pending upgrades without writing files\n\
  --ndjson                 Emit machine-readable NDJSON progress lines\n\
  --profiles-dir <dir>     Override profile directory (embedded by default)\n\
  --target-reference <dem> Override target reference demo (embedded by default)\n\
  --game-dir <dir>         Optional CS2 game directory for external fallback\n\
  -h, --help               Print help"
    );
}

fn parse_upgrade_args(args: &[String]) -> Result<UpgradeArgs> {
    let mut parsed = UpgradeArgs::default();
    let mut i = 0usize;
    while i < args.len() {
        match args[i].as_str() {
            "-h" | "--help" => {
                parsed.help = true;
                return Ok(parsed);
            }
            "--out" => {
                i += 1;
                let v = args.get(i).ok_or_else(|| anyhow!("--out requires a path"))?;
                parsed.out = Some(PathBuf::from(v));
            }
            "--in-place" => parsed.in_place = true,
            "--skip-existing" => parsed.skip_existing = true,
            "--audit-only" => parsed.audit_only = true,
            "--no-hash" => parsed.no_hash = true,
            "--ndjson" => parsed.ndjson = true,
            "--workers" => {
                i += 1;
                let v = args.get(i).ok_or_else(|| anyhow!("--workers requires an integer"))?;
                parsed.workers = Some(
                    v.parse::<usize>()
                        .with_context(|| format!("invalid --workers value {v}"))?,
                );
            }
            "--profiles-dir" => {
                i += 1;
                let v = args.get(i).ok_or_else(|| anyhow!("--profiles-dir requires a path"))?;
                parsed.profiles_dir = Some(PathBuf::from(v));
            }
            "--target-reference" => {
                i += 1;
                let v = args
                    .get(i)
                    .ok_or_else(|| anyhow!("--target-reference requires a path"))?;
                parsed.target_reference = Some(PathBuf::from(v));
            }
            "--game-dir" => {
                i += 1;
                let v = args.get(i).ok_or_else(|| anyhow!("--game-dir requires a path"))?;
                parsed.game_dir = Some(PathBuf::from(v));
            }
            flag if flag.starts_with("--") || flag.starts_with('-') => {
                bail!("unknown upgrade option {flag}")
            }
            pos => {
                if parsed.input.is_some() {
                    bail!("unexpected extra positional argument {pos}");
                }
                parsed.input = Some(PathBuf::from(pos));
            }
        }
        i += 1;
    }
    if parsed.input.is_none() {
        bail!(
            "usage: Demoparser upgrade <input> (--out <dir> | --in-place) [--workers N] [--skip-existing] [--audit-only] [--ndjson] [--profiles-dir <dir>] [--target-reference <dem>] [--game-dir <dir>]"
        );
    }
    if parsed.in_place && parsed.out.is_some() {
        bail!("--in-place and --out are mutually exclusive");
    }
    if !parsed.in_place && parsed.out.is_none() {
        bail!("specify either --out <dir> or --in-place");
    }
    if parsed.in_place && (parsed.audit_only || parsed.skip_existing) {
        bail!("--audit-only and --skip-existing apply only with --out <dir>");
    }
    Ok(parsed)
}

fn load_upgrader_config_fallback() -> config::UpgraderConfig {
    AppConfig::load().map(|c| c.upgrader).unwrap_or_default()
}

pub fn run_upgrade_from(args: &[String]) -> Result<()> {
    let parsed = parse_upgrade_args(args)?;
    if parsed.help {
        print_upgrade_usage();
        return Ok(());
    }
    let input = parsed.input.expect("validated input");
    if !input.exists() {
        bail!("input path does not exist: {}", input.display());
    }

    let cfg_upgrader = load_upgrader_config_fallback();
    let workers = resolve_worker_count(parsed.workers.unwrap_or(cfg_upgrader.workers));
    let ctx = Arc::new(UpgraderContext::load_with_overrides(
        parsed
            .target_reference
            .as_deref()
            .or(cfg_upgrader.target_reference.as_deref()),
        parsed
            .profiles_dir
            .as_deref()
            .or(cfg_upgrader.profiles_dir.as_deref()),
        parsed
            .game_dir
            .as_deref()
            .or(cfg_upgrader.game_dir.as_deref()),
    )?);

    let ndjson = parsed.ndjson;
    let print_lock = Arc::new(Mutex::new(()));

    if parsed.in_place {
        let paths = if input.is_dir() {
            discover_batch_demos(&input)?
        } else {
            vec![input.clone()]
        };
        if paths.is_empty() {
            bail!("no .dem files found in {}", input.display());
        }
        let total = paths.len();
        if ndjson {
            println!(
                "{}",
                serde_json::json!({
                    "type": "upgrade_started",
                    "mode": "in_place",
                    "total": total,
                    "workers": workers,
                    "input": input,
                })
            );
        }
        let t_wall = Instant::now();
        let outcomes = upgrade_paths_in_place(&paths, &ctx, workers, |path, res, done, total| {
            if !ndjson {
                return;
            }
            let ev = match res {
                Ok(InPlaceUpgradeOutcome::AlreadyCurrent { protocol, bytes }) => {
                    serde_json::json!({
                        "type": "upgrade_progress",
                        "mode": "in_place",
                        "completed": done,
                        "total": total,
                        "path": path,
                        "status": "already_current",
                        "protocol": protocol,
                        "bytes": bytes,
                    })
                }
                Ok(InPlaceUpgradeOutcome::Upgraded {
                    source_protocol,
                    target_protocol,
                    map_name,
                    output_bytes,
                    sha256,
                    elapsed_sec,
                }) => serde_json::json!({
                    "type": "upgrade_progress",
                    "mode": "in_place",
                    "completed": done,
                    "total": total,
                    "path": path,
                    "status": "upgraded",
                    "source_protocol": source_protocol,
                    "target_protocol": target_protocol,
                    "map_name": map_name,
                    "output_bytes": output_bytes,
                    "sha256": sha256,
                    "elapsed_sec": elapsed_sec,
                }),
                Err(err) => serde_json::json!({
                    "type": "upgrade_progress",
                    "mode": "in_place",
                    "completed": done,
                    "total": total,
                    "path": path,
                    "status": "failed",
                    "error": err,
                }),
            };
            let _guard = print_lock.lock().unwrap();
            println!("{ev}");
        })?;

        let mut upgraded = 0usize;
        let mut already_current = 0usize;
        let mut failed = 0usize;
        let mut first_err: Option<String> = None;
        for (path, res) in &outcomes {
            match res {
                Ok(InPlaceUpgradeOutcome::AlreadyCurrent { .. }) => already_current += 1,
                Ok(InPlaceUpgradeOutcome::Upgraded { .. }) => upgraded += 1,
                Err(err) => {
                    failed += 1;
                    if first_err.is_none() {
                        first_err = Some(format!("{}: {err}", path.display()));
                    }
                    if !ndjson {
                        eprintln!("Failed {}: {err}", path.display());
                    }
                }
            }
        }
        let wall_sec = (t_wall.elapsed().as_secs_f64() * 100.0).round() / 100.0;
        if ndjson {
            println!(
                "{}",
                serde_json::json!({
                    "type": "upgrade_finished",
                    "mode": "in_place",
                    "total": total,
                    "upgraded": upgraded,
                    "already_current": already_current,
                    "failed": failed,
                    "wall_sec": wall_sec,
                })
            );
        } else {
            println!(
                "upgrade in-place complete: total={total} upgraded={upgraded} already_current={already_current} failed={failed} wall={wall_sec:.2}s"
            );
        }
        if failed > 0 {
            bail!(
                "in-place upgrade finished with {failed}/{total} failures (first: {})",
                first_err.unwrap_or_default()
            );
        }
        return Ok(());
    }

    let out_dir = parsed.out.expect("validated out");
    let config = UpgradeConfig {
        audit_only: parsed.audit_only,
        skip_hash: parsed.no_hash,
        timing_mode: "idle-only".to_owned(),
    };

    if input.is_dir() {
        let total = discover_batch_demos(&input)?.len();
        if ndjson {
            println!(
                "{}",
                serde_json::json!({
                    "type": "upgrade_started",
                    "mode": "out_dir",
                    "total": total,
                    "workers": workers,
                    "input": input,
                    "out": out_dir,
                })
            );
        }
        let summary = upgrade_batch_with_progress(
            &input,
            &out_dir,
            &ctx,
            &config,
            workers,
            parsed.skip_existing,
            |item, done, total| {
                if !ndjson {
                    return;
                }
                let _guard = print_lock.lock().unwrap();
                println!(
                    "{}",
                    serde_json::json!({
                        "type": "upgrade_progress",
                        "mode": "out_dir",
                        "completed": done,
                        "total": total,
                        "stem": item.stem,
                        "source": item.source,
                        "map_name": item.map_name,
                        "source_protocol": item.source_protocol,
                        "status": item.status,
                        "elapsed_sec": item.elapsed_sec,
                        "error": item.error,
                    })
                );
            },
        )?;
        if ndjson {
            println!(
                "{}",
                serde_json::json!({
                    "type": "upgrade_finished",
                    "mode": "out_dir",
                    "total": summary.total,
                    "passed": summary.passed,
                    "failed": summary.failed,
                    "wall_sec": summary.wall_sec,
                    "summary_path": out_dir.join("batch-summary.json"),
                })
            );
        } else {
            println!(
                "upgrade batch complete: {}/{} passed in {:.2}s -> {}",
                summary.passed,
                summary.total,
                summary.wall_sec,
                out_dir.join("batch-summary.json").display()
            );
        }
    } else {
        if ndjson {
            println!(
                "{}",
                serde_json::json!({
                    "type": "upgrade_started",
                    "mode": "out_dir",
                    "total": 1,
                    "workers": 1,
                    "input": input,
                    "out": out_dir,
                })
            );
        }
        let r = upgrade_single(&input, &out_dir, &ctx, &config);
        if ndjson {
            println!(
                "{}",
                serde_json::json!({
                    "type": "upgrade_progress",
                    "mode": "out_dir",
                    "completed": 1,
                    "total": 1,
                    "source": r.source.path,
                    "map_name": r.map_name,
                    "source_protocol": r.source_protocol,
                    "status": r.status,
                    "elapsed_sec": r.elapsed_total_sec,
                    "error": r.error,
                })
            );
            println!(
                "{}",
                serde_json::json!({
                    "type": "upgrade_finished",
                    "mode": "out_dir",
                    "total": 1,
                    "passed": usize::from(r.status == "OFFLINE_VERIFIED_V1"),
                    "failed": usize::from(r.status != "OFFLINE_VERIFIED_V1"),
                    "wall_sec": r.elapsed_total_sec,
                })
            );
        } else {
            println!("{} -> {} ({:.2}s)", input.display(), r.status, r.elapsed_total_sec);
        }
        if r.status != "OFFLINE_VERIFIED_V1" {
            bail!("{}", r.error.unwrap_or_else(|| "upgrade failed".to_owned()));
        }
    }
    Ok(())
}

#[derive(Debug, Default)]
struct CatalogUpgradeArgs {
    help: bool,
    folders: Vec<PathBuf>,
    output_root: Option<PathBuf>,
    workers: Option<usize>,
    dry_run: bool,
    ndjson: bool,
    profiles_dir: Option<PathBuf>,
    target_reference: Option<PathBuf>,
    game_dir: Option<PathBuf>,
}

fn parse_catalog_upgrade_args(args: &[String]) -> Result<CatalogUpgradeArgs> {
    let mut parsed = CatalogUpgradeArgs::default();
    let mut i = 0usize;
    while i < args.len() {
        match args[i].as_str() {
            "-h" | "--help" => {
                parsed.help = true;
                return Ok(parsed);
            }
            "--dry-run" => parsed.dry_run = true,
            "--ndjson" => parsed.ndjson = true,
            "--output-root" => {
                i += 1;
                let v = args
                    .get(i)
                    .ok_or_else(|| anyhow!("--output-root requires a path"))?;
                parsed.output_root = Some(PathBuf::from(v));
            }
            "--workers" => {
                i += 1;
                let v = args.get(i).ok_or_else(|| anyhow!("--workers requires an integer"))?;
                parsed.workers = Some(
                    v.parse::<usize>()
                        .with_context(|| format!("invalid --workers value {v}"))?,
                );
            }
            "--profiles-dir" => {
                i += 1;
                let v = args.get(i).ok_or_else(|| anyhow!("--profiles-dir requires a path"))?;
                parsed.profiles_dir = Some(PathBuf::from(v));
            }
            "--target-reference" => {
                i += 1;
                let v = args
                    .get(i)
                    .ok_or_else(|| anyhow!("--target-reference requires a path"))?;
                parsed.target_reference = Some(PathBuf::from(v));
            }
            "--game-dir" => {
                i += 1;
                let v = args.get(i).ok_or_else(|| anyhow!("--game-dir requires a path"))?;
                parsed.game_dir = Some(PathBuf::from(v));
            }
            flag if flag.starts_with("--") || flag.starts_with('-') => {
                bail!("unknown upgrade-catalog option {flag}")
            }
            pos => parsed.folders.push(PathBuf::from(pos)),
        }
        i += 1;
    }
    Ok(parsed)
}

#[derive(Clone, Debug)]
struct AssetRowRef {
    database: PathBuf,
    demo_name: String,
    collection_num: i32,
}

#[derive(Debug, Default, Serialize)]
struct CatalogScanStats {
    databases: usize,
    total_unique_clips: usize,
    already_current: usize,
    needs_upgrade: usize,
    missing_clips: usize,
    unsupported_protocol: usize,
}

#[derive(Debug)]
struct CatalogUpgradePlan {
    stats: CatalogScanStats,
    queued_clips: Vec<PathBuf>,
    rows_by_clip: HashMap<String, Vec<AssetRowRef>>,
}

fn canonical_path_key(path: &Path) -> String {
    path.canonicalize()
        .unwrap_or_else(|_| path.to_path_buf())
        .to_string_lossy()
        .replace('\\', "/")
        .to_ascii_lowercase()
}

fn table_exists(conn: &duckdb::Connection, name: &str) -> Result<bool> {
    Ok(conn.query_row(
        "SELECT COUNT(*) > 0 FROM information_schema.tables WHERE table_name = ?",
        duckdb::params![name],
        |row| row.get(0),
    )?)
}

fn build_catalog_upgrade_plan(
    output_root: &Path,
    folder_filters: &[PathBuf],
) -> Result<CatalogUpgradePlan> {
    let filter_names: HashSet<String> = folder_filters
        .iter()
        .flat_map(|f| {
            let mut names = vec![config::storage::source_directory(output_root, f).to_ascii_lowercase()];
            if let Some(raw) = f.file_name().and_then(|s| s.to_str()) {
                names.push(raw.to_ascii_lowercase());
            }
            if let Some(s) = f.to_str() {
                names.push(s.to_ascii_lowercase());
            }
            names
        })
        .collect();

    let databases: Vec<PathBuf> = config::storage::databases(output_root)
        .into_iter()
        .filter(|db| {
            if filter_names.is_empty() {
                return true;
            }
            config::storage::database_identity(db)
                .is_some_and(|(_, folder)| filter_names.contains(&folder.to_ascii_lowercase()))
        })
        .collect();

    let mut stats = CatalogScanStats {
        databases: databases.len(),
        ..Default::default()
    };
    let mut clip_path_by_key: BTreeMap<String, PathBuf> = BTreeMap::new();
    let mut rows_by_clip: HashMap<String, Vec<AssetRowRef>> = HashMap::new();

    for db_path in &databases {
        let conn = duckdb::Connection::open(db_path)
            .with_context(|| format!("open catalog {}", db_path.display()))?;
        if !table_exists(&conn, "tick_assets")? {
            continue;
        }
        let mut stmt = conn.prepare(
            "SELECT demo_name, collection_num, path
             FROM tick_assets
             WHERE format = 'DEM' AND status = 'complete'",
        )?;
        let mapped = stmt.query_map([], |row| {
            Ok((
                row.get::<_, String>(0)?,
                row.get::<_, i64>(1)? as i32,
                row.get::<_, Option<String>>(2)?.unwrap_or_default(),
            ))
        })?;
        for row in mapped {
            let (demo_name, collection_num, stored_path) = row?;
            if stored_path.is_empty() {
                continue;
            }
            let resolved = config::storage::resolve_asset(output_root, db_path, &stored_path);
            let key = canonical_path_key(&resolved);
            clip_path_by_key.entry(key.clone()).or_insert(resolved);
            rows_by_clip.entry(key).or_default().push(AssetRowRef {
                database: db_path.clone(),
                demo_name,
                collection_num,
            });
        }
    }

    stats.total_unique_clips = clip_path_by_key.len();
    let mut queued_clips = Vec::new();
    for (_key, clip_path) in clip_path_by_key {
        if !clip_path.is_file() {
            stats.missing_clips += 1;
            continue;
        }
        match read_demo_protocol_from_file(&clip_path) {
            Ok(proto) if proto >= AG2_PROTOCOL_CUTOFF => stats.already_current += 1,
            Ok(proto) if proto < MIN_PRE_AG2_PROTOCOL => {
                stats.unsupported_protocol += 1;
                eprintln!(
                    "Warning: skipping {} with unsupported protocol {}",
                    clip_path.display(),
                    proto
                );
            }
            Ok(_) => {
                stats.needs_upgrade += 1;
                queued_clips.push(clip_path);
            }
            Err(err) => {
                stats.unsupported_protocol += 1;
                eprintln!(
                    "Warning: skipping {} ({err:#})",
                    clip_path.display()
                );
            }
        }
    }

    Ok(CatalogUpgradePlan {
        stats,
        queued_clips,
        rows_by_clip,
    })
}

fn commit_catalog_asset_updates(
    updates_by_db: &BTreeMap<PathBuf, Vec<(String, i32, i64, String)>>,
) -> Result<usize> {
    let mut rows_updated = 0usize;
    for (db_path, rows) in updates_by_db {
        let conn = duckdb::Connection::open(db_path)
            .with_context(|| format!("open catalog {}", db_path.display()))?;
        conn.execute("BEGIN TRANSACTION", [])?;
        let tx_res: Result<usize> = (|| {
            let mut stmt = conn.prepare(
                "UPDATE tick_assets
                 SET size_bytes = ?, checksum = ?
                 WHERE demo_name = ? AND collection_num = ? AND format = 'DEM'",
            )?;
            let mut count = 0usize;
            for (demo_name, collection_num, size_bytes, checksum) in rows {
                let changed = stmt.execute(duckdb::params![
                    *size_bytes,
                    checksum,
                    demo_name,
                    i64::from(*collection_num),
                ])?;
                if changed != 1 {
                    bail!(
                        "expected 1 tick_assets row in {} for {} collection {}, updated {changed}",
                        db_path.display(),
                        demo_name,
                        collection_num
                    );
                }
                count += 1;
            }
            Ok(count)
        })();
        match tx_res {
            Ok(count) => {
                conn.execute("COMMIT", [])?;
                rows_updated += count;
            }
            Err(err) => {
                let _ = conn.execute("ROLLBACK", []);
                return Err(err);
            }
        }
    }
    Ok(rows_updated)
}

pub fn run_upgrade_catalog_from(args: &[String]) -> Result<()> {
    let parsed = parse_catalog_upgrade_args(args)?;
    if parsed.help {
        print_catalog_upgrade_usage();
        return Ok(());
    }
    let cfg = AppConfig::load();
    let (output_root, cfg_upgrader) = match (parsed.output_root.clone(), cfg) {
        (Some(root), Ok(c)) => (root, c.upgrader),
        (Some(root), Err(_)) => (root, config::UpgraderConfig::default()),
        (None, Ok(c)) => (c.paths.parser_output, c.upgrader),
        (None, Err(e)) => {
            return Err(anyhow!(
                "could not load config.ini for output root (pass --output-root): {e}"
            ));
        }
    };

    let plan = build_catalog_upgrade_plan(&output_root, &parsed.folders)?;
    if parsed.dry_run {
        let payload = serde_json::json!({
            "type": "upgrade_catalog_dry_run",
            "output_root": output_root,
            "stats": plan.stats,
        });
        if parsed.ndjson {
            println!("{}", serde_json::to_string(&payload)?);
        } else {
            println!("{}", serde_json::to_string_pretty(&payload)?);
        }
        return Ok(());
    }

    let ndjson = parsed.ndjson;
    let total = plan.queued_clips.len();
    if total == 0 {
        if ndjson {
            println!(
                "{}",
                serde_json::json!({
                    "type": "upgrade_catalog_finished",
                    "output_root": output_root,
                    "stats": plan.stats,
                    "upgraded_clips": 0,
                    "rows_updated": 0,
                    "failed_clips": 0,
                    "wall_sec": 0.0,
                })
            );
        } else {
            println!(
                "upgrade-catalog: 0 clips need upgrade (already_current={}, missing={}, unsupported={})",
                plan.stats.already_current,
                plan.stats.missing_clips,
                plan.stats.unsupported_protocol
            );
        }
        return Ok(());
    }

    let workers = resolve_worker_count(parsed.workers.unwrap_or(cfg_upgrader.workers));
    let ctx = Arc::new(UpgraderContext::load_with_overrides(
        parsed
            .target_reference
            .as_deref()
            .or(cfg_upgrader.target_reference.as_deref()),
        parsed
            .profiles_dir
            .as_deref()
            .or(cfg_upgrader.profiles_dir.as_deref()),
        parsed
            .game_dir
            .as_deref()
            .or(cfg_upgrader.game_dir.as_deref()),
    )?);

    if ndjson {
        println!(
            "{}",
            serde_json::json!({
                "type": "upgrade_catalog_started",
                "output_root": output_root,
                "workers": workers,
                "stats": plan.stats,
            })
        );
    }

    let t_wall = Instant::now();
    let print_lock = Arc::new(Mutex::new(()));
    let outcomes = upgrade_paths_in_place(&plan.queued_clips, &ctx, workers, |path, res, done, total| {
        if !ndjson {
            return;
        }
        let ev = match res {
            Ok(InPlaceUpgradeOutcome::AlreadyCurrent { protocol, bytes }) => serde_json::json!({
                "type": "upgrade_progress",
                "mode": "catalog",
                "completed": done,
                "total": total,
                "path": path,
                "status": "already_current",
                "protocol": protocol,
                "bytes": bytes,
            }),
            Ok(InPlaceUpgradeOutcome::Upgraded {
                source_protocol,
                target_protocol,
                map_name,
                output_bytes,
                sha256,
                elapsed_sec,
            }) => serde_json::json!({
                "type": "upgrade_progress",
                "mode": "catalog",
                "completed": done,
                "total": total,
                "path": path,
                "status": "upgraded",
                "source_protocol": source_protocol,
                "target_protocol": target_protocol,
                "map_name": map_name,
                "output_bytes": output_bytes,
                "sha256": sha256,
                "elapsed_sec": elapsed_sec,
            }),
            Err(err) => serde_json::json!({
                "type": "upgrade_progress",
                "mode": "catalog",
                "completed": done,
                "total": total,
                "path": path,
                "status": "failed",
                "error": err,
            }),
        };
        let _guard = print_lock.lock().unwrap();
        println!("{ev}");
    })?;

    let mut updates_by_db: BTreeMap<PathBuf, Vec<(String, i32, i64, String)>> = BTreeMap::new();
    let mut upgraded_clips = 0usize;
    let mut failed_clips = 0usize;
    let mut first_err: Option<String> = None;

    for (clip_path, res) in &outcomes {
        match res {
            Ok(InPlaceUpgradeOutcome::Upgraded { .. }) => {
                let inspected = demo_writer::inspect_verified_clip(clip_path, false)?;
                upgraded_clips += 1;
                let key = canonical_path_key(clip_path);
                if let Some(rows) = plan.rows_by_clip.get(&key) {
                    for row in rows {
                        updates_by_db
                            .entry(row.database.clone())
                            .or_default()
                            .push((
                                row.demo_name.clone(),
                                row.collection_num,
                                inspected.output_bytes as i64,
                                inspected.checksum.clone(),
                            ));
                    }
                }
            }
            Ok(InPlaceUpgradeOutcome::AlreadyCurrent { .. }) => {}
            Err(err) => {
                failed_clips += 1;
                if first_err.is_none() {
                    first_err = Some(format!("{}: {err}", clip_path.display()));
                }
                if !ndjson {
                    eprintln!("Failed {}: {err}", clip_path.display());
                }
            }
        }
    }

    let rows_updated = commit_catalog_asset_updates(&updates_by_db)?;
    let wall_sec = (t_wall.elapsed().as_secs_f64() * 100.0).round() / 100.0;
    if ndjson {
        println!(
            "{}",
            serde_json::json!({
                "type": "upgrade_catalog_finished",
                "output_root": output_root,
                "stats": plan.stats,
                "upgraded_clips": upgraded_clips,
                "rows_updated": rows_updated,
                "failed_clips": failed_clips,
                "wall_sec": wall_sec,
            })
        );
    } else {
        println!(
            "upgrade-catalog complete: upgraded={upgraded_clips} rows_updated={rows_updated} failed={failed_clips} wall={wall_sec:.2}s"
        );
    }

    if failed_clips > 0 {
        bail!(
            "upgrade-catalog finished with {failed_clips}/{total} failures (first: {})",
            first_err.unwrap_or_default()
        );
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use kill_collection_master::duckdb::schema::initialize_tables;
    use std::fs;

    fn fake_header_demo(protocol: u32) -> Vec<u8> {
        let mut payload = Vec::new();
        // field 2 varint (network_protocol): tag = (2 << 3) | 0 = 0x10
        payload.push(0x10);
        let mut p = u64::from(protocol);
        while p > 0x7f {
            payload.push(((p & 0x7f) as u8) | 0x80);
            p >>= 7;
        }
        payload.push(p as u8);
        // field 5 bytes (map_name = "de_dust2"): tag = (5 << 3) | 2 = 0x2a
        payload.push(0x2a);
        payload.push(8);
        payload.extend_from_slice(b"de_dust2");

        let mut out = b"PBDEMS2\0".to_vec();
        out.extend_from_slice(&[0u8; 8]);
        // frame cmd=1 (DEM_FileHeader), tick=0, len=payload.len()
        out.push(1);
        out.push(0);
        out.push(payload.len() as u8);
        out.extend_from_slice(&payload);
        out
    }

    #[test]
    fn parses_upgrade_and_catalog_cli_flags() {
        let up = parse_upgrade_args(&[
            "D:/clips".into(),
            "--in-place".into(),
            "--workers".into(),
            "8".into(),
            "--ndjson".into(),
        ])
        .unwrap();
        assert!(up.in_place);
        assert!(up.ndjson);
        assert_eq!(up.workers, Some(8));

        assert!(parse_upgrade_args(&["D:/clips".into(), "--in-place".into(), "--out".into(), "D:/out".into()]).is_err());

        let cat = parse_catalog_upgrade_args(&[
            "July25".into(),
            "--output-root".into(),
            "D:/out".into(),
            "--dry-run".into(),
            "--workers".into(),
            "6".into(),
        ])
        .unwrap();
        assert_eq!(cat.folders, vec![PathBuf::from("July25")]);
        assert!(cat.dry_run);
        assert_eq!(cat.workers, Some(6));

        assert!(parse_upgrade_args(&["--help".into()]).unwrap().help);
        assert!(parse_upgrade_args(&["-h".into()]).unwrap().help);
        assert!(parse_catalog_upgrade_args(&["--help".into()]).unwrap().help);
        assert!(parse_catalog_upgrade_args(&["-h".into()]).unwrap().help);
        run_upgrade_from(&["--help".into()]).unwrap();
        run_upgrade_catalog_from(&["--help".into()]).unwrap();
    }

    #[test]
    fn catalog_plan_and_transactional_update_work() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path();
        let km = root.join("KillCollectionMaster");
        let clips = root.join("clips");
        fs::create_dir_all(&km).unwrap();
        fs::create_dir_all(&clips).unwrap();

        let pre_clip = clips.join("m1_r4.dem");
        let cur_clip = clips.join("m2_r7.dem");
        let miss_clip = clips.join("m3_r1.dem");
        fs::write(&pre_clip, fake_header_demo(14088)).unwrap();
        fs::write(&cur_clip, fake_header_demo(demo_writer::upgrader::TARGET_PROTOCOL)).unwrap();

        let db_path = km.join("ACE_July25.duckdb");
        {
            let conn = duckdb::Connection::open(&db_path).unwrap();
            initialize_tables(&conn).unwrap();
            for (demo, col, clip) in [
                ("m1", 1i64, &pre_clip),
                ("m1_dup", 2i64, &pre_clip),
                ("m2", 3i64, &cur_clip),
                ("m3", 4i64, &miss_clip),
            ] {
                conn.execute(
                    "INSERT INTO tick_assets (
                        demo_name, collection_num, format, collection_type, folder, format_version,
                        path, size_bytes, checksum, status, grenade_traj, authority_bytes,
                        agent_life_count, weapon_lifetime_count, inventory_delta_count, world_weapon_delta_count
                    ) VALUES (?, ?, 'DEM', 'ACE', 'July25', 2, ?, 10, 'OLD', 'complete', 0, 0, 0, 0, 0, 0)",
                    duckdb::params![demo, col, clip.to_string_lossy().as_ref()],
                )
                .unwrap();
            }
        }

        let plan = build_catalog_upgrade_plan(root, &[PathBuf::from("July25")]).unwrap();
        assert_eq!(plan.stats.databases, 1);
        assert_eq!(plan.stats.total_unique_clips, 3);
        assert_eq!(plan.stats.needs_upgrade, 1);
        assert_eq!(plan.stats.already_current, 1);
        assert_eq!(plan.stats.missing_clips, 1);
        assert_eq!(plan.queued_clips.len(), 1);

        let key = canonical_path_key(&pre_clip);
        let mut updates = BTreeMap::new();
        for row in &plan.rows_by_clip[&key] {
            updates
                .entry(row.database.clone())
                .or_insert_with(Vec::new)
                .push((row.demo_name.clone(), row.collection_num, 999i64, "NEWSHA".to_owned()));
        }
        let updated = commit_catalog_asset_updates(&updates).unwrap();
        assert_eq!(updated, 2);

        let conn = duckdb::Connection::open(&db_path).unwrap();
        let (sz, sha): (i64, String) = conn
            .query_row(
                "SELECT size_bytes, checksum FROM tick_assets WHERE demo_name = 'm1' AND collection_num = 1 AND format = 'DEM'",
                [],
                |r| Ok((r.get(0)?, r.get(1)?)),
            )
            .unwrap();
        assert_eq!(sz, 999);
        assert_eq!(sha, "NEWSHA");
    }
}
