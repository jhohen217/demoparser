//! Source 2 CCompressedResourceManifest codec, svc_CreateStringTable codec,
//! animation table transplantation, secondary skeleton closure, agent model repair, and Nuke windows.

use crate::bitwriter::BitWriter as NetBitWriter;
use crate::upgrader::wire::{
    copy_bits_range, demo_frames, encode_frame, pb_edit_bytes, pb_edit_varint, pb_fields,
    pb_one_bytes, pb_one_varint, pb_opt_bytes, pb_opt_varint, pb_pack_bytes,
    read_net_messages_with_spans, rewrite_frames, sha256_upper, source2_resource_id,
    write_net_message, PbValue, VpkEntry,
};
use crate::{
    apply_scheduled_entity_writes_create_only, audit_restore_entity_fields,
    inspect_restore_typed_resource_field_writes, EntityFieldAuditQuery, ScheduledFieldWrite,
    ScheduledScalar,
};
use anyhow::{bail, ensure, Context, Result};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::path::{Path, PathBuf};

pub(crate) fn upgrader_cache_dir() -> PathBuf {
    let dockcase = Path::new(r"D:\demoparser\.scratch");
    if dockcase.is_dir() {
        dockcase.join(r"demo-upgrader\cache")
    } else {
        std::env::temp_dir().join("cs2-demo-upgrader-cache")
    }
}

const MAX_MANIFEST_BYTES: usize = 16 * 1024 * 1024;
const MAX_TABLE_COUNT: usize = 0xFFFF;
const MAX_STRING_BYTES: usize = 1024 * 1024;
const ANIM_TABLE_NAMES: [&[u8]; 2] = [b"AnimTaskTypes", b"AnimAssetData"];
const ASSET_TABLE: &[u8] = b"AnimAssetData";
const WEAPON_SKELETON_PREFIX: &str = "animation/skeletons/weapons/";

// ============================================================================
// 1. CCompressedResourceManifest Bitstream & Valve LZSS Codec
// ============================================================================

struct BitReader<'a> {
    data: &'a [u8],
    bitpos: usize,
}

impl<'a> BitReader<'a> {
    fn new(data: &'a [u8]) -> Self {
        Self { data, bitpos: 0 }
    }

    fn remaining_bits(&self) -> usize {
        self.data.len() * 8 - self.bitpos
    }

    fn read(&mut self, count: usize) -> Result<u32> {
        ensure!(
            count <= 32 && self.bitpos + count <= self.data.len() * 8,
            "truncated bitstream"
        );
        let mut value = 0u32;
        for bit in 0..count {
            let b = (self.data[self.bitpos >> 3] >> (self.bitpos & 7)) & 1;
            value |= u32::from(b) << bit;
            self.bitpos += 1;
        }
        Ok(value)
    }

    fn read_bytes(&mut self, count: usize) -> Result<Vec<u8>> {
        ensure!(
            self.bitpos + count * 8 <= self.data.len() * 8,
            "truncated byte sequence"
        );
        let mut out = Vec::with_capacity(count);
        for _ in 0..count {
            out.push(self.read(8)? as u8);
        }
        Ok(out)
    }

    fn read_c_string(&mut self) -> Result<String> {
        let mut buf = Vec::new();
        while buf.len() < MAX_STRING_BYTES {
            let b = self.read(8)? as u8;
            if b == 0 {
                return String::from_utf8(buf).context("manifest string is not UTF-8");
            }
            buf.push(b);
        }
        bail!("manifest string exceeds size bound")
    }

    fn read_raw_c_string(&mut self) -> Result<Vec<u8>> {
        let mut buf = Vec::new();
        while buf.len() < MAX_STRING_BYTES {
            let b = self.read(8)? as u8;
            if b == 0 {
                return Ok(buf);
            }
            buf.push(b);
        }
        bail!("string-table key exceeds size bound")
    }

    fn ubv(&mut self) -> Result<u32> {
        let first = self.read(6)?;
        match first & 0b11_0000 {
            0b01_0000 => Ok((first & 15) | (self.read(4)? << 4)),
            0b10_0000 => Ok((first & 15) | (self.read(8)? << 4)),
            0b11_0000 => Ok((first & 15) | (self.read(28)? << 4)),
            _ => Ok(first),
        }
    }

    fn varint(&mut self) -> Result<u32> {
        let mut value = 0u32;
        for shift in (0..35).step_by(7) {
            let b = self.read(8)?;
            value |= (b & 127) << shift;
            if b < 128 {
                return Ok(value);
            }
        }
        bail!("oversized network string-table varint")
    }
}

struct BitWriter {
    data: Vec<u8>,
    bitpos: usize,
}

impl BitWriter {
    fn new() -> Self {
        Self {
            data: Vec::new(),
            bitpos: 0,
        }
    }

    fn write(&mut self, value: u32, count: usize) -> Result<()> {
        ensure!(count <= 32, "bit width exceeds 32");
        if count < 32 {
            ensure!(value < (1u32 << count), "value {value} does not fit {count} bits");
        }
        for bit in 0..count {
            if self.bitpos % 8 == 0 {
                self.data.push(0);
            }
            if ((value >> bit) & 1) != 0 {
                self.data[self.bitpos >> 3] |= 1u8 << (self.bitpos & 7);
            }
            self.bitpos += 1;
        }
        Ok(())
    }

    fn write_bytes(&mut self, data: &[u8]) -> Result<()> {
        for &b in data {
            self.write(u32::from(b), 8)?;
        }
        Ok(())
    }

    fn write_bits(&mut self, data: &[u8], bit_count: usize) -> Result<()> {
        ensure!(bit_count <= data.len() * 8, "bit count exceeds buffer");
        for i in 0..bit_count {
            let b = (data[i >> 3] >> (i & 7)) & 1;
            self.write(u32::from(b), 1)?;
        }
        Ok(())
    }

    fn write_c_string_str(&mut self, value: &str) -> Result<()> {
        ensure!(value.is_ascii(), "manifest strings must be ASCII");
        let bytes = value.as_bytes();
        ensure!(
            bytes.len() <= MAX_STRING_BYTES && !bytes.contains(&0),
            "manifest string invalid"
        );
        self.write_bytes(bytes)?;
        self.write(0, 8)
    }

    fn write_raw_c_string(&mut self, bytes: &[u8]) -> Result<()> {
        ensure!(!bytes.contains(&0), "string-table key contains NUL");
        self.write_bytes(bytes)?;
        self.write(0, 8)
    }

    fn ubv(&mut self, value: u32) -> Result<()> {
        if value <= 0xF {
            self.write(value, 6)
        } else if value <= 0xFF {
            self.write((value & 15) | 0b01_0000, 6)?;
            self.write(value >> 4, 4)
        } else if value <= 0xFFF {
            self.write((value & 15) | 0b10_0000, 6)?;
            self.write(value >> 4, 8)
        } else {
            self.write((value & 15) | 0b11_0000, 6)?;
            self.write(value >> 4, 28)
        }
    }

    fn varint(&mut self, mut value: u32) -> Result<()> {
        while value > 127 {
            self.write((value & 127) | 128, 8)?;
            value >>= 7;
        }
        self.write(value, 8)
    }

    fn finish(self) -> Vec<u8> {
        self.data
    }
}

#[inline]
fn index_width(count: usize) -> usize {
    if count <= 1 {
        1
    } else {
        (usize::BITS - (count - 1).leading_zeros()) as usize
    }
}

