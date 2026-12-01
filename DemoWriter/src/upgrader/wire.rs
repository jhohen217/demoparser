//! Low-level Source 2 demo frame, protobuf wire, network bitstream, Murmur64B, and VPK primitives.

use crate::bitwriter::{BitWriter as NetBitWriter, NetMessage};
use anyhow::{bail, ensure, Context, Result};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, HashSet};
use std::fs::File;
use std::io::{Read, Seek, SeekFrom};
use std::path::Path;

pub const MAGIC: &[u8; 8] = b"PBDEMS2\0";
pub const COMPRESSED_BIT: u32 = 64;

pub fn sha256_upper(data: &[u8]) -> String {
    const HEX: &[u8; 16] = b"0123456789ABCDEF";
    let digest = ring::digest::digest(&ring::digest::SHA256, data);
    let mut out = String::with_capacity(64);
    for &b in digest.as_ref() {
        out.push(HEX[(b >> 4) as usize] as char);
        out.push(HEX[(b & 0x0F) as usize] as char);
    }
    out
}

pub fn read_varint(buf: &[u8], pos: &mut usize) -> Result<u64> {
    let mut val = 0u64;
    for shift in (0..70).step_by(7) {
        ensure!(*pos < buf.len(), "truncated varint");
        let b = buf[*pos];
        *pos += 1;
        val |= u64::from(b & 0x7F) << shift;
        if b < 0x80 {
            return Ok(val);
        }
    }
    bail!("oversized varint")
}

pub fn encode_varint(mut n: u64) -> Vec<u8> {
    let mut out = Vec::with_capacity(4);
    while n > 0x7F {
        out.push(((n & 0x7F) as u8) | 0x80);
        n >>= 7;
    }
    out.push(n as u8);
    out
}

#[derive(Clone, Copy, Debug)]
pub enum PbValue<'a> {
    Varint(u64),
    Fixed64(&'a [u8]),
    Bytes(&'a [u8]),
    Fixed32(&'a [u8]),
}

#[derive(Clone, Copy, Debug)]
pub struct PbField<'a> {
    pub number: u32,
    pub wire_type: u8,
    pub value: PbValue<'a>,
    pub raw: &'a [u8],
}

#[inline]
pub fn for_each_pb_field<'a, F>(data: &'a [u8], mut f: F) -> Result<()>
where
    F: FnMut(PbField<'a>) -> Result<()>,
{
    let mut pos = 0usize;
    while pos < data.len() {
        let start = pos;
        let key = read_varint(data, &mut pos)?;
        let number = (key >> 3) as u32;
        ensure!(number > 0, "invalid protobuf field number 0");
        let wire_type = (key & 7) as u8;
        let value = match wire_type {
            0 => PbValue::Varint(read_varint(data, &mut pos)?),
            1 => {
                ensure!(pos + 8 <= data.len(), "truncated fixed64");
                let s = &data[pos..pos + 8];
                pos += 8;
                PbValue::Fixed64(s)
            }
            2 => {
                let sz = read_varint(data, &mut pos)? as usize;
                ensure!(pos + sz <= data.len(), "truncated length-delimited field");
                let s = &data[pos..pos + sz];
                pos += sz;
                PbValue::Bytes(s)
            }
            5 => {
                ensure!(pos + 4 <= data.len(), "truncated fixed32");
                let s = &data[pos..pos + 4];
                pos += 4;
                PbValue::Fixed32(s)
            }
            _ => bail!("unsupported protobuf wire type {wire_type}"),
        };
        f(PbField {
            number,
            wire_type,
            value,
            raw: &data[start..pos],
        })?;
    }
    Ok(())
}

pub fn pb_fields<'a>(data: &'a [u8]) -> Result<Vec<PbField<'a>>> {
    let mut out = Vec::new();
    for_each_pb_field(data, |field| {
        out.push(field);
        Ok(())
    })?;
    Ok(out)
}

pub fn pb_pack_bytes(number: u32, payload: &[u8]) -> Vec<u8> {
    let mut out = encode_varint((u64::from(number) << 3) | 2);
    out.extend_from_slice(&encode_varint(payload.len() as u64));
    out.extend_from_slice(payload);
    out
}

pub fn pb_pack_varint(number: u32, val: u64) -> Vec<u8> {
    let mut out = encode_varint(u64::from(number) << 3);
    out.extend_from_slice(&encode_varint(val));
    out
}

pub fn pb_one_bytes<'a>(data: &'a [u8], number: u32) -> Result<&'a [u8]> {
    let mut found = None;
    for_each_pb_field(data, |f| {
        if f.number == number {
            ensure!(found.is_none(), "expected single field {number}");
            match f.value {
                PbValue::Bytes(b) => found = Some(b),
                _ => bail!("field {number} is not wire type 2"),
            }
        }
        Ok(())
    })?;
    found.with_context(|| format!("missing required field {number}"))
}

