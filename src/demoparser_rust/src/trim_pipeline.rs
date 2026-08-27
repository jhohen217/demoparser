//! Integrated, DuckDB-backed round trimming.

use anyhow::{Context, Result};
use dashmap::DashMap;
use demo_writer::{
    trim_rounds_verified, VerifiedRoundTrimOutcome, VerifiedRoundTrimRequest, VerifiedTrimOptions,
    VERIFIED_TRIM_FORMAT_VERSION,
};
use interface::models::collection::KillCollection;
use interface::models::demo_source::DemoSource;
use interface::models::tick_asset::{AssetFormat, AssetStatus, TickAsset};
use kill_collection_master::master_writer::MasterWriter;
use std::collections::{BTreeMap, HashMap, HashSet};
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};
use std::time::UNIX_EPOCH;

#[derive(Debug, Clone)]
pub struct TrimTarget {
    pub collection_type: String,
    pub folder: String,
    pub demo_name: String,
    pub collection_num: i32,
}

#[derive(Debug, Clone)]
pub struct SourceTrimPlan {
    pub original_path: PathBuf,
    pub materialized_path: PathBuf,
    pub rounds: BTreeMap<i32, Vec<TrimTarget>>,
}

type GroupedAssets = HashMap<(String, String), Vec<TickAsset>>;

fn path_key(path: &Path) -> String {
    path.canonicalize()
        .unwrap_or_else(|_| path.to_path_buf())
        .to_string_lossy()
        .replace('\\', "/")
        .to_ascii_lowercase()
}

/// Build only from collections that survived selection and catalog filtering.
pub fn build_trim_plans(
    collections: &[Vec<KillCollection>],
    source_paths: &[(PathBuf, PathBuf)],
) -> Result<Vec<SourceTrimPlan>> {
    let origins: HashMap<String, (PathBuf, PathBuf)> = source_paths
        .iter()
        .map(|(materialized, original)| {
            let materialized = materialized
                .canonicalize()
                .unwrap_or_else(|_| materialized.clone());
            let original = original.canonicalize().unwrap_or_else(|_| original.clone());
            (path_key(&materialized), (materialized, original))
        })
        .collect();
    let mut plans: HashMap<String, SourceTrimPlan> = HashMap::new();

    for collection in collections.iter().flatten() {
        let materialized_key = path_key(Path::new(&collection.demo_path));
        let (materialized, original) =
            origins.get(&materialized_key).cloned().with_context(|| {
                format!(
                    "collection {} round {} lost its source provenance for {}",
                    collection.demo_name, collection.round, collection.demo_path
                )
            })?;
        let original_key = path_key(&original);
        plans
            .entry(original_key)
            .or_insert_with(|| SourceTrimPlan {
                original_path: original,
                materialized_path: materialized,
                rounds: BTreeMap::new(),
            })
            .rounds
            .entry(collection.round)
            .or_default()
            .push(TrimTarget {
                collection_type: collection.collection_type.clone(),
                folder: collection.folder.clone(),
                demo_name: collection.demo_name.clone(),
                collection_num: collection.collection_num,
            });
    }

    let mut plans: Vec<_> = plans.into_values().collect();
    plans.sort_by(|left, right| left.original_path.cmp(&right.original_path));
    Ok(plans)
}

/// Keep only rounds containing at least one trim-enabled collection type. Targets are deliberately
/// retained as a whole: one physical clip serves the entire round, so every catalogued collection
/// in a selected round should receive the same DEM asset without creating another file.
pub fn retain_trim_enabled_rounds(
    plans: &mut Vec<SourceTrimPlan>,
    is_enabled: impl Fn(&str) -> bool,
) {
    for plan in plans.iter_mut() {
        plan.rounds.retain(|_, targets| {
            targets
                .iter()
                .any(|target| is_enabled(&target.collection_type))
        });
    }
    plans.retain(|plan| !plan.rounds.is_empty());
}

