//! Verified trim/receipt adapter. The host supplies the converter. MIT-only
//! consumers use the sibling VersionUpgrade executable over standard I/O.
use super::schema::validate_light_probes;
use super::wire::{event_rows, read_demo_header, sha256_upper};
use crate::{
	bitwriter,
	frame::{CMD_FULL_PACKET, CMD_PACKET, CMD_SIGNON_PACKET},
	index::DemoIndex,
};
use anyhow::{bail, ensure, Context, Result};
use csgoproto::{CDemoFullPacket, CDemoPacket};
use prost::Message as _;
use rayon::prelude::*;
use serde::Serialize;
use std::{
	fs,
	io::Write,
	ops::Deref,
	path::{Path, PathBuf},
	sync::Arc,
	time::Instant,
};

pub const MIN_PRE_AG2_PROTOCOL: u32 = 13948;
pub const LAST_LEGACY_PROTOCOL: u32 = 14141;
pub const AG2_PROTOCOL_CUTOFF: u32 = 14155;
pub const TARGET_PROTOCOL: u32 = AG2_PROTOCOL_CUTOFF;
const MODE: &str = "ag2_14155";
const RECEIPT_SCHEMA: &str = "cs2-demo-upgrade-rust.v1.receipt.v1";
const SUMMARY_SCHEMA: &str = "cs2-demo-upgrade-rust-batch-v1.summary";

pub type ClipConverter = fn(&[u8], usize) -> Result<Vec<u8>>;

#[derive(Clone)]
pub struct UpgraderContext {
	convert: ClipConverter,
	threads: usize,
}
impl UpgraderContext {
	pub fn with_converter(convert: ClipConverter, threads: usize) -> Self {
		Self {
			convert,
			threads: resolve_worker_count(threads),
		}
	}
	pub(crate) fn for_concurrent_files(&self, files: usize) -> Self {
		Self { convert: self.convert, threads: (self.threads / files.max(1)).max(1) }
	}
	pub fn load_embedded() -> Result<Self> {
		Ok(Self::with_converter(external_convert, 0))
	}
	pub fn load_with_overrides(target: Option<&Path>, profiles: Option<&Path>, game: Option<&Path>) -> Result<Self> {
		ensure!(
			target.is_none() && profiles.is_none() && game.is_none(),
			"legacy 14201 profile overrides are incompatible with 14155"
		);
		Self::load_embedded()
	}
}

// The child consumes stdin before it writes stdout. Close stdin before waiting
// and reap the process even when a short write indicates an old installation.
fn external_convert(input: &[u8], threads: usize) -> Result<Vec<u8>> {
	use std::process::{Command, Stdio};
	let exe = match std::env::var_os("S2DVR_VERSION_UPGRADE") {
		Some(p) => PathBuf::from(p),
		None => std::env::current_exe()?.with_file_name(format!("VersionUpgrade{}", std::env::consts::EXE_SUFFIX)),
	};
	ensure!(exe.is_absolute(), "S2DVR_VERSION_UPGRADE must be an absolute path");
	let mut cmd = Command::new(&exe);
	#[cfg(windows)]
	{
		use std::os::windows::process::CommandExt;
		cmd.creation_flags(0x08000000);
	}
	let mut child = cmd
		.arg("convert-stdio")
		.arg(threads.to_string())
		.stdin(Stdio::piped())
		.stdout(Stdio::piped())
		.stderr(Stdio::piped())
		.spawn()
		.with_context(|| {
			format!(
				"start {} (install VersionUpgrade alongside this tool or set S2DVR_VERSION_UPGRADE)",
				exe.display()
			)
		})?;
	let sent = child.stdin.take().unwrap().write_all(input);
	let response = child.wait_with_output()?;
	ensure!(
		response.status.success(),
		"VersionUpgrade failed: {}",
		String::from_utf8_lossy(&response.stderr)
	);
	sent.context("send source demo to VersionUpgrade")?;
	Ok(response.stdout)
}

pub fn resolve_worker_count(requested: usize) -> usize {
	if requested == 0 {
		std::thread::available_parallelism()
			.map(|n| n.get())
			.unwrap_or(4)
			.min(16)
	} else {
		requested
	}
}

pub fn read_demo_protocol_from_file(path: &Path) -> Result<u32> {
	crate::upgrader::wire::read_demo_protocol_from_file(path)
}

#[derive(Clone, Debug)]
pub struct UpgradeConfig {
	pub audit_only: bool,
	pub skip_hash: bool,
	pub timing_mode: String,
}

#[derive(Clone, Debug, Serialize)]
pub struct FilePin {
	pub path: String,
	pub bytes: usize,
	pub sha256: String,
}

