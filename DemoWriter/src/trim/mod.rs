//! Verified round trimming, clip inspection, metadata repair, and parser window building.

pub mod verify;

use crate::boundary::{BoundaryBuilder, PreparedBoundary};
use crate::frame::*;
use crate::index::DemoIndex;
use crate::plan::{
    plan_trim, AnimationPolicy, BootstrapPolicy, MetadataPolicy, Policies, SpawnGroupsPolicy,
};
use crate::rounds;
use crate::write;
use anyhow::{bail, Context, Result};
use memmap2::Mmap;
use rayon::prelude::*;
use std::collections::{BTreeSet, HashSet};
use std::fs::File;
use std::io::{BufRead, BufReader, Read};
use std::ops::Deref;
use std::path::{Path, PathBuf};

/// Full-round S2R export keeps `round_end + 450 - 3`, or 447 ticks, when no
/// authoritative `round_officially_ended` event is available. A canonical
/// round clip must cover that same fallback window so it can reproduce every
/// downstream S2R record without reopening the source demo.
pub const DEFAULT_TAIL_TICKS: i32 = 447;

/// On-disk format identifier stored alongside verified DEM assets. Increment this only when the
/// emitted clip contract changes in a way that requires consumers to distinguish old outputs.
pub const VERIFIED_TRIM_FORMAT_VERSION: i32 = 4;

pub enum DemoData {
    Mapped(Mmap),
    Decompressed(Vec<u8>),
}

impl Deref for DemoData {
    type Target = [u8];

    fn deref(&self) -> &Self::Target {
        match self {
            Self::Mapped(mapped) => mapped,
            Self::Decompressed(bytes) => bytes,
        }
    }
}

/// Read in large contiguous chunks even when several archives share a disk. The
/// first frame size is only an allocation hint, never a bound on stream length.
pub fn read_zstd_demo(file: File) -> std::io::Result<Vec<u8>> {
    let mut reader = BufReader::with_capacity(4 * 1024 * 1024, file);
    let mut bytes = Vec::new();
    if let Ok(Some(size)) = zstd::zstd_safe::get_frame_content_size(reader.fill_buf()?) {
        // Bound speculative allocation for untrusted headers. Leave room for
        // read_to_end's EOF probe without growing a full demo-sized buffer.
        let hint = size.min(512 * 1024 * 1024) as usize;
        let _ = bytes.try_reserve_exact(hint + 1);
    }
    zstd::stream::Decoder::with_buffer(reader)?.read_to_end(&mut bytes)?;
    Ok(bytes)
}

pub fn map_demo(path: &Path) -> Result<DemoData> {
    let lower = path.to_string_lossy().to_ascii_lowercase();
    if lower.ends_with(".dem.gz") || lower.ends_with(".gz") {
        let file =
            File::open(path).with_context(|| format!("could not open {}", path.display()))?;
        let mut decoder = flate2::read::GzDecoder::new(file);
        let mut bytes = Vec::new();
        decoder
            .read_to_end(&mut bytes)
            .with_context(|| format!("could not decompress {}", path.display()))?;
        return Ok(DemoData::Decompressed(bytes));
    }
    if lower.ends_with(".dem.zst") || lower.ends_with(".zst") {
        let file =
            File::open(path).with_context(|| format!("could not open {}", path.display()))?;
        let bytes = read_zstd_demo(file)
            .with_context(|| format!("could not decompress {}", path.display()))?;
        return Ok(DemoData::Decompressed(bytes));
    }
    let file = File::open(path).with_context(|| format!("could not open {}", path.display()))?;
    // SAFETY: the demo is read-only for the lifetime of the process; we never write to it.
    unsafe { Mmap::map(&file) }
        .map(DemoData::Mapped)
        .with_context(|| format!("could not map {}", path.display()))
}

/// Stable user-facing clip stem. Compression is transport, and `.dem` is the source format;
/// neither belongs in `match_r15.dem`. Dots that are part of the actual match name are retained.
pub fn source_demo_stem(path: &Path) -> Result<String> {
    let mut name = path
        .file_name()
        .and_then(|name| name.to_str())
        .ok_or_else(|| anyhow::anyhow!("source demo has no usable file name"))?
        .to_string();

    for suffix in [".gz", ".zst"] {
        if name.to_ascii_lowercase().ends_with(suffix) {
            name.truncate(name.len() - suffix.len());
            break;
        }
    }
    if name.to_ascii_lowercase().ends_with(".dem") {
        name.truncate(name.len() - ".dem".len());
    }

    if name.is_empty() {
        bail!("source demo has no usable file stem");
    }
    Ok(name)
}

