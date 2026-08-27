// Keep the standalone tool and embedded feature on the same implementation. A function named
// `main` is harmless in a library; the public `run_from` entry point is what Demoparser calls.
include!("main.rs");

#[derive(Debug, Clone)]
pub struct VerifiedClipInspection {
    pub path: std::path::PathBuf,
    pub output_bytes: u64,
    pub checksum: String,
    pub first_full_packet_tick: i32,
}

/// Validate and hash an already-published clip without rewriting it. This is the migration seam
/// for legacy clips: only files that still satisfy the writer's structural and parser checks may
/// be registered as complete DEM assets.
pub fn inspect_verified_clip(
    path: &std::path::Path,
    parse_check: bool,
) -> anyhow::Result<VerifiedClipInspection> {
    let mapped = map_demo(path)?;
    let index = DemoIndex::build(&mapped)
        .with_context(|| format!("{} is not frame-aligned", path.display()))?;
    let failed_checks = index
        .structural_report()
        .into_iter()
        .filter(|check| !check.passed)
        .map(|check| format!("{}: {}", check.name, check.detail))
        .collect::<Vec<_>>();
    if !failed_checks.is_empty() {
        anyhow::bail!(
            "structural verification failed for {} ({})",
            path.display(),
            failed_checks.join("; ")
        );
    }
    let first_full_packet_tick = index
        .frames
        .iter()
        .find(|frame| frame.cmd == CMD_FULL_PACKET)
        .map(|frame| frame.tick())
        .ok_or_else(|| anyhow::anyhow!("{} has no DEM_FullPacket", path.display()))?;
    if parse_check {
        rounds::parse_rounds(&mapped)
            .with_context(|| format!("{} does not reparse", path.display()))?;
    }
    Ok(VerifiedClipInspection {
        path: path.to_path_buf(),
        output_bytes: mapped.len() as u64,
        checksum: fnv1a64(&mapped),
        first_full_packet_tick,
    })
}

/// Source-timeline identity for an existing round clip, resolved without writing a clip.
///
/// This is the repair seam for clips produced before their checkpoint and logical window were
/// persisted in DuckDB. It runs the exact same round resolver and trim planner as
/// `trim_rounds_verified`, but stops before estimating, writing, hashing, or publishing output.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RoundTrimMetadata {
    pub round: i32,
    pub checkpoint_tick: i32,
    pub logical_start_tick: i32,
    pub logical_end_tick: i32,
}

pub fn inspect_round_trim_metadata(
    source: &std::path::Path,
    requested_rounds: &[i32],
    tail_ticks: i32,
) -> anyhow::Result<Vec<RoundTrimMetadata>> {
    if requested_rounds.is_empty() {
        return Ok(Vec::new());
    }
    let mut unique = std::collections::HashSet::with_capacity(requested_rounds.len());
    for round in requested_rounds {
        if *round <= 0 {
            anyhow::bail!("round numbers must be positive");
        }
        if !unique.insert(*round) {
            anyhow::bail!("round {} was requested more than once", round);
        }
    }

    let policies = Policies {
        animation: AnimationPolicy::Keep,
        bootstrap: BootstrapPolicy::Full,
        metadata: MetadataPolicy::Absolute,
        spawn_groups: SpawnGroupsPolicy::Preserve,
        tickrate: 64.0,
        include_startup: true,
        sync_string_tables: true,
        align_startup: true,
        rebase_ticks: true,
    };
    let demo = map_demo(source)?;
    let index = DemoIndex::build(&demo)?;
    let all_rounds = rounds::parse_rounds(&demo)?;
    requested_rounds
        .iter()
        .map(|round| {
            let (start_tick, end_tick) = round_tick_window(&all_rounds, *round, tail_ticks)?;
            let plan = plan_trim(&index, start_tick, end_tick, policies)?;
            Ok(RoundTrimMetadata {
                round: *round,
                checkpoint_tick: plan.checkpoint_tick,
                logical_start_tick: plan.requested_start_tick,
                logical_end_tick: plan.requested_end_tick,
            })
        })
        .collect()
}

/// Builds parser-only checkpoint-backed demo windows. These windows preserve source tick
/// numbers and the network bootstrap required by the parser, but intentionally omit animation
/// and playback-only trailer data. They are an internal acceleration structure, not a user-facing
/// trimmed demo.
pub struct ParserWindowBuilder<'a> {
    demo: &'a [u8],
    index: DemoIndex,
    policies: Policies,
}

impl<'a> ParserWindowBuilder<'a> {
    pub fn new(demo: &'a [u8]) -> Result<Self> {
        Ok(Self {
            demo,
            index: DemoIndex::build(demo)?,
            policies: Policies {
                animation: AnimationPolicy::Keep,
                bootstrap: BootstrapPolicy::Full,
                metadata: MetadataPolicy::Absolute,
                spawn_groups: SpawnGroupsPolicy::Preserve,
                tickrate: 64.0,
                include_startup: true,
                sync_string_tables: true,
                align_startup: false,
                rebase_ticks: false,
            },
        })
    }

    pub fn source_bytes(&self) -> u64 {
        self.index.file_len
    }

    pub fn estimate_window_bytes(&self, start_tick: i32, end_tick: i32) -> Result<u64> {
        let plan = plan_trim(&self.index, start_tick, end_tick, self.policies)?;
        write::estimate_size(self.demo, &self.index, &plan, self.policies)
    }

    /// Materialize a short-lived parser window entirely in memory. User-requested trim output
    /// still uses the durable atomic file writer; this path exists only for parser scheduling.
    pub fn build_window(&self, start_tick: i32, end_tick: i32) -> Result<Vec<u8>> {
        let plan = plan_trim(&self.index, start_tick, end_tick, self.policies)?;
        write::write_trimmed_bytes(self.demo, &self.index, &plan, self.policies)
    }
}

#[cfg(test)]
mod metadata_repair_tests {
    use super::*;

    #[test]
    fn empty_metadata_request_does_not_open_the_source() {
        let missing = std::path::Path::new("this-source-does-not-exist.dem");
        assert!(inspect_round_trim_metadata(missing, &[], 256)
            .unwrap()
            .is_empty());
    }

    #[test]
    fn metadata_request_rejects_invalid_rounds_before_source_io() {
        let missing = std::path::Path::new("this-source-does-not-exist.dem");
        assert!(inspect_round_trim_metadata(missing, &[0], 256).is_err());
        assert!(inspect_round_trim_metadata(missing, &[2, 2], 256).is_err());
    }
}