#[derive(Clone, Debug, Serialize)]
pub struct StageTimings {
	pub base_sec: f64,
	pub weapon_timing_sec: f64,
	pub weapon_timing_mode: String,
	pub assets_sec: f64,
	pub body_and_aim_sec: f64,
	pub last_tick: Option<i32>,
	pub checkpoint_ticks: Vec<i32>,
	pub render_gate_sec: f64,
	pub render_gate_mode: String,
	pub render_gate_error: Option<String>,
	pub weapon_bodygroups_sec: f64,
	pub verify_sec: f64,
}

#[derive(Clone, Debug, Serialize)]
pub struct UpgradeReceipt {
	pub schema: &'static str,
	pub source: FilePin,
	pub source_protocol: u32,
	pub source_build: Option<u32>,
	pub map_name: String,
	pub preserved_events: usize,
	pub mode: String,
	pub stages: Option<StageTimings>,
	pub verification_frames: Option<usize>,
	pub verification_packets_checked: Option<usize>,
	pub output: Option<FilePin>,
	pub audit_only: bool,
	pub elapsed_total_sec: f64,
	pub status: String,
	pub error: Option<String>,
}

fn save_receipt_atomic(path: &Path, receipt: &UpgradeReceipt) -> Result<()> {
	write_output_atomic(path, &serde_json::to_vec_pretty(receipt)?)
}

fn find_unique_pb_bytes_slice<'a>(data: &'a [u8], target_field: u32) -> Option<&'a [u8]> {
	let mut pos = 0usize;
	let mut found: Option<&'a [u8]> = None;
	while pos < data.len() {
		let key = crate::upgrader::wire::read_varint(data, &mut pos).ok()?;
		let field = (key >> 3) as u32;
		if field == 0 {
			return None;
		}
		let wire_type = (key & 7) as u8;
		match wire_type {
			0 => {
				crate::upgrader::wire::read_varint(data, &mut pos).ok()?;
			}
			1 => {
				pos = pos.checked_add(8)?;
				if pos > data.len() {
					return None;
				}
			}
			2 => {
				let len = usize::try_from(crate::upgrader::wire::read_varint(data, &mut pos).ok()?).ok()?;
				let end = pos.checked_add(len)?;
				if end > data.len() {
					return None;
				}
				if field == target_field {
					if found.is_some() {
						return None;
					}
					found = Some(&data[pos..end]);
				}
				pos = end;
			}
			5 => {
				pos = pos.checked_add(4)?;
				if pos > data.len() {
					return None;
				}
			}
			_ => return None,
		}
	}
	found
}

fn verify_packet_frame_stream(
	cmd: u32,
	tick: i32,
	compressed: bool,
	raw: &[u8],
	decoder: &mut snap::raw::Decoder,
	dec_buf: &mut Vec<u8>,
	payload_buf: &mut Vec<u8>,
	rebuilt_buf: &mut Vec<u8>,
	evs: &mut Vec<(i32, Vec<u8>)>,
) -> Result<Option<bool>> {
	let owned_data: prost::bytes::Bytes;
	let decoded: &[u8] = if compressed {
		let Ok(need) = snap::raw::decompress_len(raw) else {
			return Ok(None);
		};
		if dec_buf.len() < need {
			dec_buf.resize(need, 0);
		}
		let Ok(n) = decoder.decompress(raw, dec_buf) else {
			return Ok(None);
		};
		&dec_buf[..n]
	} else {
		raw
	};
	let data: &[u8] = if cmd == CMD_FULL_PACKET {
		if let Some(pkt_bytes) =
			find_unique_pb_bytes_slice(decoded, 2).and_then(|pkt| find_unique_pb_bytes_slice(pkt, 3))
		{
			pkt_bytes
		} else {
			let full = CDemoFullPacket::decode(decoded)?;
			let packet = full.packet.context("full packet missing nested packet")?;
			owned_data = packet.data.context("full packet missing packet data")?;
			&owned_data
		}
	} else if let Some(pkt_data) = find_unique_pb_bytes_slice(decoded, 3) {
		pkt_data
	} else {
		let Ok(packet) = CDemoPacket::decode(decoded) else {
			return Ok(None);
		};
		let Some(d) = packet.data else {
			return Ok(None);
		};
		owned_data = d;
		&owned_data
	};

	let want_msg = if cmd == CMD_SIGNON_PACKET || cmd == CMD_PACKET {
		207
	} else {
		u32::MAX
	};
	let ok =
		bitwriter::verify_message_stream_roundtrip_into(data, want_msg, payload_buf, rebuilt_buf, |msg_payload| {
			evs.push((tick, msg_payload.to_vec()))
		})?;
	Ok(Some(ok))
}