pub fn grouped_demo_sources(
    plans: &[SourceTrimPlan],
) -> Result<HashMap<(String, String), Vec<DemoSource>>> {
    let mut grouped = HashMap::<(String, String), HashMap<String, DemoSource>>::new();
    for plan in plans {
        let metadata = std::fs::metadata(&plan.original_path).with_context(|| {
            format!(
                "could not read source metadata for {}",
                plan.original_path.display()
            )
        })?;
        let size_bytes = i64::try_from(metadata.len()).with_context(|| {
            format!(
                "source is too large to catalogue: {}",
                plan.original_path.display()
            )
        })?;
        let modified_ns = metadata
            .modified()
            .with_context(|| format!("could not read mtime for {}", plan.original_path.display()))?
            .duration_since(UNIX_EPOCH)
            .with_context(|| {
                format!(
                    "source mtime predates the Unix epoch: {}",
                    plan.original_path.display()
                )
            })?
            .as_nanos()
            .min(i64::MAX as u128) as i64;
        for target in plan.rounds.values().flatten() {
            grouped
                .entry((target.collection_type.clone(), target.folder.clone()))
                .or_default()
                .entry(target.demo_name.clone())
                .or_insert_with(|| DemoSource {
                    demo_name: target.demo_name.clone(),
                    source_path: plan.original_path.to_string_lossy().to_string(),
                    size_bytes,
                    modified_ns,
                });
        }
    }
    Ok(grouped
        .into_iter()
        .map(|(key, values)| (key, values.into_values().collect()))
        .collect())
}

fn source_stem(path: &Path) -> Result<String> {
    let mut name = path
        .file_name()
        .and_then(|value| value.to_str())
        .context("source demo has no valid file name")?
        .to_string();
    for suffix in [".gz", ".zst", ".dem"] {
        if name.to_ascii_lowercase().ends_with(suffix) {
            name.truncate(name.len() - suffix.len());
        }
    }
    Ok(name)
}

fn output_for(plan: &SourceTrimPlan, round: i32) -> Result<PathBuf> {
    let directory = plan
        .original_path
        .parent()
        .unwrap_or_else(|| Path::new("."));
    Ok(directory.join(format!(
        "{}_r{round}.dem",
        source_stem(&plan.original_path)?
    )))
}

fn fan_out_outcome(
    plan: &SourceTrimPlan,
    outcome: &VerifiedRoundTrimOutcome,
    grouped_assets: &mut GroupedAssets,
) -> Result<()> {
    let source_bytes = i64::try_from(
        std::fs::metadata(&plan.original_path)
            .with_context(|| {
                format!(
                    "could not read source metadata for DEM asset {}",
                    plan.original_path.display()
                )
            })?
            .len(),
    )
    .context("source is too large to describe in a DEM asset row")?;
    let source_path = plan.original_path.to_string_lossy().to_string();
    let targets = plan
        .rounds
        .get(&outcome.round)
        .with_context(|| format!("trim returned unexpected round {}", outcome.round))?;
    for target in targets {
        grouped_assets
            .entry((target.collection_type.clone(), target.folder.clone()))
            .or_default()
            .push(TickAsset {
                demo_name: target.demo_name.clone(),
                collection_num: target.collection_num,
                collection_type: target.collection_type.clone(),
                folder: target.folder.clone(),
                format: AssetFormat::Dem,
                format_version: VERIFIED_TRIM_FORMAT_VERSION,
                path: outcome.destination.to_string_lossy().to_string(),
                size_bytes: outcome.output_bytes as i64,
                checksum: outcome.checksum.clone(),
                status: AssetStatus::Complete,
                grenade_traj: 0,
                authority_bytes: 0,
                agent_life_count: 0,
                weapon_lifetime_count: 0,
                inventory_delta_count: 0,
                world_weapon_delta_count: 0,
                checkpoint_tick: Some(outcome.checkpoint_tick),
                logical_start_tick: Some(outcome.logical_start_tick),
                logical_end_tick: Some(outcome.logical_end_tick),
                source_path: Some(source_path.clone()),
                source_bytes: Some(source_bytes),
            });
    }
    Ok(())
}