pub fn pb_opt_bytes<'a>(data: &'a [u8], number: u32) -> Result<Option<&'a [u8]>> {
    let mut found = None;
    for_each_pb_field(data, |f| {
        if f.number == number {
            ensure!(found.is_none(), "ambiguous field {number}");
            match f.value {
                PbValue::Bytes(b) => found = Some(b),
                _ => bail!("field {number} is not wire type 2"),
            }
        }
        Ok(())
    })?;
    Ok(found)
}

pub(crate) fn find_unique_pb_bytes_span(
    data: &[u8],
    number: u32,
) -> Option<(usize, std::ops::Range<usize>)> {
    let mut found: Option<(usize, std::ops::Range<usize>)> = None;
    let base = data.as_ptr() as usize;
    let mut ambiguous_or_bad = false;
    let res = for_each_pb_field(data, |f| {
        if f.number == number {
            if found.is_some() {
                ambiguous_or_bad = true;
                return Ok(());
            }
            match f.value {
                PbValue::Bytes(b) => {
                    let field_start = (f.raw.as_ptr() as usize) - base;
                    let data_start = (b.as_ptr() as usize) - base;
                    found = Some((field_start, data_start..data_start + b.len()));
                }
                _ => ambiguous_or_bad = true,
            }
        }
        Ok(())
    });
    if res.is_err() || ambiguous_or_bad {
        None
    } else {
        found
    }
}

pub fn pb_one_varint(data: &[u8], number: u32) -> Result<u64> {
    let mut found = None;
    for_each_pb_field(data, |f| {
        if f.number == number {
            ensure!(found.is_none(), "expected single varint field {number}");
            match f.value {
                PbValue::Varint(v) => found = Some(v),
                _ => bail!("field {number} is not wire type 0"),
            }
        }
        Ok(())
    })?;
    found.with_context(|| format!("missing required varint field {number}"))
}

pub fn pb_opt_varint(data: &[u8], number: u32) -> Result<Option<u64>> {
    let mut found = None;
    for_each_pb_field(data, |f| {
        if f.number == number {
            ensure!(found.is_none(), "ambiguous varint field {number}");
            match f.value {
                PbValue::Varint(v) => found = Some(v),
                _ => bail!("field {number} is not wire type 0"),
            }
        }
        Ok(())
    })?;
    Ok(found)
}

pub fn pb_edit_varint<F>(data: &[u8], number: u32, mut f: F) -> Result<Vec<u8>>
where
    F: FnMut(u64) -> Result<u64>,
{
    let mut out = Vec::with_capacity(data.len() + 16);
    let mut count = 0usize;
    for_each_pb_field(data, |field| {
        if field.number == number {
            count += 1;
            let old = match field.value {
                PbValue::Varint(v) => v,
                _ => bail!("field {number} has unexpected wire type {}", field.wire_type),
            };
            let new = f(old)?;
            if new != old {
                out.extend_from_slice(&pb_pack_varint(number, new));
                return Ok(());
            }
        }
        out.extend_from_slice(field.raw);
        Ok(())
    })?;
    ensure!(count == 1, "expected exactly one field {number}, found {count}");
    Ok(out)
}

pub fn pb_edit_bytes<F>(data: &[u8], number: u32, mut f: F) -> Result<Vec<u8>>
where
    F: FnMut(&[u8]) -> Result<Vec<u8>>,
{
    let mut out = Vec::with_capacity(data.len() + 64);
    let mut count = 0usize;
    for_each_pb_field(data, |field| {
        if field.number == number {
            count += 1;
            let old = match field.value {
                PbValue::Bytes(b) => b,
                _ => bail!("field {number} has unexpected wire type {}", field.wire_type),
            };
            let new = f(old)?;
            if new.as_slice() != old {
                out.extend_from_slice(&pb_pack_bytes(number, &new));
                return Ok(());
            }
        }
        out.extend_from_slice(field.raw);
        Ok(())
    })?;
    ensure!(count == 1, "expected exactly one field {number}, found {count}");
    Ok(out)
}

#[derive(Clone, Copy, Debug)]
pub struct RawFrame<'a> {
    pub ordinal: usize,
    pub offset: usize,
    pub cmd_raw: u64,
    pub tick_raw: u64,
    pub payload: &'a [u8],
    pub raw: &'a [u8],
}

impl<'a> RawFrame<'a> {
    #[inline]
    pub fn kind(&self) -> u32 {
        (self.cmd_raw as u32) & !COMPRESSED_BIT
    }

    #[inline]
    pub fn compressed(&self) -> bool {
        (self.cmd_raw as u32) & COMPRESSED_BIT != 0
    }

    #[inline]
    pub fn tick_i32(&self) -> i32 {
        (self.tick_raw as u32) as i32
    }

    pub fn decoded_payload(&self) -> Result<Vec<u8>> {
        if self.compressed() {
            Ok(snap::raw::Decoder::new().decompress_vec(self.payload)?)
        } else {
            Ok(self.payload.to_vec())
        }
    }