pub fn round_tick_window(
    all: &[rounds::Round],
    number: i32,
    tail_ticks: i32,
    skip_buy_time: bool,
) -> Result<(i32, i32)> {
    let round = all
        .iter()
        .find(|round| round.round == number)
        .ok_or_else(|| {
            anyhow::anyhow!(
                "round {number} not found; demo has rounds {}-{}",
                all.first().map(|round| round.round).unwrap_or(0),
                all.last().map(|round| round.round).unwrap_or(0)
            )
        })?;
    let next_start = round.next_start_tick.or_else(|| {
        all.iter()
            .filter(|candidate| candidate.start_tick > round.start_tick)
            .map(|candidate| candidate.start_tick)
            .min()
    });
    // A score change/round_end declares the winner; players can still move, fire and
    // trigger effects afterward. Preserve that entire interval until the next respawn.
    let end = next_start
        .map(|next| next.saturating_sub(1))
        .unwrap_or_else(|| {
            round
                .officially_ended
                .unwrap_or(round.end_tick.saturating_add(tail_ticks))
        });
    let start = if skip_buy_time {
        round.freeze_end.max(round.start_tick)
    } else {
        round.start_tick
    };
    Ok((start, end))
}

#[derive(Debug, Clone)]
pub struct VerifiedRoundTrimRequest {
    pub round: i32,
    pub destination: PathBuf,
}

#[derive(Debug, Clone, Copy)]
pub struct VerifiedTrimOptions {
    pub force: bool,
    pub parse_check: bool,
    pub tail_ticks: i32,
    pub skip_buy_time: bool,
    pub sync_output: bool,
}

impl Default for VerifiedTrimOptions {
    fn default() -> Self {
        Self {
            force: false,
            parse_check: true,
            tail_ticks: DEFAULT_TAIL_TICKS,
            skip_buy_time: true,
            sync_output: true,
        }
    }
}

#[derive(Debug, Clone)]
pub struct VerifiedRoundTrimOutcome {
    pub round: i32,
    pub destination: PathBuf,
    pub output_bytes: u64,
    pub checksum: String,
    pub checkpoint_tick: i32,
    pub logical_start_tick: i32,
    pub logical_end_tick: i32,
    pub file_info_offset: u32,
    pub spawn_groups_offset: u32,
    pub playback_ticks: i32,
    pub playback_frames: i32,
    pub playback_time: f32,
}

pub(crate) fn canonical_trim_policies() -> Policies {
    Policies {
        animation: AnimationPolicy::Drop,
        bootstrap: BootstrapPolicy::Full,
        metadata: MetadataPolicy::Absolute,
        spawn_groups: SpawnGroupsPolicy::Preserve,
        tickrate: 64.0,
        include_startup: true,
        sync_string_tables: true,
        align_startup: true,
        rebase_ticks: true,
    }
}

pub(crate) fn needed_checkpoints_for_windows(
    index: &DemoIndex,
    windows: &[(i32, i32)],
) -> BTreeSet<usize> {
    let mut needed = BTreeSet::new();
    for &(start_tick, _) in windows {
        let checkpoint_frame = index
            .checkpoint_at_or_before(start_tick.saturating_sub(1))
            .or_else(|| index.checkpoint_at_or_before(start_tick));
        if let Some(frame_idx) = checkpoint_frame {
            if index.frames[frame_idx].tick() < start_tick {
                needed.insert(frame_idx);
            }
        }
    }
    needed
}

#[allow(dead_code)]
pub(crate) fn write_verified_prepared(
    demo: &[u8],
    index: &DemoIndex,
    prepared: &PreparedBoundary,
    policies: Policies,
    round: i32,
    destination: &Path,
    options: VerifiedTrimOptions,
) -> Result<VerifiedRoundTrimOutcome> {
    write_verified_prepared_with_options(
        demo,
        index,
        prepared,
        policies,
        round,
        destination,
        options,
        None,
        None,
    )
}

