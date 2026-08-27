// demo-writer — cut one round, or a contiguous range of rounds, out of a CS2 demo.
//
// Validity is claimed in layers, and they are not the same claim:
//   structural (this tool's own verifier) < parser-valid (this repo's parser) < playback.
// Nothing here can promise the last one; only CS2 can.

mod bitwriter;
mod frame;
mod index;
mod plan;
mod props;
mod retarget;
mod rounds;
mod serverinfo;
mod write;

use anyhow::{bail, Context, Result};
use clap::{Args, Parser as ClapParser, Subcommand, ValueEnum};
use frame::*;
use index::DemoIndex;
use memmap2::Mmap;
use plan::*;
use std::fs::File;
use std::io::Read;
use std::ops::Deref;
use std::path::{Path, PathBuf};
use std::time::Instant;

#[derive(ClapParser)]
#[command(name = "demo-writer", version, about, long_about = None)]
struct Cli {
    #[command(subcommand)]
    command: Command,
}

#[derive(Subcommand)]
enum Command {
    /// Frame census and structural check of a demo.
    Inspect {
        demo: PathBuf,
        /// Also list every checkpoint tick.
        #[arg(long)]
        checkpoints: bool,
    },
    /// List rounds. Requires a full parse of the demo, which is the slow part.
    Rounds { demo: PathBuf },
    /// Structural verification only — usable on a source demo or on our own output.
    Verify { demo: PathBuf },
    /// Show the demo's svc_ServerInfo — the message CS2's version gate reads.
    Serverinfo { demo: PathBuf },
    /// Experimental: point a demo at a different map.
    Retarget {
        demo: PathBuf,
        #[arg(long)]
        map: String,
        /// Replacement world name for the old map's prefab spawn groups (skybox). Dropped
        /// when not given.
        #[arg(long)]
        sky: Option<String>,
        /// Workshop published file id, for pointing the demo at a workshop copy.
        #[arg(long)]
        addon: Option<String>,
        /// Keep the old map's resource manifests instead of clearing them.
        #[arg(long)]
        keep_manifests: bool,
        #[arg(long, short)]
        output: PathBuf,
        #[arg(long)]
        force: bool,
    },
    /// Decode and re-encode every inner packet stream, checking the bytes come back
    /// identical. Proves the bit writer before it is trusted with an edit.
    Roundtrip {
        demo: PathBuf,
        /// Stop after this many packet frames.
        #[arg(long, default_value_t = 2000)]
        limit: usize,
    },
    /// Dump the string tables carried by a DEM_FullPacket.
    Tables {
        demo: PathBuf,
        /// Checkpoint tick; defaults to the first full packet.
        #[arg(long)]
        tick: Option<i32>,
        /// Report whether this class id appears in instancebaseline.
        #[arg(long)]
        class: Option<String>,
    },
    /// Sample player properties at one tick, for comparing a clip against its source.
    Props {
        demo: PathBuf,
        #[arg(long)]
        tick: i32,
        /// Comma-separated property names; defaults to a small fidelity set.
        #[arg(long)]
        props: Option<String>,
        /// Use the parser's single-threaded path.
        #[arg(long)]
        single_threaded: bool,
    },
    /// Write a trimmed demo.
    Trim(TrimArgs),
}

#[derive(Args)]
struct TrimArgs {
    demo: PathBuf,
    /// Single round number, as reported by `rounds`.
    #[arg(long, group = "selection")]
    round: Option<i32>,
    /// Inclusive round range, e.g. 12-14.
    #[arg(long, group = "selection")]
    rounds: Option<String>,
    /// Separate round clips to emit in one process, e.g. 3,7,12. Round boundaries are resolved
    /// with one full parse of the source instead of reparsing it once per output.
    #[arg(long, group = "selection", requires = "output_directory")]
    round_list: Option<String>,
    /// Raw tick range, e.g. 45000-51000. Skips the full parse; expert/debug option.
    #[arg(long, group = "selection")]
    ticks: Option<String>,
    #[arg(long, short)]
    output: Option<PathBuf>,
    /// Destination for --round-list clips. Files retain the standard <source>_r<N>.dem names.
    #[arg(long, requires = "round_list", conflicts_with = "output")]
    output_directory: Option<PathBuf>,
    /// Ticks to keep after round_end when round_officially_ended is unavailable.
    #[arg(long, default_value_t = DEFAULT_TAIL_TICKS)]
    tail_ticks: i32,
    #[arg(long, value_enum, default_value_t = AnimationArg::Keep)]
    animation: AnimationArg,
    #[arg(long, value_enum, default_value_t = BootstrapArg::Full)]
    bootstrap: BootstrapArg,
    #[arg(long = "metadata-policy", value_enum, default_value_t = MetadataArg::Absolute)]
    metadata_policy: MetadataArg,
    #[arg(long = "spawn-groups", value_enum, default_value_t = SpawnGroupsArg::Preserve)]
    spawn_groups: SpawnGroupsArg,
    #[arg(long, default_value_t = 64.0)]
    tickrate: f32,
    /// Omit the demo's opening gameplay burst. CS2 will not finish loading without it —
    /// for experiments only.
    #[arg(long)]
    no_startup: bool,
    /// Do not re-emit the checkpoint's string tables. CS2 fails on GetClassBaseline
    /// without them — for experiments only.
    #[arg(long)]
    no_string_table_sync: bool,
    /// Leave the startup burst at its original tick. Playback then begins with a long
    /// stretch of dead air — for experiments only.
    #[arg(long)]
    no_align_startup: bool,
    /// Keep the source's absolute tick numbering instead of rebasing the clip to tick 1.
    /// The clip then reports the full match length as its duration.
    #[arg(long)]
    no_rebase: bool,
    /// Plan and report without writing anything.
    #[arg(long)]
    dry_run: bool,
    /// Overwrite an existing destination.
    #[arg(long)]
    force: bool,
    /// Skip the reparse of the output with this repository's parser.
    #[arg(long)]
    no_parse_check: bool,
    /// Write the trim report as JSON.
    #[arg(long)]
    json_report: Option<PathBuf>,
    /// Write one <source>_r<N>.json report per --round-list clip in this directory.
    #[arg(long, requires = "round_list", conflicts_with = "json_report")]
    json_report_directory: Option<PathBuf>,
}

#[derive(Copy, Clone, PartialEq, Eq, ValueEnum)]
enum AnimationArg {
    Keep,
    BodyOnly,
    Drop,
}
#[derive(Copy, Clone, PartialEq, Eq, ValueEnum)]
enum BootstrapArg {
    Full,
    Required,
}
#[derive(Copy, Clone, PartialEq, Eq, ValueEnum)]
enum MetadataArg {
    Absolute,
    Window,
}
#[derive(Copy, Clone, PartialEq, Eq, ValueEnum)]
enum SpawnGroupsArg {
    Preserve,
    Empty,
    Omit,
}