fn copy_lzss(source: &[u8], expected_size: usize) -> Result<Vec<u8>> {
    ensure!(
        source.len() >= 10 && &source[..4] == b"LZSS",
        "compressed manifest payload lacks LZSS header"
    );
    let declared = u32::from_le_bytes(source[4..8].try_into().unwrap()) as usize;
    ensure!(
        declared == expected_size && declared <= MAX_MANIFEST_BYTES,
        "LZSS declared size mismatch"
    );
    let mut src = 8usize;
    let mut out = Vec::with_capacity(declared);
    let mut cmd = 0u8;
    let mut slot = 0u8;
    let mut terminated = false;

    let take = |s: &mut usize| -> Result<u8> {
        ensure!(*s < source.len(), "truncated LZSS input");
        let v = source[*s];
        *s += 1;
        Ok(v)
    };

    while !terminated {
        if slot == 0 {
            cmd = take(&mut src)?;
        }
        slot = (slot + 1) & 7;
        if (cmd & 1) != 0 {
            let pos_hi = usize::from(take(&mut src)?);
            let pos_len = usize::from(take(&mut src)?);
            let dist_minus_1 = (pos_hi << 4) | (pos_len >> 4);
            let count = (pos_len & 0x0F) + 1;
            if count == 1 {
                terminated = true;
                break;
            }
            ensure!(dist_minus_1 < out.len(), "LZSS back-reference precedes output");
            ensure!(out.len() + count <= declared, "LZSS output exceeds declared size");
            for _ in 0..count {
                let b = out[out.len() - dist_minus_1 - 1];
                out.push(b);
            }
        } else {
            ensure!(out.len() < declared, "LZSS output exceeds declared size");
            out.push(take(&mut src)?);
        }
        cmd >>= 1;
    }

    ensure!(terminated && src == source.len() && out.len() == declared, "invalid LZSS terminator/length");
    Ok(out)
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ResourceEntry {
    pub directory_index: usize,
    pub basename: String,
    pub extension_index: usize,
}

#[derive(Clone, Debug)]
pub struct ResourceManifest {
    pub extensions: Vec<String>,
    pub directories: Vec<String>,
    pub entries: Vec<ResourceEntry>,
    pub compressed: bool,
    pub original_bytes: Vec<u8>,
    pub trailing_body_bits: usize,
    pub trailing_body_value: u32,
}

impl ResourceManifest {
    pub fn decode(data: &[u8]) -> Result<Self> {
        ensure!(!data.is_empty() && data.len() <= MAX_MANIFEST_BYTES, "invalid manifest size");
        let mut r = BitReader::new(data);
        let compressed = r.read(1)? != 0;
        let payload_size = r.read(24)? as usize;
        let expected_total = (25 + payload_size * 8 + 7) / 8;
        ensure!(expected_total == data.len(), "manifest envelope size mismatch");
        let payload = r.read_bytes(payload_size)?;
        let body = if compressed {
            ensure!(payload.len() >= 8 && &payload[..4] == b"LZSS", "invalid LZSS header");
            let declared = u32::from_le_bytes(payload[4..8].try_into().unwrap()) as usize;
            copy_lzss(&payload, declared)?
        } else {
            payload
        };

        let mut br = BitReader::new(&body);
        let ext_count = br.read(16)? as usize;
        let dir_count = br.read(16)? as usize;
        let res_count = br.read(16)? as usize;
        ensure!(
            ext_count.max(dir_count).max(res_count) <= MAX_TABLE_COUNT,
            "manifest count exceeds u16 limit"
        );
        ensure!(
            res_count == 0 || (ext_count > 0 && dir_count > 0),
            "resource records require non-empty dictionaries"
        );
        let mut extensions = Vec::with_capacity(ext_count);
        for _ in 0..ext_count {
            extensions.push(br.read_c_string()?);
        }
        let mut directories = Vec::with_capacity(dir_count);
        for _ in 0..dir_count {
            directories.push(br.read_c_string()?);
        }
        let ext_w = index_width(ext_count);
        let dir_w = index_width(dir_count);
        let mut entries = Vec::with_capacity(res_count);
        for _ in 0..res_count {
            let directory_index = br.read(dir_w)? as usize;
            let basename = br.read_c_string()?;
            let extension_index = br.read(ext_w)? as usize;
            ensure!(
                directory_index < dir_count && extension_index < ext_count,
                "resource record index out of bounds"
            );
            entries.push(ResourceEntry {
                directory_index,
                basename,
                extension_index,
            });
        }
        let trailing_body_bits = br.remaining_bits();
        let trailing_body_value = if trailing_body_bits > 0 {
            br.read(trailing_body_bits)?
        } else {
            0
        };
        Ok(Self {
            extensions,
            directories,
            entries,
            compressed,
            original_bytes: data.to_vec(),
            trailing_body_bits,
            trailing_body_value,
        })
    }

    pub fn paths(&self) -> Result<Vec<String>> {
        let mut out = Vec::with_capacity(self.entries.len());
        for e in &self.entries {
            let dir = self.directories.get(e.directory_index).context("bad dir index")?;
            let ext = self.extensions.get(e.extension_index).context("bad ext index")?;
            out.push(format!("{dir}{}.{ext}", e.basename));
        }
        Ok(out)
    }

    fn split_canonical_path(path: &str) -> Result<(String, String, String)> {
        ensure!(
            !path.is_empty() && !path.starts_with('/') && !path.contains('\\') && path == path.to_ascii_lowercase(),
            "non-canonical resource path: {path}"
        );
        let (dir, filename) = match path.rsplit_once('/') {
            Some((d, f)) => (format!("{d}/"), f),
            None => (String::new(), path),
        };
        let (base, ext) = filename.rsplit_once('.').context("resource path missing extension")?;
        ensure!(!base.is_empty() && !ext.is_empty(), "empty basename/extension");
        Ok((dir, base.to_owned(), ext.to_owned()))
    }

    pub fn replace_paths(&mut self, replacements: &BTreeMap<String, String>) -> Result<()> {
        let current = self.paths()?;
        let cur_set: HashSet<&str> = current.iter().map(String::as_str).collect();
        for src in replacements.keys() {
            ensure!(cur_set.contains(src.as_str()), "replacement source {src} missing from manifest");
        }
        let mut directories = self.directories.clone();
        let mut extensions = self.extensions.clone();
        let mut rebuilt = Vec::with_capacity(self.entries.len());

        for (entry, orig_path) in self.entries.iter().zip(&current) {
            let Some(target) = replacements.get(orig_path) else {
                rebuilt.push(entry.clone());
                continue;
            };
            if target == orig_path {
                rebuilt.push(entry.clone());
                continue;
            }
            let (dir, mut base, ext) = Self::split_canonical_path(target)?;
            let dir_no_slash = dir.strip_suffix('/').unwrap_or(&dir);
            let preferred_dir_matches = directories
                .get(entry.directory_index)
                .is_some_and(|v| v == &dir || v == dir_no_slash);
            let dir_idx = if preferred_dir_matches {
                entry.directory_index
            } else if let Some(pos) = directories.iter().position(|v| v == &dir || v == dir_no_slash) {
                pos
            } else {
                let idx = directories.len();
                directories.push(dir.clone());
                idx
            };
            if !dir.is_empty() && directories[dir_idx] == dir_no_slash {
                base = format!("/{base}");
            }
            let ext_idx = if extensions.get(entry.extension_index).is_some_and(|v| v == &ext) {
                entry.extension_index
            } else if let Some(pos) = extensions.iter().position(|v| v == &ext) {
                pos
            } else {
                let idx = extensions.len();
                extensions.push(ext);
                idx
            };
            rebuilt.push(ResourceEntry {
                directory_index: dir_idx,
                basename: base,
                extension_index: ext_idx,
            });
        }
        self.directories = directories;
        self.extensions = extensions;
        self.entries = rebuilt;
        Ok(())
    }

    pub fn append_paths(&mut self, paths: &[String]) -> Result<bool> {
        if paths.is_empty() {
            return Ok(false);
        }
        let mut cur_set: HashSet<String> = self.paths()?.into_iter().collect();
        let mut directories = self.directories.clone();
        let mut extensions = self.extensions.clone();
        let mut appended = false;
        for target in paths {
            if !cur_set.insert(target.clone()) {
                continue;
            }
            let (dir, mut base, ext) = Self::split_canonical_path(target)?;
            let dir_no_slash = dir.strip_suffix('/').unwrap_or(&dir);
            let dir_idx = if let Some(pos) = directories.iter().position(|v| v == &dir || v == dir_no_slash) {
                pos
            } else {
                let idx = directories.len();
                directories.push(dir.clone());
                idx
            };
            if !dir.is_empty() && directories[dir_idx] == dir_no_slash {
                base = format!("/{base}");
            }
            let ext_idx = if let Some(pos) = extensions.iter().position(|v| v == &ext) {
                pos
            } else {
                let idx = extensions.len();
                extensions.push(ext);
                idx
            };
            self.entries.push(ResourceEntry {
                directory_index: dir_idx,
                basename: base,
                extension_index: ext_idx,
            });
            appended = true;
        }
        if appended {
            self.directories = directories;
            self.extensions = extensions;
        }
        Ok(appended)
    }

    pub fn encode_uncompressed(&self) -> Result<Vec<u8>> {
        let counts = [self.extensions.len(), self.directories.len(), self.entries.len()];
        ensure!(
            counts.iter().all(|&c| c <= MAX_TABLE_COUNT),
            "manifest table exceeds u16 count"
        );
        let ext_w = index_width(self.extensions.len());
        let dir_w = index_width(self.directories.len());
        let mut w = BitWriter::new();
        for c in counts {
            w.write(c as u32, 16)?;
        }
        for s in &self.extensions {
            w.write_c_string_str(s)?;
        }
        for s in &self.directories {
            w.write_c_string_str(s)?;
        }
        for e in &self.entries {
            w.write(e.directory_index as u32, dir_w)?;
            w.write_c_string_str(&e.basename)?;
            w.write(e.extension_index as u32, ext_w)?;
        }
        ensure!(self.trailing_body_bits <= 7, "trailing body bits > 7");
        let pad = (8 - (w.bitpos % 8)) % 8;
        if pad > 0 {
            let val = if self.trailing_body_bits == pad {
                self.trailing_body_value
            } else {
                0
            };
            w.write(val, pad)?;
        }
        let body = w.finish();
        ensure!(body.len() <= 0x00FF_FFFF, "manifest body exceeds 24-bit length");
        let mut env = BitWriter::new();
        env.write(0, 1)?;
        env.write(body.len() as u32, 24)?;
        env.write_bytes(&body)?;
        Ok(env.finish())
    }
}

#[derive(Clone, Debug)]
pub struct ManifestRecord {
    pub command: u32,
    pub tick: i32,
    pub msg_type: u32,
    pub manifest_sha256: String,
}

pub fn manifest_paths_before_playback(demo: &[u8]) -> Result<BTreeMap<String, ManifestRecord>> {
    let mut found = BTreeMap::new();
    for f in demo_frames(demo)? {
        let kind = f.kind();
        if kind == 7 || kind == 13 {
            break;
        }
        if kind != 8 {
            continue;
        }
        let dec = f.decoded_payload()?;
        for field in pb_fields(&dec)? {
            if field.number != 3 {
                continue;
            }
            if let PbValue::Bytes(stream) = field.value {
                for msg in read_net_messages_with_spans(stream)? {
                    let Some(tag) = (match msg.msg_type {
                        8 => Some(8u32),
                        9 => Some(2u32),
                        40 => Some(20u32),
                        _ => None,
                    }) else {
                        continue;
                    };
                    if let Some(blob) = pb_opt_bytes(&msg.payload, tag)? {
                        if blob.is_empty() {
                            continue;
                        }
                        let sha = sha256_upper(blob);
                        let paths = ResourceManifest::decode(blob)?.paths()?;
                        for p in paths {
                            found.entry(p).or_insert_with(|| ManifestRecord {
                                command: kind,
                                tick: f.tick_i32(),
                                msg_type: msg.msg_type,
                                manifest_sha256: sha.clone(),
                            });
                        }
                    }
                }
            }
        }
    }
    Ok(found)
}

/// Apply multiple resource manifest replacement batches in a single `rewrite_frames` pass.
/// Each batch specifies `(replacements_map, expected_manifest_sha, retain_originals)`.
pub fn repair_resource_manifests_batch(
    demo: &[u8],
    batches: &[(BTreeMap<String, String>, Option<String>, bool)],
) -> Result<(Vec<u8>, usize)> {
    let active: Vec<(&BTreeMap<String, String>, HashSet<&str>, Option<&str>, bool)> = batches
        .iter()
        .filter(|(rep, _, _)| !rep.is_empty())
        .map(|(rep, sha, retain)| {
            let targets: HashSet<&str> = rep.keys().map(String::as_str).collect();
            (rep, targets, sha.as_deref(), *retain)
        })
        .collect();
    if active.is_empty() {
        return Ok((demo.to_vec(), 0));
    }
    let mut edited_manifests = 0usize;

    let edit_blob = |blob: &[u8]| -> Result<Vec<u8>> {
        if blob.is_empty() {
            return Ok(Vec::new());
        }
        let mut parsed_opt: Option<ResourceManifest> = None;
        let mut cur_blob = blob.to_vec();
        let mut blob_sha_checked = false;
        let mut modified = false;

        for (replacements, targets, expected_manifest_sha, retain_originals) in &active {
            let mut parsed = match parsed_opt.take() {
                Some(p) => p,
                None => ResourceManifest::decode(&cur_blob)?,
            };
            let before = parsed.paths()?;
            let hits: HashSet<&str> = before
                .iter()
                .filter(|p| targets.contains(p.as_str()))
                .map(String::as_str)
                .collect();
            if hits.is_empty() {
                parsed_opt = Some(parsed);
                continue;
            }
            ensure!(
                hits.len() == targets.len(),
                "target manifest contains only partial replacement mapping"
            );
            if !blob_sha_checked {
                if let Some(exp) = expected_manifest_sha {
                    ensure!(sha256_upper(blob) == *exp, "target manifest SHA mismatch");
                }
                blob_sha_checked = true;
            }
            if *retain_originals {
                let original_entries = parsed.entries.clone();
                parsed.replace_paths(replacements)?;
                let mut appended = Vec::new();
                for (orig_path, entry) in before.iter().zip(parsed.entries.iter()) {
                    if replacements.contains_key(orig_path) {
                        appended.push(entry.clone());
                    }
                }
                parsed.entries = original_entries;
                parsed.entries.extend(appended);
            } else {
                parsed.replace_paths(replacements)?;
            }
            modified = true;
            parsed_opt = Some(parsed);
        }
        if !modified {
            return Ok(cur_blob);
        }
        cur_blob = parsed_opt.unwrap().encode_uncompressed()?;
        Ok(cur_blob)
    };

    let out = rewrite_frames(demo, |frame| {
        let kind = frame.kind();
        if !matches!(kind, 7 | 8 | 13 | 15) {
            return Ok(None);
        }
        let decoded = frame.decoded_payload()?;
        let mut edit_stream = |stream: &[u8]| -> Result<Vec<u8>> {
            let parsed = read_net_messages_with_spans(stream)?;
            let mut changed = false;
            let mut w = NetBitWriter::new();
            let mut cursor = 0usize;
            for msg in &parsed {
                if msg.raw_bits_start > cursor {
                    copy_bits_range(&mut w, stream, cursor, msg.raw_bits_start);
                }
                let tag = match msg.msg_type {
                    8 => Some(8u32),
                    9 => Some(2u32),
                    40 => Some(20u32),
                    _ => None,
                };
                if let Some(tag) = tag {
                    if let Some(blob) = pb_opt_bytes(&msg.payload, tag)? {
                        if !blob.is_empty() {
                            let new_blob = edit_blob(blob)?;
                            if new_blob.as_slice() != blob {
                                let new_body = pb_edit_bytes(&msg.payload, tag, |_| Ok(new_blob.clone()))?;
                                write_net_message(&mut w, msg.msg_type, &new_body);
                                edited_manifests += 1;
                                changed = true;
                                cursor = msg.raw_bits_end;
                                continue;
                            }
                        }
                    }
                }
                copy_bits_range(&mut w, stream, msg.raw_bits_start, msg.raw_bits_end);
                cursor = msg.raw_bits_end;
            }
            if !changed {
                return Ok(stream.to_vec());
            }
            let total_bits = stream.len() * 8;
            if cursor < total_bits {
                copy_bits_range(&mut w, stream, cursor, total_bits);
            }
            Ok(w.finish())
        };

        let updated = if kind == 13 {
            if pb_opt_bytes(&decoded, 2)?.is_none() {
                return Ok(None);
            }
            pb_edit_bytes(&decoded, 2, |pkt| {
                if pb_opt_bytes(pkt, 3)?.is_none() {
                    return Ok(pkt.to_vec());
                }
                pb_edit_bytes(pkt, 3, &mut edit_stream)
            })?
        } else if kind == 15 {
            let mut rebuilt = Vec::with_capacity(decoded.len());
            for field in pb_fields(&decoded)? {
                if field.number == 3 {
                    let PbValue::Bytes(stream) = field.value else {
                        bail!("unexpected SpawnGroups field 3 wire type {}", field.wire_type);
                    };
                    let new_stream = edit_stream(stream)?;
                    if new_stream.as_slice() != stream {
                        rebuilt.extend_from_slice(&pb_pack_bytes(3, &new_stream));
                        continue;
                    }
                }
                rebuilt.extend_from_slice(field.raw);
            }
            rebuilt
        } else {
            if pb_opt_bytes(&decoded, 3)?.is_none() {
                return Ok(None);
            }
            pb_edit_bytes(&decoded, 3, &mut edit_stream)?
        };
        if updated == decoded {
            return Ok(None);
        }
        Ok(Some(encode_frame(frame.cmd_raw, frame.tick_raw, &updated)?))
    })?;
    Ok((out, edited_manifests))
}

/// Apply all deferred non-entity frame edits after Stage 6 in at most ONE pass (or zero work when
/// nothing needs patching):
/// - Stage 3 resource manifest batches (`kinds 7 | 8 | 13 | 15`)
/// - Missing `instancebaseline` class backfill (`kinds 6 | 8 | 13`)
/// - Rare `CMD_PACKET` `ServerInfo` protocol patch if any ordinary packet carried `msg_type == 40`.
struct ManifestBatchEntry {
    replacements: BTreeMap<String, String>,
    targets: HashSet<String>,
    expected_manifest_sha: Option<String>,
    retain_originals: bool,
}

pub(crate) type BaselineRemapper<'a> =
    dyn Fn(u32, &[u8]) -> Result<Option<Vec<u8>>> + Sync + 'a;

/// Precomputed immutable configuration for fused Stage 6 per-frame patching (`Send + Sync`).
pub(crate) struct Stage6FramePatcherConfig<'a> {
    batches: Vec<ManifestBatchEntry>,
    extra_append_paths: Vec<String>,
    primary_manifest_sha: Option<String>,
    missing_baseline_cids: BTreeSet<u32>,
    empty_baseline: Option<Vec<u8>>,
    baseline_remapper: Option<&'a BaselineRemapper<'a>>,
    server_info_packet_frames: HashSet<usize>,
    manifest_packet_frames: HashSet<usize>,
    expected_src_proto: u32,
    target_proto: u32,
    scrub_userinfo: bool,
    userinfo_table_id: Option<u32>,
    userinfo_table_format: Option<StringTableFormat>,
    userinfo_packet_frames: HashSet<usize>,
}

impl<'a> Stage6FramePatcherConfig<'a> {
    #[allow(clippy::too_many_arguments)]
    pub(crate) fn new(
        batches: &[(BTreeMap<String, String>, Option<String>, bool)],
        extra_append_paths: &[String],
        primary_manifest_sha: Option<String>,
        missing_baseline_cids: &BTreeSet<u32>,
        baseline_remapper: Option<&'a BaselineRemapper<'a>>,
        server_info_packet_frames: &[usize],
        manifest_packet_frames: &[usize],
        expected_src_proto: u32,
        target_proto: u32,
        scrub_userinfo: bool,
        userinfo_table_id: Option<u32>,
        userinfo_table_format: Option<StringTableFormat>,
        userinfo_packet_frames: &[usize],
    ) -> Result<Self> {
        let active: Vec<ManifestBatchEntry> = batches
            .iter()
            .filter(|(rep, _, _)| !rep.is_empty())
            .map(|(rep, sha, retain)| ManifestBatchEntry {
                targets: rep.keys().cloned().collect(),
                replacements: rep.clone(),
                expected_manifest_sha: sha.clone(),
                retain_originals: *retain,
            })
            .collect();
        let empty_baseline = if !missing_baseline_cids.is_empty() {
            Some(empty_baseline_payload()?)
        } else {
            None
        };
        Ok(Self {
            batches: active,
            extra_append_paths: extra_append_paths.to_vec(),
            primary_manifest_sha,
            missing_baseline_cids: missing_baseline_cids.clone(),
            empty_baseline,
            baseline_remapper,
            server_info_packet_frames: server_info_packet_frames.iter().copied().collect(),
            manifest_packet_frames: manifest_packet_frames.iter().copied().collect(),
            expected_src_proto,
            target_proto,
            scrub_userinfo,
            userinfo_table_id,
            userinfo_table_format,
            userinfo_packet_frames: userinfo_packet_frames.iter().copied().collect(),
        })
    }

    pub(crate) fn has_any_work(&self) -> bool {
        !self.batches.is_empty()
            || !self.extra_append_paths.is_empty()
            || !self.missing_baseline_cids.is_empty()
            || self.baseline_remapper.is_some()
            || !self.server_info_packet_frames.is_empty()
            || self.scrub_userinfo
    }

    pub(crate) fn has_string_or_manifest_work(&self) -> bool {
        !self.batches.is_empty()
            || !self.extra_append_paths.is_empty()
            || !self.missing_baseline_cids.is_empty()
            || self.baseline_remapper.is_some()
            || self.scrub_userinfo
    }

    pub(crate) fn packet_patch_frames(&self) -> ahash::AHashSet<usize> {
        let mut set = ahash::AHashSet::with_capacity(
            self.server_info_packet_frames.len()
                + self.manifest_packet_frames.len()
                + self.userinfo_packet_frames.len(),
        );
        set.extend(self.server_info_packet_frames.iter().copied());
        if !self.batches.is_empty() || !self.extra_append_paths.is_empty() {
            set.extend(self.manifest_packet_frames.iter().copied());
        }
        if self.scrub_userinfo {
            set.extend(self.userinfo_packet_frames.iter().copied());
        }
        set
    }

    fn edit_manifest_blob(&self, blob: &[u8]) -> Result<Vec<u8>> {
        if blob.is_empty() || (self.batches.is_empty() && self.extra_append_paths.is_empty()) {
            return Ok(blob.to_vec());
        }
        let mut parsed_opt: Option<ResourceManifest> = None;
        let cur_blob = blob.to_vec();
        let mut blob_sha: Option<String> = None;
        let mut blob_sha_checked = false;
        let mut modified = false;

        for batch in &self.batches {
            let mut parsed = match parsed_opt.take() {
                Some(p) => p,
                None => ResourceManifest::decode(&cur_blob)?,
            };
            let before = parsed.paths()?;
            let hits: HashSet<&str> = before
                .iter()
                .filter(|p| batch.targets.contains(p.as_str()))
                .map(String::as_str)
                .collect();
            if hits.is_empty() {
                parsed_opt = Some(parsed);
                continue;
            }
            ensure!(
                hits.len() == batch.targets.len(),
                "target manifest contains only partial replacement mapping"
            );
            if !blob_sha_checked {
                if let Some(ref exp) = batch.expected_manifest_sha {
                    let actual = blob_sha.get_or_insert_with(|| sha256_upper(blob));
                    ensure!(actual == exp, "target manifest SHA mismatch");
                }
                blob_sha_checked = true;
            }
            if batch.retain_originals {
                let original_entries = parsed.entries.clone();
                parsed.replace_paths(&batch.replacements)?;
                let mut appended = Vec::new();
                for (orig_path, entry) in before.iter().zip(parsed.entries.iter()) {
                    if batch.replacements.contains_key(orig_path) {
                        appended.push(entry.clone());
                    }
                }
                parsed.entries = original_entries;
                parsed.entries.extend(appended);
            } else {
                parsed.replace_paths(&batch.replacements)?;
            }
            modified = true;
            parsed_opt = Some(parsed);
        }
        if !self.extra_append_paths.is_empty() {
            let matches_primary = self.primary_manifest_sha.as_deref().is_none_or(|exp| {
                let actual = blob_sha.get_or_insert_with(|| sha256_upper(blob));
                actual == exp
            });
            if matches_primary {
                let mut parsed = match parsed_opt.take() {
                    Some(p) => p,
                    None => ResourceManifest::decode(&cur_blob)?,
                };
                if parsed.append_paths(&self.extra_append_paths)? {
                    modified = true;
                }
                parsed_opt = Some(parsed);
            }
        }
        if !modified {
            return Ok(cur_blob);
        }
        parsed_opt.unwrap().encode_uncompressed()
    }
}