#[allow(dead_code)]
pub(crate) fn write_verified_prepared_with_anim(
    demo: &[u8],
    index: &DemoIndex,
    prepared: &PreparedBoundary,
    policies: Policies,
    round: i32,
    destination: &Path,
    options: VerifiedTrimOptions,
    packed_anim: Option<&write::PrePackedAnimFrames>,
) -> Result<VerifiedRoundTrimOutcome> {
    write_verified_prepared_with_options(
        demo,
        index,
        prepared,
        policies,
        round,
        destination,
        options,
        None,
        packed_anim,
    )
}

#[allow(clippy::too_many_arguments)]
pub(crate) fn write_verified_prepared_with_options(
    demo: &[u8],
    index: &DemoIndex,
    prepared: &PreparedBoundary,
    policies: Policies,
    round: i32,
    destination: &Path,
    options: VerifiedTrimOptions,
    upgrader: Option<&crate::upgrader::UpgraderContext>,
    packed_anim: Option<&write::PrePackedAnimFrames>,
) -> Result<VerifiedRoundTrimOutcome> {
    if destination.exists() && !options.force {
        bail!(
            "{} already exists (enable force to overwrite)",
            destination.display()
        );
    }
    let (mut bytes, mut summary) =
        write::write_prepared_bytes_with_anim(demo, index, prepared, policies, packed_anim)?;
    let did_upgrade = if let Some(ctx) = upgrader {
        let (next_bytes, upgraded) = crate::upgrader::upgrade_clip_bytes(bytes, ctx)?;
        bytes = next_bytes;
        if upgraded {
            summary.output_bytes = bytes.len() as u64;
        }
        upgraded
    } else {
        false
    };
    let checkpoint_tick = prepared.checkpoint_tick();
    let expected_checkpoint_tick = checkpoint_tick - policies.tick_shift(checkpoint_tick);
    let checked = verify::verify_and_publish_bytes(
        &bytes,
        (!did_upgrade).then_some(expected_checkpoint_tick),
        options.parse_check,
        destination,
        options.force,
        options.sync_output,
    )?;
    let plan = prepared.plan();
    Ok(VerifiedRoundTrimOutcome {
        round,
        destination: destination.to_path_buf(),
        output_bytes: summary.output_bytes,
        checksum: checked.checksum,
        checkpoint_tick,
        logical_start_tick: plan.requested_start_tick,
        logical_end_tick: plan.requested_end_tick,
        file_info_offset: checked.index.header_file_info_offset,
        spawn_groups_offset: checked.index.header_spawn_groups_offset,
        playback_ticks: summary.playback_ticks,
        playback_frames: summary.playback_frames,
        playback_time: summary.playback_time,
    })
}

/// Writes, structurally verifies, reparses, hashes, and only then publishes every requested
/// round clip. The source is mapped/decompressed and parsed once for the entire batch.
pub fn trim_rounds_verified(
    source: &Path,
    requests: &[VerifiedRoundTrimRequest],
    options: VerifiedTrimOptions,
) -> Result<Vec<VerifiedRoundTrimOutcome>> {
    trim_rounds_verified_with_bytes(source, requests, options, None)
}

/// Reuse the import pipeline's immutable decompressed source. This changes only loading;
/// planning, atomic publication, hashing and reparsing checks are identical to the file API.
pub fn trim_rounds_verified_with_bytes(
    source: &Path,
    requests: &[VerifiedRoundTrimRequest],
    options: VerifiedTrimOptions,
    source_bytes: Option<&[u8]>,
) -> Result<Vec<VerifiedRoundTrimOutcome>> {
    trim_rounds_verified_with_source_data(source, requests, options, source_bytes, None)
}

/// Reuse round events from the source's collection-discovery pass. The same round resolver
/// and all clip verification still run; only the redundant source entity decode is avoided.
pub fn trim_rounds_verified_with_source_data(
    source: &Path,
    requests: &[VerifiedRoundTrimRequest],
    options: VerifiedTrimOptions,
    source_bytes: Option<&[u8]>,
    round_events: Option<&[parser::second_pass::game_events::GameEvent]>,
) -> Result<Vec<VerifiedRoundTrimOutcome>> {
    trim_rounds_verified_with_source_data_and_upgrader(
        source,
        requests,
        options,
        source_bytes,
        round_events,
        None,
        None,
    )
}