enum DemoData {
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

fn map_demo(path: &Path) -> Result<DemoData> {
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
        let mut decoder = zstd::stream::Decoder::new(file)
            .with_context(|| format!("could not open zstd stream {}", path.display()))?;
        let mut bytes = Vec::new();
        decoder
            .read_to_end(&mut bytes)
            .with_context(|| format!("could not decompress {}", path.display()))?;
        return Ok(DemoData::Decompressed(bytes));
    }
    let file = File::open(path).with_context(|| format!("could not open {}", path.display()))?;
    // SAFETY: the demo is read-only for the lifetime of the process; we never write to it.
    unsafe { Mmap::map(&file) }
        .map(DemoData::Mapped)
        .with_context(|| format!("could not map {}", path.display()))
}

fn human(bytes: u64) -> String {
    const UNITS: [&str; 4] = ["B", "KB", "MB", "GB"];
    let mut value = bytes as f64;
    let mut unit = 0;
    while value >= 1000.0 && unit < UNITS.len() - 1 {
        value /= 1000.0;
        unit += 1;
    }
    if unit == 0 {
        format!("{bytes} B")
    } else {
        format!("{value:.1} {}", UNITS[unit])
    }
}

fn cmd_inspect(path: &Path, show_checkpoints: bool) -> Result<()> {
    let demo = map_demo(path)?;
    let started = Instant::now();
    let index = DemoIndex::build(&demo)?;

    println!("file    {}", path.display());
    println!(
        "size    {} ({} bytes)   frames {}   scan {:.2}s",
        human(index.file_len),
        index.file_len,
        index.frames.len(),
        started.elapsed().as_secs_f64()
    );
    println!("ticks   last tick {}", index.last_tick());
    println!();

    println!(
        "{:<24} {:<5} {:>8} {:>15} {:>10} {:>10}",
        "command", "group", "frames", "payload bytes", "tick min", "tick max"
    );
    for row in index.census() {
        println!(
            "{:<24} {:<5} {:>8} {:>15} {:>10} {:>10}",
            cmd_name(row.cmd),
            row.group,
            row.frames,
            row.payload_bytes,
            row.tick_min.unwrap_or(0),
            row.tick_max.unwrap_or(0),
        );
    }
    println!();

    let init_end = index.first_gameplay.unwrap_or(0);
    let init_bytes: u64 = index.frames[..init_end].iter().map(|f| f.total_len()).sum();
    println!(
        "init region       {} frames, {} (ends at frame {})",
        init_end,
        human(init_bytes),
        init_end
    );
    let tail = index.tail_block();
    println!(
        "tick-final block  {} frames, {}",
        tail.len(),
        human(index.tail_block_bytes())
    );
    println!(
        "checkpoints       {} (first tick {}, last tick {})",
        index.full_packets.len(),
        index
            .full_packets
            .first()
            .map(|i| index.frames[*i].tick())
            .unwrap_or(-1),
        index
            .full_packets
            .last()
            .map(|i| index.frames[*i].tick())
            .unwrap_or(-1),
    );
    if index.full_packets.len() > 1 {
        let ticks: Vec<i32> = index
            .full_packets
            .iter()
            .map(|i| index.frames[*i].tick())
            .collect();
        let intervals: Vec<i32> = ticks.windows(2).map(|w| w[1] - w[0]).collect();
        let min = intervals.iter().min().copied().unwrap_or(0);
        let max = intervals.iter().max().copied().unwrap_or(0);
        println!(
            "checkpoint gap    {}",
            if min == max {
                format!("{min} ticks, uniform")
            } else {
                format!("{min}..{max} ticks, irregular")
            }
        );
    }
    if show_checkpoints {
        let ticks: Vec<String> = index
            .full_packets
            .iter()
            .map(|i| index.frames[*i].tick().to_string())
            .collect();
        println!("checkpoint ticks  {}", ticks.join(", "));
    }
    println!();

    print_checks(&index);
    Ok(())
}

fn print_checks(index: &DemoIndex) -> bool {
    let checks = index.structural_report();
    let mut all_passed = true;
    println!("structural checks");
    for check in &checks {
        println!(
            "  [{}] {:<52} {}",
            if check.passed { "ok" } else { "FAIL" },
            check.name,
            check.detail
        );
        all_passed &= check.passed;
    }
    all_passed
}

fn cmd_verify(path: &Path) -> Result<()> {
    let demo = map_demo(path)?;
    let index = DemoIndex::build(&demo)?;
    println!("file  {}", path.display());
    println!("size  {} ({} bytes)", human(index.file_len), index.file_len);
    println!();
    if !print_checks(&index) {
        bail!("structural verification failed");
    }
    println!("\nstructurally valid");
    Ok(())
}

fn cmd_rounds(path: &Path) -> Result<()> {
    let demo = map_demo(path)?;
    let started = Instant::now();
    let rounds = rounds::parse_rounds(&demo)?;
    println!(
        "parsed {} rounds in {:.1}s\n",
        rounds.len(),
        started.elapsed().as_secs_f64()
    );
    println!(
        "{:>5} {:>10} {:>11} {:>10} {:>12}  {:<4} {}",
        "round", "start", "freeze end", "end", "officially", "win", "reason"
    );
    for round in &rounds {
        println!(
            "{:>5} {:>10} {:>11} {:>10} {:>12}  {:<4} {}",
            round.round,
            round.start_tick,
            round.freeze_end,
            round.end_tick,
            round
                .officially_ended
                .map(|t| t.to_string())
                .unwrap_or_else(|| "-".to_string()),
            round.winner,
            round.win_reason,
        );
    }
    Ok(())
}

fn cmd_retarget(
    path: &Path,
    map: &str,
    sky: Option<&str>,
    addon: Option<&str>,
    keep_manifests: bool,
    output: &Path,
    force: bool,
) -> Result<()> {
    if output.exists() && !force {
        bail!("{} already exists (pass --force)", output.display());
    }
    let demo = map_demo(path)?;
    let index = DemoIndex::build(&demo)?;
    let options = retarget::RetargetOptions {
        map,
        sky,
        addon,
        keep_manifests,
    };
    let report = retarget::retarget(&demo, &index, &options, output)?;
    println!("source              {}", path.display());
    println!("target map          {map}");
    println!("sky spawn group     {}", sky.unwrap_or("dropped"));
    println!("workshop addon      {}", addon.unwrap_or("none"));
    println!(
        "manifests           {}",
        if keep_manifests { "kept" } else { "cleared" }
    );
    println!("FileHeader patched  {}", report.file_header_patched);
    println!("svc_ServerInfo      {} patched", report.server_info_patched);
    println!(
        "spawn groups        {} patched, {} dropped",
        report.spawn_groups_patched, report.spawn_groups_dropped
    );
    println!(
        "signon states       {} patched",
        report.signon_states_patched
    );
    println!("packets rewritten   {}", report.packets_rewritten);
    println!(
        "output              {} ({})",
        output.display(),
        human(report.output_bytes)
    );

    let written = map_demo(output)?;
    let out_index = DemoIndex::build(&written).context("output is not frame-aligned")?;
    println!();
    if !print_checks(&out_index) {
        bail!("structural verification failed");
    }
    Ok(())
}