    #[must_use]
    #[inline]
    pub fn decoded_payload_into<'b>(
        &'a self,
        decoder: &mut snap::raw::Decoder,
        buf: &'b mut Vec<u8>,
    ) -> Result<&'b [u8]>
    where
        'a: 'b,
    {
        if !self.compressed() {
            return Ok(self.payload);
        }
        let need = snap::raw::decompress_len(self.payload)?;
        if buf.len() < need {
            buf.resize(need, 0);
        }
        let n = decoder.decompress(self.payload, buf)?;
        buf.truncate(n);
        Ok(&buf[..n])
    }
}

pub fn demo_frames<'a>(demo: &'a [u8]) -> Result<Vec<RawFrame<'a>>> {
    ensure!(demo.len() >= 16 && &demo[..8] == MAGIC, "not a PBDEMS2 demo");
    let mut out = Vec::new();
    let mut pos = 16usize;
    let mut ordinal = 0usize;
    while pos < demo.len() {
        let offset = pos;
        let cmd_raw = read_varint(demo, &mut pos)?;
        let tick_raw = read_varint(demo, &mut pos)?;
        let sz = read_varint(demo, &mut pos)? as usize;
        ensure!(pos + sz <= demo.len(), "truncated demo frame at {offset}");
        let payload = &demo[pos..pos + sz];
        pos += sz;
        out.push(RawFrame {
            ordinal,
            offset,
            cmd_raw,
            tick_raw,
            payload,
            raw: &demo[offset..pos],
        });
        ordinal += 1;
    }
    Ok(out)
}

pub fn encode_frame(cmd_raw: u64, tick_raw: u64, decoded_payload: &[u8]) -> Result<Vec<u8>> {
    let mut enc = snap::raw::Encoder::new();
    let mut buf = Vec::new();
    encode_frame_with(cmd_raw, tick_raw, decoded_payload, &mut enc, &mut buf)
}

pub fn encode_frame_with(
    cmd_raw: u64,
    tick_raw: u64,
    decoded_payload: &[u8],
    encoder: &mut snap::raw::Encoder,
    snap_buf: &mut Vec<u8>,
) -> Result<Vec<u8>> {
    let payload = if (cmd_raw as u32) & COMPRESSED_BIT != 0 {
        let max_len = snap::raw::max_compress_len(decoded_payload.len());
        if snap_buf.len() < max_len {
            snap_buf.resize(max_len, 0);
        }
        let n = encoder.compress(decoded_payload, snap_buf)?;
        &snap_buf[..n]
    } else {
        decoded_payload
    };
    let mut out = Vec::with_capacity(payload.len() + 24);
    let push_varint = |buf: &mut Vec<u8>, mut n: u64| {
        while n > 0x7F {
            buf.push(((n & 0x7F) as u8) | 0x80);
            n >>= 7;
        }
        buf.push(n as u8);
    };
    push_varint(&mut out, cmd_raw);
    push_varint(&mut out, tick_raw);
    push_varint(&mut out, payload.len() as u64);
    out.extend_from_slice(payload);
    Ok(out)
}