/// Reuse round events and optionally fuse in-memory AG2 upgrading before clip verification and
/// publication, avoiding post-trim disk re-reads and re-hashes. Optional `round_parse_checks`
/// overrides `options.parse_check` per request index.
pub fn trim_rounds_verified_with_source_data_and_upgrader(
    source: &Path,
    requests: &[VerifiedRoundTrimRequest],
    options: VerifiedTrimOptions,
    source_bytes: Option<&[u8]>,
    round_events: Option<&[parser::second_pass::game_events::GameEvent]>,
    upgrader: Option<&crate::upgrader::UpgraderContext>,
    round_parse_checks: Option<&[bool]>,
) -> Result<Vec<VerifiedRoundTrimOutcome>> {
    if requests.is_empty() {
        return Ok(Vec::new());
    }

    let mut seen_rounds = HashSet::with_capacity(requests.len());
    let mut seen_destinations = HashSet::with_capacity(requests.len());
    for request in requests {
        if request.round <= 0 {
            bail!("round numbers must be positive");
        }
        if !seen_rounds.insert(request.round) {
            bail!("round {} was requested more than once", request.round);
        }
        if !seen_destinations.insert(request.destination.clone()) {
            bail!(
                "destination {} was requested more than once",
                request.destination.display()
            );
        }
        if request.destination == source {
            bail!("destination is the same file as the source");
        }
        if request.destination.exists() && !options.force {
            bail!(
                "{} already exists (enable force to overwrite)",
                request.destination.display()
            );
        }
    }

    let policies = canonical_trim_policies();
    let loaded;
    let demo = match source_bytes {
        Some(bytes) => bytes,
        None => {
            loaded = map_demo(source)?;
            &loaded
        }
    };
    let (all_rounds, index, schema) = match round_events {
        Some(events) => (
            rounds::build_rounds(events)?,
            DemoIndex::build(demo)?,
            BoundaryBuilder::new_schema_only(demo)?,
        ),
        None => {
            let (rounds_res, index_and_schema_res) = rayon::join(
                || rounds::parse_rounds(demo),
                || -> Result<(DemoIndex, BoundaryBuilder)> {
                    Ok((
                        DemoIndex::build(demo)?,
                        BoundaryBuilder::new_schema_only(demo)?,
                    ))
                },
            );
            let (index, schema) = index_and_schema_res?;
            (rounds_res?, index, schema)
        }
    };
    let windows: Vec<(i32, i32)> = requests
        .iter()
        .map(|request| {
            round_tick_window(
                &all_rounds,
                request.round,
                options.tail_ticks,
                options.skip_buy_time,
            )
        })
        .collect::<Result<Vec<_>>>()?;
    let needed = needed_checkpoints_for_windows(&index, &windows);
    let boundary =
        BoundaryBuilder::new_for_checkpoints_with_schema(schema, demo, &index, Some(&needed))?;
    let packed_anim = (requests.len() >= 2)
        .then(|| write::PrePackedAnimFrames::build(demo, &index, policies))
        .flatten();

    let parallel = rayon::current_thread_index().is_some();
    let files = if parallel { requests.len().min(rayon::current_num_threads()) } else { 1 };
    let upgrader = upgrader.map(|ctx| ctx.for_concurrent_files(files));
    let write_request =
        |(req_idx, (request, &(start_tick, end_tick))): (
            usize,
            (&VerifiedRoundTrimRequest, &(i32, i32)),
        )| {
            let prepared = boundary.prepare_direct(demo, &index, start_tick, end_tick, policies)?;
            let mut round_options = options;
            if let Some(override_pc) = round_parse_checks.and_then(|s| s.get(req_idx).copied()) {
                round_options.parse_check = override_pc;
            }
            write_verified_prepared_with_options(
                demo,
                &index,
                &prepared,
                policies,
                request.round,
                &request.destination,
                round_options,
                upgrader.as_ref(),
                packed_anim.as_ref(),
            )
        };
    // Integrated imports already run inside a bounded trim pool. Let its idle workers help
    // with a source containing many rounds; nested Rayon work reuses that same pool. The
    // standalone API keeps serial clip publication rather than creating an unbounded pool.
    if parallel {
        requests
            .par_iter()
            .zip(windows.par_iter())
            .enumerate()
            .map(write_request)
            .collect()
    } else {
        requests
            .iter()
            .zip(windows.iter())
            .enumerate()
            .map(write_request)
            .collect()
    }
}

#[derive(Debug, Clone)]
pub struct VerifiedClipInspection {
    pub path: PathBuf,
    pub output_bytes: u64,
    pub checksum: String,
    pub first_full_packet_tick: i32,
    pub last_packet_tick: i32,
}