fn cmd_roundtrip(path: &Path, limit: usize) -> Result<()> {
    use prost::Message;
    let demo = map_demo(path)?;
    let index = DemoIndex::build(&demo)?;
    let mut checked = 0usize;
    let mut identical = 0usize;
    let mut mismatched: Vec<(usize, usize, usize)> = Vec::new();
    let mut messages_seen = 0usize;

    for frame in &index.frames {
        if checked >= limit {
            break;
        }
        if frame.cmd != CMD_SIGNON_PACKET && frame.cmd != CMD_PACKET {
            continue;
        }
        let raw = frame.payload(&demo);
        let decoded = if frame.compressed {
            match snap::raw::Decoder::new().decompress_vec(raw) {
                Ok(b) => b,
                Err(_) => continue,
            }
        } else {
            raw.to_vec()
        };
        let packet = match csgoproto::CDemoPacket::decode(&decoded[..]) {
            Ok(p) => p,
            Err(_) => continue,
        };
        let Some(data) = packet.data else { continue };
        let messages = bitwriter::read_messages(&data)?;
        messages_seen += messages.len();
        let (reencoded, bits) = bitwriter::write_messages_with_bits(&messages);
        checked += 1;
        if bitwriter::streams_match(&data, &reencoded, bits) {
            identical += 1;
        } else if mismatched.len() < 5 {
            if mismatched.is_empty() {
                let first_diff = data
                    .iter()
                    .zip(&reencoded)
                    .position(|(a, b)| a != b)
                    .unwrap_or(0);
                println!("first mismatching packet: frame {}", frame.index);
                println!(
                    "  messages: {:?}",
                    messages
                        .iter()
                        .map(|m| (m.msg_type, m.payload.len()))
                        .take(8)
                        .collect::<Vec<_>>()
                );
                println!("  first differing byte at {first_diff}");
                let lo = first_diff.saturating_sub(4);
                let hi = (first_diff + 8).min(data.len());
                println!("  original  {:02x?}", &data[lo..hi.min(data.len())]);
                println!(
                    "  re-encoded {:02x?}",
                    &reencoded[lo..hi.min(reencoded.len())]
                );
            }
            mismatched.push((frame.index, data.len(), reencoded.len()));
        }
    }

    println!("packets checked   {checked}");
    println!("messages decoded  {messages_seen}");
    println!("byte-identical    {identical}");
    if identical == checked {
        println!("\nbit writer round-trips every packet exactly");
    } else {
        println!("mismatches (frame, original len, re-encoded len):");
        for (frame, a, b) in &mismatched {
            println!("  frame {frame}: {a} -> {b}");
        }
        bail!("round-trip is not exact; the bit writer cannot be trusted to edit packets");
    }
    Ok(())
}

fn cmd_serverinfo(path: &Path) -> Result<()> {
    let demo = map_demo(path)?;
    let index = DemoIndex::build(&demo)?;
    println!("file {}", path.display());
    match serverinfo::find(&demo, &index)? {
        Some(found) => {
            let i = &found.info;
            println!("svc_ServerInfo in frame {}", found.frame_index);
            println!("  protocol       {:?}", i.protocol);
            println!("  max_classes    {:?}", i.max_classes);
            println!("  max_clients    {:?}", i.max_clients);
            println!("  tick_interval  {:?}", i.tick_interval);
            println!("  game_dir       {:?}", i.game_dir);
            println!("  map_name       {:?}", i.map_name);
            println!("  addon_name     {:?}", i.addon_name);
            println!(
                "  manifest bytes {}",
                i.game_session_manifest
                    .as_ref()
                    .map(|m| m.len())
                    .unwrap_or(0)
            );
            match &i.game_session_config {
                Some(config) => {
                    println!("  session config:");
                    println!("    s1_mapname   {:?}", config.s1_mapname);
                    println!("    gamemode     {:?}", config.gamemode);
                    println!(
                        "    data bytes   {}",
                        config.data.as_ref().map(|d| d.len()).unwrap_or(0)
                    );
                }
                None => println!("  session config: absent"),
            }
        }
        None => println!("no svc_ServerInfo found"),
    }
    let header_frame = index
        .frames
        .iter()
        .find(|f| f.cmd == CMD_FILE_HEADER)
        .map(|f| f.index);
    if let Some(hf) = header_frame {
        use prost::Message;
        let frame = &index.frames[hf];
        if let Ok(header) = csgoproto::CDemoFileHeader::decode(frame.payload(&demo)) {
            println!("DEM_FileHeader");
            println!("  demo_version_name  {:?}", header.demo_version_name);
            println!("  demo_version_guid  {:?}", header.demo_version_guid);
            println!("  patch_version      {:?}", header.patch_version);
            println!("  build_num          {:?}", header.build_num);
            println!("  fullpackets_ver    {:?}", header.fullpackets_version);
            println!("  map_name           {:?}", header.map_name);
        }
    }
    let class_count = index
        .frames
        .iter()
        .find(|f| f.cmd == CMD_CLASS_INFO)
        .map(|f| f.payload_len);
    println!("DEM_ClassInfo payload bytes {:?}", class_count);
    Ok(())
}

fn cmd_tables(path: &Path, tick: Option<i32>, class: Option<&str>) -> Result<()> {
    use prost::Message;
    let demo = map_demo(path)?;
    let index = DemoIndex::build(&demo)?;
    let frame_index = match tick {
        Some(t) => index
            .full_packets
            .iter()
            .copied()
            .find(|i| index.frames[*i].tick() == t)
            .ok_or_else(|| anyhow::anyhow!("no full packet at tick {t}"))?,
        None => *index
            .full_packets
            .first()
            .ok_or_else(|| anyhow::anyhow!("no full packets"))?,
    };
    println!(
        "full packet at tick {} (frame {})",
        index.frames[frame_index].tick(),
        frame_index
    );
    let Some(bytes) = write::full_packet_string_tables(&demo, &index, frame_index)? else {
        println!("  no string_table submessage");
        return Ok(());
    };
    let tables = csgoproto::CDemoStringTables::decode(&bytes[..])?;
    println!("  encoded size {} bytes", bytes.len());
    for table in &tables.tables {
        println!(
            "  {:<28} {:>6} items",
            table.table_name(),
            table.items.len()
        );
        if table.table_name() == "instancebaseline" {
            if let Some(wanted) = class {
                let found = table.items.iter().any(|i| i.str() == wanted);
                println!("      class {wanted} present: {found}");
            }
            let mut keys: Vec<&str> = table.items.iter().map(|i| i.str()).collect();
            keys.sort_by_key(|k| k.parse::<i64>().unwrap_or(i64::MAX));
            println!("      keys: {}", keys.join(","));
        }
    }
    Ok(())
}