/// Rewrite frames using `transform(frame) -> Result<Option<Vec<u8>>>` (Some = new frame bytes; None = keep `frame.raw`),
/// or `keep_frame(frame) -> bool` + new frame bytes via a single pass that relocates footer offsets `(8, 12)`.
pub fn rewrite_frames<F>(demo: &[u8], f: F) -> Result<Vec<u8>>
where
    F: FnMut(&RawFrame<'_>) -> Result<Option<Vec<u8>>>,
{
    rewrite_frames_with_capacity(demo, demo.len() + 4096, f)
}

/// Same as [`rewrite_frames`], but pre-sizes the output buffer to `capacity` bytes. Use when the
/// transform drops large frame classes so the output is much smaller than the input.
/// Returning `Some(Vec::new())` from the transform drops the frame entirely.
pub fn rewrite_frames_with_capacity<F>(demo: &[u8], capacity: usize, f: F) -> Result<Vec<u8>>
where
    F: FnMut(&RawFrame<'_>) -> Result<Option<Vec<u8>>>,
{
    let frames = demo_frames(demo)?;
    rewrite_parsed_frames_with_capacity(demo, &frames, capacity, f)
}

/// Rewrite already-parsed demo frames with O(1) header offset relocation (avoids re-scanning frames or allocating a BTreeMap).
pub fn rewrite_parsed_frames_with_capacity<F>(
    demo: &[u8],
    frames: &[RawFrame<'_>],
    capacity: usize,
    mut f: F,
) -> Result<Vec<u8>>
where
    F: FnMut(&RawFrame<'_>) -> Result<Option<Vec<u8>>>,
{
    ensure!(demo.len() >= 16 && &demo[..8] == MAGIC, "not a PBDEMS2 demo");
    let old8 = u32::from_le_bytes(demo[8..12].try_into().unwrap()) as usize;
    let old12 = u32::from_le_bytes(demo[12..16].try_into().unwrap()) as usize;
    let mut new8: Option<usize> = None;
    let mut new12: Option<usize> = None;

    let mut out = Vec::with_capacity(capacity.max(16));
    out.extend_from_slice(&demo[..16]);
    for frame in frames {
        if old8 != 0 && frame.offset == old8 {
            new8 = Some(out.len());
        }
        if old12 != 0 && frame.offset == old12 {
            new12 = Some(out.len());
        }
        if let Some(replacement) = f(frame)? {
            out.extend_from_slice(&replacement);
        } else {
            out.extend_from_slice(frame.raw);
        }
    }
    for (at, old, found) in [(8usize, old8, new8), (12usize, old12, new12)] {
        if old != 0 {
            let new_off = found
                .with_context(|| format!("header pointer at {at} ({old}) did not match a frame offset"))?;
            let new_u32 = u32::try_from(new_off).context("relocated footer offset exceeds u32")?;
            out[at..at + 4].copy_from_slice(&new_u32.to_le_bytes());
        }
    }
    Ok(out)
}

#[derive(Clone, Debug)]
pub struct SlicedNetMessage {
    pub msg_type: u32,
    pub payload: Vec<u8>,
    pub raw_bits_start: usize,
    pub raw_bits_end: usize,
    pub header_bits_end: usize,
}

/// Parse an LSB-first bitstream of network messages (`u_bit_var type | varint len | bytes`) while keeping bit spans.
pub fn read_net_messages_with_spans(data: &[u8]) -> Result<Vec<SlicedNetMessage>> {
    use parser::first_pass::read_bits::Bitreader;
    let total_bits = data.len() * 8;
    let mut br = Bitreader::new(data);
    let mut out = Vec::new();
    while br.bits_remaining().unwrap_or(0) > 8 {
        let start = total_bits - br.bits_remaining().unwrap_or(0);
        let msg_type = br.read_u_bit_var()?;
        let size = br.read_varint()? as usize;
        let head_end = total_bits - br.bits_remaining().unwrap_or(0);
        ensure!(
            br.bits_remaining().unwrap_or(0) >= size * 8,
            "truncated network message (type={msg_type}, size={size})"
        );
        let payload = br.read_n_bytes(size)?;
        let end = total_bits - br.bits_remaining().unwrap_or(0);
        out.push(SlicedNetMessage {
            msg_type,
            payload,
            raw_bits_start: start,
            raw_bits_end: end,
            header_bits_end: head_end,
        });
    }
    Ok(out)
}

pub fn copy_bits_range(dst: &mut NetBitWriter, src: &[u8], start_bit: usize, end_bit: usize) {
    if start_bit >= end_bit {
        return;
    }
    let mut cur = start_bit;
    let align = cur & 7;
    if align != 0 {
        let take = (8 - align).min(end_bit - cur);
        let mask = (1u32 << take) - 1;
        let val = (u32::from(src[cur >> 3]) >> align) & mask;
        dst.write_nbits(val, take as u32);
        cur += take;
    }
    if cur + 8 <= end_bit {
        let byte_start = cur >> 3;
        let whole_bytes = (end_bit - cur) >> 3;
        dst.write_bytes(&src[byte_start..byte_start + whole_bytes]);
        cur += whole_bytes * 8;
    }
    if cur < end_bit {
        let rem = end_bit - cur;
        let mask = (1u32 << rem) - 1;
        let val = u32::from(src[cur >> 3]) & mask;
        dst.write_nbits(val, rem as u32);
    }
}

pub fn write_net_message(dst: &mut NetBitWriter, msg_type: u32, payload: &[u8]) {
    dst.write_u_bit_var(msg_type);
    dst.write_varint(payload.len() as u32);
    dst.write_bytes(payload);
}

/// Encode `NetMessage` list into bitstream bytes (preserving nothing after last message).
pub fn encode_net_messages(msgs: &[NetMessage]) -> Vec<u8> {
    let mut w = NetBitWriter::new();
    for m in msgs {
        write_net_message(&mut w, m.msg_type, &m.payload);
    }
    w.finish()
}

/// Source 2 MurmurHash64B resource ID (`seed = 0xEDABCDEF`, slash- & lowercase-normalized).
pub fn source2_resource_id(path: &str) -> u64 {
    const M: u64 = 0x5BD1E995;
    const SEED: u64 = 0xEDABCDEF;
    const MASK: u64 = 0xFFFF_FFFF;

    let norm = path.replace('\\', "/").to_ascii_lowercase();
    let key = norm.as_bytes();
    let mut len = key.len();
    let mut h1 = (SEED ^ (len as u64)) & MASK;
    let mut h2 = 0u64;
    let mut at = 0usize;

    while len >= 8 {
        let mut k1 = u64::from(u32::from_le_bytes(key[at..at + 4].try_into().unwrap()));
        k1 = (k1 * M) & MASK;
        k1 ^= k1 >> 24;
        k1 = (k1 * M) & MASK;
        h1 = ((h1 * M) & MASK) ^ k1;

        let mut k2 = u64::from(u32::from_le_bytes(key[at + 4..at + 8].try_into().unwrap()));
        k2 = (k2 * M) & MASK;
        k2 ^= k2 >> 24;
        k2 = (k2 * M) & MASK;
        h2 = ((h2 * M) & MASK) ^ k2;

        at += 8;
        len -= 8;
    }
    if len >= 4 {
        let mut k1 = u64::from(u32::from_le_bytes(key[at..at + 4].try_into().unwrap()));
        k1 = (k1 * M) & MASK;
        k1 ^= k1 >> 24;
        k1 = (k1 * M) & MASK;
        h1 = ((h1 * M) & MASK) ^ k1;
        at += 4;
        len -= 4;
    }
    if len > 0 {
        for i in 0..len {
            h2 ^= u64::from(key[at + i]) << (8 * i);
        }
        h2 = (h2 * M) & MASK;
    }
    h1 = ((h1 ^ (h2 >> 18)) * M) & MASK;
    h2 = ((h2 ^ (h1 >> 22)) * M) & MASK;
    h1 = ((h1 ^ (h2 >> 17)) * M) & MASK;
    h2 = ((h2 ^ (h1 >> 19)) * M) & MASK;
    (h1 << 32) | h2
}

#[derive(Clone, Debug)]
pub struct DemoHeaderInfo {
    pub network_protocol: u32,
    pub build_number: Option<u32>,
    pub map_name: String,
    pub tag15_origin: Option<i32>,
}

fn first_file_header_payload(demo: &[u8]) -> Result<std::borrow::Cow<'_, [u8]>> {
    ensure!(demo.len() >= 16 && &demo[..8] == MAGIC, "not a PBDEMS2 demo");
    let mut pos = 16usize;
    while pos < demo.len() {
        let cmd_raw = read_varint(demo, &mut pos)? as u32;
        let _tick_raw = read_varint(demo, &mut pos)?;
        let sz = read_varint(demo, &mut pos)? as usize;
        let end = pos.checked_add(sz).context("frame length overflow")?;
        ensure!(end <= demo.len(), "truncated demo frame");
        let kind = cmd_raw & !COMPRESSED_BIT;
        if kind == 1 {
            ensure!(sz <= 1024 * 1024, "oversized DEM_FileHeader ({sz} bytes)");
            let raw = &demo[pos..end];
            if cmd_raw & COMPRESSED_BIT != 0 {
                return Ok(std::borrow::Cow::Owned(
                    snap::raw::Decoder::new().decompress_vec(raw)?,
                ));
            }
            return Ok(std::borrow::Cow::Borrowed(raw));
        }
        pos = end;
    }
    bail!("missing DEM_FileHeader");
}

pub fn read_demo_protocol_from_bytes(demo: &[u8]) -> Result<u32> {
    let payload = first_file_header_payload(demo)?;
    for f in pb_fields(&payload)? {
        if let (2, PbValue::Varint(v)) = (f.number, f.value) {
            return Ok(v as u32);
        }
    }
    bail!("DEM_FileHeader missing network_protocol");
}

pub fn read_demo_protocol_from_file(path: &Path) -> Result<u32> {
    let file = File::open(path).with_context(|| format!("open {}", path.display()))?;
    let mut reader = std::io::BufReader::new(file);
    let mut header = [0u8; 16];
    reader
        .read_exact(&mut header)
        .with_context(|| format!("read PBDEMS2 header from {}", path.display()))?;
    ensure!(&header[..8] == MAGIC, "not a PBDEMS2 demo");
    let read_varint_from = |r: &mut std::io::BufReader<File>| -> Result<u64> {
        let mut val = 0u64;
        for shift in (0..70).step_by(7) {
            let mut byte = [0u8; 1];
            r.read_exact(&mut byte)?;
            let b = byte[0];
            val |= u64::from(b & 0x7F) << shift;
            if b < 0x80 {
                return Ok(val);
            }
        }
        bail!("oversized varint")
    };
    loop {
        let cmd_raw = read_varint_from(&mut reader)?;
        let _tick_raw = read_varint_from(&mut reader)?;
        let sz = read_varint_from(&mut reader)? as usize;
        let kind = (cmd_raw as u32) & !COMPRESSED_BIT;
        if kind == 1 {
            ensure!(sz <= 1024 * 1024, "oversized DEM_FileHeader ({sz} bytes)");
            let mut raw = vec![0u8; sz];
            reader.read_exact(&mut raw)?;
            let payload = if (cmd_raw as u32) & COMPRESSED_BIT != 0 {
                snap::raw::Decoder::new().decompress_vec(&raw)?
            } else {
                raw
            };
            for f in pb_fields(&payload)? {
                if let (2, PbValue::Varint(v)) = (f.number, f.value) {
                    return Ok(v as u32);
                }
            }
            bail!("DEM_FileHeader missing network_protocol");
        }
        let skip = i64::try_from(sz).context("frame size exceeds i64")?;
        reader.seek(SeekFrom::Current(skip))?;
    }
}

pub fn read_demo_header(demo: &[u8]) -> Result<DemoHeaderInfo> {
    let payload = first_file_header_payload(demo)?;
    let fields = pb_fields(&payload)?;
    let mut proto = None;
    let mut build = None;
    let mut map_name = None;
    let mut tag15 = None;
    for f in fields {
        match (f.number, f.value) {
            (2, PbValue::Varint(v)) => proto = Some(v as u32),
            (13, PbValue::Varint(v)) => build = Some(v as u32),
            (5, PbValue::Bytes(b)) => {
                map_name = Some(String::from_utf8(b.to_vec()).context("non-UTF8 map_name")?);
            }
            (15, PbValue::Varint(v)) => tag15 = Some(v as i32),
            _ => {}
        }
    }
    let map = map_name.context("DEM_FileHeader missing map_name")?;
    ensure!(
        !map.is_empty() && !map.starts_with('/') && !map.contains('\\') && !map.contains(".."),
        "invalid demo header map_name: {map}"
    );
    Ok(DemoHeaderInfo {
        network_protocol: proto.context("DEM_FileHeader missing network_protocol")?,
        build_number: build,
        map_name: map,
        tag15_origin: tag15,
    })
}

pub fn derive_clock_origin(demo: &[u8]) -> Result<i32> {
    let hdr = read_demo_header(demo)?;
    if let Some(t) = hdr.tag15_origin {
        if t > 0 {
            return Ok(t);
        }
    }
    for f in demo_frames(demo)? {
        let kind = f.kind();
        let tick = f.tick_i32();
        if (kind == 7 || kind == 13) && tick >= 1 {
            let dec = f.decoded_payload()?;
            let pkt = if kind == 13 {
                pb_one_bytes(&dec, 2)?.to_vec()
            } else {
                dec
            };
            if let Some(stream) = pb_opt_bytes(&pkt, 3)? {
                for msg in read_net_messages_with_spans(stream)? {
                    if msg.msg_type == 4 {
                        if let Some(net_tick) = pb_opt_varint(&msg.payload, 1)? {
                            return Ok((net_tick as i32) - tick);
                        }
                    }
                }
            }
        }
    }
    bail!("could not derive simulation clock origin from header or packet ticks")
}

/// Read sequential `CMsgSource1LegacyGameEvent` (`msg_type=207`) rows from frames `7` and `8` in wire order.
pub fn event_rows(demo: &[u8]) -> Result<Vec<(i32, Vec<u8>)>> {
    use rayon::prelude::*;
    let frames = demo_frames(demo)?;
    let extract_chunk = |chunk: &[RawFrame<'_>]| -> Result<Vec<(i32, Vec<u8>)>> {
        let mut decoder = snap::raw::Decoder::new();
        let mut dec_buf = Vec::new();
        let mut msg_scratch = Vec::new();
        let mut out = Vec::new();
        for f in chunk {
            let kind = f.kind();
            if kind != 7 && kind != 8 {
                continue;
            }
            let dec = f.decoded_payload_into(&mut decoder, &mut dec_buf)?;
            let tick = f.tick_i32();
            for_each_pb_field(dec, |field| {
                if field.number == 3 {
                    if let PbValue::Bytes(stream) = field.value {
                        crate::bitwriter::for_each_message_filtered_slice_indexed_with_scratch(
                            stream,
                            &mut msg_scratch,
                            |msg_type| msg_type == 207,
                            |_, _msg_type, payload| {
                                out.push((tick, payload.to_vec()));
                                Ok(())
                            },
                        )?;
                    }
                }
                Ok(())
            })?;
        }
        Ok(out)
    };
    if crate::in_batch_worker() || frames.len() < 512 {
        return extract_chunk(&frames);
    }
    let per_chunk: Vec<Vec<(i32, Vec<u8>)>> = frames
        .par_chunks(256)
        .map(extract_chunk)
        .collect::<Result<_>>()?;
    let total: usize = per_chunk.iter().map(Vec::len).sum();
    let mut flat = Vec::with_capacity(total);
    for mut chunk_evs in per_chunk {
        flat.append(&mut chunk_evs);
    }
    Ok(flat)
}

/// Convert `CSVCMsg_ServerInfo` (`msg_type=40`, field 1) protocol across `7`, `8`, `13`.
pub fn convert_protocol(demo: &[u8], expected_src_proto: u32, target_proto: u32) -> Result<(Vec<u8>, usize)> {
    let mut seen_protos = HashSet::new();
    let mut changed_frames = 0usize;
    let out = rewrite_frames(demo, |frame| {
        let kind = frame.kind();
        if kind != 7 && kind != 8 && kind != 13 {
            return Ok(None);
        }
        let decoded = frame.decoded_payload()?;
        let stream_has_server_info = |stream: &[u8]| -> Result<bool> {
            Ok(read_net_messages_with_spans(stream)?
                .iter()
                .any(|m| m.msg_type == 40))
        };
        let mut edit_stream = |stream: &[u8]| -> Result<Vec<u8>> {
            let parsed = read_net_messages_with_spans(stream)?;
            if !parsed.iter().any(|m| m.msg_type == 40) {
                return Ok(stream.to_vec());
            }
            let mut changed = false;
            let mut w = NetBitWriter::new();
            let mut cursor = 0usize;
            for msg in &parsed {
                if msg.raw_bits_start > cursor {
                    copy_bits_range(&mut w, stream, cursor, msg.raw_bits_start);
                }
                if msg.msg_type == 40 {
                    let new_body = pb_edit_varint(&msg.payload, 1, |old| {
                        seen_protos.insert(old as u32);
                        ensure!(
                            old as u32 == expected_src_proto,
                            "expected server protocol {expected_src_proto}, got {old}"
                        );
                        Ok(u64::from(target_proto))
                    })?;
                    if new_body != msg.payload {
                        ensure!(
                            new_body.len() == msg.payload.len(),
                            "protocol patch changed ServerInfo payload length"
                        );
                        copy_bits_range(&mut w, stream, msg.raw_bits_start, msg.header_bits_end);
                        w.write_bytes(&new_body);
                        changed = true;
                        cursor = msg.raw_bits_end;
                        continue;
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
            let Some(pkt) = pb_opt_bytes(&decoded, 2)? else {
                return Ok(None);
            };
            let Some(stream) = pb_opt_bytes(pkt, 3)? else {
                return Ok(None);
            };
            if !stream_has_server_info(stream)? {
                return Ok(None);
            }
            pb_edit_bytes(&decoded, 2, |p| pb_edit_bytes(p, 3, &mut edit_stream))?
        } else {
            let Some(stream) = pb_opt_bytes(&decoded, 3)? else {
                return Ok(None);
            };
            if !stream_has_server_info(stream)? {
                return Ok(None);
            }
            pb_edit_bytes(&decoded, 3, &mut edit_stream)?
        };
        if updated == decoded {
            return Ok(None);
        }
        changed_frames += 1;
        Ok(Some(encode_frame(frame.cmd_raw, frame.tick_raw, &updated)?))
    })?;
    ensure!(
        seen_protos.contains(&expected_src_proto) && seen_protos.len() == 1,
        "unexpected ServerInfo protocols: {seen_protos:?}"
    );
    Ok((out, changed_frames))
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct VpkEntry {
    pub crc: u32,
    pub archive: u16,
    pub offset: u32,
    pub length: u32,
    pub preload: Vec<u8>,
}

fn take_vpk_cstr_ref<'a>(data: &'a [u8], at: &mut usize, limit: usize) -> Result<&'a str> {
    let rel_end = data[*at..limit]
        .iter()
        .position(|&b| b == 0)
        .context("unterminated VPK tree string")?;
    let s = std::str::from_utf8(&data[*at..*at + rel_end])?;
    *at += rel_end + 1;
    Ok(s)
}

/// Read VPK v2 directory tree (`pak01_dir.vpk` or map `.vpk`), optionally keeping only
/// entries whose extension matches `keep_exts` (when non-empty).
pub fn read_vpk_directory_filtered(
    vpk_path: &Path,
    keep_exts: &[&str],
) -> Result<(BTreeMap<String, VpkEntry>, usize)> {
    let data = std::fs::read(vpk_path)
        .with_context(|| format!("read VPK directory {}", vpk_path.display()))?;
    ensure!(data.len() >= 28, "VPK header missing");
    let magic = u32::from_le_bytes(data[0..4].try_into().unwrap());
    let version = u32::from_le_bytes(data[4..8].try_into().unwrap());
    let tree_size = u32::from_le_bytes(data[8..12].try_into().unwrap()) as usize;
    ensure!(magic == 0x55AA_1234 && version == 2, "VPK v2 required");
    let limit = 28 + tree_size;
    ensure!(limit <= data.len(), "VPK tree extent exceeds file");

    let mut at = 28usize;
    let mut entries = BTreeMap::new();
    loop {
        let ext = take_vpk_cstr_ref(&data, &mut at, limit)?;
        if ext.is_empty() {
            break;
        }
        let want_ext = keep_exts.is_empty() || keep_exts.contains(&ext);
        loop {
            let folder = take_vpk_cstr_ref(&data, &mut at, limit)?;
            if folder.is_empty() {
                break;
            }
            loop {
                let name = take_vpk_cstr_ref(&data, &mut at, limit)?;
                if name.is_empty() {
                    break;
                }
                ensure!(at + 18 <= limit, "truncated VPK entry");
                let crc = u32::from_le_bytes(data[at..at + 4].try_into().unwrap());
                let preload_len = u16::from_le_bytes(data[at + 4..at + 6].try_into().unwrap()) as usize;
                let archive = u16::from_le_bytes(data[at + 6..at + 8].try_into().unwrap());
                let offset = u32::from_le_bytes(data[at + 8..at + 12].try_into().unwrap());
                let length = u32::from_le_bytes(data[at + 12..at + 16].try_into().unwrap());
                let terminator = u16::from_le_bytes(data[at + 16..at + 18].try_into().unwrap());
                at += 18;
                ensure!(terminator == 0xFFFF && at + preload_len <= limit, "invalid VPK entry");
                if want_ext {
                    let preload = data[at..at + preload_len].to_vec();
                    let path = if folder == " " {
                        format!("{name}.{ext}")
                    } else {
                        format!("{folder}/{name}.{ext}")
                    };
                    entries.insert(
                        path,
                        VpkEntry {
                            crc,
                            archive,
                            offset,
                            length,
                            preload,
                        },
                    );
                }
                at += preload_len;
            }
        }
    }
    ensure!(at == limit, "trailing bytes in VPK tree");
    Ok((entries, limit))
}

/// Read VPK v2 directory tree (`pak01_dir.vpk` or map `.vpk`).
pub fn read_vpk_directory(vpk_path: &Path) -> Result<(BTreeMap<String, VpkEntry>, usize)> {
    read_vpk_directory_filtered(vpk_path, &[])
}

pub fn read_inline_vpk_payload(vpk_path: &Path, data_start: usize, entry: &VpkEntry) -> Result<Vec<u8>> {
    ensure!(entry.archive == 0x7FFF, "expected inline VPK payload");
    let offset = (data_start as u64) + u64::from(entry.offset);
    let len = entry.length as usize;
    ensure!(len + entry.preload.len() <= 16 * 1024 * 1024, "oversized VPK entry");
    let mut file = File::open(vpk_path)?;
    file.seek(SeekFrom::Start(offset))?;
    let mut out = Vec::with_capacity(entry.preload.len() + len);
    out.extend_from_slice(&entry.preload);
    let mut rest = vec![0u8; len];
    file.read_exact(&mut rest)?;
    out.extend_from_slice(&rest);
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sha256_upper_matches_standard_vectors() {
        assert_eq!(
            sha256_upper(b""),
            "E3B0C44298FC1C149AFBF4C8996FB92427AE41E4649B934CA495991B7852B855"
        );
        assert_eq!(
            sha256_upper(b"abc"),
            "BA7816BF8F01CFEA414140DE5DAE2223B00361A396177A9CB410FF61F20015AD"
        );
    }

    #[test]
    fn source2_resource_id_matches_known_murmur64b() {
        // Empty and slash/case normalization
        let a = source2_resource_id("characters\\models\\ctm_sas\\ctm_sas.vmdl");
        let b = source2_resource_id("characters/models/ctm_sas/ctm_sas.vmdl");
        let c = source2_resource_id("CHARACTERS/Models/CTM_SAS/ctm_sas.vmdl");
        assert_eq!(a, b);
        assert_eq!(b, c);
        assert_ne!(a, 0);
        // AK-47 from weapon_bodygroups_2000950.json: weapons/models/ak47/weapon_rif_ak47.vmdl -> 13735004462736315425
        assert_eq!(
            source2_resource_id("weapons/models/ak47/weapon_rif_ak47.vmdl"),
            13_735_004_462_736_315_425
        );
    }

    #[test]
    fn protobuf_field_edits_preserve_siblings() {
        let mut msg = pb_pack_varint(1, 42);
        msg.extend_from_slice(&pb_pack_bytes(2, b"hello"));
        msg.extend_from_slice(&pb_pack_varint(3, 99));
        let edited = pb_edit_varint(&msg, 1, |old| {
            assert_eq!(old, 42);
            Ok(14201)
        })
        .unwrap();
        assert_eq!(pb_one_varint(&edited, 1).unwrap(), 14201);
        assert_eq!(pb_one_bytes(&edited, 2).unwrap(), b"hello");
        assert_eq!(pb_one_varint(&edited, 3).unwrap(), 99);

        let edited_b = pb_edit_bytes(&edited, 2, |_| Ok(b"world!".to_vec())).unwrap();
        assert_eq!(pb_one_bytes(&edited_b, 2).unwrap(), b"world!");
        assert_eq!(pb_one_varint(&edited_b, 3).unwrap(), 99);
    }

    #[test]
    fn copy_bits_range_matches_bit_by_bit_across_alignments() {
        let src: Vec<u8> = (0u8..32).map(|i| i.wrapping_mul(73).wrapping_add(19)).collect();
        for &(start, end) in &[(0, 0), (3, 6), (5, 25), (0, 64), (7, 133), (8, 96), (11, 200)] {
            let mut fast = NetBitWriter::new();
            let mut slow = NetBitWriter::new();
            fast.write_nbits(0b10110, 5);
            slow.write_nbits(0b10110, 5);
            copy_bits_range(&mut fast, &src, start, end);
            for bit in start..end {
                let b = (src[bit >> 3] >> (bit & 7)) & 1;
                slow.write_nbits(u32::from(b), 1);
            }
            assert_eq!(fast.bits_written(), slow.bits_written());
            assert_eq!(fast.finish(), slow.finish(), "mismatch for ({start}, {end})");
        }
    }
}