fn has_archive_sibling(path: &Path) -> bool {
    let lower = path.to_string_lossy().to_ascii_lowercase();
    if !lower.ends_with(".dem") {
        return false;
    }
    [".gz", ".zst"].iter().any(|extension| {
        let mut archive = path.as_os_str().to_os_string();
        archive.push(extension);
        PathBuf::from(archive).is_file()
    })
}

fn register_assets_then_cleanup<F>(
    plans: &[SourceTrimPlan],
    grouped_assets: GroupedAssets,
    delete_sources: bool,
    mut register: F,
) -> Result<()>
where
    F: FnMut(&str, &str, &[TickAsset]) -> Result<()>,
{
    if !plans.is_empty() && grouped_assets.is_empty() {
        anyhow::bail!("refusing source cleanup because no DEM assets were produced");
    }

    // Registration is deliberately complete before deletion begins. Any error returns through
    // `?` with every original still present.
    for ((collection_type, folder), assets) in grouped_assets {
        register(&collection_type, &folder, &assets)?;
    }

    if delete_sources {
        let mut deleted = HashSet::new();
        for plan in plans {
            if !deleted.insert(path_key(&plan.original_path)) || !plan.original_path.exists() {
                continue;
            }
            if has_archive_sibling(&plan.original_path) {
                std::fs::remove_file(&plan.original_path).with_context(|| {
                    format!(
                        "could not delete redundant raw source {}",
                        plan.original_path.display()
                    )
                })?;
            } else {
                println!(
                    "Keeping source {}: no .dem.gz or .dem.zst archive sibling exists",
                    plan.original_path.display()
                );
            }
        }
    }
    Ok(())
}