fn cmd_props(path: &Path, tick: i32, props: Option<&str>, single_threaded: bool) -> Result<()> {
    let demo = map_demo(path)?;
    let wanted: Vec<String> = match props {
        Some(list) => list.split(',').map(|s| s.trim().to_string()).collect(),
        None => props::DEFAULT_PROPS.iter().map(|s| s.to_string()).collect(),
    };
    let columns = props::sample(&demo, tick, &wanted, single_threaded)?;
    if columns.is_empty() {
        println!("no rows at tick {tick}");
        return Ok(());
    }
    let rows = columns.iter().map(|(_, v)| v.len()).max().unwrap_or(0);
    println!("tick {tick} in {}", path.display());
    let header: Vec<&str> = columns.iter().map(|(n, _)| n.as_str()).collect();
    println!(
        "{}",
        header
            .iter()
            .map(|h| format!("{h:>14}"))
            .collect::<String>()
    );
    for row in 0..rows {
        let line: String = columns
            .iter()
            .map(|(_, values)| {
                let cell = values.get(row).cloned().unwrap_or_else(|| "-".to_string());
                format!("{cell:>14}")
            })
            .collect();
        println!("{line}");
    }
    Ok(())
}

fn parse_range(text: &str) -> Result<(i32, i32)> {
    let (a, b) = text
        .split_once('-')
        .ok_or_else(|| anyhow::anyhow!("expected a range like 12-14, got '{text}'"))?;
    let start: i32 = a.trim().parse().context("range start")?;
    let end: i32 = b.trim().parse().context("range end")?;
    if end < start {
        bail!("range {text} is reversed");
    }
    Ok((start, end))
}

fn parse_round_list(text: &str) -> Result<Vec<i32>> {
    let mut rounds = text
        .split(',')
        .map(str::trim)
        .filter(|part| !part.is_empty())
        .map(|part| {
            part.parse::<i32>()
                .with_context(|| format!("invalid round '{part}'"))
        })
        .collect::<Result<Vec<_>>>()?;
    if rounds.iter().any(|round| *round <= 0) {
        bail!("round numbers must be positive");
    }
    rounds.sort_unstable();
    rounds.dedup();
    if rounds.is_empty() {
        bail!("--round-list must contain at least one round");
    }
    Ok(rounds)
}

fn round_tick_window(all: &[rounds::Round], number: i32, tail_ticks: i32) -> Result<(i32, i32)> {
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
    let next_start = all
        .iter()
        .find(|candidate| candidate.round > number)
        .map(|candidate| candidate.start_tick);
    let mut end = round
        .officially_ended
        .unwrap_or(round.end_tick + tail_ticks);
    if let Some(next) = next_start {
        if end >= next {
            end = next - 1;
        }
    }
    Ok((round.start_tick, end))
}

/// On-disk format identifier stored alongside verified DEM assets. Increment this only when the
/// emitted clip contract changes in a way that requires consumers to distinguish old outputs.
/// Full-round S2R export keeps `round_end + 450 - 3`, or 447 ticks, when no
/// authoritative `round_officially_ended` event is available. A canonical
/// round clip must cover that same fallback window so it can reproduce every
/// downstream S2R record without reopening the source demo.
pub const DEFAULT_TAIL_TICKS: i32 = 447;

pub const VERIFIED_TRIM_FORMAT_VERSION: i32 = 2;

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
}