pub(super) fn verify_candidate_inproc(candidate: &[u8], orig_events: &[(i32, Vec<u8>)]) -> Result<(usize, usize)> {
	let idx = DemoIndex::build(candidate)?;
	let report = idx.structural_report();
	for check in &report {
		ensure!(
			check.passed,
			"structural check failed [{}]: {}",
			check.name,
			check.detail
		);
	}

	let check_chunk = |frames: &[crate::frame::FrameRef]| -> Result<(usize, usize, Vec<(i32, Vec<u8>)>)> {
		let mut decoder = snap::raw::Decoder::new();
		let mut dec_buf = Vec::new();
		let mut payload_buf = Vec::new();
		let mut rebuilt_buf = Vec::new();
		let mut checked = 0usize;
		let mut identical = 0usize;
		let mut evs = Vec::new();

		for frame in frames {
			if frame.cmd != CMD_SIGNON_PACKET && frame.cmd != CMD_PACKET && frame.cmd != CMD_FULL_PACKET {
				continue;
			}
			if let Some(matched) = verify_packet_frame_stream(
				frame.cmd,
				frame.tick(),
				frame.compressed,
				frame.payload(candidate),
				&mut decoder,
				&mut dec_buf,
				&mut payload_buf,
				&mut rebuilt_buf,
				&mut evs,
			)? {
				checked += 1;
				identical += usize::from(matched);
			}
		}

		Ok((checked, identical, evs))
	};

	let per_chunk: Vec<(usize, usize, Vec<(i32, Vec<u8>)>)> = if crate::in_batch_worker() {
		vec![check_chunk(&idx.frames)?]
	} else {
		idx.frames.par_chunks(256).map(check_chunk).collect::<Result<_>>()?
	};

	let mut checked = 0usize;
	let mut identical = 0usize;
	let mut new_events = Vec::with_capacity(orig_events.len());
	for (c, i, evs) in per_chunk {
		checked += c;
		identical += i;
		new_events.extend(evs);
	}
	ensure!(
		identical == checked && checked > 0,
		"packet roundtrip mismatch: {identical}/{checked} identical"
	);

	ensure!(new_events == *orig_events, "candidate altered source game events");
	validate_light_probes(candidate)?;
	Ok((idx.frames.len(), checked))
}
#[derive(Clone, Debug)]
pub struct UpgradeProgress {
	pub stage: &'static str,
	pub step: usize,
	pub total_steps: usize,
	pub elapsed_sec: f64,
}

#[derive(Clone, Debug)]
pub struct UpgradedDemoMeta {
	pub source: FilePin,
	pub source_protocol: u32,
	pub source_build: Option<u32>,
	pub map_name: String,
	pub preserved_events: usize,
	pub mode: String,
	pub stages: Option<StageTimings>,
	pub verification_frames: usize,
	pub verification_packets_checked: usize,
	pub output: Option<FilePin>,
	pub output_bytes_len: u64,
}

pub struct UpgradedDemoData {
	pub source_protocol: u32,
	pub source_build: Option<u32>,
	pub map_name: String,
	pub preserved_events: usize,
	pub mode: String,
	pub stages: Option<StageTimings>,
	pub verification_frames: usize,
	pub verification_packets_checked: usize,
	pub output_bytes: Vec<u8>,
}

#[derive(Clone, Debug, Serialize)]
pub enum InPlaceUpgradeOutcome {
	AlreadyCurrent {
		protocol: u32,
		bytes: u64,
	},
	Upgraded {
		source_protocol: u32,
		target_protocol: u32,
		map_name: String,
		output_bytes: u64,
		sha256: String,
		elapsed_sec: f64,
	},
}
enum SourceBytes {
	Mmap(memmap2::Mmap),
	Owned(Vec<u8>),
}

impl SourceBytes {
	fn open(path: &Path) -> Result<Self> {
		let file = fs::File::open(path).with_context(|| format!("open source {}", path.display()))?;
		let len = file
			.metadata()
			.with_context(|| format!("stat {}", path.display()))?
			.len();
		if len > 0 {
			if let Ok(map) = unsafe { memmap2::Mmap::map(&file) } {
				return Ok(Self::Mmap(map));
			}
		}
		drop(file);
		Ok(Self::Owned(
			fs::read(path).with_context(|| format!("read source {}", path.display()))?,
		))
	}
}

impl Deref for SourceBytes {
	type Target = [u8];

	fn deref(&self) -> &[u8] {
		match self {
			Self::Mmap(m) => m,
			Self::Owned(v) => v,
		}
	}
}