/// Validate and hash an already-published clip without rewriting it. This is the migration seam
/// for legacy clips: only files that still satisfy the writer's structural and parser checks may
/// be registered as complete DEM assets.
pub fn inspect_verified_clip(path: &Path, parse_check: bool) -> Result<VerifiedClipInspection> {
    let mapped = map_demo(path)?;
    let checked = verify::verify_clip_bytes(&mapped, None, parse_check)
        .with_context(|| format!("clip verification failed for {}", path.display()))?;
    let first_full_packet_tick = checked
        .first_full_tick
        .ok_or_else(|| anyhow::anyhow!("{} has no DEM_FullPacket", path.display()))?;
    let last_packet_tick = checked
        .index
        .frames
        .iter()
        .filter(|f| f.cmd == CMD_PACKET || f.cmd == CMD_FULL_PACKET)
        .map(|f| f.tick())
        .max()
        .unwrap_or(first_full_packet_tick);
    Ok(VerifiedClipInspection {
        path: path.to_path_buf(),
        output_bytes: mapped.len() as u64,
        checksum: checked.checksum,
        first_full_packet_tick,
        last_packet_tick,
    })
}

/// Source-timeline identity of a requested round window.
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

/// Repair legacy metadata from the bytes actually retained, never from today's trim
/// policy. A previous writer may have used a shorter tail or a different checkpoint.
pub fn inspect_existing_round_clips(
    source: &Path,
    clips: &[(i32, PathBuf)],
) -> Result<Vec<RoundTrimMetadata>> {
    let source_data = map_demo(source)?;
    let source_index = DemoIndex::build(&source_data)?;
    let rounds = rounds::parse_rounds(&source_data)?;
    clips
        .iter()
        .map(|(number, path)| {
            let clip = map_demo(path)?;
            let clip_index = DemoIndex::build(&clip)?;
            let checkpoint = &clip_index.frames[*clip_index
                .full_packets
                .first()
                .context("legacy clip has no checkpoint")?];
            let matches = source_index
                .full_packets
                .iter()
                .map(|i| &source_index.frames[*i])
                .filter(|frame| {
                    frame.compressed == checkpoint.compressed
                        && frame.payload(&source_data) == checkpoint.payload(&clip)
                })
                .collect::<Vec<_>>();
            if matches.len() != 1 {
                anyhow::bail!("{} has no unique source checkpoint", path.display());
            }
            let source_checkpoint = matches[0];
            let shift = source_checkpoint
                .tick()
                .checked_sub(checkpoint.tick())
                .context("tick shift overflow")?;
            let last = &clip_index.frames[clip_index
                .last_packet
                .context("legacy clip has no final packet")?];
            let source_end = last
                .tick()
                .checked_add(shift)
                .context("end tick overflow")?;
            if !source_index.frames[source_checkpoint.index..]
                .iter()
                .any(|frame| {
                    frame.cmd == CMD_PACKET
                        && frame.tick() == source_end
                        && frame.compressed == last.compressed
                        && frame.payload(&source_data) == last.payload(&clip)
                })
            {
                anyhow::bail!(
                    "{} final packet does not match its source timeline",
                    path.display()
                );
            }
            let round = rounds
                .iter()
                .find(|r| r.round == *number)
                .context("legacy round not found")?;
            Ok(RoundTrimMetadata {
                round: *number,
                checkpoint_tick: source_checkpoint.tick(),
                logical_start_tick: round.start_tick.max(source_checkpoint.tick()),
                logical_end_tick: source_end,
            })
        })
        .collect()
}