impl Default for VerifiedTrimOptions {
    fn default() -> Self {
        Self {
            force: false,
            parse_check: true,
            tail_ticks: DEFAULT_TAIL_TICKS,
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

fn fnv1a64(bytes: &[u8]) -> String {
    let mut hash = 0xcbf29ce484222325_u64;
    for byte in bytes {
        hash ^= u64::from(*byte);
        hash = hash.wrapping_mul(0x100000001b3);
    }
    format!("{hash:016x}")
}

fn publish_verified(temp: &Path, destination: &Path, force: bool) -> Result<()> {
    publish_verified_with(temp, destination, force, |from, to| {
        std::fs::rename(from, to)
    })
}

fn publish_verified_with<R>(
    temp: &Path,
    destination: &Path,
    force: bool,
    mut rename: R,
) -> Result<()>
where
    R: FnMut(&Path, &Path) -> std::io::Result<()>,
{
    let backup = destination.with_file_name(format!(
        "{}.replaced",
        destination
            .file_name()
            .map(|value| value.to_string_lossy())
            .unwrap_or_else(|| "output.dem".into())
    ));

    // Recover either crash boundary from a previous replacement. With both files present the new
    // destination was published and the backup is stale; with only the backup present, restore it.
    // The stable backup name makes that recovery possible across process restarts, but assumes
    // callers serialize publication to a destination: concurrent writers for one clip would share
    // this recovery file. DemoWriter serializes writes within a process; external callers must not
    // publish the same destination from multiple processes at once.
    if backup.exists() {
        if destination.exists() {
            std::fs::remove_file(&backup).with_context(|| {
                format!(
                    "could not remove stale replacement backup {}",
                    backup.display()
                )
            })?;
        } else {
            rename(&backup, destination).with_context(|| {
                format!(
                    "could not restore replacement backup {} to {}",
                    backup.display(),
                    destination.display()
                )
            })?;
        }
    }

    if !destination.exists() {
        return rename(temp, destination).with_context(|| {
            format!(
                "could not move {} to {}",
                temp.display(),
                destination.display()
            )
        });
    }
    if !force {
        bail!(
            "{} already exists (enable force to overwrite)",
            destination.display()
        );
    }

    // Windows rename cannot replace an existing file. Move the old clip aside first and restore
    // it if publication fails, so --force never turns a rename error into data loss.
    rename(destination, &backup).with_context(|| {
        format!(
            "could not preserve existing output {} before replacement",
            destination.display()
        )
    })?;
    if let Err(error) = rename(temp, destination) {
        let restore = rename(&backup, destination);
        bail!(
            "could not publish verified output {}: {}; restoring the previous output {}",
            destination.display(),
            error,
            if restore.is_ok() {
                "succeeded"
            } else {
                "failed"
            }
        );
    }
    let _ = std::fs::remove_file(backup);
    Ok(())
}

fn write_plan_verified(
    demo: &[u8],
    index: &DemoIndex,
    plan: &TrimPlan,
    policies: Policies,
    round: i32,
    destination: &Path,
    force: bool,
    parse_check: bool,
) -> Result<VerifiedRoundTrimOutcome> {
    if destination.exists() && !force {
        bail!(
            "{} already exists (enable force to overwrite)",
            destination.display()
        );
    }
    let outcome = write::write_trimmed(demo, index, plan, policies, destination)?;
    let mapped = map_demo(&outcome.temp_path)?;
    let out_index = DemoIndex::build(&mapped).with_context(|| {
        format!(
            "output is not frame-aligned; partial output left at {}",
            outcome.temp_path.display()
        )
    })?;
    let failed_checks = out_index
        .structural_report()
        .into_iter()
        .filter(|check| !check.passed)
        .map(|check| format!("{}: {}", check.name, check.detail))
        .collect::<Vec<_>>();
    if !failed_checks.is_empty() {
        bail!(
            "structural verification failed ({}); partial output left at {}",
            failed_checks.join("; "),
            outcome.temp_path.display()
        );
    }
    let expected_checkpoint_tick = plan.checkpoint_tick - policies.tick_shift(plan.checkpoint_tick);
    let first_full_tick = out_index
        .frames
        .iter()
        .find(|frame| frame.cmd == CMD_FULL_PACKET)
        .map(|frame| frame.tick());
    if first_full_tick != Some(expected_checkpoint_tick) {
        bail!(
            "first DEM_FullPacket is {:?}, expected checkpoint tick {}; partial output left at {}",
            first_full_tick,
            expected_checkpoint_tick,
            outcome.temp_path.display()
        );
    }
    if parse_check {
        rounds::parse_rounds(&mapped).with_context(|| {
            format!(
                "output does not reparse; partial output left at {}",
                outcome.temp_path.display()
            )
        })?;
    }
    // Hash the same read-only mapping used for verification. This includes the header offsets
    // patched by the seekable writer and avoids a second allocation or disk read.
    let checksum = fnv1a64(&mapped);
    drop(mapped);

    publish_verified(&outcome.temp_path, destination, force)?;

    Ok(VerifiedRoundTrimOutcome {
        round,
        destination: destination.to_path_buf(),
        output_bytes: outcome.output_bytes,
        checksum,
        checkpoint_tick: plan.checkpoint_tick,
        logical_start_tick: plan.requested_start_tick,
        logical_end_tick: plan.requested_end_tick,
        file_info_offset: outcome.file_info_offset,
        spawn_groups_offset: outcome.spawn_groups_offset,
        playback_ticks: outcome.playback_ticks,
        playback_frames: outcome.playback_frames,
        playback_time: outcome.playback_time,
    })
}

/// Writes, structurally verifies, reparses, hashes, and only then publishes every requested
/// round clip. The source is mapped/decompressed and parsed once for the entire batch.
pub fn trim_rounds_verified(
    source: &Path,
    requests: &[VerifiedRoundTrimRequest],
    options: VerifiedTrimOptions,
) -> Result<Vec<VerifiedRoundTrimOutcome>> {
    if requests.is_empty() {
        return Ok(Vec::new());
    }

    let mut seen_rounds = std::collections::HashSet::with_capacity(requests.len());
    let mut seen_destinations = std::collections::HashSet::with_capacity(requests.len());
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
    let mut outcomes = Vec::with_capacity(requests.len());

    for request in requests {
        let (start_tick, end_tick) =
            round_tick_window(&all_rounds, request.round, options.tail_ticks)?;
        let plan = plan_trim(&index, start_tick, end_tick, policies)?;
        outcomes.push(write_plan_verified(
            &demo,
            &index,
            &plan,
            policies,
            request.round,
            &request.destination,
            options.force,
            options.parse_check,
        )?);
    }

    Ok(outcomes)
}

#[allow(clippy::too_many_arguments)]
fn write_batch_clip(
    source: &Path,
    demo: &[u8],
    index: &DemoIndex,
    start_tick: i32,
    end_tick: i32,
    round: i32,
    policies: Policies,
    destination: &Path,
    json_report: Option<&Path>,
    dry_run: bool,
    force: bool,
    no_parse_check: bool,
) -> Result<()> {
    if destination == source {
        bail!("destination is the same file as the source");
    }
    if destination.exists() && !force && !dry_run {
        bail!(
            "{} already exists (pass --force to overwrite)",
            destination.display()
        );
    }

    let label = format!("round {round}");
    let plan = plan_trim(index, start_tick, end_tick, policies)?;
    let estimated = write::estimate_size(demo, index, &plan, policies)?;
    println!("source            {}", source.display());
    println!("selection         {label}");
    println!(
        "logical ticks     {} .. {}",
        plan.requested_start_tick, plan.requested_end_tick
    );
    println!(
        "estimated output  {} ({:.1}% of source)",
        human(estimated),
        estimated as f64 / index.file_len as f64 * 100.0
    );
    for warning in &plan.warnings {
        println!("warning           {warning}");
    }
    if dry_run {
        println!("dry run           nothing written");
        return Ok(());
    }

    let started = Instant::now();
    let outcome = write_plan_verified(
        demo,
        index,
        &plan,
        policies,
        round,
        destination,
        force,
        !no_parse_check,
    )?;
    println!(
        "wrote             {} in {:.1}s",
        human(outcome.output_bytes),
        started.elapsed().as_secs_f64()
    );
    println!(
        "verified          structure, checkpoint, parser, fnv1a {}",
        outcome.checksum
    );
    println!("output            {}", destination.display());

    if let Some(report_path) = json_report {
        let report = serde_json::json!({
            "source": source.display().to_string(),
            "source_bytes": index.file_len,
            "output": destination.display().to_string(),
            "output_bytes": outcome.output_bytes,
            "checksum": outcome.checksum,
            "selection": label,
            "round": round,
            "logical_start_tick": plan.requested_start_tick,
            "logical_end_tick": plan.requested_end_tick,
            "checkpoint_tick": plan.checkpoint_tick,
            "checkpoint_frame": plan.checkpoint_frame,
            "body_last_frame": plan.body_last_frame,
            "last_tick": plan.body_last_tick,
            "checkpoint_padding_ticks": plan.checkpoint_padding_ticks,
            "checkpoint_padding_bytes": plan.checkpoint_padding_bytes,
            "bootstrap_frames": plan.bootstrap_count,
            "bootstrap_bytes": plan.bootstrap_bytes,
            "body_frames": plan.selected.len() - plan.bootstrap_count,
            "body_bytes": plan.body_bytes,
            "packet_frames": plan.packet_frames,
            "animation_bytes_kept": plan.animation_bytes_kept,
            "animation_bytes_dropped": plan.animation_bytes_dropped,
            "tail_block_bytes_dropped": plan.tail_block_bytes_dropped,
            "file_info_offset": outcome.file_info_offset,
            "spawn_groups_offset": outcome.spawn_groups_offset,
            "playback_ticks": outcome.playback_ticks,
            "playback_frames": outcome.playback_frames,
            "playback_time": outcome.playback_time,
            "warnings": plan.warnings,
            "playback_validated": false,
        });
        std::fs::write(report_path, serde_json::to_string_pretty(&report)?)?;
        println!("report            {}", report_path.display());
    }
    Ok(())
}

fn cmd_trim_many(args: &TrimArgs, list: &str) -> Result<()> {
    let requested = parse_round_list(list)?;
    let output_directory = args
        .output_directory
        .as_ref()
        .ok_or_else(|| anyhow::anyhow!("--output-directory is required with --round-list"))?;
    if !args.dry_run {
        std::fs::create_dir_all(output_directory)
            .with_context(|| format!("could not create {}", output_directory.display()))?;
        if let Some(reports) = &args.json_report_directory {
            std::fs::create_dir_all(reports)
                .with_context(|| format!("could not create {}", reports.display()))?;
        }
    }

    let policies = Policies {
        animation: match args.animation {
            AnimationArg::Keep => AnimationPolicy::Keep,
            AnimationArg::BodyOnly => AnimationPolicy::BodyOnly,
            AnimationArg::Drop => AnimationPolicy::Drop,
        },
        bootstrap: match args.bootstrap {
            BootstrapArg::Full => BootstrapPolicy::Full,
            BootstrapArg::Required => BootstrapPolicy::Required,
        },
        metadata: match args.metadata_policy {
            MetadataArg::Absolute => MetadataPolicy::Absolute,
            MetadataArg::Window => MetadataPolicy::Window,
        },
        spawn_groups: match args.spawn_groups {
            SpawnGroupsArg::Preserve => SpawnGroupsPolicy::Preserve,
            SpawnGroupsArg::Empty => SpawnGroupsPolicy::Empty,
            SpawnGroupsArg::Omit => SpawnGroupsPolicy::Omit,
        },
        tickrate: args.tickrate,
        include_startup: !args.no_startup,
        sync_string_tables: !args.no_string_table_sync,
        align_startup: !args.no_align_startup,
        rebase_ticks: !args.no_rebase,
    };

    let demo = map_demo(&args.demo)?;
    let demo_index = DemoIndex::build(&demo)?;
    let started = Instant::now();
    eprintln!(
        "resolving {} requested rounds (one full parse of the source demo)...",
        requested.len()
    );
    let all = rounds::parse_rounds(&demo)?;
    eprintln!(
        "  {} rounds in {:.1}s",
        all.len(),
        started.elapsed().as_secs_f64()
    );

    let source_stem = source_demo_stem(&args.demo)?;

    println!("batch             {} distinct round clips", requested.len());
    for (clip_index, number) in requested.iter().copied().enumerate() {
        let (start_tick, end_tick) = round_tick_window(&all, number, args.tail_ticks)?;
        let file_stem = format!("{source_stem}_r{number}");
        let output = output_directory.join(format!("{file_stem}.dem"));
        let json_report = args
            .json_report_directory
            .as_ref()
            .map(|directory| directory.join(format!("{file_stem}.json")));
        println!(
            "\n=== clip {} of {}: round {} ===",
            clip_index + 1,
            requested.len(),
            number
        );

        write_batch_clip(
            &args.demo,
            &demo,
            &demo_index,
            start_tick,
            end_tick,
            number,
            policies,
            &output,
            json_report.as_deref(),
            args.dry_run,
            args.force,
            args.no_parse_check,
        )?;
    }
    println!("\nbatch complete    {} round clips", requested.len());
    Ok(())
}

fn cmd_trim(args: &TrimArgs) -> Result<()> {
    if let Some(list) = &args.round_list {
        return cmd_trim_many(args, list);
    }
    let policies = Policies {
        animation: match args.animation {
            AnimationArg::Keep => AnimationPolicy::Keep,
            AnimationArg::BodyOnly => AnimationPolicy::BodyOnly,
            AnimationArg::Drop => AnimationPolicy::Drop,
        },
        bootstrap: match args.bootstrap {
            BootstrapArg::Full => BootstrapPolicy::Full,
            BootstrapArg::Required => BootstrapPolicy::Required,
        },
        metadata: match args.metadata_policy {
            MetadataArg::Absolute => MetadataPolicy::Absolute,
            MetadataArg::Window => MetadataPolicy::Window,
        },
        spawn_groups: match args.spawn_groups {
            SpawnGroupsArg::Preserve => SpawnGroupsPolicy::Preserve,
            SpawnGroupsArg::Empty => SpawnGroupsPolicy::Empty,
            SpawnGroupsArg::Omit => SpawnGroupsPolicy::Omit,
        },
        tickrate: args.tickrate,
        include_startup: !args.no_startup,
        sync_string_tables: !args.no_string_table_sync,
        align_startup: !args.no_align_startup,
        rebase_ticks: !args.no_rebase,
    };

    // Check the destination before doing anything expensive: resolving rounds costs a full
    // parse, and finding out afterwards that the output already exists is a waste.
    if !args.dry_run {
        let destination = args
            .output
            .as_ref()
            .ok_or_else(|| anyhow::anyhow!("--output is required unless --dry-run is given"))?;
        if destination == &args.demo {
            bail!("destination is the same file as the source");
        }
        if destination.exists() && !args.force {
            bail!(
                "{} already exists (pass --force to overwrite)",
                destination.display()
            );
        }
    }

    let demo = map_demo(&args.demo)?;
    let index = DemoIndex::build(&demo)?;

    let (start_tick, end_tick, label) = if let Some(text) = &args.ticks {
        let (start, end) = parse_range(text)?;
        (start, end, format!("ticks {start}-{end}"))
    } else {
        let (first, last) = match (args.round, &args.rounds) {
            (Some(n), None) => (n, n),
            (None, Some(text)) => parse_range(text)?,
            _ => bail!("choose exactly one of --round, --rounds or --ticks"),
        };
        let started = Instant::now();
        eprintln!("resolving rounds (full parse of the source demo)...");
        let all = rounds::parse_rounds(&demo)?;
        eprintln!(
            "  {} rounds in {:.1}s",
            all.len(),
            started.elapsed().as_secs_f64()
        );
        let find = |n: i32| {
            all.iter().find(|r| r.round == n).ok_or_else(|| {
                anyhow::anyhow!(
                    "round {n} not found; demo has rounds {}-{}",
                    all.first().map(|r| r.round).unwrap_or(0),
                    all.last().map(|r| r.round).unwrap_or(0)
                )
            })
        };
        let first_round = find(first)?;
        let last_round = find(last)?;
        let next_start = all
            .iter()
            .find(|r| r.round > last_round.round)
            .map(|r| r.start_tick);
        let mut end = last_round
            .officially_ended
            .unwrap_or(last_round.end_tick + args.tail_ticks);
        if let Some(next) = next_start {
            if end >= next {
                end = next - 1;
            }
        }
        (
            first_round.start_tick,
            end,
            if first == last {
                format!("round {first}")
            } else {
                format!("rounds {first}-{last}")
            },
        )
    };

    let plan = plan_trim(&index, start_tick, end_tick, policies)?;
    let estimated = write::estimate_size(&demo, &index, &plan, policies)?;

    println!("source            {}", args.demo.display());
    println!(
        "                  {} ({} frames)",
        human(index.file_len),
        index.frames.len()
    );
    println!("selection         {label}");
    println!(
        "logical ticks     {} .. {}",
        plan.requested_start_tick, plan.requested_end_tick
    );
    println!(
        "physical ticks    {} .. {}  (checkpoint frame {})",
        plan.checkpoint_tick, plan.body_last_tick, plan.checkpoint_frame
    );
    println!(
        "checkpoint pad    {} ticks ({:.1} s), {}",
        plan.checkpoint_padding_ticks,
        plan.checkpoint_padding_ticks as f32 / policies.tickrate,
        human(plan.checkpoint_padding_bytes)
    );
    println!(
        "policies          animation={} bootstrap={} metadata={} spawn-groups={}",
        policies.animation, policies.bootstrap, policies.metadata, policies.spawn_groups
    );
    println!(
        "bootstrap         {} frames, {}",
        plan.bootstrap_count,
        human(plan.bootstrap_bytes)
    );
    println!(
        "startup burst     {} frames, {}",
        plan.startup_count,
        human(plan.startup_bytes)
    );
    println!(
        "body              {} frames, {} ({} DEM_Packet in output)",
        plan.selected.len() - plan.prefix_count(),
        human(plan.body_bytes),
        plan.packet_frames
    );
    println!(
        "animation         kept {} frames / {}, dropped {} (of which {} is the tick-final block)",
        plan.animation_frames_kept,
        human(plan.animation_bytes_kept),
        human(plan.animation_bytes_dropped + plan.tail_block_bytes_dropped),
        human(plan.tail_block_bytes_dropped)
    );
    println!(
        "estimated output  {} ({:.1}% of source)",
        human(estimated),
        estimated as f64 / index.file_len as f64 * 100.0
    );
    for warning in &plan.warnings {
        println!("warning           {warning}");
    }

    if args.dry_run {
        println!("\ndry run — nothing written");
        return Ok(());
    }

    let destination = match &args.output {
        Some(path) => path.clone(),
        None => bail!("--output is required unless --dry-run is given"),
    };
    if destination == args.demo {
        bail!("destination is the same file as the source");
    }
    if destination.exists() && !args.force {
        bail!(
            "{} already exists (pass --force to overwrite)",
            destination.display()
        );
    }

    let started = Instant::now();
    let outcome = write::write_trimmed(&demo, &index, &plan, policies, &destination)?;
    println!(
        "\nwrote             {} in {:.1}s",
        human(outcome.output_bytes),
        started.elapsed().as_secs_f64()
    );
    if outcome.output_bytes != estimated {
        println!(
            "note              estimate was off by {} bytes",
            outcome.output_bytes as i64 - estimated as i64
        );
    }
    println!(
        "fileinfo          playback_ticks={} playback_frames={} playback_time={}",
        outcome.playback_ticks, outcome.playback_frames, outcome.playback_time
    );

    // Structural verification of the temp file, before it is allowed to become the output.
    let verified = {
        let temp = map_demo(&outcome.temp_path)?;
        let out_index = DemoIndex::build(&temp).context("output is not frame-aligned")?;
        println!();
        let ok = print_checks(&out_index);
        // The output's first full packet must be the checkpoint: it is what establishes
        // entity state, for CS2 and for the parser's single-threaded path alike.
        let expected_checkpoint_tick =
            plan.checkpoint_tick - policies.tick_shift(plan.checkpoint_tick);
        let first_full = out_index.frames.iter().find(|f| f.cmd == CMD_FULL_PACKET);
        let first_body = first_full.map(|f| f.tick()) == Some(expected_checkpoint_tick);
        println!(
            "  [{}] {:<52} {}",
            if first_body { "ok" } else { "FAIL" },
            "first DEM_FullPacket in the output is the checkpoint",
            match first_full {
                Some(f) => format!("tick {} (expected {})", f.tick(), expected_checkpoint_tick),
                None => "no full packet".to_string(),
            }
        );
        ok && first_body
    };
    if !verified {
        bail!(
            "structural verification failed; the partial output is left at {}",
            outcome.temp_path.display()
        );
    }

    if !args.no_parse_check {
        print!("\nreparsing output with this repository's parser... ");
        use std::io::Write as _;
        std::io::stdout().flush().ok();
        let temp = map_demo(&outcome.temp_path)?;
        match rounds::parse_rounds(&temp) {
            Ok(found) => println!("ok ({} rounds visible in the clip)", found.len()),
            Err(e) => {
                println!("FAILED");
                bail!(
                    "the output does not parse: {e}. Partial output left at {}",
                    outcome.temp_path.display()
                );
            }
        }
    }

    std::fs::rename(&outcome.temp_path, &destination).with_context(|| {
        format!(
            "could not move {} to {}",
            outcome.temp_path.display(),
            destination.display()
        )
    })?;
    println!("\noutput            {}", destination.display());
    println!(
        "size              {} ({:.1}% of source)",
        human(outcome.output_bytes),
        outcome.output_bytes as f64 / index.file_len as f64 * 100.0
    );
    println!("status            structurally valid, parser-valid; CS2 playback NOT tested");

    if let Some(report_path) = &args.json_report {
        let report = serde_json::json!({
            "source": args.demo.display().to_string(),
            "source_bytes": index.file_len,
            "output": destination.display().to_string(),
            "output_bytes": outcome.output_bytes,
            "selection": label,
            "round": args.round,
            "logical_start_tick": plan.requested_start_tick,
            "logical_end_tick": plan.requested_end_tick,
            "checkpoint_tick": plan.checkpoint_tick,
            "checkpoint_frame": plan.checkpoint_frame,
            "body_last_frame": plan.body_last_frame,
            "last_tick": plan.body_last_tick,
            "checkpoint_padding_ticks": plan.checkpoint_padding_ticks,
            "checkpoint_padding_bytes": plan.checkpoint_padding_bytes,
            "bootstrap_frames": plan.bootstrap_count,
            "bootstrap_bytes": plan.bootstrap_bytes,
            "body_frames": plan.selected.len() - plan.bootstrap_count,
            "body_bytes": plan.body_bytes,
            "packet_frames": plan.packet_frames,
            "animation_bytes_kept": plan.animation_bytes_kept,
            "animation_bytes_dropped": plan.animation_bytes_dropped,
            "tail_block_bytes_dropped": plan.tail_block_bytes_dropped,
            "policy_animation": policies.animation.to_string(),
            "policy_bootstrap": policies.bootstrap.to_string(),
            "policy_metadata": policies.metadata.to_string(),
            "policy_spawn_groups": policies.spawn_groups.to_string(),
            "file_info_offset": outcome.file_info_offset,
            "spawn_groups_offset": outcome.spawn_groups_offset,
            "playback_ticks": outcome.playback_ticks,
            "playback_frames": outcome.playback_frames,
            "playback_time": outcome.playback_time,
            "warnings": plan.warnings,
            "playback_validated": false,
        });
        std::fs::write(report_path, serde_json::to_string_pretty(&report)?)?;
        println!("report            {}", report_path.display());
    }

    Ok(())
}

/// Stable user-facing clip stem. Compression is transport, and `.dem` is the source format;
/// neither belongs in `match_r15.dem`. Dots that are part of the actual match name are retained.
fn source_demo_stem(path: &Path) -> Result<String> {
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

/// Runs the writer CLI from a supplied argument vector. Demoparser uses this entry point to expose
/// trimming as one of its own features while this crate retains its standalone development tool.
pub fn run_from(args: Vec<std::ffi::OsString>) -> Result<()> {
    let cli = Cli::parse_from(args);
    match &cli.command {
        Command::Inspect { demo, checkpoints } => cmd_inspect(demo, *checkpoints),
        Command::Rounds { demo } => cmd_rounds(demo),
        Command::Verify { demo } => cmd_verify(demo),
        Command::Props {
            demo,
            tick,
            props,
            single_threaded,
        } => cmd_props(demo, *tick, props.as_deref(), *single_threaded),
        Command::Tables { demo, tick, class } => cmd_tables(demo, *tick, class.as_deref()),
        Command::Serverinfo { demo } => cmd_serverinfo(demo),
        Command::Roundtrip { demo, limit } => cmd_roundtrip(demo, *limit),
        Command::Retarget {
            demo,
            map,
            sky,
            addon,
            keep_manifests,
            output,
            force,
        } => cmd_retarget(
            demo,
            map,
            sky.as_deref(),
            addon.as_deref(),
            *keep_manifests,
            output,
            *force,
        ),
        Command::Trim(args) => cmd_trim(args),
    }
}

fn main() -> Result<()> {
    run_from(std::env::args_os().collect())
}

#[cfg(test)]
mod batch_trim_tests {
    use super::*;
    use std::sync::atomic::{AtomicUsize, Ordering};

    static TEMP_ID: AtomicUsize = AtomicUsize::new(0);

    fn temp_directory() -> PathBuf {
        let directory = std::env::temp_dir().join(format!(
            "demo-writer-publish-test-{}-{}",
            std::process::id(),
            TEMP_ID.fetch_add(1, Ordering::Relaxed)
        ));
        std::fs::create_dir_all(&directory).unwrap();
        directory
    }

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
            officially_ended,
            winner: String::new(),
            win_reason: String::new(),
        }
    }

    #[test]
    fn round_list_is_sorted_and_deduplicated() {
        assert_eq!(parse_round_list("7, 3,7").unwrap(), vec![3, 7]);
    }

    #[test]
    fn round_list_rejects_non_positive_values() {
        assert!(parse_round_list("1,0,2").is_err());
    }

    #[test]
    fn round_window_never_overlaps_the_next_round() {
        let rounds = vec![round(1, 100, 190, Some(250)), round(2, 220, 320, Some(330))];

        assert_eq!(
            round_tick_window(&rounds, 1, DEFAULT_TAIL_TICKS).unwrap(),
            (100, 219)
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
            round_tick_window(&rounds, 1, DEFAULT_TAIL_TICKS).unwrap(),
            (100, 637)
        );
        assert_eq!(VERIFIED_TRIM_FORMAT_VERSION, 2);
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

    #[test]
    fn verified_publish_replaces_an_existing_clip() {
        let directory = temp_directory();
        let temp = directory.join("new.partial");
        let destination = directory.join("clip.dem");
        std::fs::write(&temp, b"new").unwrap();
        std::fs::write(&destination, b"old").unwrap();

        publish_verified(&temp, &destination, true).unwrap();

        assert_eq!(std::fs::read(&destination).unwrap(), b"new");
        assert!(!temp.exists());
        assert!(!directory.join("clip.dem.replaced").exists());
        std::fs::remove_dir_all(directory).unwrap();
    }

    #[test]
    fn failed_second_rename_restores_the_existing_clip() {
        let directory = temp_directory();
        let temp = directory.join("new.partial");
        let destination = directory.join("clip.dem");
        std::fs::write(&temp, b"new").unwrap();
        std::fs::write(&destination, b"old").unwrap();
        let mut calls = 0;

        let result = publish_verified_with(&temp, &destination, true, |from, to| {
            calls += 1;
            if calls == 2 {
                Err(std::io::Error::other("induced publication failure"))
            } else {
                std::fs::rename(from, to)
            }
        });

        assert!(result.is_err());
        assert_eq!(std::fs::read(&destination).unwrap(), b"old");
        assert_eq!(std::fs::read(&temp).unwrap(), b"new");
        assert!(!directory.join("clip.dem.replaced").exists());
        std::fs::remove_dir_all(directory).unwrap();
    }

    #[test]
    fn stale_backup_is_removed_before_replacing_published_clip() {
        let directory = temp_directory();
        let temp = directory.join("new.partial");
        let destination = directory.join("clip.dem");
        let backup = directory.join("clip.dem.replaced");
        std::fs::write(&temp, b"new").unwrap();
        std::fs::write(&destination, b"published-before-crash").unwrap();
        std::fs::write(&backup, b"stale-old").unwrap();

        publish_verified(&temp, &destination, true).unwrap();

        assert_eq!(std::fs::read(&destination).unwrap(), b"new");
        assert!(!temp.exists());
        assert!(!backup.exists());
        std::fs::remove_dir_all(directory).unwrap();
    }

    #[test]
    fn backup_without_destination_is_restored_before_replacement() {
        let directory = temp_directory();
        let temp = directory.join("new.partial");
        let destination = directory.join("clip.dem");
        let backup = directory.join("clip.dem.replaced");
        std::fs::write(&temp, b"new").unwrap();
        std::fs::write(&backup, b"old-before-crash").unwrap();

        publish_verified(&temp, &destination, true).unwrap();

        assert_eq!(std::fs::read(&destination).unwrap(), b"new");
        assert!(!temp.exists());
        assert!(!backup.exists());
        std::fs::remove_dir_all(directory).unwrap();
    }

    #[test]
    fn backup_only_recovery_preserves_old_clip_without_force() {
        let directory = temp_directory();
        let temp = directory.join("new.partial");
        let destination = directory.join("clip.dem");
        let backup = directory.join("clip.dem.replaced");
        std::fs::write(&temp, b"new").unwrap();
        std::fs::write(&backup, b"old-before-crash").unwrap();

        let result = publish_verified(&temp, &destination, false);

        assert!(result.is_err());
        assert_eq!(std::fs::read(&destination).unwrap(), b"old-before-crash");
        assert_eq!(std::fs::read(&temp).unwrap(), b"new");
        assert!(!backup.exists());
        std::fs::remove_dir_all(directory).unwrap();
    }
}