fn write_output_atomic(path: &Path, bytes: &[u8]) -> Result<()> {
	let parent = path
		.parent()
		.filter(|parent| !parent.as_os_str().is_empty())
		.unwrap_or_else(|| Path::new("."));
	let mut pending = tempfile::NamedTempFile::new_in(parent)
		.with_context(|| format!("create temporary output in {}", parent.display()))?;
	let _ = pending.as_file().set_len(bytes.len() as u64);
	pending
		.write_all(bytes)
		.with_context(|| format!("write temporary output for {}", path.display()))?;
	pending
		.persist(path)
		.with_context(|| format!("commit {}", path.display()))?;
	Ok(())
}

pub fn upgrade_demo_bytes(src_bytes: &[u8], ctx: &UpgraderContext) -> Result<UpgradedDemoData> {
	upgrade_demo_bytes_with_progress(src_bytes, ctx, |_| {})
}

pub fn upgrade_demo_bytes_with_progress<F: Fn(&UpgradeProgress) + Sync>(
	src: &[u8],
	ctx: &UpgraderContext,
	progress: F,
) -> Result<UpgradedDemoData> {
	let start = Instant::now();
	let hdr = read_demo_header(src)?;
	let modern = hdr.network_protocol >= AG2_PROTOCOL_CUTOFF;
	ensure!(
		modern || (MIN_PRE_AG2_PROTOCOL..=LAST_LEGACY_PROTOCOL).contains(&hdr.network_protocol),
		"unsupported demo protocol {} (supported legacy range 13948..=14141, passthrough from 14155)",
		hdr.network_protocol
	);
	let emit = |stage, step| {
		progress(&UpgradeProgress {
			stage,
			step,
			total_steps: 2,
			elapsed_sec: start.elapsed().as_secs_f64(),
		})
	};
	emit("convert", 1);
	let threads = if crate::in_batch_worker() { 1 } else { ctx.threads };
	let bytes = if modern {
		src.to_vec()
	} else {
		(ctx.convert)(src, threads)?
	};
	let expected = if modern { hdr.network_protocol } else { TARGET_PROTOCOL };
	ensure!(
		read_demo_header(&bytes)?.network_protocol == expected,
		"unexpected converter output protocol"
	);
	emit("verify", 2);
	let events = event_rows(src)?;
	let (frames, packets) = verify_candidate_inproc(&bytes, &events)?;
	Ok(UpgradedDemoData {
		source_protocol: hdr.network_protocol,
		source_build: hdr.build_number,
		map_name: hdr.map_name,
		preserved_events: events.len(),
		mode: if modern { "ag2_native_passthrough" } else { MODE }.into(),
		stages: None,
		verification_frames: frames,
		verification_packets_checked: packets,
		output_bytes: bytes,
	})
}