/// Generate every clip first, register all fan-out rows second, and delete no sources until every
/// registration succeeds. This makes deletion a batch-level commit consequence, not a subprocess
/// exit-code consequence.
pub fn execute_trim_plans(
    plans: &[SourceTrimPlan],
    parser_output: &Path,
    master_file_lock: &Arc<DashMap<PathBuf, Arc<Mutex<()>>>>,
    delete_sources: bool,
) -> Result<()> {
    if plans.is_empty() {
        return Ok(());
    }

    let mut grouped_assets = GroupedAssets::new();
    for plan in plans {
        let requests = plan
            .rounds
            .keys()
            .map(|round| {
                Ok(VerifiedRoundTrimRequest {
                    round: *round,
                    destination: output_for(plan, *round)?,
                })
            })
            .collect::<Result<Vec<_>>>()?;
        let outcomes = trim_rounds_verified(
            &plan.materialized_path,
            &requests,
            VerifiedTrimOptions {
                force: true,
                ..Default::default()
            },
        )
        .with_context(|| format!("could not trim {}", plan.original_path.display()))?;

        for outcome in outcomes {
            fan_out_outcome(plan, &outcome, &mut grouped_assets)?;
        }
    }

    register_assets_then_cleanup(
        plans,
        grouped_assets,
        delete_sources,
        |collection_type, folder, assets| {
            let output_dir = parser_output.join("KillCollectionMaster");
            let master_path = output_dir.join(format!("{}_{}_Master.csv", collection_type, folder));
            let writer =
                MasterWriter::new(&master_path.to_string_lossy(), &collection_type, &folder)?;
            let entry = master_file_lock
                .entry(master_path)
                .or_insert_with(|| Arc::new(Mutex::new(())));
            let lock = Arc::clone(entry.value());
            writer.write_tick_assets(assets, Some(&lock))?;
            Ok(())
        },
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    fn target(collection_type: &str, collection_num: i32) -> TrimTarget {
        TrimTarget {
            collection_type: collection_type.into(),
            folder: "folder".into(),
            demo_name: "match".into(),
            collection_num,
        }
    }

    fn outcome(path: &Path) -> VerifiedRoundTrimOutcome {
        VerifiedRoundTrimOutcome {
            round: 4,
            destination: path.to_path_buf(),
            output_bytes: 123,
            checksum: "abc".into(),
            checkpoint_tick: 10,
            logical_start_tick: 20,
            logical_end_tick: 30,
            file_info_offset: 20,
            spawn_groups_offset: 30,
            playback_ticks: 40,
            playback_frames: 50,
            playback_time: 1.0,
        }
    }

    fn plan(source: PathBuf) -> SourceTrimPlan {
        SourceTrimPlan {
            original_path: source.clone(),
            materialized_path: source.clone(),
            rounds: BTreeMap::from([(4, vec![target("ACE", 1)])]),
        }
    }

    #[test]
    fn source_stem_handles_compressed_demo_suffixes() {
        assert_eq!(source_stem(Path::new("match.dem.gz")).unwrap(), "match");
        assert_eq!(source_stem(Path::new("match.dem.zst")).unwrap(), "match");
        assert_eq!(source_stem(Path::new("match.dem")).unwrap(), "match");
    }

    #[test]
    fn one_round_fans_out_to_every_collection_and_partition() {
        let directory = tempfile::tempdir().unwrap();
        let source = directory.path().join("match.dem");
        std::fs::write(&source, b"source demo").unwrap();
        let plan = SourceTrimPlan {
            original_path: source.clone(),
            materialized_path: source.clone(),
            rounds: BTreeMap::from([(
                4,
                vec![target("ACE", 1), target("ACE", 2), target("TRIPLE", 3)],
            )]),
        };
        let clip = PathBuf::from("match_r4.dem");
        let mut grouped = GroupedAssets::new();

        fan_out_outcome(&plan, &outcome(&clip), &mut grouped).unwrap();

        assert_eq!(grouped.values().map(Vec::len).sum::<usize>(), 3);
        assert_eq!(grouped.len(), 2);
        assert!(grouped
            .values()
            .flatten()
            .all(|asset| asset.path == clip.to_string_lossy()));
        assert!(grouped.values().flatten().all(|asset| {
            asset.checkpoint_tick == Some(10)
                && asset.logical_start_tick == Some(20)
                && asset.logical_end_tick == Some(30)
                && asset.source_path.as_deref() == Some(source.to_string_lossy().as_ref())
                && asset.source_bytes == Some(11)
        }));
    }

    #[test]
    fn provenance_miss_is_an_error_instead_of_a_temp_path_guess() {
        let collection = KillCollection {
            demo_name: "match".into(),
            demo_path: "missing-materialized.dem".into(),
            round: 4,
            ..Default::default()
        };

        assert!(build_trim_plans(&[vec![collection]], &[]).is_err());
    }

    #[test]
    fn unreadable_source_metadata_is_an_error() {
        let missing = PathBuf::from("definitely-missing-source.dem");
        assert!(grouped_demo_sources(&[plan(missing)]).is_err());
    }

    #[test]
    fn same_source_and_round_build_one_plan_with_all_targets() {
        let directory = tempfile::tempdir().unwrap();
        let source = directory.path().join("match.dem");
        std::fs::write(&source, b"demo").unwrap();
        let collections = vec![
            KillCollection {
                collection_type: "ACE".into(),
                folder: "folder".into(),
                demo_name: "match".into(),
                demo_path: source.to_string_lossy().into(),
                collection_num: 1,
                round: 4,
                ..Default::default()
            },
            KillCollection {
                collection_type: "TRIPLE".into(),
                folder: "folder".into(),
                demo_name: "match".into(),
                demo_path: source.to_string_lossy().into(),
                collection_num: 2,
                round: 4,
                ..Default::default()
            },
        ];

        let plans = build_trim_plans(&[collections], &[(source.clone(), source)]).unwrap();

        assert_eq!(plans.len(), 1);
        assert_eq!(plans[0].rounds.len(), 1);
        assert_eq!(plans[0].rounds[&4].len(), 2);
    }

    #[test]
    fn trim_filter_drops_unwanted_only_rounds_and_empty_sources() {
        let source = PathBuf::from("match.dem");
        let mut plans = vec![SourceTrimPlan {
            original_path: source.clone(),
            materialized_path: source,
            rounds: BTreeMap::from([(4, vec![target("TRIPLE", 1)])]),
        }];

        retain_trim_enabled_rounds(&mut plans, |kind| matches!(kind, "ACE" | "QUAD" | "MULTI"));

        assert!(plans.is_empty());
    }

    #[test]
    fn trim_filter_keeps_all_targets_when_any_type_selects_the_round() {
        let source = PathBuf::from("match.dem");
        let mut plans = vec![SourceTrimPlan {
            original_path: source.clone(),
            materialized_path: source,
            rounds: BTreeMap::from([
                (4, vec![target("TRIPLE", 1)]),
                (5, vec![target("QUAD", 2), target("TRIPLE", 3)]),
            ]),
        }];

        retain_trim_enabled_rounds(&mut plans, |kind| matches!(kind, "ACE" | "QUAD" | "MULTI"));

        assert_eq!(plans.len(), 1);
        assert!(!plans[0].rounds.contains_key(&4));
        assert_eq!(plans[0].rounds[&5].len(), 2);
    }

    #[test]
    fn registration_failure_keeps_even_a_redundant_raw_source() {
        let directory = tempfile::tempdir().unwrap();
        let source = directory.path().join("match.dem");
        std::fs::write(&source, b"raw").unwrap();
        std::fs::write(directory.path().join("match.dem.zst"), b"archive").unwrap();
        let plan = plan(source.clone());
        let mut assets = GroupedAssets::new();
        fan_out_outcome(
            &plan,
            &outcome(&directory.path().join("match_r4.dem")),
            &mut assets,
        )
        .unwrap();

        let result = register_assets_then_cleanup(&[plan], assets, true, |_, _, _| {
            anyhow::bail!("induced registration failure")
        });

        assert!(result.is_err());
        assert!(source.exists());
    }

    #[test]
    fn archive_guard_deletes_only_redundant_raw_demo() {
        let directory = tempfile::tempdir().unwrap();
        let source = directory.path().join("match.dem");
        let archive = directory.path().join("match.dem.gz");
        std::fs::write(&source, b"raw").unwrap();
        std::fs::write(&archive, b"archive").unwrap();
        let plan = plan(source.clone());
        let mut assets = GroupedAssets::new();
        fan_out_outcome(
            &plan,
            &outcome(&directory.path().join("match_r4.dem")),
            &mut assets,
        )
        .unwrap();

        register_assets_then_cleanup(&[plan], assets, true, |_, _, _| Ok(())).unwrap();

        assert!(!source.exists());
        assert!(archive.exists());
    }

    #[test]
    fn disabled_cleanup_keeps_redundant_raw_demo() {
        let directory = tempfile::tempdir().unwrap();
        let source = directory.path().join("match.dem");
        let archive = directory.path().join("match.dem.gz");
        std::fs::write(&source, b"raw").unwrap();
        std::fs::write(&archive, b"archive").unwrap();
        let plan = plan(source.clone());
        let mut assets = GroupedAssets::new();
        fan_out_outcome(
            &plan,
            &outcome(&directory.path().join("match_r4.dem")),
            &mut assets,
        )
        .unwrap();

        register_assets_then_cleanup(&[plan], assets, false, |_, _, _| Ok(())).unwrap();

        assert!(source.exists());
        assert!(archive.exists());
    }

    #[test]
    fn archive_source_is_never_deleted() {
        let directory = tempfile::tempdir().unwrap();
        let archive = directory.path().join("match.dem.zst");
        std::fs::write(&archive, b"archive").unwrap();
        let plan = plan(archive.clone());
        let mut assets = GroupedAssets::new();
        fan_out_outcome(
            &plan,
            &outcome(&directory.path().join("match_r4.dem")),
            &mut assets,
        )
        .unwrap();

        register_assets_then_cleanup(&[plan], assets, true, |_, _, _| Ok(())).unwrap();

        assert!(archive.exists());
    }
}