pub fn inspect_round_trim_metadata(
    source: &Path,
    requested_rounds: &[i32],
    tail_ticks: i32,
) -> Result<Vec<RoundTrimMetadata>> {
    if requested_rounds.is_empty() {
        return Ok(Vec::new());
    }
    let mut unique = HashSet::with_capacity(requested_rounds.len());
    for round in requested_rounds {
        if *round <= 0 {
            anyhow::bail!("round numbers must be positive");
        }
        if !unique.insert(*round) {
            anyhow::bail!("round {} was requested more than once", round);
        }
    }

    let policies = canonical_trim_policies();
    let demo = map_demo(source)?;
    let index = DemoIndex::build(&demo)?;
    let all_rounds = rounds::parse_rounds(&demo)?;
    requested_rounds
        .iter()
        .map(|round| {
            let (start_tick, end_tick) = round_tick_window(&all_rounds, *round, tail_ticks, false)?;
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
                animation: AnimationPolicy::Drop,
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
    fn zstd_size_hint_does_not_truncate_concatenated_frames_or_hide_errors() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("match.dem.zst");
        let mut frames = zstd::bulk::compress(b"first", 1).unwrap();
        frames.extend(zstd::stream::encode_all(&b"second"[..], 1).unwrap());
        std::fs::write(&path, &frames).unwrap();
        assert_eq!(&*map_demo(&path).unwrap(), b"firstsecond");
        frames.pop();
        std::fs::write(&path, &frames).unwrap();
        assert!(map_demo(&path).is_err());
    }

    #[test]
    fn empty_metadata_request_does_not_open_the_source() {
        let missing = Path::new("this-source-does-not-exist.dem");
        assert!(inspect_round_trim_metadata(missing, &[], 256)
            .unwrap()
            .is_empty());
    }

    #[test]
    fn metadata_request_rejects_invalid_rounds_before_source_io() {
        let missing = Path::new("this-source-does-not-exist.dem");
        assert!(inspect_round_trim_metadata(missing, &[0], 256).is_err());
        assert!(inspect_round_trim_metadata(missing, &[2, 2], 256).is_err());
    }
}

#[cfg(test)]
mod batch_trim_tests {
    use super::*;

    fn round(
        number: i32,
        start_tick: i32,
        end_tick: i32,
        officially_ended: Option<i32>,
    ) -> rounds::Round {
        rounds::Round {
            round: number,
            start_tick,
            freeze_end: start_tick,
            end_tick,
            next_start_tick: None,
            officially_ended,
            winner: String::new(),
            win_reason: String::new(),
        }
    }

    #[test]
    fn round_window_never_overlaps_the_next_round() {
        let rounds = vec![round(1, 100, 190, Some(250)), round(2, 220, 320, Some(330))];

        assert_eq!(
            round_tick_window(&rounds, 1, DEFAULT_TAIL_TICKS, true).unwrap(),
            (100, 219)
        );
    }

    #[test]
    fn round_window_preserves_gameplay_after_early_official_end() {
        let rounds = vec![round(1, 100, 190, Some(200)), round(2, 900, 1000, None)];
        assert_eq!(
            round_tick_window(&rounds, 1, DEFAULT_TAIL_TICKS, true).unwrap(),
            (100, 899)
        );
    }

    #[test]
    fn incomplete_next_round_still_limits_the_clip() {
        let mut first = round(1, 100, 190, Some(200));
        first.next_start_tick = Some(300);
        assert_eq!(
            round_tick_window(&[first], 1, DEFAULT_TAIL_TICKS, true).unwrap(),
            (100, 299)
        );
    }

    #[test]
    fn buy_time_option_changes_start_without_shortening_post_win_gameplay() {
        let mut first = round(1, 100, 400, Some(410));
        first.freeze_end = 200;
        let rounds = vec![first, round(2, 600, 800, None)];
        assert!(VerifiedTrimOptions::default().skip_buy_time);
        assert_eq!(
            round_tick_window(&rounds, 1, DEFAULT_TAIL_TICKS, true).unwrap(),
            (200, 599)
        );
        assert_eq!(
            round_tick_window(&rounds, 1, DEFAULT_TAIL_TICKS, false).unwrap(),
            (100, 599)
        );
    }

    #[test]
    fn default_round_tail_matches_full_round_s2r_window() {
        let rounds = vec![round(1, 100, 190, None)];

        assert_eq!(DEFAULT_TAIL_TICKS, 450 - 3);
        assert_eq!(
            VerifiedTrimOptions::default().tail_ticks,
            DEFAULT_TAIL_TICKS
        );
        assert_eq!(
            round_tick_window(&rounds, 1, DEFAULT_TAIL_TICKS, true).unwrap(),
            (100, 637)
        );
        assert_eq!(VERIFIED_TRIM_FORMAT_VERSION, 4);
    }

    #[test]
    fn compressed_transport_suffixes_do_not_leak_into_clip_names() {
        assert_eq!(
            source_demo_stem(Path::new("C:/captures/match.one.dem.gz")).unwrap(),
            "match.one"
        );
        assert_eq!(
            source_demo_stem(Path::new("C:/captures/match.one.dem.zst")).unwrap(),
            "match.one"
        );
        assert_eq!(
            source_demo_stem(Path::new("C:/captures/match.one.dem")).unwrap(),
            "match.one"
        );
    }
}