pub fn upgrade_demo_to_path_with_progress<F>(
	source_path: &Path,
	out_path: &Path,
	ctx: &UpgraderContext,
	audit_only: bool,
	compute_hashes: bool,
	on_progress: F,
) -> Result<UpgradedDemoMeta>
where
	F: Fn(&UpgradeProgress) + Sync,
{
	let t_start = Instant::now();
	let emit_progress = |stage: &'static str, step: usize| {
		on_progress(&UpgradeProgress {
			stage,
			step,
			total_steps: 6,
			elapsed_sec: t_start.elapsed().as_secs_f64(),
		});
	};

	let src_bytes = SourceBytes::open(source_path)?;
	let src_len = src_bytes.len();
	let hdr = read_demo_header(&src_bytes)?;
	ensure!(
		hdr.network_protocol >= MIN_PRE_AG2_PROTOCOL,
		"unsupported source protocol {}",
		hdr.network_protocol
	);

	if hdr.network_protocol >= AG2_PROTOCOL_CUTOFF {
		let (src_sha, orig_events) = if compute_hashes {
			crate::maybe_join(|| sha256_upper(&src_bytes), || event_rows(&src_bytes))
		} else {
			(String::new(), event_rows(&src_bytes))
		};
		let orig_events = orig_events?;
		let preserved_events = orig_events.len();
		let (frames_n, pkts_n) = verify_candidate_inproc(&src_bytes, &orig_events)?;
		emit_progress("stage7_verify_and_write", 6);
		let out_sha = if audit_only {
			src_sha.clone()
		} else {
			let parent = out_path
				.parent()
				.filter(|p| !p.as_os_str().is_empty())
				.unwrap_or_else(|| Path::new("."));
			fs::create_dir_all(parent)?;
			let mut pending = tempfile::NamedTempFile::new_in(parent)
				.with_context(|| format!("create temporary output in {}", parent.display()))?;
			let _ = pending.as_file().set_len(src_bytes.len() as u64);
			pending
				.write_all(&src_bytes)
				.with_context(|| format!("write temporary output for {}", out_path.display()))?;
			pending
				.flush()
				.with_context(|| format!("flush temporary output for {}", out_path.display()))?;
			// Release source mmap before committing so in-place replacement works on Windows.
			drop(src_bytes);
			pending
				.persist(out_path)
				.with_context(|| format!("commit {}", out_path.display()))?;
			src_sha.clone()
		};
		return Ok(UpgradedDemoMeta {
			source: FilePin {
				path: source_path.display().to_string(),
				bytes: src_len,
				sha256: src_sha,
			},
			source_protocol: hdr.network_protocol,
			source_build: hdr.build_number,
			map_name: hdr.map_name,
			preserved_events,
			mode: "ag2_native_passthrough".to_owned(),
			stages: None,
			verification_frames: frames_n,
			verification_packets_checked: pkts_n,
			output: Some(FilePin {
				path: out_path.display().to_string(),
				bytes: src_len,
				sha256: out_sha,
			}),
			output_bytes_len: src_len as u64,
		});
	}
	let converted = upgrade_demo_bytes_with_progress(&src_bytes, ctx, on_progress)?;
	let src_sha = if compute_hashes {
		sha256_upper(&src_bytes)
	} else {
		String::new()
	};
	drop(src_bytes);
	let data = &converted.output_bytes;
	let out_sha = if compute_hashes {
		sha256_upper(data)
	} else {
		String::new()
	};
	if !audit_only {
		if let Some(dir) = out_path.parent().filter(|d| !d.as_os_str().is_empty()) {
			fs::create_dir_all(dir)?;
		}
		write_output_atomic(out_path, data)?;
	}
	Ok(UpgradedDemoMeta {
		source: FilePin {
			path: source_path.display().to_string(),
			bytes: src_len,
			sha256: src_sha,
		},
		source_protocol: converted.source_protocol,
		source_build: converted.source_build,
		map_name: converted.map_name,
		preserved_events: converted.preserved_events,
		mode: converted.mode,
		stages: None,
		verification_frames: converted.verification_frames,
		verification_packets_checked: converted.verification_packets_checked,
		output: Some(FilePin {
			path: out_path.display().to_string(),
			bytes: data.len(),
			sha256: out_sha,
		}),
		output_bytes_len: data.len() as u64,
	})
}
pub fn upgrade_clip_bytes(bytes: Vec<u8>, ctx: &UpgraderContext) -> Result<(Vec<u8>, bool)> {
	let protocol = crate::upgrader::wire::read_demo_protocol_from_bytes(&bytes)?;
	if protocol >= AG2_PROTOCOL_CUTOFF {
		return Ok((bytes, false));
	}
	let upgraded = upgrade_demo_bytes(&bytes, ctx)?;
	Ok((upgraded.output_bytes, true))
}

pub fn upgrade_clip_in_place(path: &Path, ctx: &UpgraderContext) -> Result<InPlaceUpgradeOutcome> {
	let t0 = Instant::now();
	let protocol = read_demo_protocol_from_file(path)?;
	if protocol >= AG2_PROTOCOL_CUTOFF {
		let bytes = fs::metadata(path)
			.with_context(|| format!("stat {}", path.display()))?
			.len();
		return Ok(InPlaceUpgradeOutcome::AlreadyCurrent { protocol, bytes });
	}
	let meta = upgrade_demo_to_path_with_progress(path, path, ctx, false, true, |_| {})?;
	let output_sha = meta.output.map(|o| o.sha256).unwrap_or_default();
	Ok(InPlaceUpgradeOutcome::Upgraded {
		source_protocol: meta.source_protocol,
		target_protocol: TARGET_PROTOCOL,
		map_name: meta.map_name,
		output_bytes: meta.output_bytes_len,
		sha256: output_sha,
		elapsed_sec: (t0.elapsed().as_secs_f64() * 100.0).round() / 100.0,
	})
}