/// Patch a single decoded (uncompressed) demo frame in Stage 6. Returns `Ok(None)` when unchanged.
pub(crate) fn patch_stage6_frame(
    kind: u32,
    ordinal: usize,
    decoded: &[u8],
    cfg: &Stage6FramePatcherConfig<'_>,
) -> Result<Option<Vec<u8>>> {
    let has_manifests = !cfg.batches.is_empty() || !cfg.extra_append_paths.is_empty();
    let has_baselines = !cfg.missing_baseline_cids.is_empty() || cfg.baseline_remapper.is_some();
    let patch_pkt_si = kind == 7 && cfg.server_info_packet_frames.contains(&ordinal);
    let patch_pkt_ui = kind == 7 && cfg.scrub_userinfo && cfg.userinfo_packet_frames.contains(&ordinal);
    let want_manifests = has_manifests
        && (matches!(kind, 8 | 13 | 15)
            || (kind == 7 && cfg.manifest_packet_frames.contains(&ordinal)));
    let want_baselines = has_baselines && matches!(kind, 6 | 8 | 13);
    let want_userinfo_st = cfg.scrub_userinfo && matches!(kind, 6 | 13);
    let want_userinfo_msgs = cfg.scrub_userinfo && (matches!(kind, 8 | 13) || patch_pkt_ui);
    if !want_manifests
        && !want_baselines
        && !patch_pkt_si
        && !want_userinfo_st
        && !want_userinfo_msgs
    {
        return Ok(None);
    }

    let edit_stream =
        |stream: &[u8], do_baselines: bool, do_si: bool, do_userinfo: bool| -> Result<Vec<u8>> {
            let parsed = read_net_messages_with_spans(stream)?;
            let mut changed = false;
            let mut w = NetBitWriter::new();
            let mut cursor = 0usize;
            for msg in &parsed {
                if msg.raw_bits_start > cursor {
                    copy_bits_range(&mut w, stream, cursor, msg.raw_bits_start);
                }
                if do_si && msg.msg_type == 40 {
                    let mut body = pb_edit_varint(&msg.payload, 1, |old| {
                        ensure!(
                            old as u32 == cfg.expected_src_proto || old as u32 == cfg.target_proto,
                            "unexpected ServerInfo protocol {old}"
                        );
                        Ok(u64::from(cfg.target_proto))
                    })?;
                    ensure!(
                        body.len() == msg.payload.len(),
                        "protocol patch changed ServerInfo payload length"
                    );
                    if has_manifests {
                        if let Some(blob) = pb_opt_bytes(&body, 20)? {
                            if !blob.is_empty() {
                                let new_blob = cfg.edit_manifest_blob(blob)?;
                                if new_blob.as_slice() != blob {
                                    body = pb_edit_bytes(&body, 20, |_| Ok(new_blob.clone()))?;
                                }
                            }
                        }
                    }
                    if body.as_slice() != msg.payload.as_slice() {
                        write_net_message(&mut w, msg.msg_type, &body);
                        changed = true;
                        cursor = msg.raw_bits_end;
                        continue;
                    }
                } else if do_baselines
                    && msg.msg_type == 44
                    && pb_opt_bytes(&msg.payload, 1)? == Some(BASELINE_TABLE)
                {
                    let eb = cfg.empty_baseline.as_deref().unwrap_or(&[]);
                    if let Some(new_body) = patch_instancebaseline_create_msg_with_remap(
                        &msg.payload,
                        &cfg.missing_baseline_cids,
                        eb,
                        cfg.baseline_remapper,
                    )? {
                        write_net_message(&mut w, msg.msg_type, &new_body);
                        changed = true;
                        cursor = msg.raw_bits_end;
                        continue;
                    }
                } else if do_userinfo
                    && msg.msg_type == 44
                    && pb_opt_bytes(&msg.payload, 1)? == Some(USERINFO_TABLE)
                {
                    if let Some(new_body) = patch_userinfo_create_msg(&msg.payload)? {
                        write_net_message(&mut w, msg.msg_type, &new_body);
                        changed = true;
                        cursor = msg.raw_bits_end;
                        continue;
                    }
                } else if do_userinfo
                    && msg.msg_type == 45
                    && cfg.userinfo_table_id.is_some_and(|uid| {
                        pb_opt_varint(&msg.payload, 1).ok().flatten() == Some(u64::from(uid))
                    })
                {
                    if let Some(ref fmt) = cfg.userinfo_table_format {
                        if let Some(new_body) = patch_userinfo_update_msg(&msg.payload, fmt)? {
                            write_net_message(&mut w, msg.msg_type, &new_body);
                            changed = true;
                            cursor = msg.raw_bits_end;
                            continue;
                        }
                    }
                } else if want_manifests {
                    let tag = match msg.msg_type {
                        8 => Some(8u32),
                        9 => Some(2u32),
                        40 => Some(20u32),
                        _ => None,
                    };
                    if let Some(tag) = tag {
                        if let Some(blob) = pb_opt_bytes(&msg.payload, tag)? {
                            if !blob.is_empty() {
                                let new_blob = cfg.edit_manifest_blob(blob)?;
                                if new_blob.as_slice() != blob {
                                    let new_body =
                                        pb_edit_bytes(&msg.payload, tag, |_| Ok(new_blob.clone()))?;
                                    write_net_message(&mut w, msg.msg_type, &new_body);
                                    changed = true;
                                    cursor = msg.raw_bits_end;
                                    continue;
                                }
                            }
                        }
                    }
                }
                copy_bits_range(&mut w, stream, msg.raw_bits_start, msg.raw_bits_end);
                cursor = msg.raw_bits_end;
            }
            if !changed {
                return Ok(stream.to_vec());
            }
            let total_bits = stream.len() * 8;
            if cursor < total_bits {
                copy_bits_range(&mut w, stream, cursor, total_bits);
            }
            Ok(w.finish())
        };

    let updated = if kind == 6 {
        let mut cur_st = decoded.to_vec();
        let mut any = false;
        if want_baselines {
            let eb = cfg.empty_baseline.as_deref().unwrap_or(&[]);
            if let Some(patched) = patch_instancebaseline_string_table_with_remap(
                &cur_st,
                &cfg.missing_baseline_cids,
                eb,
                cfg.baseline_remapper,
            )? {
                cur_st = patched;
                any = true;
            }
        }
        if want_userinfo_st {
            if let Some(patched) = patch_userinfo_string_table(&cur_st)? {
                cur_st = patched;
                any = true;
            }
        }
        if !any {
            return Ok(None);
        }
        cur_st
    } else if kind == 13 {
        let mut cur_dec = decoded.to_vec();
        if (want_baselines || want_userinfo_st) && pb_opt_bytes(&cur_dec, 1)?.is_some() {
            cur_dec = pb_edit_bytes(&cur_dec, 1, |st| {
                let mut cur_st = st.to_vec();
                if want_baselines {
                    let eb = cfg.empty_baseline.as_deref().unwrap_or(&[]);
                    if let Some(p) = patch_instancebaseline_string_table_with_remap(
                        &cur_st,
                        &cfg.missing_baseline_cids,
                        eb,
                        cfg.baseline_remapper,
                    )? {
                        cur_st = p;
                    }
                }
                if want_userinfo_st {
                    if let Some(p) = patch_userinfo_string_table(&cur_st)? {
                        cur_st = p;
                    }
                }
                Ok(cur_st)
            })?;
        }
        if (want_manifests || want_userinfo_msgs) && pb_opt_bytes(&cur_dec, 2)?.is_some() {
            cur_dec = pb_edit_bytes(&cur_dec, 2, |pkt| {
                if pb_opt_bytes(pkt, 3)?.is_none() {
                    return Ok(pkt.to_vec());
                }
                pb_edit_bytes(pkt, 3, |s| edit_stream(s, false, false, want_userinfo_msgs))
            })?;
        }
        cur_dec
    } else if kind == 15 {
        let mut rebuilt = Vec::with_capacity(decoded.len());
        for field in pb_fields(decoded)? {
            if field.number == 3 {
                let PbValue::Bytes(stream) = field.value else {
                    bail!(
                        "unexpected SpawnGroups field 3 wire type {}",
                        field.wire_type
                    );
                };
                let new_stream = edit_stream(stream, false, false, false)?;
                if new_stream.as_slice() != stream {
                    rebuilt.extend_from_slice(&pb_pack_bytes(3, &new_stream));
                    continue;
                }
            }
            rebuilt.extend_from_slice(field.raw);
        }
        rebuilt
    } else {
        if pb_opt_bytes(decoded, 3)?.is_none() {
            return Ok(None);
        }
        pb_edit_bytes(decoded, 3, |s| {
            edit_stream(s, want_baselines, patch_pkt_si, want_userinfo_msgs)
        })?
    };

    if updated == decoded {
        Ok(None)
    } else {
        Ok(Some(updated))
    }
}

#[allow(dead_code)]
pub(crate) fn apply_post_stage6_frame_patches(
    demo: &[u8],
    batches: &[(BTreeMap<String, String>, Option<String>, bool)],
    missing_baseline_cids: &BTreeSet<u32>,
    server_info_packet_frames: &[usize],
    manifest_packet_frames: &[usize],
    expected_src_proto: u32,
    target_proto: u32,
) -> Result<Option<Vec<u8>>> {
    let cfg = Stage6FramePatcherConfig::new(
        batches,
        &[],
        None,
        missing_baseline_cids,
        None,
        server_info_packet_frames,
        manifest_packet_frames,
        expected_src_proto,
        target_proto,
        false,
        None,
        None,
        &[],
    )?;
    if !cfg.has_any_work() {
        return Ok(None);
    }
    let out = rewrite_frames(demo, |frame| {
        let decoded = frame.decoded_payload()?;
        match patch_stage6_frame(frame.kind(), frame.ordinal, &decoded, &cfg)? {
            Some(updated) => Ok(Some(encode_frame(frame.cmd_raw, frame.tick_raw, &updated)?)),
            None => Ok(None),
        }
    })?;
    Ok(Some(out))
}

pub fn repair_resource_manifests(
    demo: &[u8],
    replacements: &BTreeMap<String, String>,
    expected_manifest_sha: Option<&str>,
    retain_originals: bool,
) -> Result<(Vec<u8>, usize)> {
    ensure!(!replacements.is_empty(), "empty manifest replacement map");
    repair_resource_manifests_batch(
        demo,
        &[(
            replacements.clone(),
            expected_manifest_sha.map(str::to_owned),
            retain_originals,
        )],
    )
}