pub fn upgrade_single(
	source_path: &Path,
	out_dir: &Path,
	ctx: &UpgraderContext,
	config: &UpgradeConfig,
) -> UpgradeReceipt {
	let t_total = Instant::now();
	let src_meta = match fs::metadata(source_path) {
		Ok(m) => m,
		Err(e) => {
			return UpgradeReceipt {
				schema: RECEIPT_SCHEMA,
				source: FilePin {
					path: source_path.display().to_string(),
					bytes: 0,
					sha256: String::new(),
				},
				source_protocol: 0,
				source_build: None,
				map_name: String::new(),
				preserved_events: 0,
				mode: "failed_io".to_owned(),
				stages: None,
				verification_frames: None,
				verification_packets_checked: None,
				output: None,
				audit_only: config.audit_only,
				elapsed_total_sec: t_total.elapsed().as_secs_f64(),
				status: "FAILED".to_owned(),
				error: Some(format!("read source failed: {e}")),
			};
		}
	};
	let src_len = src_meta.len() as usize;
	let receipt_path = out_dir.join("upgrade-receipt.json");
	let cand_path = out_dir.join("candidate.dem");

	let mut receipt = match upgrade_demo_to_path_with_progress(
		source_path,
		&cand_path,
		ctx,
		config.audit_only,
		!config.skip_hash,
		|_| {},
	) {
		Ok(meta) => UpgradeReceipt {
			schema: RECEIPT_SCHEMA,
			source: meta.source,
			source_protocol: meta.source_protocol,
			source_build: meta.source_build,
			map_name: meta.map_name,
			preserved_events: meta.preserved_events,
			mode: meta.mode,
			stages: meta.stages,
			verification_frames: Some(meta.verification_frames),
			verification_packets_checked: Some(meta.verification_packets_checked),
			output: meta.output,
			audit_only: config.audit_only,
			elapsed_total_sec: (t_total.elapsed().as_secs_f64() * 100.0).round() / 100.0,
			status: "OFFLINE_VERIFIED_V1".to_owned(),
			error: None,
		},
		Err(e) => {
			let hdr_info = fs::File::open(source_path).ok().and_then(|mut f| {
				use std::io::Read;
				let mut prefix = vec![0u8; src_len.min(1024 * 1024)];
				let n = f.read(&mut prefix).ok()?;
				prefix.truncate(n);
				read_demo_header(&prefix).ok()
			});
			let hdr_proto = hdr_info.as_ref().map_or(0, |h| h.network_protocol);
			let hdr_build = hdr_info.as_ref().and_then(|h| h.build_number);
			let hdr_map = hdr_info.as_ref().map_or_else(String::new, |h| h.map_name.clone());
			UpgradeReceipt {
				schema: RECEIPT_SCHEMA,
				source: FilePin {
					path: source_path.display().to_string(),
					bytes: src_len,
					sha256: String::new(),
				},
				source_protocol: hdr_proto,
				source_build: hdr_build,
				map_name: hdr_map,
				preserved_events: 0,
				mode: MODE.to_owned(),
				stages: None,
				verification_frames: None,
				verification_packets_checked: None,
				output: None,
				audit_only: config.audit_only,
				elapsed_total_sec: (t_total.elapsed().as_secs_f64() * 100.0).round() / 100.0,
				status: "FAILED".to_owned(),
				error: Some(format!("{e:#}")),
			}
		}
	};
	if let Err(err) = fs::create_dir_all(out_dir)
		.map_err(anyhow::Error::from)
		.and_then(|_| save_receipt_atomic(&receipt_path, &receipt))
	{
		receipt.status = "FAILED".to_owned();
		let prior = receipt.error.take().map(|error| format!("{error}. ")).unwrap_or_default();
		receipt.error = Some(format!("{prior}Could not save {}: {err:#}", receipt_path.display()));
	}
	receipt
}

// Neither an old target receipt nor a replaced input/output may satisfy --skip-existing.
// A hashless run is deliberately not a cache hit.
fn matches_receipt(path: &Path, pin: &serde_json::Value) -> bool {
	let Some(hash) = pin["sha256"].as_str().filter(|s| s.len() == 64) else { return false };
	let Ok(bytes) = SourceBytes::open(path) else { return false };
	pin["bytes"].as_u64() == Some(bytes.len() as u64) && sha256_upper(&bytes) == hash
}

#[derive(Clone, Debug, Serialize)]
pub struct BatchItemResult {
	pub stem: String,
	pub source: String,
	pub out_dir: String,
	pub map_name: String,
	pub source_protocol: u32,
	pub render_gate_mode: Option<String>,
	pub elapsed_sec: f64,
	pub status: String,
	pub error: Option<String>,
}

#[derive(Clone, Debug, Serialize)]
pub struct BatchSummary {
	pub schema: &'static str,
	pub input_dir: String,
	pub out_dir: String,
	pub workers: usize,
	pub audit_only: bool,
	pub total: usize,
	pub passed: usize,
	pub failed: usize,
	pub wall_sec: f64,
	pub results: Vec<BatchItemResult>,
}

pub fn discover_batch_demos(input_dir: &Path) -> Result<Vec<PathBuf>> {
	let mut demos = Vec::new();
	for entry in fs::read_dir(input_dir)? {
		let entry = entry?;
		let p = entry.path();
		if !p.is_file() {
			continue;
		}
		let Some(name) = p.file_name().and_then(|s| s.to_str()) else {
			continue;
		};
		let lower = name.to_ascii_lowercase();
		if lower.ends_with(".dem") && name != "candidate.dem" && !lower.contains("upgraded") {
			demos.push(p);
		}
	}
	demos.sort();
	Ok(demos)
}

pub fn upgrade_batch(
	input_dir: &Path,
	out_dir: &Path,
	ctx: &Arc<UpgraderContext>,
	config: &UpgradeConfig,
	workers: usize,
	skip_existing: bool,
) -> Result<BatchSummary> {
	upgrade_batch_with_progress(input_dir, out_dir, ctx, config, workers, skip_existing, |_, _, _| {})
}

const LARGE_DEMO_THRESHOLD_BYTES: u64 = 20 * 1024 * 1024;
const MAX_CONCURRENT_LARGE_DEMOS: usize = 4;

fn resolve_batch_concurrency(file_sizes: &[u64], resolved_workers: usize) -> (usize, bool) {
	if file_sizes.len() <= 1 || resolved_workers <= 1 {
		return (1, false);
	}
	let large_count = file_sizes
		.iter()
		.filter(|&&sz| sz >= LARGE_DEMO_THRESHOLD_BYTES)
		.count();
	if large_count * 2 >= file_sizes.len() {
		let outer = resolved_workers.min(file_sizes.len()).min(MAX_CONCURRENT_LARGE_DEMOS);
		let suppress_inner = outer >= resolved_workers;
		(outer, suppress_inner)
	} else {
		let outer = resolved_workers.min(file_sizes.len());
		let suppress_inner = resolved_workers > 1 && file_sizes.len() * 2 >= resolved_workers;
		(outer, suppress_inner)
	}
}

fn sort_paths_by_size_desc(paths: Vec<PathBuf>) -> Vec<(PathBuf, u64)> {
	let mut with_sizes: Vec<(PathBuf, u64)> = paths
		.into_iter()
		.map(|p| {
			let len = fs::metadata(&p).map(|m| m.len()).unwrap_or(0);
			(p, len)
		})
		.collect();
	// Longest-processing-time first (size proxy) prevents tail stragglers in the worker pool.
	with_sizes.sort_by_key(|(_, len)| std::cmp::Reverse(*len));
	with_sizes
}

fn run_pooled_batch<T, F>(items: &[(PathBuf, u64)], resolved_workers: usize, process: F) -> Result<Vec<(usize, T)>>
where
	T: Send,
	F: Fn(&Path, usize) -> T + Send + Sync,
{
	let sizes: Vec<u64> = items.iter().map(|(_, len)| *len).collect();
	let (outer_workers, suppress_inner_parallel) = resolve_batch_concurrency(&sizes, resolved_workers);
	let next_idx = std::sync::atomic::AtomicUsize::new(0);
	let results_buf = std::sync::Mutex::new(Vec::with_capacity(items.len()));
	let pool = rayon::ThreadPoolBuilder::new().num_threads(resolved_workers).build()?;
	pool.install(|| {
		(0..outer_workers).into_par_iter().for_each(|_| {
			let _batch_guard = crate::BatchWorkerGuard::enter(suppress_inner_parallel);
			loop {
				let idx = next_idx.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
				let Some((path, _)) = items.get(idx) else {
					break;
				};
				let value = process(path, (resolved_workers / outer_workers).max(1));
				results_buf.lock().unwrap().push((idx, value));
			}
		});
	});
	let mut indexed = results_buf.into_inner().unwrap();
	indexed.sort_by_key(|(idx, _)| *idx);
	Ok(indexed)
}