// ============================================================================
// 2. Network String Table Entries Codec & Anim Tables
// ============================================================================

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct StringTableFormat {
    pub fixed: bool,
    pub size_bits: u32,
    pub flags: u32,
    pub varbit: bool,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct StringTableEntry {
    pub index: i32,
    pub key: Option<Vec<u8>>,
    pub value: Option<Vec<u8>>,
    pub bit_count: Option<usize>,
    pub compressed: bool,
}

pub fn decode_string_table_entries(fmt: &StringTableFormat, data: &[u8], count: usize) -> Result<Vec<StringTableEntry>> {
    let mut r = BitReader::new(data);
    let mut out = Vec::with_capacity(count);
    let mut index = -1i32;
    let mut history: Vec<Vec<u8>> = Vec::with_capacity(32);

    for _ in 0..count {
        if r.read(1)? != 0 {
            index += 1;
        } else {
            index = 1 + (r.varint()? as i32);
        }
        let key = if r.read(1)? != 0 {
            let k = if r.read(1)? != 0 {
                let pos = r.read(5)? as usize;
                let prefix_len = r.read(5)? as usize;
                ensure!(
                    pos < history.len() && prefix_len <= history[pos].len(),
                    "invalid string-table prefix history"
                );
                let mut k = history[pos][..prefix_len].to_vec();
                k.extend_from_slice(&r.read_raw_c_string()?);
                k
            } else {
                r.read_raw_c_string()?
            };
            if history.len() == 32 {
                history.remove(0);
            }
            history.push(k.clone());
            Some(k)
        } else {
            None
        };

        let mut value = None;
        let mut bit_count = None;
        let mut compressed = false;
        if r.read(1)? != 0 {
            let bc = if fmt.fixed {
                fmt.size_bits as usize
            } else {
                if (fmt.flags & 1) != 0 {
                    compressed = r.read(1)? != 0;
                }
                let size_bytes = if fmt.varbit { r.ubv()? } else { r.read(17)? } as usize;
                size_bytes * 8
            };
            bit_count = Some(bc);
            let mut raw = Vec::with_capacity((bc + 7) / 8);
            for _ in 0..(bc / 8) {
                raw.push(r.read(8)? as u8);
            }
            if bc % 8 != 0 {
                raw.push(r.read(bc % 8)? as u8);
            }
            if compressed {
                raw = snap::raw::Decoder::new().decompress_vec(&raw)?;
            }
            value = Some(raw);
        }
        out.push(StringTableEntry {
            index,
            key,
            value,
            bit_count,
            compressed,
        });
    }
    Ok(out)
}

pub fn encode_string_table_entries(fmt: &StringTableFormat, entries: &[StringTableEntry]) -> Result<Vec<u8>> {
    let mut w = BitWriter::new();
    let mut index = -1i32;
    for e in entries {
        if e.index == index + 1 {
            w.write(1, 1)?;
        } else {
            ensure!(e.index >= 1, "explicit string-table index must be >= 1");
            w.write(0, 1)?;
            w.varint((e.index - 1) as u32)?;
        }
        index = e.index;
        w.write(u32::from(e.key.is_some()), 1)?;
        if let Some(k) = &e.key {
            w.write(0, 1)?;
            w.write_raw_c_string(k)?;
        }
        w.write(u32::from(e.value.is_some()), 1)?;
        if let Some(val) = &e.value {
            let stored = if e.compressed {
                snap::raw::Encoder::new().compress_vec(val)?
            } else {
                val.clone()
            };
            let bc = if e.compressed {
                stored.len() * 8
            } else {
                e.bit_count.unwrap_or(stored.len() * 8)
            };
            if fmt.fixed {
                ensure!(bc == fmt.size_bits as usize, "fixed string-table bit size mismatch");
            } else {
                if (fmt.flags & 1) != 0 {
                    w.write(u32::from(e.compressed), 1)?;
                }
                ensure!(bc % 8 == 0, "variable string-table entries must be byte-sized");
                let sz = (bc / 8) as u32;
                if fmt.varbit {
                    w.ubv(sz)?;
                } else {
                    ensure!(sz < (1 << 17), "string-table entry exceeds 17-bit length");
                    w.write(sz, 17)?;
                }
            }
            w.write_bits(&stored, bc)?;
        }
    }
    Ok(w.finish())
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct ControlAnimTables {
    /// Raw table payload bytes inside `CDemoStringTables.tables` (`field 1` inner bytes).
    pub tables: BTreeMap<Vec<u8>, Vec<u8>>,
    /// Exact serialized net message (`msg_type=44`, `payload`) from signon packet.
    pub signon_create_messages: BTreeMap<Vec<u8>, (u32, Vec<u8>)>,
    /// Number of missing secondary skeletons pre-closed into `AnimAssetData`.
    pub preclosed_additions: usize,
}

fn string_table_name(table_bytes: &[u8]) -> Result<Option<&[u8]>> {
    pb_opt_bytes(table_bytes, 1)
}

fn extend_anim_asset_create_body(msg_body: &[u8], additions: &[(String, Vec<u8>)]) -> Result<Vec<u8>> {
    let fmt = StringTableFormat {
        fixed: pb_opt_varint(msg_body, 3)?.unwrap_or(0) != 0,
        size_bits: pb_opt_varint(msg_body, 5)?.unwrap_or(0) as u32,
        flags: pb_opt_varint(msg_body, 6)?.unwrap_or(0) as u32,
        varbit: pb_opt_varint(msg_body, 10)?.unwrap_or(0) != 0,
    };
    let count = pb_one_varint(msg_body, 2)? as usize;
    let compressed = pb_opt_varint(msg_body, 9)?.unwrap_or(0) != 0;
    let extent = pb_opt_varint(msg_body, 8)?;
    let raw_data = pb_one_bytes(msg_body, 7)?;
    let raw_dec = if compressed {
        snap::raw::Decoder::new().decompress_vec(raw_data)?
    } else {
        raw_data.to_vec()
    };
    ensure!(
        extent.is_none_or(|e| e as usize == raw_dec.len()),
        "AnimAssetData uncompressed extent differs"
    );
    let mut entries = decode_string_table_entries(&fmt, &raw_dec, count)?;
    for (i, (k, v)) in additions.iter().enumerate() {
        entries.push(StringTableEntry {
            index: (count + i) as i32,
            key: Some(k.as_bytes().to_vec()),
            value: Some(v.clone()),
            bit_count: Some(v.len() * 8),
            compressed: false,
        });
    }
    let rebuilt = encode_string_table_entries(&fmt, &entries)?;
    let encoded = if compressed {
        snap::raw::Encoder::new().compress_vec(&rebuilt)?
    } else {
        rebuilt.clone()
    };
    let m1 = pb_edit_varint(msg_body, 2, |_| Ok(entries.len() as u64))?;
    let m2 = pb_edit_bytes(&m1, 7, |_| Ok(encoded.clone()))?;
    if extent.is_some() {
        pb_edit_varint(&m2, 8, |_| Ok(rebuilt.len() as u64))
    } else {
        Ok(m2)
    }
}

/// Pre-close `ControlAnimTables` with the installed secondary weapon skeletons so Stage 1's
/// animation table transplant includes them directly without a second Stage 3 demo rewrite.
pub fn merge_secondary_skeletons_into_control_anim(
    control: &mut ControlAnimTables,
    skeletons: &[(String, Vec<u8>)],
) -> Result<usize> {
    let initial_asset = control
        .tables
        .get(ASSET_TABLE)
        .context("missing AnimAssetData table in ControlAnimTables")?
        .clone();
    let mut known: HashMap<String, Vec<u8>> = HashMap::new();
    let mut before_len = 0usize;
    for f in pb_fields(&initial_asset)? {
        if f.number == 2 {
            if let PbValue::Bytes(item) = f.value {
                let k = std::str::from_utf8(pb_one_bytes(item, 1)?)?.to_owned();
                let v = pb_one_bytes(item, 2)?.to_vec();
                known.insert(k, v);
                before_len += 1;
            }
        }
    }
    ensure!(known.len() == before_len, "duplicate keys in ControlAnimTables AnimAssetData");
    let skel_map: HashMap<&str, &[u8]> = skeletons
        .iter()
        .map(|(k, v)| (k.as_str(), v.as_slice()))
        .collect();
    for (k, v) in &known {
        if k.starts_with(WEAPON_SKELETON_PREFIX) {
            ensure!(
                skel_map.get(k.as_str()).copied() == Some(v.as_slice()),
                "control skeleton entry {k} differs from installed profile"
            );
        }
    }
    let additions: Vec<(String, Vec<u8>)> = skeletons
        .iter()
        .filter(|(k, _)| !known.contains_key(k.as_str()))
        .cloned()
        .collect();
    if additions.is_empty() {
        return Ok(0);
    }
    let mut extended = initial_asset;
    for (k, v) in &additions {
        let mut item = pb_pack_bytes(1, k.as_bytes());
        item.extend_from_slice(&pb_pack_bytes(2, v));
        extended.extend_from_slice(&pb_pack_bytes(2, &item));
    }
    control.tables.insert(ASSET_TABLE.to_vec(), extended);
    let signon_entry = control
        .signon_create_messages
        .get_mut(ASSET_TABLE)
        .context("missing AnimAssetData signon create in ControlAnimTables")?;
    signon_entry.1 = extend_anim_asset_create_body(&signon_entry.1, &additions)?;
    control.preclosed_additions += additions.len();
    Ok(additions.len())
}

pub fn patch_string_tables_append_anim(doc: &[u8], control: &ControlAnimTables) -> Result<Vec<u8>> {
    let mut existing = HashSet::<&[u8]>::new();
    for field in pb_fields(doc)? {
        if field.number == 1 {
            if let PbValue::Bytes(tbl) = field.value {
                if let Some(name) = string_table_name(tbl)? {
                    if ANIM_TABLE_NAMES.contains(&name) {
                        existing.insert(name);
                    }
                }
            }
        }
    }
    if existing.len() == ANIM_TABLE_NAMES.len() {
        return Ok(doc.to_vec());
    }
    ensure!(existing.is_empty(), "partial animation tables already present");
    let mut rebuilt = doc.to_vec();
    for name in ANIM_TABLE_NAMES {
        rebuilt.extend_from_slice(&pb_pack_bytes(1, &control.tables[name]));
    }
    Ok(rebuilt)
}

pub fn extract_control_anim_tables(control_demo: &[u8]) -> Result<ControlAnimTables> {
    let frames = demo_frames(control_demo)?;
    let init = frames
        .iter()
        .find(|f| f.kind() == 6 && f.tick_raw as u32 == u32::MAX)
        .context("control demo missing initial DEM_StringTables frame")?;
    let init_dec = init.decoded_payload()?;
    let mut tables = BTreeMap::new();
    for f in pb_fields(&init_dec)? {
        if f.number == 1 {
            if let PbValue::Bytes(tbl) = f.value {
                if let Some(name) = string_table_name(tbl)? {
                    if ANIM_TABLE_NAMES.contains(&name) {
                        tables.insert(name.to_vec(), tbl.to_vec());
                    }
                }
            }
        }
    }
    ensure!(tables.len() == 2, "control demo missing AnimTaskTypes/AnimAssetData tables");

    let mut signon_create_messages = BTreeMap::new();
    for frame in &frames {
        if frame.kind() != 8 {
            continue;
        }
        let dec = frame.decoded_payload()?;
        if let Some(stream) = pb_opt_bytes(&dec, 3)? {
            for msg in read_net_messages_with_spans(stream)? {
                if msg.msg_type == 44 {
                    if let Some(name) = pb_opt_bytes(&msg.payload, 1)? {
                        if ANIM_TABLE_NAMES.contains(&name) {
                            signon_create_messages.insert(
                                name.to_vec(),
                                (msg.msg_type, msg.payload),
                            );
                        }
                    }
                }
            }
        }
    }
    ensure!(
        signon_create_messages.len() == 2,
        "control demo missing AnimTaskTypes/AnimAssetData signon creates"
    );
    Ok(ControlAnimTables {
        tables,
        signon_create_messages,
        preclosed_additions: 0,
    })
}

pub fn transplant_anim_tables(demo: &[u8], control: &ControlAnimTables) -> Result<Vec<u8>> {
    let frames = demo_frames(demo)?;
    let init_ordinal = frames
        .iter()
        .find(|f| f.kind() == 6 && f.tick_raw as u32 == u32::MAX)
        .map(|f| f.ordinal)
        .context("source demo missing initial DEM_StringTables frame")?;
    let mut signon_updated = 0usize;
    let mut saw_init = false;

    let out = rewrite_frames(demo, |frame| {
        let kind = frame.kind();
        if frame.ordinal == init_ordinal {
            let dec = frame.decoded_payload()?;
            for field in pb_fields(&dec)? {
                if field.number == 1 {
                    if let PbValue::Bytes(tbl) = field.value {
                        if let Some(name) = string_table_name(tbl)? {
                            ensure!(
                                !ANIM_TABLE_NAMES.contains(&name),
                                "source already contains animation table"
                            );
                        }
                    }
                }
            }
            let rebuilt = patch_string_tables_append_anim(&dec, control)?;
            saw_init = true;
            return Ok(Some(encode_frame(frame.cmd_raw, frame.tick_raw, &rebuilt)?));
        }
        if kind == 8 {
            let dec = frame.decoded_payload()?;
            let Some(stream) = pb_opt_bytes(&dec, 3)? else {
                return Ok(None);
            };
            let parsed = read_net_messages_with_spans(stream)?;
            let positions: Vec<(usize, Option<&[u8]>)> = parsed
                .iter()
                .enumerate()
                .filter(|(_, m)| m.msg_type == 44)
                .map(|(i, m)| Ok((i, pb_opt_bytes(&m.payload, 1)?)))
                .collect::<Result<Vec<_>>>()?;
            if positions.is_empty() {
                return Ok(None);
            }
            for &(_, name) in &positions {
                if let Some(n) = name {
                    ensure!(
                        !ANIM_TABLE_NAMES.contains(&n),
                        "source signon already has animation tables"
                    );
                }
            }
            let last_pos = positions.last().unwrap().0;
            let mut w = NetBitWriter::new();
            let mut cursor = 0usize;
            for (i, msg) in parsed.iter().enumerate() {
                if msg.raw_bits_start > cursor {
                    copy_bits_range(&mut w, stream, cursor, msg.raw_bits_start);
                }
                copy_bits_range(&mut w, stream, msg.raw_bits_start, msg.raw_bits_end);
                cursor = msg.raw_bits_end;
                if i == last_pos {
                    for name in ANIM_TABLE_NAMES {
                        let (msg_type, payload) = &control.signon_create_messages[name];
                        write_net_message(&mut w, *msg_type, payload);
                    }
                }
            }
            let total_bits = stream.len() * 8;
            if cursor < total_bits {
                copy_bits_range(&mut w, stream, cursor, total_bits);
            }
            let new_stream = w.finish();
            let updated = pb_edit_bytes(&dec, 3, |_| Ok(new_stream.clone()))?;
            signon_updated += 1;
            return Ok(Some(encode_frame(frame.cmd_raw, frame.tick_raw, &updated)?));
        }
        if kind == 13 && control.preclosed_additions > 0 {
            let dec = frame.decoded_payload()?;
            let updated = pb_edit_bytes(&dec, 1, |st| patch_string_tables_append_anim(st, control))?;
            if updated != dec {
                return Ok(Some(encode_frame(frame.cmd_raw, frame.tick_raw, &updated)?));
            }
        }
        Ok(None)
    })?;
    ensure!(saw_init && signon_updated == 1, "expected 1 init stringtable and 1 signon frame");
    Ok(out)
}

const USERINFO_TABLE: &[u8] = b"userinfo";

/// Rewrite legacy pre-AG2 `CMsgPlayerInfo.userid` (`tag 3`) values carrying the `0xFF00` prefix
/// (`(userid & 0xFF00) == 0xFF00 && userid <= 0xFFFF`) down to their low byte `userid & 0xFF`.
pub fn scrub_userinfo_playerinfo(raw: &[u8]) -> Result<Option<Vec<u8>>> {
    if raw.is_empty() {
        return Ok(None);
    }
    let Some(uid) = pb_opt_varint(raw, 3)? else {
        return Ok(None);
    };
    if (uid & 0xFF00) != 0xFF00 || uid > 0xFFFF {
        return Ok(None);
    }
    Ok(Some(pb_edit_varint(raw, 3, |_| Ok(uid & 0xFF))?))
}

/// Returns `true` if a `DEM_StringTables` protobuf payload contains a `userinfo` table with any
/// `CMsgPlayerInfo` entry whose `userid` carries the legacy `0xFF00` prefix.
pub fn userinfo_string_table_has_legacy_prefix(st_bytes: &[u8]) -> Result<bool> {
    for f in pb_fields(st_bytes)? {
        if f.number == 1 {
            if let PbValue::Bytes(tbl) = f.value {
                if string_table_name(tbl)? == Some(USERINFO_TABLE) {
                    for tf in pb_fields(tbl)? {
                        if tf.number == 2 {
                            if let PbValue::Bytes(item) = tf.value {
                                if let Some(val) = pb_opt_bytes(item, 2)? {
                                    if scrub_userinfo_playerinfo(val)?.is_some() {
                                        return Ok(true);
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
    Ok(false)
}

pub fn patch_userinfo_string_table(st_bytes: &[u8]) -> Result<Option<Vec<u8>>> {
    let mut rebuilt = Vec::with_capacity(st_bytes.len());
    let mut changed = false;
    for f in pb_fields(st_bytes)? {
        if f.number == 1 {
            if let PbValue::Bytes(tbl) = f.value {
                if string_table_name(tbl)? == Some(USERINFO_TABLE) {
                    let mut tbl_out = Vec::with_capacity(tbl.len());
                    let mut tbl_changed = false;
                    for tf in pb_fields(tbl)? {
                        if tf.number == 2 {
                            if let PbValue::Bytes(item) = tf.value {
                                if let Some(val) = pb_opt_bytes(item, 2)? {
                                    if let Some(new_val) = scrub_userinfo_playerinfo(val)? {
                                        let new_item = pb_edit_bytes(item, 2, |_| Ok(new_val.clone()))?;
                                        tbl_out.extend_from_slice(&pb_pack_bytes(2, &new_item));
                                        tbl_changed = true;
                                        continue;
                                    }
                                }
                            }
                        }
                        tbl_out.extend_from_slice(tf.raw);
                    }
                    if tbl_changed {
                        rebuilt.extend_from_slice(&pb_pack_bytes(1, &tbl_out));
                        changed = true;
                        continue;
                    }
                }
            }
        }
        rebuilt.extend_from_slice(f.raw);
    }
    Ok(changed.then_some(rebuilt))
}

fn scrub_string_table_entries(entries: &mut [StringTableEntry]) -> Result<bool> {
    let mut changed = false;
    for entry in entries {
        if let Some(val) = entry.value.as_deref() {
            if let Some(new_val) = scrub_userinfo_playerinfo(val)? {
                entry.bit_count = Some(new_val.len() * 8);
                entry.value = Some(new_val);
                changed = true;
            }
        }
    }
    Ok(changed)
}

pub fn userinfo_update_msg_has_legacy_prefix(msg_body: &[u8], fmt: &StringTableFormat) -> Result<bool> {
    let count = pb_opt_varint(msg_body, 2)?.unwrap_or(0) as usize;
    let Some(raw_data) = pb_opt_bytes(msg_body, 3)? else {
        return Ok(false);
    };
    if count == 0 || raw_data.is_empty() {
        return Ok(false);
    }
    let entries = decode_string_table_entries(fmt, raw_data, count)?;
    for e in &entries {
        if let Some(val) = e.value.as_deref() {
            if scrub_userinfo_playerinfo(val)?.is_some() {
                return Ok(true);
            }
        }
    }
    Ok(false)
}

pub fn patch_userinfo_create_msg(msg_body: &[u8]) -> Result<Option<Vec<u8>>> {
    let fmt = StringTableFormat {
        fixed: pb_opt_varint(msg_body, 3)?.unwrap_or(0) != 0,
        size_bits: pb_opt_varint(msg_body, 5)?.unwrap_or(0) as u32,
        flags: pb_opt_varint(msg_body, 6)?.unwrap_or(0) as u32,
        varbit: pb_opt_varint(msg_body, 10)?.unwrap_or(0) != 0,
    };
    let count = pb_opt_varint(msg_body, 2)?.unwrap_or(0) as usize;
    if count == 0 {
        return Ok(None);
    }
    let compressed = pb_opt_varint(msg_body, 9)?.unwrap_or(0) != 0;
    let extent = pb_opt_varint(msg_body, 8)?;
    let raw_data = pb_one_bytes(msg_body, 7)?;
    let raw_dec = if compressed {
        snap::raw::Decoder::new().decompress_vec(raw_data)?
    } else {
        raw_data.to_vec()
    };
    ensure!(
        extent.is_none_or(|e| e as usize == raw_dec.len()),
        "userinfo create uncompressed extent differs"
    );
    let mut entries = decode_string_table_entries(&fmt, &raw_dec, count)?;
    if !scrub_string_table_entries(&mut entries)? {
        return Ok(None);
    }
    let rebuilt = encode_string_table_entries(&fmt, &entries)?;
    let encoded = if compressed {
        snap::raw::Encoder::new().compress_vec(&rebuilt)?
    } else {
        rebuilt.clone()
    };
    let m1 = pb_edit_bytes(msg_body, 7, |_| Ok(encoded.clone()))?;
    let out = if extent.is_some() {
        pb_edit_varint(&m1, 8, |_| Ok(rebuilt.len() as u64))?
    } else {
        m1
    };
    Ok(Some(out))
}

pub fn patch_userinfo_update_msg(msg_body: &[u8], fmt: &StringTableFormat) -> Result<Option<Vec<u8>>> {
    let count = pb_opt_varint(msg_body, 2)?.unwrap_or(0) as usize;
    let Some(raw_data) = pb_opt_bytes(msg_body, 3)? else {
        return Ok(None);
    };
    if count == 0 || raw_data.is_empty() {
        return Ok(None);
    }
    let mut entries = decode_string_table_entries(fmt, raw_data, count)?;
    if !scrub_string_table_entries(&mut entries)? {
        return Ok(None);
    }
    let rebuilt = encode_string_table_entries(fmt, &entries)?;
    Ok(Some(pb_edit_bytes(msg_body, 3, |_| Ok(rebuilt.clone()))?))
}

const BASELINE_TABLE: &[u8] = b"instancebaseline";

pub fn empty_baseline_payload() -> Result<Vec<u8>> {
    let huf = parser::second_pass::parser_settings::create_huffman_lookup_table();
    let (bits, (_, len)) = huf
        .iter()
        .enumerate()
        .find(|(_, (s, _))| *s == 39)
        .context("missing Huffman FieldPathFinish symbol 39")?;
    let mut bw = NetBitWriter::new();
    bw.write_nbits(bits as u32, u32::from(*len));
    Ok(bw.finish())
}

pub fn patch_instancebaseline_string_table(
    st_bytes: &[u8],
    created_class_ids: &BTreeSet<u32>,
    empty_baseline: &[u8],
) -> Result<Option<Vec<u8>>> {
    patch_instancebaseline_string_table_with_remap(st_bytes, created_class_ids, empty_baseline, None)
}

pub(crate) fn patch_instancebaseline_string_table_with_remap(
    st_bytes: &[u8],
    created_class_ids: &BTreeSet<u32>,
    empty_baseline: &[u8],
    baseline_remapper: Option<&BaselineRemapper<'_>>,
) -> Result<Option<Vec<u8>>> {
    if created_class_ids.is_empty() && baseline_remapper.is_none() {
        return Ok(None);
    }
    let mut rebuilt = Vec::with_capacity(st_bytes.len() + 256);
    let mut changed = false;
    for f in pb_fields(st_bytes)? {
        if f.number == 1 {
            if let PbValue::Bytes(tbl) = f.value {
                if string_table_name(tbl)? == Some(BASELINE_TABLE) {
                    let mut existing = HashSet::<String>::new();
                    let mut tbl_out = Vec::with_capacity(tbl.len() + 128);
                    let mut tbl_changed = false;
                    for tf in pb_fields(tbl)? {
                        if tf.number == 2 {
                            if let PbValue::Bytes(item) = tf.value {
                                if let Ok(k) = pb_one_bytes(item, 1) {
                                    if let Ok(s) = std::str::from_utf8(k) {
                                        existing.insert(s.to_owned());
                                        if let Some(remap) = baseline_remapper {
                                            if let Ok(cid) = s.parse::<u32>() {
                                                if let Ok(Some(val)) = pb_opt_bytes(item, 2) {
                                                    if let Some(new_val) = remap(cid, val)? {
                                                        let new_item = pb_edit_bytes(item, 2, |_| Ok(new_val.clone()))?;
                                                        tbl_out.extend_from_slice(&pb_pack_bytes(2, &new_item));
                                                        tbl_changed = true;
                                                        continue;
                                                    }
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                        tbl_out.extend_from_slice(tf.raw);
                    }
                    for &cid in created_class_ids {
                        let key = cid.to_string();
                        if !existing.contains(&key) {
                            let mut item = pb_pack_bytes(1, key.as_bytes());
                            item.extend_from_slice(&pb_pack_bytes(2, empty_baseline));
                            tbl_out.extend_from_slice(&pb_pack_bytes(2, &item));
                            tbl_changed = true;
                        }
                    }
                    if tbl_changed {
                        rebuilt.extend_from_slice(&pb_pack_bytes(1, &tbl_out));
                        changed = true;
                        continue;
                    }
                }
            }
        }
        rebuilt.extend_from_slice(f.raw);
    }
    Ok(changed.then_some(rebuilt))
}

pub fn patch_instancebaseline_create_msg(
    msg_body: &[u8],
    created_class_ids: &BTreeSet<u32>,
    empty_baseline: &[u8],
) -> Result<Option<Vec<u8>>> {
    patch_instancebaseline_create_msg_with_remap(msg_body, created_class_ids, empty_baseline, None)
}

pub(crate) fn patch_instancebaseline_create_msg_with_remap(
    msg_body: &[u8],
    created_class_ids: &BTreeSet<u32>,
    empty_baseline: &[u8],
    baseline_remapper: Option<&BaselineRemapper<'_>>,
) -> Result<Option<Vec<u8>>> {
    if created_class_ids.is_empty() && baseline_remapper.is_none() {
        return Ok(None);
    }
    let fmt = StringTableFormat {
        fixed: pb_opt_varint(msg_body, 3)?.unwrap_or(0) != 0,
        size_bits: pb_opt_varint(msg_body, 5)?.unwrap_or(0) as u32,
        flags: pb_opt_varint(msg_body, 6)?.unwrap_or(0) as u32,
        varbit: pb_opt_varint(msg_body, 10)?.unwrap_or(0) != 0,
    };
    let count = pb_one_varint(msg_body, 2)? as usize;
    let compressed = pb_opt_varint(msg_body, 9)?.unwrap_or(0) != 0;
    let extent = pb_opt_varint(msg_body, 8)?;
    let raw_data = pb_one_bytes(msg_body, 7)?;
    let raw_dec = if compressed {
        snap::raw::Decoder::new().decompress_vec(raw_data)?
    } else {
        raw_data.to_vec()
    };
    ensure!(
        extent.is_none_or(|e| e as usize == raw_dec.len()),
        "instancebaseline uncompressed extent differs"
    );
    let mut entries = decode_string_table_entries(&fmt, &raw_dec, count)?;
    let mut existing = HashSet::<String>::new();
    let mut modified = false;
    for e in &mut entries {
        if let Some(k) = &e.key {
            if let Ok(s) = std::str::from_utf8(k) {
                existing.insert(s.to_owned());
                if let Some(remap) = baseline_remapper {
                    if let Ok(cid) = s.parse::<u32>() {
                        if let Some(val) = e.value.as_deref() {
                            if let Some(new_val) = remap(cid, val)? {
                                e.bit_count = Some(new_val.len() * 8);
                                e.value = Some(new_val);
                                e.compressed = false;
                                modified = true;
                            }
                        }
                    }
                }
            }
        }
    }
    let missing: Vec<String> = created_class_ids
        .iter()
        .map(|cid| cid.to_string())
        .filter(|k| !existing.contains(k))
        .collect();
    if missing.is_empty() && !modified {
        return Ok(None);
    }
    let mut next_idx = entries.last().map_or(0, |e| e.index + 1);
    for key in &missing {
        entries.push(StringTableEntry {
            index: next_idx,
            key: Some(key.as_bytes().to_vec()),
            value: Some(empty_baseline.to_vec()),
            bit_count: Some(empty_baseline.len() * 8),
            compressed: false,
        });
        next_idx += 1;
    }
    let rebuilt = encode_string_table_entries(&fmt, &entries)?;
    let encoded = if compressed {
        snap::raw::Encoder::new().compress_vec(&rebuilt)?
    } else {
        rebuilt.clone()
    };
    let m1 = pb_edit_varint(msg_body, 2, |_| Ok(entries.len() as u64))?;
    let m2 = pb_edit_bytes(&m1, 7, |_| Ok(encoded.clone()))?;
    let out_body = if extent.is_some() {
        pb_edit_varint(&m2, 8, |_| Ok(rebuilt.len() as u64))?
    } else {
        m2
    };
    Ok(Some(out_body))
}

/// Append empty `instancebaseline` entries for any entity class IDs created in the demo
/// whose string key (`"{class_id}"`) is missing from `instancebaseline` in
/// `DEM_SignonPacket` (`svc_CreateStringTable`), `DEM_StringTables`, or `DEM_FullPacket`.
pub fn backfill_missing_instancebaselines(demo: &[u8]) -> Result<Vec<u8>> {
    let idx = crate::index::DemoIndex::build(demo)?;
    let events = crate::boundary::entity_events(demo, &idx)?;
    let mut created_class_ids = BTreeSet::<u32>::new();
    for ev in &events {
        if ev.kind == "create" {
            created_class_ids.insert(ev.class_id);
        }
    }
    if created_class_ids.is_empty() {
        return Ok(demo.to_vec());
    }
    let empty_baseline = empty_baseline_payload()?;

    let patch_st_payload = |st_bytes: &[u8]| -> Result<Option<Vec<u8>>> {
        patch_instancebaseline_string_table(st_bytes, &created_class_ids, &empty_baseline)
    };

    let patch_baseline_create = |msg_body: &[u8]| -> Result<Option<Vec<u8>>> {
        patch_instancebaseline_create_msg(msg_body, &created_class_ids, &empty_baseline)
    };

    rewrite_frames(demo, |frame| {
        let kind = frame.kind();
        if !matches!(kind, 6 | 8 | 13) {
            return Ok(None);
        }
        let dec = frame.decoded_payload()?;
        match kind {
            6 => {
                let Some(new_st) = patch_st_payload(&dec)? else {
                    return Ok(None);
                };
                Ok(Some(encode_frame(frame.cmd_raw, frame.tick_raw, &new_st)?))
            }
            8 => {
                let Some(stream) = pb_opt_bytes(&dec, 3)? else {
                    return Ok(None);
                };
                let parsed = read_net_messages_with_spans(stream)?;
                let mut w = NetBitWriter::new();
                let mut cursor = 0usize;
                let mut changed = false;
                for msg in &parsed {
                    if msg.raw_bits_start > cursor {
                        copy_bits_range(&mut w, stream, cursor, msg.raw_bits_start);
                    }
                    if msg.msg_type == 44 && pb_opt_bytes(&msg.payload, 1)? == Some(BASELINE_TABLE) {
                        if let Some(new_body) = patch_baseline_create(&msg.payload)? {
                            write_net_message(&mut w, msg.msg_type, &new_body);
                            changed = true;
                            cursor = msg.raw_bits_end;
                            continue;
                        }
                    }
                    copy_bits_range(&mut w, stream, msg.raw_bits_start, msg.raw_bits_end);
                    cursor = msg.raw_bits_end;
                }
                if !changed {
                    return Ok(None);
                }
                let total_bits = stream.len() * 8;
                if cursor < total_bits {
                    copy_bits_range(&mut w, stream, cursor, total_bits);
                }
                let new_stream = w.finish();
                let updated = pb_edit_bytes(&dec, 3, |_| Ok(new_stream.clone()))?;
                Ok(Some(encode_frame(frame.cmd_raw, frame.tick_raw, &updated)?))
            }
            13 => {
                let Some(st) = pb_opt_bytes(&dec, 1)? else {
                    return Ok(None);
                };
                let Some(new_st) = patch_st_payload(st)? else {
                    return Ok(None);
                };
                let updated = pb_edit_bytes(&dec, 1, |_| Ok(new_st.clone()))?;
                Ok(Some(encode_frame(frame.cmd_raw, frame.tick_raw, &updated)?))
            }
            _ => unreachable!(),
        }
    })
}

// ============================================================================
// 3. Installed Secondary Skeletons Closure
// ============================================================================

#[derive(Deserialize)]
struct SecondarySkeletonsDoc {
    schema: String,
    total: usize,
    identical: usize,
    rows: Vec<SecondarySkeletonRow>,
}

#[derive(Deserialize)]
struct SecondarySkeletonRow {
    key: String,
    matches_legacy: bool,
    userdata_hex: String,
}

pub fn load_secondary_skeletons_from_slice(
    bytes: &[u8],
    vpk_entries: &BTreeMap<String, VpkEntry>,
) -> Result<Vec<(String, Vec<u8>)>> {
    let doc: SecondarySkeletonsDoc = serde_json::from_slice(bytes)?;
    ensure!(
        doc.schema == "r22-installed-secondary-skeleton-rows.v1"
            && doc.total == doc.identical
            && doc.rows.len() == doc.total,
        "invalid secondary skeletons profile"
    );
    let mut rows = Vec::with_capacity(doc.rows.len());
    let mut seen = HashSet::new();
    for r in doc.rows {
        ensure!(
            r.key.starts_with(WEAPON_SKELETON_PREFIX)
                && r.key.ends_with(".vnmskel")
                && r.matches_legacy
                && seen.insert(r.key.clone()),
            "invalid skeleton row {}",
            r.key
        );
        ensure!(
            vpk_entries.contains_key(&format!("{}_c", r.key)),
            "installed VPK missing compiled skeleton {}_c",
            r.key
        );
        let value = decode_hex(&r.userdata_hex)?;
        ensure!(value.len() >= 12 && &value[..4] == b"\x01\0\0\0", "invalid skeleton bone header");
        rows.push((r.key, value));
    }
    Ok(rows)
}

pub fn load_secondary_skeletons(
    profile_path: &Path,
    vpk_entries: &BTreeMap<String, VpkEntry>,
) -> Result<Vec<(String, Vec<u8>)>> {
    let bytes = std::fs::read(profile_path)?;
    load_secondary_skeletons_from_slice(&bytes, vpk_entries)
}

pub fn decode_hex(hex: &str) -> Result<Vec<u8>> {
    ensure!(hex.len() % 2 == 0, "odd hex length");
    let mut out = Vec::with_capacity(hex.len() / 2);
    for i in (0..hex.len()).step_by(2) {
        out.push(u8::from_str_radix(&hex[i..i + 2], 16)?);
    }
    Ok(out)
}

pub fn close_secondary_skeletons(
    demo: &[u8],
    skeletons: &[(String, Vec<u8>)],
) -> Result<(Vec<u8>, Option<(usize, usize)>)> {
    // Verify static asset table invariants before editing.
    let mut tables = Vec::<Option<Vec<u8>>>::new();
    let mut created = 0usize;
    let mut checkpoints = Vec::new();
    for f in demo_frames(demo)? {
        let kind = f.kind();
        if kind == 13 {
            checkpoints.push(f.tick_i32());
        }
        if !matches!(kind, 7 | 8 | 13) {
            continue;
        }
        let dec = f.decoded_payload()?;
        let pkt = if kind == 13 { pb_one_bytes(&dec, 2)?.to_vec() } else { dec };
        if let Some(stream) = pb_opt_bytes(&pkt, 3)? {
            for msg in read_net_messages_with_spans(stream)? {
                match msg.msg_type {
                    51 => {
                        ensure!(
                            !tables.iter().any(|t| t.as_deref() == Some(ASSET_TABLE)),
                            "AnimAssetData table cleared during playback"
                        );
                        tables.clear();
                    }
                    44 => {
                        let name = pb_opt_bytes(&msg.payload, 1)?.map(|b| b.to_vec());
                        let is_asset = name.as_deref() == Some(ASSET_TABLE);
                        tables.push(name);
                        if is_asset {
                            ensure!(kind == 8, "AnimAssetData must be created in signon");
                            created += 1;
                        }
                    }
                    45 => {
                        let tid = pb_opt_varint(&msg.payload, 1)?.unwrap_or(0) as usize;
                        ensure!(
                            tid < tables.len() && tables[tid].as_deref() != Some(ASSET_TABLE),
                            "AnimAssetData updated dynamically during playback"
                        );
                    }
                    _ => {}
                }
            }
        }
    }
    ensure!(created == 1, "expected exactly 1 AnimAssetData create");

    let frames = demo_frames(demo)?;
    let init_frame = frames
        .iter()
        .find(|f| f.kind() == 6 && f.tick_raw as u32 == u32::MAX)
        .context("missing initial DEM_StringTables frame")?;
    let init_dec = init_frame.decoded_payload()?;
    let mut initial_task_table = None;
    let mut initial_asset_table = None;
    for f in pb_fields(&init_dec)? {
        if f.number == 1 {
            if let PbValue::Bytes(tbl) = f.value {
                if let Some(name) = string_table_name(tbl)? {
                    if name == b"AnimTaskTypes" {
                        initial_task_table = Some(tbl.to_vec());
                    } else if name == ASSET_TABLE {
                        initial_asset_table = Some(tbl.to_vec());
                    }
                }
            }
        }
    }
    let initial_task_table = initial_task_table.context("missing initial AnimTaskTypes table")?;
    let initial_asset_table = initial_asset_table.context("missing initial AnimAssetData table")?;

    let mut before: Vec<(usize, String, Vec<u8>)> = Vec::new();
    let mut known: HashMap<String, Vec<u8>> = HashMap::new();
    for f in pb_fields(&initial_asset_table)? {
        if f.number == 2 {
            if let PbValue::Bytes(item) = f.value {
                let k = std::str::from_utf8(pb_one_bytes(item, 1)?)?.to_owned();
                let v = pb_one_bytes(item, 2)?.to_vec();
                let idx = before.len();
                known.insert(k.clone(), v.clone());
                before.push((idx, k, v));
            }
        }
    }
    let skel_map: HashMap<&str, &[u8]> = skeletons
        .iter()
        .map(|(k, v)| (k.as_str(), v.as_slice()))
        .collect();
    ensure!(known.len() == before.len(), "duplicate keys in AnimAssetData");
    for (k, v) in &known {
        if k.starts_with(WEAPON_SKELETON_PREFIX) {
            ensure!(
                skel_map.get(k.as_str()).copied() == Some(v.as_slice()),
                "opening skeleton entry {k} differs from installed profile"
            );
        }
    }
    let additions: Vec<&(String, Vec<u8>)> = skeletons
        .iter()
        .filter(|(k, _)| !known.contains_key(k.as_str()))
        .collect();
    if additions.is_empty() {
        return Ok((demo.to_vec(), None));
    }

    let mut suffix = Vec::new();
    for (k, v) in &additions {
        let mut item = pb_pack_bytes(1, k.as_bytes());
        item.extend_from_slice(&pb_pack_bytes(2, v));
        suffix.extend_from_slice(&pb_pack_bytes(2, &item));
    }

    let edit_snapshot = |doc: &[u8]| -> Result<Vec<u8>> {
        let mut res = Vec::with_capacity(doc.len() + suffix.len() + 64);
        let mut count = 0usize;
        for f in pb_fields(doc)? {
            if f.number == 1 {
                if let PbValue::Bytes(tbl) = f.value {
                    if string_table_name(tbl)? == Some(ASSET_TABLE) {
                        ensure!(
                            tbl == initial_asset_table.as_slice(),
                            "snapshot AnimAssetData differs from initial table"
                        );
                        let mut extended = Vec::with_capacity(tbl.len() + suffix.len());
                        extended.extend_from_slice(tbl);
                        extended.extend_from_slice(&suffix);
                        res.extend_from_slice(&pb_pack_bytes(1, &extended));
                        count += 1;
                        continue;
                    }
                }
            }
            res.extend_from_slice(f.raw);
        }
        ensure!(count <= 1, "duplicate AnimAssetData in snapshot");
        if count == 0 {
            let mut extended = Vec::with_capacity(initial_asset_table.len() + suffix.len());
            extended.extend_from_slice(&initial_asset_table);
            extended.extend_from_slice(&suffix);
            res.extend_from_slice(&pb_pack_bytes(1, &initial_task_table));
            res.extend_from_slice(&pb_pack_bytes(1, &extended));
        }
        Ok(res)
    };

    let extend_asset_create = |msg_body: &[u8]| -> Result<Vec<u8>> {
        let fmt = StringTableFormat {
            fixed: pb_opt_varint(msg_body, 3)?.unwrap_or(0) != 0,
            size_bits: pb_opt_varint(msg_body, 5)?.unwrap_or(0) as u32,
            flags: pb_opt_varint(msg_body, 6)?.unwrap_or(0) as u32,
            varbit: pb_opt_varint(msg_body, 10)?.unwrap_or(0) != 0,
        };
        let count = pb_one_varint(msg_body, 2)? as usize;
        let compressed = pb_opt_varint(msg_body, 9)?.unwrap_or(0) != 0;
        let extent = pb_opt_varint(msg_body, 8)?;
        let raw_data = pb_one_bytes(msg_body, 7)?;
        let raw_dec = if compressed {
            snap::raw::Decoder::new().decompress_vec(raw_data)?
        } else {
            raw_data.to_vec()
        };
        ensure!(
            extent.is_none_or(|e| e as usize == raw_dec.len()),
            "AnimAssetData uncompressed extent differs"
        );
        let mut entries = decode_string_table_entries(&fmt, &raw_dec, count)?;
        ensure!(entries.len() == before.len(), "signon AnimAssetData entry count differs");
        for (row, (_, k, v)) in entries.iter().zip(&before) {
            ensure!(
                row.key.as_deref() == Some(k.as_bytes()) && row.value.as_deref() == Some(v.as_slice()),
                "signon AnimAssetData mismatch at {k}"
            );
        }
        for (i, (k, v)) in additions.iter().enumerate() {
            entries.push(StringTableEntry {
                index: (count + i) as i32,
                key: Some(k.as_bytes().to_vec()),
                value: Some(v.clone()),
                bit_count: Some(v.len() * 8),
                compressed: false,
            });
        }
        let rebuilt = encode_string_table_entries(&fmt, &entries)?;
        let encoded = if compressed {
            snap::raw::Encoder::new().compress_vec(&rebuilt)?
        } else {
            rebuilt.clone()
        };
        let m1 = pb_edit_varint(msg_body, 2, |_| Ok(entries.len() as u64))?;
        let m2 = pb_edit_bytes(&m1, 7, |_| Ok(encoded.clone()))?;
        if extent.is_some() {
            pb_edit_varint(&m2, 8, |_| Ok(rebuilt.len() as u64))
        } else {
            Ok(m2)
        }
    };

    let mut cp_changed = Vec::new();
    let mut frames_updated = 0usize;
    let out = rewrite_frames(demo, |frame| {
        let kind = frame.kind();
        if !matches!(kind, 6 | 8 | 13) {
            return Ok(None);
        }
        let old = frame.decoded_payload()?;
        let new = match kind {
            6 => edit_snapshot(&old)?,
            8 => {
                let Some(stream) = pb_opt_bytes(&old, 3)? else {
                    return Ok(None);
                };
                let parsed = read_net_messages_with_spans(stream)?;
                let mut w = NetBitWriter::new();
                let mut cursor = 0usize;
                let mut updated = 0usize;
                for msg in &parsed {
                    if msg.raw_bits_start > cursor {
                        copy_bits_range(&mut w, stream, cursor, msg.raw_bits_start);
                    }
                    if msg.msg_type == 44 && pb_opt_bytes(&msg.payload, 1)? == Some(ASSET_TABLE) {
                        let new_body = extend_asset_create(&msg.payload)?;
                        write_net_message(&mut w, msg.msg_type, &new_body);
                        updated += 1;
                    } else {
                        copy_bits_range(&mut w, stream, msg.raw_bits_start, msg.raw_bits_end);
                    }
                    cursor = msg.raw_bits_end;
                }
                if updated == 0 {
                    return Ok(None);
                }
                ensure!(updated == 1, "expected 1 AnimAssetData signon message");
                let total_bits = stream.len() * 8;
                if cursor < total_bits {
                    copy_bits_range(&mut w, stream, cursor, total_bits);
                }
                let new_stream = w.finish();
                pb_edit_bytes(&old, 3, |_| Ok(new_stream.clone()))?
            }
            13 => {
                cp_changed.push(frame.tick_i32());
                pb_edit_bytes(&old, 1, &edit_snapshot)?
            }
            _ => unreachable!(),
        };
        if new == old {
            return Ok(None);
        }
        frames_updated += 1;
        Ok(Some(encode_frame(frame.cmd_raw, frame.tick_raw, &new)?))
    })?;
    ensure!(
        cp_changed == checkpoints,
        "secondary skeleton closure did not reach every checkpoint"
    );
    Ok((out, Some((additions.len(), frames_updated))))
}

// ============================================================================
// 4. Legacy Agent Model Repair
// ============================================================================

fn agent_destination(old_path: &str) -> String {
    let rest = old_path.strip_prefix("characters/").unwrap_or(old_path);
    format!("agents/{rest}")
}

#[derive(Clone, Debug, Default)]
pub struct AgentRepairStats {
    pub registrations: usize,
    pub creates: usize,
    pub deltas: usize,
}

#[allow(dead_code)]
#[derive(Clone)]
struct TypedEvent {
    tick: i32,
    entity: i32,
    class_id: u32,
    class_name: String,
    serial: u32,
    kind: String,
}

fn exact_create_for(events: &[TypedEvent], entity: i32, class_id: u32, serial: u32, tick: i32, record_kind: &str) -> bool {
    let mut born = false;
    for ev in events.iter().filter(|e| e.entity == entity && e.class_id == class_id && e.serial == serial) {
        if ev.tick > tick {
            continue;
        }
        match ev.kind.as_str() {
            "create" => born = true,
            "delete" if ev.tick < tick || (record_kind == "effective_create_snapshot" && ev.tick == tick) => {
                born = false;
            }
            _ => {}
        }
    }
    born
}

fn is_resource_type(schema_type: &str) -> bool {
    let outer = schema_type.trim().split(['<', '[', '*', ' ']).next().unwrap_or("");
    outer == "CStrongHandle" || outer == "ResourceId_t"
}

pub fn repair_agent_models(
    demo: &[u8],
    vpk_entries: &BTreeMap<String, VpkEntry>,
) -> Result<(Vec<u8>, AgentRepairStats)> {
    repair_agent_models_with_events(demo, vpk_entries, None)
}

pub fn plan_agent_model_repairs(
    demo: &[u8],
    vpk_entries: &BTreeMap<String, VpkEntry>,
    precomputed_events: Option<&[crate::boundary::EntityEvent]>,
) -> Result<(
    BTreeMap<String, BTreeMap<String, String>>,
    Vec<ScheduledFieldWrite>,
    Vec<ScheduledFieldWrite>,
    AgentRepairStats,
)> {
    let registered = manifest_paths_before_playback(demo)?;
    let mapping = compute_agent_manifest_mapping(&registered, vpk_entries);
    if mapping.is_empty() {
        return Ok((
            BTreeMap::new(),
            Vec::new(),
            Vec::new(),
            AgentRepairStats::default(),
        ));
    }

    let idx = crate::index::DemoIndex::build(demo)?;
    let owned_raw_events;
    let raw_events = match precomputed_events {
        Some(evs) => evs,
        None => {
            owned_raw_events = crate::boundary::entity_events(demo, &idx)?;
            &owned_raw_events
        }
    };
    let resource_paths_by_class =
        crate::boundary::class_matching_schema_field_paths(demo, &idx, is_resource_type)?;
    let mut query_keys = BTreeSet::new();
    for ev in raw_events {
        if ev.kind == "create" && resource_paths_by_class.contains_key(&ev.class_id) {
            query_keys.insert((ev.tick, ev.entity, ev.class_id, ev.serial));
        }
    }
    let queries: Vec<EntityFieldAuditQuery> = query_keys
        .into_iter()
        .filter_map(|(tick, entity_id, class_id, serial)| {
            let paths = resource_paths_by_class.get(&class_id)?;
            Some(EntityFieldAuditQuery {
                tick,
                entity_id,
                class_id,
                serial,
                field_paths: paths.clone(),
            })
        })
        .collect();
    let (writes_res, snapshots_res) = crate::maybe_join(
        || inspect_restore_typed_resource_field_writes(demo),
        || {
            if queries.is_empty() {
                Ok(Vec::new())
            } else {
                audit_restore_entity_fields(demo, queries)
            }
        },
    );
    let writes = writes_res?;
    let snapshots = snapshots_res?;

    plan_model_repairs_from_inputs(
        &registered,
        mapping,
        raw_events,
        writes.iter().map(|w| (
            w.tick,
            w.entity_id,
            w.class_id,
            w.serial,
            w.field_path.as_slice(),
            w.field_name.as_str(),
            w.schema_type.as_str(),
            w.value.as_str(),
        )),
        snapshots.iter().filter_map(|r| {
            Some((
                r.tick,
                r.entity_id,
                r.class_id,
                r.serial,
                r.field_path.as_slice(),
                r.field_name.as_str(),
                r.schema_type.as_deref()?,
                r.value.as_str(),
            ))
        }),
        true,
    )
}

pub(crate) fn plan_agent_model_repairs_from_scan(
    registered: &BTreeMap<String, ManifestRecord>,
    vpk_entries: &BTreeMap<String, VpkEntry>,
    raw_events: &[crate::boundary::EntityEvent],
    resource_writes: &[crate::boundary::FieldWrite],
    create_snapshots: &[crate::boundary::UnifiedCreateSnapshot],
) -> Result<(
    BTreeMap<String, BTreeMap<String, String>>,
    Vec<ScheduledFieldWrite>,
    Vec<ScheduledFieldWrite>,
    AgentRepairStats,
)> {
    let mapping = compute_agent_manifest_mapping(registered, vpk_entries);
    if mapping.is_empty() {
        return Ok((
            BTreeMap::new(),
            Vec::new(),
            Vec::new(),
            AgentRepairStats::default(),
        ));
    }
    plan_model_repairs_from_inputs(
        registered,
        mapping,
        raw_events,
        resource_writes.iter().filter_map(|w| {
            let st = w.schema_type.as_deref()?;
            is_resource_type(st).then_some((
                w.tick,
                w.entity,
                w.class_id,
                w.serial,
                w.path.as_slice(),
                w.name.as_str(),
                st,
                w.value.as_str(),
            ))
        }),
        create_snapshots.iter().filter_map(|s| {
            let r = &s.field;
            let st = r.schema_type.as_deref()?;
            is_resource_type(st).then_some((
                r.tick,
                r.entity_id,
                r.class_id,
                r.serial,
                r.field_path.as_slice(),
                r.field_name.as_str(),
                st,
                r.value.as_str(),
            ))
        }),
        true,
    )
}

pub(crate) fn compute_agent_manifest_mapping(
    registered: &BTreeMap<String, ManifestRecord>,
    vpk_entries: &BTreeMap<String, VpkEntry>,
) -> BTreeMap<String, String> {
    let mut mapping = BTreeMap::<String, String>::new();
    for path in registered.keys() {
        if path.ends_with(".vmdl")
            && (path.starts_with("characters/models/ctm_") || path.starts_with("characters/models/tm_"))
        {
            let dst = agent_destination(path);
            if vpk_entries.contains_key(&format!("{dst}_c")) {
                mapping.insert(path.clone(), dst);
            }
        }
    }
    mapping
}

pub(crate) fn compute_phase2_weapon_manifest_mapping(
    registered: &BTreeMap<String, ManifestRecord>,
    vpk_entries: &BTreeMap<String, VpkEntry>,
) -> BTreeMap<String, BTreeMap<String, String>> {
    let mut by_sha = BTreeMap::<String, BTreeMap<String, String>>::new();
    for (path, rec) in registered {
        if path.starts_with("weapons/models/") && path.ends_with("_phase2.vmdl") {
            let dst = format!("{}.vmdl", &path[..path.len() - "_phase2.vmdl".len()]);
            if vpk_entries.contains_key(&format!("{dst}_c")) {
                by_sha
                    .entry(rec.manifest_sha256.clone())
                    .or_default()
                    .insert(path.clone(), dst);
            }
        }
    }
    by_sha
}

pub(crate) fn plan_phase2_weapon_repairs_from_scan(
    registered: &BTreeMap<String, ManifestRecord>,
    vpk_entries: &BTreeMap<String, VpkEntry>,
    raw_events: &[crate::boundary::EntityEvent],
    resource_writes: &[crate::boundary::FieldWrite],
    create_snapshots: &[crate::boundary::UnifiedCreateSnapshot],
) -> Result<(
    BTreeMap<String, BTreeMap<String, String>>,
    Vec<ScheduledFieldWrite>,
    Vec<ScheduledFieldWrite>,
    ahash::AHashMap<u64, u64>,
)> {
    let by_sha = compute_phase2_weapon_manifest_mapping(registered, vpk_entries);
    if by_sha.is_empty() {
        return Ok((
            BTreeMap::new(),
            Vec::new(),
            Vec::new(),
            ahash::AHashMap::new(),
        ));
    }
    let mut flat_mapping = BTreeMap::new();
    let mut old_to_new_ids = ahash::AHashMap::new();
    for map in by_sha.values() {
        for (old_p, new_p) in map {
            old_to_new_ids.insert(source2_resource_id(old_p), source2_resource_id(new_p));
            flat_mapping.insert(old_p.clone(), new_p.clone());
        }
    }
    let (mut edits_by_sha, creates, deltas, _) = plan_model_repairs_from_inputs(
        registered,
        flat_mapping,
        raw_events,
        resource_writes.iter().filter_map(|w| {
            let st = w.schema_type.as_deref()?;
            is_resource_type(st).then_some((
                w.tick,
                w.entity,
                w.class_id,
                w.serial,
                w.path.as_slice(),
                w.name.as_str(),
                st,
                w.value.as_str(),
            ))
        }),
        create_snapshots.iter().filter_map(|s| {
            let r = &s.field;
            let st = r.schema_type.as_deref()?;
            is_resource_type(st).then_some((
                r.tick,
                r.entity_id,
                r.class_id,
                r.serial,
                r.field_path.as_slice(),
                r.field_name.as_str(),
                st,
                r.value.as_str(),
            ))
        }),
        false,
    )?;
    for (sha, rep) in by_sha {
        let entry = edits_by_sha.entry(sha).or_default();
        for (k, v) in rep {
            entry.entry(k).or_insert(v);
        }
    }
    Ok((edits_by_sha, creates, deltas, old_to_new_ids))
}

fn plan_model_repairs_from_inputs<'a, W, S>(
    registered: &BTreeMap<String, ManifestRecord>,
    mapping: BTreeMap<String, String>,
    raw_events: &[crate::boundary::EntityEvent],
    writes_iter: W,
    snapshots_iter: S,
    require_pawn: bool,
) -> Result<(
    BTreeMap<String, BTreeMap<String, String>>,
    Vec<ScheduledFieldWrite>,
    Vec<ScheduledFieldWrite>,
    AgentRepairStats,
)>
where
    W: Iterator<Item = (i32, i32, u32, u32, &'a [i32], &'a str, &'a str, &'a str)>,
    S: Iterator<Item = (i32, i32, u32, u32, &'a [i32], &'a str, &'a str, &'a str)>,
{
    let mut ids_to_path = BTreeMap::<u64, String>::new();
    for old_path in mapping.keys() {
        ids_to_path.insert(source2_resource_id(old_path), old_path.clone());
    }

    let mut class_name_by_actor = HashMap::<(i32, u32, u32), &str>::new();
    let events: Vec<TypedEvent> = raw_events
        .iter()
        .map(|e| {
            class_name_by_actor
                .entry((e.entity, e.class_id, e.serial))
                .or_insert(e.class_name.as_str());
            TypedEvent {
                tick: e.tick,
                entity: e.entity,
                class_id: e.class_id,
                class_name: e.class_name.clone(),
                serial: e.serial,
                kind: e.kind.to_string(),
            }
        })
        .collect();

    type CellKey = (i32, i32, u32, u32, Vec<i32>);
    let mut creates = BTreeMap::<CellKey, String>::new();
    let mut physical = BTreeMap::<CellKey, String>::new();
    let mut used_old = BTreeSet::<String>::new();

    let mut consider = |kind_tag: &str,
                        tick: i32,
                        entity: i32,
                        class_id: u32,
                        serial: u32,
                        field_path: &[i32],
                        field_name: &str,
                        schema_type: &str,
                        value: &str|
     -> Result<()> {
        if !is_resource_type(schema_type) {
            return Ok(());
        }
        let Some(handle) = value.trim().strip_prefix("U64(").and_then(|s| s.strip_suffix(')')).and_then(|s| s.parse::<u64>().ok()) else {
            return Ok(());
        };
        let Some(old_name) = ids_to_path.get(&handle) else {
            return Ok(());
        };
        if !exact_create_for(&events, entity, class_id, serial, tick, kind_tag) {
            return Ok(());
        }
        let class_name = class_name_by_actor
            .get(&(entity, class_id, serial))
            .copied()
            .unwrap_or("");
        ensure!(
            (!require_pawn || class_name == "CCSPlayerPawn")
                && field_name.ends_with(".m_hModel")
                && schema_type == "CStrongHandle< InfoForResourceTypeCModel >",
            "legacy model handle outside expected .m_hModel: {class_name}.{field_name}"
        );
        used_old.insert(old_name.clone());
        let addr = (tick, entity, class_id, serial, field_path.to_vec());
        let target = &mapping[old_name];
        if kind_tag == "effective_create_snapshot" {
            if let Some(prev) = creates.insert(addr, target.clone()) {
                ensure!(prev == *target, "ambiguous agent create target");
            }
        } else if let Some(prev) = physical.insert(addr, target.clone()) {
            ensure!(prev == *target, "ambiguous agent delta target");
        }
        Ok(())
    };

    for (tick, entity_id, class_id, serial, field_path, field_name, schema_type, value) in writes_iter {
        consider(
            "packet_write",
            tick,
            entity_id,
            class_id,
            serial,
            field_path,
            field_name,
            schema_type,
            value,
        )?;
    }
    for (tick, entity_id, class_id, serial, field_path, field_name, schema_type, value) in snapshots_iter {
        consider(
            "effective_create_snapshot",
            tick,
            entity_id,
            class_id,
            serial,
            field_path,
            field_name,
            schema_type,
            value,
        )?;
    }
    for (addr, dst) in &physical {
        if let Some(c_dst) = creates.get(addr) {
            ensure!(c_dst == dst, "same-tick agent create and packet write disagree");
        }
    }
    physical.retain(|addr, _| !creates.contains_key(addr));
    if creates.is_empty() && physical.is_empty() {
        return Ok((
            BTreeMap::new(),
            Vec::new(),
            Vec::new(),
            AgentRepairStats::default(),
        ));
    }

    let mut edits_by_sha = BTreeMap::<String, BTreeMap<String, String>>::new();
    for old_name in &used_old {
        let dst = &mapping[old_name];
        if !registered.contains_key(dst) {
            let sha = registered[old_name].manifest_sha256.clone();
            edits_by_sha
                .entry(sha)
                .or_default()
                .insert(old_name.clone(), dst.clone());
        }
    }

    let create_count = creates.len();
    let delta_count = physical.len();
    let create_list: Vec<ScheduledFieldWrite> = creates
        .into_iter()
        .map(|((tick, entity_id, class_id, serial, field_path), name)| ScheduledFieldWrite {
            tick,
            entity_id,
            class_id,
            serial,
            field_path: crate::SmallPath::from_slice(&field_path),
            value: ScheduledScalar::U64(source2_resource_id(&name)),
        })
        .collect();
    let delta_list: Vec<ScheduledFieldWrite> = physical
        .into_iter()
        .map(|((tick, entity_id, class_id, serial, field_path), name)| ScheduledFieldWrite {
            tick,
            entity_id,
            class_id,
            serial,
            field_path: crate::SmallPath::from_slice(&field_path),
            value: ScheduledScalar::U64(source2_resource_id(&name)),
        })
        .collect();

    Ok((
        edits_by_sha,
        create_list,
        delta_list,
        AgentRepairStats {
            registrations: 0,
            creates: create_count,
            deltas: delta_count,
        },
    ))
}

pub fn repair_agent_models_with_events(
    demo: &[u8],
    vpk_entries: &BTreeMap<String, VpkEntry>,
    precomputed_events: Option<&[crate::boundary::EntityEvent]>,
) -> Result<(Vec<u8>, AgentRepairStats)> {
    let (edits_by_sha, create_list, delta_list, mut stats) =
        plan_agent_model_repairs(demo, vpk_entries, precomputed_events)?;
    if edits_by_sha.is_empty() && create_list.is_empty() && delta_list.is_empty() {
        return Ok((demo.to_vec(), stats));
    }

    let mut cur = demo.to_vec();
    for (sha, rep) in &edits_by_sha {
        let (next, count) = repair_resource_manifests(&cur, rep, Some(sha), true)?;
        cur = next;
        stats.registrations += count;
    }

    let create_count = create_list.len();
    let delta_count = delta_list.len();
    if create_count > 0 || delta_count > 0 {
        let (next, applied_c, applied_d) =
            crate::apply_scheduled_entity_writes_combined(&cur, create_list, delta_list)?;
        ensure!(applied_c == create_count, "agent create write count mismatch");
        ensure!(applied_d == delta_count, "agent delta write count mismatch");
        cur = next;
    }

    Ok((cur, stats))
}

// ============================================================================
// 5. Nuke Window Brush Model Repair
// ============================================================================

#[derive(Clone, Debug, Deserialize)]
pub struct NukeWindowsProfile {
    pub schema: String,
    pub map: NukeMapPin,
    pub models: Vec<NukeWindowModel>,
}

#[derive(Clone, Debug, Deserialize)]
pub struct NukeMapPin {
    pub bytes: u64,
    pub sha256: String,
}

#[derive(Clone, Debug, Deserialize)]
pub struct NukeWindowModel {
    pub path: String,
    pub resource_id: u64,
    pub geometry: BTreeMap<String, String>,
}

pub(crate) const NUKE_SIG_FIELDS: &[&str] = &[
    "m_cellX",
    "m_cellY",
    "m_cellZ",
    "m_vecX",
    "m_vecY",
    "m_vecZ",
    "m_angRotation",
    "m_nCollisionGroup",
    "m_vecMins",
    "m_vecMaxs",
    "m_usSolidFlags",
    "m_nSolidType",
    "m_vecSpecifiedSurroundingMins",
    "m_vecSpecifiedSurroundingMaxs",
];

fn is_nuke_additive_window(path_with_c: &str) -> bool {
    let Some(rest) = path_with_c.strip_prefix("maps/de_nuke/entities/") else {
        return false;
    };
    let Some(stem) = rest.strip_suffix("_2.vmdl_c") else {
        return false;
    };
    let Some((a, b)) = stem.split_once("_window_additive_") else {
        return false;
    };
    !a.is_empty() && a == b && a.bytes().all(|c| c.is_ascii_digit())
}

#[derive(Clone, Debug, Serialize, Deserialize)]
struct NukeVpkPinCache {
    path: String,
    bytes: u64,
    mtime_secs: i64,
    mtime_nanos: u32,
    sha256: String,
}

fn file_mtime_pair(meta: &std::fs::Metadata) -> Option<(i64, u32)> {
    let mod_time = meta.modified().ok()?;
    match mod_time.duration_since(std::time::UNIX_EPOCH) {
        Ok(d) => Some((d.as_secs() as i64, d.subsec_nanos())),
        Err(e) => {
            let d = e.duration();
            Some((-(d.as_secs() as i64), d.subsec_nanos()))
        }
    }
}

pub fn load_nuke_windows_profile_from_bytes(
    profile_bytes: &[u8],
    game_dir: Option<&Path>,
) -> Result<Option<NukeWindowsProfile>> {
    let profile: NukeWindowsProfile = serde_json::from_slice(profile_bytes)?;
    ensure!(
        profile.schema == "nuke-window-geometry-reference.v1",
        "unexpected nuke window schema"
    );
    let Some(game_dir) = game_dir else {
        return Ok(Some(profile));
    };
    let map_vpk = game_dir.join("csgo/maps/de_nuke.vpk");
    let Ok(meta) = std::fs::metadata(&map_vpk) else {
        return Ok(None);
    };
    if !meta.is_file() || meta.len() != profile.map.bytes {
        return Ok(None);
    }
    let map_vpk_str = map_vpk.to_string_lossy().into_owned();
    let mtime = file_mtime_pair(&meta);
    let cache_path = upgrader_cache_dir().join("nuke-vpk-pin.json");
    if let Some((m_s, m_ns)) = mtime {
        if let Ok(raw) = std::fs::read(&cache_path) {
            if let Ok(pin) = serde_json::from_slice::<NukeVpkPinCache>(&raw) {
                if pin.path == map_vpk_str
                    && pin.bytes == profile.map.bytes
                    && pin.mtime_secs == m_s
                    && pin.mtime_nanos == m_ns
                    && pin.sha256 == profile.map.sha256
                {
                    return Ok(Some(profile));
                }
            }
        }
    }
    let bytes = std::fs::read(&map_vpk)?;
    if bytes.len() as u64 != profile.map.bytes || sha256_upper(&bytes) != profile.map.sha256 {
        return Ok(None);
    }
    if let Some((m_s, m_ns)) = mtime {
        if let Some(parent) = cache_path.parent() {
            let _ = std::fs::create_dir_all(parent);
        }
        let pin = NukeVpkPinCache {
            path: map_vpk_str,
            bytes: profile.map.bytes,
            mtime_secs: m_s,
            mtime_nanos: m_ns,
            sha256: profile.map.sha256.clone(),
        };
        if let Ok(data) = serde_json::to_vec(&pin) {
            let tmp = cache_path.with_extension(format!("tmp.{}", std::process::id()));
            if std::fs::write(&tmp, data).is_ok() {
                let _ = std::fs::rename(&tmp, &cache_path);
            }
        }
    }
    Ok(Some(profile))
}

pub fn load_nuke_windows_profile(path: &Path, game_dir: &Path) -> Result<Option<NukeWindowsProfile>> {
    if !path.is_file() {
        return Ok(None);
    }
    let bytes = std::fs::read(path)?;
    load_nuke_windows_profile_from_bytes(&bytes, Some(game_dir))
}

pub(crate) fn nuke_ids_to_old(
    reg: &BTreeMap<String, ManifestRecord>,
    profile: &NukeWindowsProfile,
) -> BTreeMap<u64, String> {
    let current_set: HashSet<&str> = profile
        .models
        .iter()
        .map(|m| m.path.strip_suffix("_c").unwrap_or(&m.path))
        .collect();
    let mut ids_to_old = BTreeMap::<u64, String>::new();
    for p in reg.keys() {
        let with_c = format!("{p}_c");
        if is_nuke_additive_window(&with_c) && !current_set.contains(p.as_str()) {
            ids_to_old.insert(source2_resource_id(p), with_c);
        }
    }
    ids_to_old
}

pub fn plan_nuke_window_repairs(
    demo: &[u8],
    profile: &NukeWindowsProfile,
    precomputed_events: Option<&[crate::boundary::EntityEvent]>,
) -> Result<(Option<(String, BTreeMap<String, String>)>, Vec<ScheduledFieldWrite>)> {
    let reg = manifest_paths_before_playback(demo)?;
    let ids_to_old = nuke_ids_to_old(&reg, profile);
    if ids_to_old.is_empty() {
        return Ok((None, Vec::new()));
    }

    let idx = crate::index::DemoIndex::build(demo)?;
    let owned_events;
    let events = match precomputed_events {
        Some(evs) => evs,
        None => {
            owned_events = crate::boundary::entity_events(demo, &idx)?;
            &owned_events
        }
    };

    // Resolve only m_hModel + NUKE_SIG_FIELDS per created class instead of dumping every entity field.
    let created_classes: BTreeSet<&str> = events
        .iter()
        .filter(|e| e.kind == "create")
        .map(|e| e.class_name.as_str())
        .collect();
    let created_class_vec: Vec<&str> = created_classes.into_iter().collect();
    let raw_class_paths =
        crate::boundary::class_field_paths_batch(demo, &idx, &created_class_vec)?;
    let sig_set: HashSet<&str> = NUKE_SIG_FIELDS.iter().copied().collect();
    let mut nuke_paths_by_class = HashMap::<&str, Vec<Vec<i32>>>::new();
    for (cls, rows) in &raw_class_paths {
        let mut has_model = false;
        let mut paths = Vec::new();
        for (full_name, path) in rows {
            let bare = full_name.rsplit('.').next().unwrap_or(full_name.as_str());
            if bare == "m_hModel" {
                has_model = true;
                paths.push(path.clone());
            } else if sig_set.contains(bare) {
                paths.push(path.clone());
            }
        }
        if has_model {
            nuke_paths_by_class.insert(cls.as_str(), paths);
        }
    }

    let mut query_keys = BTreeSet::new();
    let mut class_name_by_id = HashMap::new();
    for ev in events {
        if ev.kind == "create" && nuke_paths_by_class.contains_key(ev.class_name.as_str()) {
            query_keys.insert((ev.tick, ev.entity, ev.class_id, ev.serial));
            class_name_by_id.entry(ev.class_id).or_insert(ev.class_name.as_str());
        }
    }
    let queries: Vec<EntityFieldAuditQuery> = query_keys
        .into_iter()
        .filter_map(|(tick, entity_id, class_id, serial)| {
            let cls = class_name_by_id.get(&class_id)?;
            let paths = nuke_paths_by_class.get(cls)?;
            Some(EntityFieldAuditQuery {
                tick,
                entity_id,
                class_id,
                serial,
                field_paths: paths.clone(),
            })
        })
        .collect();
    let snapshots = if queries.is_empty() {
        Vec::new()
    } else {
        audit_restore_entity_fields(demo, queries)?
    };

    plan_nuke_window_repairs_from_snapshots(&reg, &ids_to_old, profile, events, &snapshots)
}

pub(crate) fn plan_nuke_window_repairs_from_scan(
    registered: &BTreeMap<String, ManifestRecord>,
    profile: &NukeWindowsProfile,
    events: &[crate::boundary::EntityEvent],
    create_snapshots: &[crate::boundary::UnifiedCreateSnapshot],
) -> Result<(Option<(String, BTreeMap<String, String>)>, Vec<ScheduledFieldWrite>)> {
    let ids_to_old = nuke_ids_to_old(registered, profile);
    if ids_to_old.is_empty() {
        return Ok((None, Vec::new()));
    }
    let sig_set: ahash::AHashSet<&str> = NUKE_SIG_FIELDS.iter().copied().collect();
    let snapshots: Vec<crate::boundary::AuditedEntityField> = create_snapshots
        .iter()
        .filter_map(|s| {
            let bare = s
                .field
                .field_name
                .rsplit('.')
                .next()
                .unwrap_or(s.field.field_name.as_str());
            (bare == "m_hModel" || sig_set.contains(bare)).then(|| s.field.clone())
        })
        .collect();
    plan_nuke_window_repairs_from_snapshots(registered, &ids_to_old, profile, events, &snapshots)
}

fn plan_nuke_window_repairs_from_snapshots(
    reg: &BTreeMap<String, ManifestRecord>,
    ids_to_old: &BTreeMap<u64, String>,
    profile: &NukeWindowsProfile,
    events: &[crate::boundary::EntityEvent],
    snapshots: &[crate::boundary::AuditedEntityField],
) -> Result<(Option<(String, BTreeMap<String, String>)>, Vec<ScheduledFieldWrite>)> {
    let typed_events: Vec<TypedEvent> = events
        .iter()
        .map(|e| TypedEvent {
            tick: e.tick,
            entity: e.entity,
            class_id: e.class_id,
            class_name: e.class_name.clone(),
            serial: e.serial,
            kind: e.kind.to_string(),
        })
        .collect();

    type WindowHit = (i32, i32, u32, u32, Vec<i32>, String);
    let mut hits: Vec<WindowHit> = Vec::new();
    for r in snapshots {
        if r.field_name.rsplit('.').next() != Some("m_hModel") {
            continue;
        }
        let Some(st) = r.schema_type.as_deref() else { continue };
        if st != "CStrongHandle< InfoForResourceTypeCModel >" {
            continue;
        }
        let Some(handle) = r.value.trim().strip_prefix("U64(").and_then(|s| s.strip_suffix(')')).and_then(|s| s.parse::<u64>().ok()) else {
            continue;
        };
        if let Some(old_c) = ids_to_old.get(&handle) {
            if exact_create_for(&typed_events, r.entity_id, r.class_id, r.serial, r.tick, "effective_create_snapshot") {
                hits.push((r.tick, r.entity_id, r.class_id, r.serial, r.field_path.clone(), old_c.clone()));
            }
        }
    }
    if hits.is_empty() {
        return Ok((None, Vec::new()));
    }

    let mut geom_by_cell = BTreeMap::<(i32, i32, u32, u32), BTreeMap<String, String>>::new();
    for r in snapshots {
        let key = (r.tick, r.entity_id, r.class_id, r.serial);
        if hits.iter().any(|h| (h.0, h.1, h.2, h.3) == key) {
            if let Some(leaf) = r.field_name.rsplit('.').next() {
                if NUKE_SIG_FIELDS.contains(&leaf) && r.value != "<absent/default>" {
                    geom_by_cell
                        .entry(key)
                        .or_default()
                        .insert(leaf.to_owned(), r.value.clone());
                }
            }
        }
    }

    let mut scheduled = Vec::new();
    let mut path_mapping = BTreeMap::<String, String>::new();
    for (tick, entity_id, class_id, serial, field_path, old_c) in hits {
        let geom = geom_by_cell
            .get(&(tick, entity_id, class_id, serial))
            .context("missing nuke window geometry")?;
        ensure!(geom.len() == NUKE_SIG_FIELDS.len(), "incomplete nuke window geometry");
        let matches: Vec<&NukeWindowModel> = profile
            .models
            .iter()
            .filter(|m| &m.geometry == geom)
            .collect();
        ensure!(matches.len() == 1, "expected unique nuke window geometry match");
        let target = matches[0];
        let old_plain = old_c.strip_suffix("_c").unwrap_or(&old_c).to_owned();
        let new_plain = target.path.strip_suffix("_c").unwrap_or(&target.path).to_owned();
        path_mapping.insert(old_plain, new_plain);
        scheduled.push(ScheduledFieldWrite {
            tick,
            entity_id,
            class_id,
            serial,
            field_path: crate::SmallPath::from_slice(&field_path),
            value: ScheduledScalar::U64(target.resource_id),
        });
    }

    let manifest_sha = reg[path_mapping.keys().next().unwrap()].manifest_sha256.clone();
    Ok((Some((manifest_sha, path_mapping)), scheduled))
}

pub fn repair_nuke_windows(demo: &[u8], profile: &NukeWindowsProfile) -> Result<(Vec<u8>, usize)> {
    let (manifest_edit, scheduled) = plan_nuke_window_repairs(demo, profile, None)?;
    let Some((manifest_sha, path_mapping)) = manifest_edit else {
        return Ok((demo.to_vec(), 0));
    };
    let write_count = scheduled.len();
    let (with_fields, applied) = apply_scheduled_entity_writes_create_only(demo, scheduled)?;
    ensure!(applied == write_count, "nuke window create write mismatch");
    let (repaired, _) = repair_resource_manifests(&with_fields, &path_mapping, Some(&manifest_sha), false)?;
    Ok((repaired, write_count))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn resource_manifest_roundtrip_and_replace() {
        let mut manifest = ResourceManifest {
            extensions: vec!["vmdl".to_owned()],
            directories: vec!["characters/models/ctm_sas/".to_owned()],
            entries: vec![ResourceEntry {
                directory_index: 0,
                basename: "ctm_sas".to_owned(),
                extension_index: 0,
            }],
            compressed: false,
            original_bytes: Vec::new(),
            trailing_body_bits: 0,
            trailing_body_value: 0,
        };
        let mut rep = BTreeMap::new();
        rep.insert(
            "characters/models/ctm_sas/ctm_sas.vmdl".to_owned(),
            "agents/models/ctm_sas/ctm_sas.vmdl".to_owned(),
        );
        manifest.replace_paths(&rep).unwrap();
        let encoded = manifest.encode_uncompressed().unwrap();
        let decoded = ResourceManifest::decode(&encoded).unwrap();
        assert_eq!(
            decoded.paths().unwrap(),
            vec!["agents/models/ctm_sas/ctm_sas.vmdl"]
        );

        let mut app = decoded;
        let to_add = vec![
            "agents/models/ctm_sas/ctm_sas.vmdl".to_owned(),
            "particles/unified_weapon_fx/uweapon_muzflsh_riffle.vpcf".to_owned(),
            "particles/weapons/cs_weapon_fx/weapon_shell_casing_rifle.vpcf".to_owned(),
        ];
        assert!(app.append_paths(&to_add).unwrap());
        assert!(!app.append_paths(&to_add).unwrap());
        let re_encoded = app.encode_uncompressed().unwrap();
        let re_decoded = ResourceManifest::decode(&re_encoded).unwrap();
        assert_eq!(
            re_decoded.paths().unwrap(),
            vec![
                "agents/models/ctm_sas/ctm_sas.vmdl",
                "particles/unified_weapon_fx/uweapon_muzflsh_riffle.vpcf",
                "particles/weapons/cs_weapon_fx/weapon_shell_casing_rifle.vpcf",
            ]
        );
    }

    #[test]
    fn string_table_entries_roundtrip() {
        let fmt = StringTableFormat {
            fixed: false,
            size_bits: 0,
            flags: 1,
            varbit: true,
        };
        let v1 = b"\x01\0\0\0\x01\0\0\0weapon\0\0\0\0\0".to_vec();
        let v2 = b"\x01\0\0\0\x01\0\0\0scope\0\0\0\0\0".to_vec();
        let entries = vec![
            StringTableEntry {
                index: 0,
                key: Some(b"animation/skeletons/weapons/ak47.vnmskel".to_vec()),
                bit_count: Some(v1.len() * 8),
                value: Some(v1),
                compressed: false,
            },
            StringTableEntry {
                index: 2,
                key: Some(b"animation/skeletons/weapons/awp.vnmskel".to_vec()),
                bit_count: Some(v2.len() * 8),
                value: Some(v2),
                compressed: false,
            },
        ];
        let raw = encode_string_table_entries(&fmt, &entries).unwrap();
        let decoded = decode_string_table_entries(&fmt, &raw, entries.len()).unwrap();
        assert_eq!(decoded, entries);
    }

    #[test]
    fn phase2_weapon_manifest_mapping_filters_vpk_and_groups_by_sha() {
        let dummy_vpk = VpkEntry {
            crc: 0,
            archive: 0,
            offset: 0,
            length: 0,
            preload: Vec::new(),
        };
        let mut vpk = BTreeMap::new();
        vpk.insert("weapons/models/ak47/weapon_rif_ak47.vmdl_c".to_owned(), dummy_vpk.clone());

        let mut reg = BTreeMap::new();
        reg.insert(
            "weapons/models/ak47/weapon_rif_ak47_phase2.vmdl".to_owned(),
            ManifestRecord {
                command: 8,
                tick: 0,
                msg_type: 40,
                manifest_sha256: "SHA_A".to_owned(),
            },
        );
        reg.insert(
            "weapons/models/missing/weapon_missing_phase2.vmdl".to_owned(),
            ManifestRecord {
                command: 8,
                tick: 0,
                msg_type: 40,
                manifest_sha256: "SHA_A".to_owned(),
            },
        );

        let mapped = compute_phase2_weapon_manifest_mapping(&reg, &vpk);
        assert_eq!(mapped.len(), 1);
        assert_eq!(
            mapped["SHA_A"].get("weapons/models/ak47/weapon_rif_ak47_phase2.vmdl").map(String::as_str),
            Some("weapons/models/ak47/weapon_rif_ak47.vmdl")
        );
        assert!(!mapped["SHA_A"].contains_key("weapons/models/missing/weapon_missing_phase2.vmdl"));
    }

    #[test]
    fn scrub_userinfo_playerinfo_strips_legacy_prefix_only_above_255() {
        let make_playerinfo = |userid: u64| -> Vec<u8> {
            let mut raw = Vec::new();
            raw.extend_from_slice(&pb_pack_bytes(1, b"player"));
            raw.extend_from_slice(&crate::upgrader::wire::pb_pack_varint(3, userid));
            raw
        };

        let legacy = make_playerinfo(0xFF00 | 3);
        let scrubbed = scrub_userinfo_playerinfo(&legacy)
            .unwrap()
            .expect("expected legacy userid scrub");
        assert_eq!(pb_opt_varint(&scrubbed, 3).unwrap(), Some(3));
        assert_eq!(pb_opt_bytes(&scrubbed, 1).unwrap(), Some(b"player".as_slice()));

        let normal = make_playerinfo(17);
        assert_eq!(scrub_userinfo_playerinfo(&normal).unwrap(), None);
    }

    #[test]
    fn fire_bullets_sound_type_patch_rewrites_10_to_9() {
        let mut raw = Vec::new();
        raw.extend_from_slice(&crate::upgrader::wire::pb_pack_varint(1, 0x1234));
        raw.extend_from_slice(&crate::upgrader::wire::pb_pack_varint(10, 10));
        assert_eq!(pb_opt_varint(&raw, 10).unwrap(), Some(10));
        let patched = pb_edit_varint(&raw, 10, |_| Ok(9)).unwrap();
        assert_eq!(pb_opt_varint(&patched, 10).unwrap(), Some(9));
        assert_eq!(pb_opt_varint(&patched, 1).unwrap(), Some(0x1234));
    }
}