pub fn upgrade_batch_with_progress<F>(
	input_dir: &Path,
	out_dir: &Path,
	ctx: &Arc<UpgraderContext>,
	config: &UpgradeConfig,
	workers: usize,
	skip_existing: bool,
	on_item: F,
) -> Result<BatchSummary>
where
	F: Fn(&BatchItemResult, usize, usize) + Send + Sync,
{
	let demos = discover_batch_demos(input_dir)?;
	ensure!(!demos.is_empty(), "no .dem files found in {}", input_dir.display());
	fs::create_dir_all(out_dir)?;

	let resolved_workers = resolve_worker_count(workers).max(1);
	let total = demos.len();
	let completed = std::sync::atomic::AtomicUsize::new(0);
	let ordered = sort_paths_by_size_desc(demos);

	let t_wall = Instant::now();
	let indexed = run_pooled_batch(&ordered, resolved_workers, |src, threads| {
		let local = UpgraderContext::with_converter(ctx.convert, threads);
		let stem = src.file_stem().and_then(|s| s.to_str()).unwrap_or("demo").to_owned();
		let item_out = out_dir.join(&stem);
		let receipt_file = item_out.join("upgrade-receipt.json");
		let item = if skip_existing && receipt_file.is_file() {
			if let Ok(raw) = fs::read(&receipt_file) {
				if let Ok(val) = serde_json::from_slice::<serde_json::Value>(&raw) {
					if val.get("status").and_then(|v| v.as_str()) == Some("OFFLINE_VERIFIED_V1")
						&& val["schema"].as_str() == Some(RECEIPT_SCHEMA)
						&& matches_receipt(src, &val["source"])
						&& matches!(val["mode"].as_str(), Some(MODE | "ag2_native_passthrough"))
						&& (config.audit_only
							|| (val["audit_only"].as_bool() == Some(false) && matches_receipt(&item_out.join("candidate.dem"), &val["output"])))
					{
						Some(BatchItemResult {
							stem: stem.clone(),
							source: src.display().to_string(),
							out_dir: item_out.display().to_string(),
							map_name: val["map_name"].as_str().unwrap_or("").to_owned(),
							source_protocol: val["source_protocol"].as_u64().unwrap_or(0) as u32,
							render_gate_mode: val["stages"]["render_gate_mode"].as_str().map(str::to_owned),
							elapsed_sec: val["elapsed_total_sec"].as_f64().unwrap_or(0.0),
							status: "SKIPPED_EXISTING".to_owned(),
							error: None,
						})
					} else {
						None
					}
				} else {
					None
				}
			} else {
				None
			}
		} else {
			None
		};
		let item = if let Some(cached) = item {
			cached
		} else {
			let r = upgrade_single(src, &item_out, &local, config);
			eprintln!(
				"[rust-upgrade] {} | proto={} | map={} | {} ({:.1}s){}",
				stem,
				r.source_protocol,
				r.map_name,
				r.status,
				r.elapsed_total_sec,
				r.error.as_deref().map(|e| format!(" err={e}")).unwrap_or_default()
			);
			BatchItemResult {
				stem,
				source: src.display().to_string(),
				out_dir: item_out.display().to_string(),
				map_name: r.map_name,
				source_protocol: r.source_protocol,
				render_gate_mode: r.stages.as_ref().map(|s| s.render_gate_mode.clone()),
				elapsed_sec: r.elapsed_total_sec,
				status: r.status,
				error: r.error,
			}
		};
		let done = completed.fetch_add(1, std::sync::atomic::Ordering::Relaxed) + 1;
		on_item(&item, done, total);
		item
	})?;
	let mut results: Vec<BatchItemResult> = indexed.into_iter().map(|(_, item)| item).collect();
	results.sort_by(|a, b| a.stem.cmp(&b.stem));

	let passed = results
		.iter()
		.filter(|r| matches!(r.status.as_str(), "OFFLINE_VERIFIED_V1" | "SKIPPED_EXISTING"))
		.count();
	let failed = results.len() - passed;
	let summary = BatchSummary {
		schema: SUMMARY_SCHEMA,
		input_dir: input_dir.display().to_string(),
		out_dir: out_dir.display().to_string(),
		workers: resolved_workers,
		audit_only: config.audit_only,
		total: results.len(),
		passed,
		failed,
		wall_sec: (t_wall.elapsed().as_secs_f64() * 100.0).round() / 100.0,
		results,
	};
	write_output_atomic(
		&out_dir.join("batch-summary.json"),
		&serde_json::to_vec_pretty(&summary)?,
	)?;
	if failed > 0 {
		bail!("batch finished with {failed}/{} failures", summary.total);
	}
	Ok(summary)
}

pub fn upgrade_paths_in_place<F>(
	paths: &[PathBuf],
	ctx: &Arc<UpgraderContext>,
	workers: usize,
	on_item: F,
) -> Result<Vec<(PathBuf, std::result::Result<InPlaceUpgradeOutcome, String>)>>
where
	F: Fn(&Path, &std::result::Result<InPlaceUpgradeOutcome, String>, usize, usize) + Send + Sync,
{
	let ordered = sort_paths_by_size_desc(paths.to_vec());
	let total = ordered.len();
	let resolved_workers = resolve_worker_count(workers).max(1);
	let completed = std::sync::atomic::AtomicUsize::new(0);
	let indexed = run_pooled_batch(&ordered, resolved_workers, |p, threads| {
		let local = UpgraderContext::with_converter(ctx.convert, threads);
		let outcome = upgrade_clip_in_place(p, &local).map_err(|e| format!("{e:#}"));
		let done = completed.fetch_add(1, std::sync::atomic::Ordering::Relaxed) + 1;
		on_item(p, &outcome, done, total);
		(p.to_path_buf(), outcome)
	})?;
	Ok(indexed.into_iter().map(|(_, item)| item).collect())
}
