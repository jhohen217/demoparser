//! Build an exact logical boundary from the source checkpoint's raw entity fields.
//! Initialization is retained at start-1; all ordinary gameplay starts at the requested tick.
use crate::frame::*;
use crate::{bitwriter, index, plan};
use anyhow::{ensure, Context, Result};
use bitwriter::{read_messages, write_messages, BitWriter, NetMessage};
use csgoproto::{CDemoFullPacket, CDemoPacket, CDemoStringTables, CsvcMsgPacketEntities};
use parser::first_pass::{
    parser_settings::{FirstPassParser, ParserInputs},
    read_bits::Bitreader,
    sendtables::{find_field, get_decoder_from_field, Field, Serializer},
};
use parser::second_pass::usercmd_delta;
use parser::second_pass::{
    decoder::Decoder,
    decoder::QfMapper,
    other_netmessages::Class,
    path_ops::{do_op, generate_fp, FieldPath},
    variants::Variant,
};
#[cfg(test)]
use parser::second_pass::parser_settings::create_huffman_lookup_table;
use prost::Message;
use std::collections::{BTreeMap, BTreeSet};

#[path = "boundary_packet_inventory_audit.rs"]
mod packet_inventory_audit;
pub use packet_inventory_audit::write_packet_inventory_economy_jsonl;
#[path = "boundary_ag2_audit.rs"]
mod ag2_audit;
pub use ag2_audit::audit_cached_ag2_bounds;
#[path = "boundary_generated_body.rs"]
mod generated_body;
pub use generated_body::{
    borrow_generated_body_state, BorrowedBodyMapping, BorrowedBodyTick, BorrowedBodyValue,
};
#[path = "boundary_generated_body_restore.rs"]
mod generated_body_restore;
pub use generated_body_restore::{
    borrow_generated_body_native_zero_exit, qualify_native_body_zero_restore, NativeBodyZeroRestore,
};
#[path = "boundary_generated_body_systemic.rs"]
mod generated_body_systemic;
pub use generated_body_systemic::{
    borrow_systemic_generated_body_state, qualify_systemic_native_body_zero_restore,
    validate_systemic_body_mapping, SystemicBodyGroup, SystemicBodyMapping,
    SystemicNativeZeroRestore,
};
#[path = "boundary_generated_body_systemic_v4.rs"]
mod generated_body_systemic_v4;
pub use generated_body_systemic_v4::{
    borrow_systemic_generated_body_state_v4, qualify_systemic_body_v4_native_boundaries,
    validate_systemic_body_v4_contract, validate_systemic_body_v4_sources, SystemicBodyV4Actor,
    SystemicBodyV4Contract, SystemicBodyV4Group, SystemicBodyV4Island, SystemicBodyV4NativeProof,
    SystemicBodyV4OwnerInterval, SystemicBodyV4Seam,
};
#[path = "boundary_generated_body_systemic_v5.rs"]
mod generated_body_systemic_v5;
pub use generated_body_systemic_v5::{
    borrow_systemic_generated_body_state_v5, qualify_systemic_body_v5_native_boundaries,
    validate_systemic_body_v5_contract, validate_systemic_body_v5_sources, SystemicBodyV5Actor,
    SystemicBodyV5Contract, SystemicBodyV5Group, SystemicBodyV5Island, SystemicBodyV5NativeProof,
    SystemicBodyV5OwnerInterval, SystemicBodyV5PacketBoundary, SystemicBodyV5Seam,
};

#[path = "boundary_pose_baseline.rs"]
mod pose_baseline;
#[path = "boundary_trim.rs"]
mod trim_builder;
pub(crate) use trim_builder::Tables;
#[cfg(test)]
pub(crate) use trim_builder::TableFormat;
pub use trim_builder::{BoundaryBuilder, PreparedBoundary};

#[derive(Clone, PartialEq, Eq)]
pub struct Bits {
    bytes: smallvec::SmallVec<[u8; 16]>,
    len: usize,
}
impl Bits {
    pub fn wire_hex(&self) -> String {
        let mut out = format!("{}:", self.len);
        for byte in &self.bytes {
            out.push_str(&format!("{byte:02x}"));
        }
        out
    }
}
fn slice_bits(data: &[u8], first: usize, last: usize) -> Bits {
    let len = last.saturating_sub(first);
    if len == 0 {
        return Bits {
            bytes: smallvec::SmallVec::new(),
            len: 0,
        };
    }
    let byte_count = len.div_ceil(8);
    let mut bytes = smallvec::SmallVec::with_capacity(byte_count);
    let start_byte = first / 8;
    let bit_offset = first % 8;
    if bit_offset == 0 {
        bytes.extend_from_slice(&data[start_byte..start_byte + byte_count]);
    } else {
        let last_byte = (last - 1) / 8;
        let rshift = bit_offset;
        let lshift = 8 - bit_offset;
        for i in 0..byte_count {
            let low = data[start_byte + i] >> rshift;
            let high = if start_byte + i + 1 <= last_byte {
                data[start_byte + i + 1] << lshift
            } else {
                0
            };
            bytes.push(low | high);
        }
    }
    let rem = len % 8;
    if rem != 0 {
        bytes[byte_count - 1] &= (1u8 << rem) - 1;
    }
    Bits { bytes, len }
}
/// Bits per angle component, and the span they cover.
///
/// `read_bit_coord_pres` in the parser reads twenty bits and maps them linearly onto a full turn:
/// `n * 360 / 2^20 - 180`. So the inverse is exact arithmetic rather than a search, and a written
/// angle lands within a third of a thousandth of a degree of whatever is asked for.
const ANGLE_BITS: u32 = 20;
const ANGLE_STEPS: f32 = (1u32 << ANGLE_BITS) as f32;

/// Raw thirty-two bits, for a value that is an integer wearing a float's clothes.
///
/// A sticker id lives in the same slot as a paint kit's float, but is not a float: 1507 arrives as
/// 2.112e-42, which is that integer reinterpreted. So it is written as bits, not converted.
fn encode_raw_u32(value: u32) -> Bits {
    Bits {
        bytes: smallvec::SmallVec::from_slice(&value.to_le_bytes()),
        len: 32,
    }
}

/// A varint, the way an unsigned field is read.
#[inline]
fn encode_varint(mut value: u32) -> Bits {
    if value < 128 {
        return Bits {
            bytes: smallvec::smallvec![value as u8],
            len: 8,
        };
    }
    if value < 16384 {
        return Bits {
            bytes: smallvec::smallvec![((value & 0x7f) as u8) | 0x80, (value >> 7) as u8],
            len: 16,
        };
    }
    let mut bytes = smallvec::SmallVec::new();
    loop {
        let mut byte = (value & 0x7f) as u8;
        value >>= 7;
        if value != 0 {
            byte |= 0x80;
        }
        bytes.push(byte);
        if value == 0 {
            break;
        }
    }
    let len = bytes.len() * 8;
    Bits { bytes, len }
}

/// A resized vector must prune its outgoing delta as well as cached entity state.
/// Otherwise an old 96-byte recipe can follow a new length of 64 with child 64,
/// which the native client rejects before applying the rest of that update.
fn vector_child_in_bounds(child: &[i32], vector: &[i32], len: usize) -> bool {
    !child.starts_with(vector)
        || child.len() <= vector.len()
        || (child[vector.len()] >= 0 && (child[vector.len()] as usize) < len)
}

fn prune_vector_delta(fields: &mut Vec<(Vec<i32>, Bits)>, vector: &[i32], len: usize) {
    fields.retain(|(child, _)| vector_child_in_bounds(child, vector, len));
}

fn observe_slot_pool_input(
    previous: &mut Option<Vec<Vec<u8>>>,
    fields: &[(Vec<i32>, Bits)],
    body: i32,
    slots: i32,
    is_create: bool,
) {
    // The cached pool describes our last authored output, not inherited writes
    // from an earlier graft. Even an unscheduled update can invalidate it.
    // An unscheduled checkpoint/create can restore a baseline pool without
    // explicitly writing any of its fields in this delta.
    if is_create
        || fields
            .iter()
            .any(|(path, _)| path.starts_with(&[body, slots]))
    {
        *previous = None;
    }
}

fn slot_pool_writes(
    desired: &[Vec<u8>],
    previous: Option<&[Vec<u8>]>,
    body: i32,
    slots: i32,
) -> Vec<(Vec<i32>, Bits)> {
    let mut writes = Vec::new();
    if previous.map(<[Vec<u8>]>::len) != Some(desired.len()) {
        writes.push((vec![body, slots], encode_varint(desired.len() as u32)));
    }
    for (slot, topology) in desired.iter().enumerate() {
        if previous.and_then(|p| p.get(slot)) != Some(topology) {
            writes.push((
                vec![body, slots, slot as i32, 0],
                encode_binary_block(topology),
            ));
        }
    }
    writes
}

/// A plain thirty-two bit float, the way a no-scale field is read.
///
/// Econ attribute values arrive this way — a paint kit, a seed and a wear all sit in the same list
/// as raw floats, which is why 818.0 survives exactly. Nothing about them is quantised, so a new
/// value can simply be written.
fn encode_f32_noscale(value: f32) -> Bits {
    Bits {
        bytes: smallvec::SmallVec::from_slice(&value.to_bits().to_le_bytes()),
        len: 32,
    }
}

/// Encode a pitch/yaw/roll triple the way `QanglePresDecoder` reads it.
///
/// Three presence flags, then twenty bits for each component present.
///
/// Pitch and yaw are always sent, even when zero. Marking a component absent does not mean it is
/// zero — it means it is unchanged, so the client keeps whatever it last held. Omitting a level
/// pitch therefore leaves the recorded pitch standing, which is most of the way to the original
/// view and showed up as the spin still bobbing. Roll is genuinely always zero here and stays out.
fn encode_qangle_pres(angles: [f32; 3]) -> Bits {
    let mut writer = BitWriter::new();
    let mut len = 0usize;
    let present = [true, true, false];
    for sent in present {
        writer.write_nbits(u32::from(sent), 1);
        len += 1;
    }
    for (value, sent) in angles.into_iter().zip(present) {
        if !sent {
            continue;
        }
        let wrapped = value.rem_euclid(360.0);
        let shifted = if wrapped >= 180.0 {
            wrapped - 360.0
        } else {
            wrapped
        };
        let step = ((shifted + 180.0) / 360.0 * ANGLE_STEPS).round();
        let n = step.clamp(0.0, ANGLE_STEPS - 1.0) as u32;
        writer.write_nbits(n, ANGLE_BITS);
        len += ANGLE_BITS as usize;
    }
    Bits {
        bytes: smallvec::SmallVec::from_vec(writer.finish()),
        len,
    }
}

/// Encode an explicit 3-component QAnglePres triple verified against the real decoder.
fn encode_scheduled_qangle_pres(
    angles: [f32; 3],
    max_abs_error: f32,
    decoder: &Decoder,
    qf: &QfMapper,
) -> Result<Bits> {
    ensure!(
        matches!(decoder, Decoder::QanglePresDecoder),
        "QAnglePres write does not match schema decoder {decoder:?}"
    );
    ensure!(
        max_abs_error.is_finite() && max_abs_error >= 0.0,
        "angle error bound must be finite and nonnegative"
    );
    let encode_codes = |codes: [u32; 3]| -> Bits {
        let mut writer = BitWriter::new();
        writer.write_nbits(7, 3);
        for code in codes {
            writer.write_nbits(code, 20);
        }
        let len = writer.bits_written();
        Bits {
            bytes: smallvec::SmallVec::from_vec(writer.finish()),
            len,
        }
    };
    let decode_bits = |bits: &Bits| -> Result<[f32; 3]> {
        let mut reader = Bitreader::new(&bits.bytes);
        let before = reader.bits_remaining().context("angle readback length")?;
        let Variant::VecXYZ(value) = reader.decode(decoder, qf)? else {
            anyhow::bail!("angle decoder returned a non-vector");
        };
        ensure!(
            before - reader.bits_remaining().context("angle readback remainder")? == bits.len,
            "angle readback width mismatch"
        );
        Ok(value)
    };
    let mut codes = [0u32; 3];
    for (axis, raw) in angles.into_iter().enumerate() {
        ensure!(raw.is_finite(), "angle must be finite");
        let mut value = raw.rem_euclid(360.0);
        if value >= 180.0 {
            value -= 360.0;
        }
        let (mut low, mut high) = (0u32, 1u32 << 20);
        let at = |code: u32| -> Result<f32> {
            let mut trial = [0u32; 3];
            trial[axis] = code;
            Ok(decode_bits(&encode_codes(trial))?[axis])
        };
        while low < high {
            let mid = low + (high - low) / 2;
            if at(mid)? < value {
                low = mid + 1;
            } else {
                high = mid;
            }
        }
        let candidates = [low.saturating_sub(1), low.min((1u32 << 20) - 1)];
        let mut best = (f64::INFINITY, 0u32);
        for code in candidates {
            let err = (f64::from(at(code)?) - f64::from(value)).abs();
            if err < best.0 {
                best = (err, code);
            }
        }
        ensure!(
            best.0 <= f64::from(max_abs_error),
            "angle axis {axis} decoded error {} exceeds {max_abs_error}",
            best.0
        );
        codes[axis] = best.1;
    }
    let bits = encode_codes(codes);
    let actual = decode_bits(&bits)?;
    for (raw, got) in angles.into_iter().zip(actual) {
        let mut want = raw.rem_euclid(360.0);
        if want >= 180.0 {
            want -= 360.0;
        }
        ensure!(
            (f64::from(want) - f64::from(got)).abs() <= f64::from(max_abs_error),
            "complete angle readback exceeds bound"
        );
    }
    Ok(bits)
}

fn append_bits(writer: &mut BitWriter, bits: &Bits) {
    let full_bytes = bits.len / 8;
    if full_bytes > 0 {
        writer.write_bytes(&bits.bytes[..full_bytes]);
    }
    let rem = bits.len % 8;
    if rem > 0 {
        writer.write_nbits(bits.bytes[full_bytes] as u32, rem as u32);
    }
}

#[cfg(test)]
mod bit_slice_tests {
    use super::*;

    fn ref_slice_bits(data: &[u8], first: usize, last: usize) -> Bits {
        let mut writer = BitWriter::new();
        for pos in first..last {
            writer.write_nbits(((data[pos / 8] >> (pos % 8)) & 1) as u32, 1);
        }
        Bits {
            bytes: smallvec::SmallVec::from_vec(writer.finish()),
            len: last - first,
        }
    }

    #[test]
    fn slice_bits_append_bits_and_reader_match_bit_by_bit_reference() {
        let data = [0xD3u8, 0xA9, 0x5E, 0x17, 0xF0, 0x42, 0x99, 0x0C];
        let total = data.len() * 8;
        for first in [0usize, 1, 5, 7, 8, 13, 19, 31] {
            for len in [0usize, 1, 3, 7, 8, 9, 16, 17, 23, 24, 25, 31, 32, 33] {
                if first + len > total {
                    continue;
                }
                let got = slice_bits(&data, first, first + len);
                let expected = ref_slice_bits(&data, first, first + len);
                assert_eq!(got.len, expected.len, "len first={first} len={len}");
                assert_eq!(got.bytes, expected.bytes, "bytes first={first} len={len}");

                for prefix_bits in [0u32, 3, 7] {
                    let mut fast = BitWriter::new();
                    let mut slow = BitWriter::new();
                    if prefix_bits > 0 {
                        fast.write_nbits(0x55, prefix_bits);
                        slow.write_nbits(0x55, prefix_bits);
                    }
                    append_bits(&mut fast, &got);
                    for pos in 0..got.len {
                        slow.write_nbits(((got.bytes[pos / 8] >> (pos % 8)) & 1) as u32, 1);
                    }
                    let rebuilt = fast.finish();
                    assert_eq!(rebuilt, slow.finish(), "append prefix={prefix_bits} first={first} len={len}");

                    let mut reader = Bitreader::new(&rebuilt);
                    if prefix_bits > 0 {
                        assert_eq!(reader.read_nbits(prefix_bits).unwrap(), 0x55 & ((1 << prefix_bits) - 1));
                    }
                    assert!(
                        reader_matches_bits(&mut reader, &got).unwrap(),
                        "reader_matches_bits true failed prefix={prefix_bits} first={first} len={len}"
                    );
                }
            }
        }
        let sample = slice_bits(&data, 3, 30);
        let mut flipped = sample.clone();
        flipped.bytes[1] ^= 0x04;
        let mut w = BitWriter::new();
        append_bits(&mut w, &sample);
        let encoded = w.finish();
        let mut r = Bitreader::new(&encoded);
        assert!(!reader_matches_bits(&mut r, &flipped).unwrap());
    }

    #[test]
    fn raw_fields_passthrough_matches_encoded_fields_and_verifies() {
        let huf = create_huffman_lookup_table();
        let mut path_writer = BitWriter::new();
        let sample_fields = vec![
            (vec![0i32], slice_bits(&[0xAB, 0x05], 0, 11)),
            (vec![1i32], slice_bits(&[0x3C], 0, 6)),
        ];
        encode_paths(
            &mut path_writer,
            sample_fields.iter().map(|(k, _)| k),
            &huf,
        )
        .unwrap();
        for (_, bits) in &sample_fields {
            append_bits(&mut path_writer, bits);
        }
        let exact_bits = path_writer.bits_written();
        let raw_bytes = path_writer.finish();
        let raw_bits = Bits {
            bytes: smallvec::SmallVec::from_vec(raw_bytes),
            len: exact_bits,
        };

        let mut from_fields = BitWriter::new();
        let mut from_raw = BitWriter::new();
        let e_fields = RewrittenEntity {
            id: 5,
            step: 5,
            command: 0,
            create: None,
            pvs: None,
            fields: sample_fields,
            raw_fields: None,
        };
        let e_raw = RewrittenEntity {
            id: 5,
            step: 5,
            command: 0,
            create: None,
            pvs: None,
            fields: Vec::new(),
            raw_fields: Some(raw_bits),
        };
        for (writer, entry) in [(&mut from_fields, &e_fields), (&mut from_raw, &e_raw)] {
            writer.write_u_bit_var(entry.step);
            writer.write_nbits(entry.command, 2);
            if let Some(raw) = &entry.raw_fields {
                append_bits(writer, raw);
            } else {
                encode_paths(writer, entry.fields.iter().map(|(k, _)| k), &huf).unwrap();
                for (_, bits) in &entry.fields {
                    append_bits(writer, bits);
                }
            }
        }
        let b_fields = from_fields.finish();
        let b_raw = from_raw.finish();
        assert_eq!(b_fields, b_raw);
        assert!(verify_rebuilt(&b_raw, &[e_raw], 9, &huf).unwrap());
    }
}
fn restore_alternates(packet: &mut CsvcMsgPacketEntities, prior: &BTreeMap<i32, i32>) {
    for (&entity_index, &baseline_index) in prior {
        // An assignment on the live packet supersedes the pre-cut assignment.
        if !packet
            .alternate_baselines
            .iter()
            .any(|b| b.entity_index() == entity_index)
        {
            packet.alternate_baselines.push(
                csgoproto::csvc_msg_packet_entities::AlternateBaselineT {
                    entity_index: Some(entity_index),
                    baseline_index: Some(baseline_index),
                },
            );
        }
    }
}
/// Stack-allocated Source 2 field path (up to 7 elements, matching `FieldPath`), eliminating
/// heap `Vec<i32>` allocations in `Entity.values` and decoded baseline maps.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq, Hash)]
pub struct SmallPath {
    len: u8,
    elems: [i32; 7],
}

impl SmallPath {
    #[inline]
    pub fn from_slice(slice: &[i32]) -> Self {
        assert!(slice.len() <= 7, "field path depth {} exceeds 7", slice.len());
        let mut elems = [0i32; 7];
        elems[..slice.len()].copy_from_slice(slice);
        Self {
            len: slice.len() as u8,
            elems,
        }
    }

    #[inline]
    pub(crate) fn from_fp(fp: &FieldPath) -> Self {
        Self::from_slice(&fp.path[..=fp.last])
    }

    #[inline]
    pub fn as_slice(&self) -> &[i32] {
        &self.elems[..self.len as usize]
    }

    #[inline]
    pub fn len(&self) -> usize {
        self.len as usize
    }

    #[inline]
    pub fn is_empty(&self) -> bool {
        self.len == 0
    }

    #[inline]
    pub fn push(&mut self, elem: i32) {
        let idx = self.len as usize;
        assert!(idx < 7, "field path depth {} exceeds 7", idx + 1);
        self.elems[idx] = elem;
        self.len += 1;
    }

    #[inline]
    pub fn starts_with(&self, prefix: &[i32]) -> bool {
        self.as_slice().starts_with(prefix)
    }

    #[inline]
    pub fn to_vec(self) -> Vec<i32> {
        self.as_slice().to_vec()
    }
}

impl std::ops::Deref for SmallPath {
    type Target = [i32];

    #[inline]
    fn deref(&self) -> &[i32] {
        self.as_slice()
    }
}

impl From<&[i32]> for SmallPath {
    #[inline]
    fn from(slice: &[i32]) -> Self {
        Self::from_slice(slice)
    }
}

impl From<Vec<i32>> for SmallPath {
    #[inline]
    fn from(vec: Vec<i32>) -> Self {
        Self::from_slice(&vec)
    }
}

impl From<&Vec<i32>> for SmallPath {
    #[inline]
    fn from(vec: &Vec<i32>) -> Self {
        Self::from_slice(vec.as_slice())
    }
}

impl Ord for SmallPath {
    #[inline]
    fn cmp(&self, other: &Self) -> std::cmp::Ordering {
        self.as_slice().cmp(other.as_slice())
    }
}

impl PartialOrd for SmallPath {
    #[inline]
    fn partial_cmp(&self, other: &Self) -> Option<std::cmp::Ordering> {
        Some(self.cmp(other))
    }
}

impl AsRef<[i32]> for SmallPath {
    #[inline]
    fn as_ref(&self) -> &[i32] {
        self.as_slice()
    }
}

impl serde::Serialize for SmallPath {
    #[inline]
    fn serialize<S: serde::Serializer>(&self, serializer: S) -> std::result::Result<S::Ok, S::Error> {
        self.as_slice().serialize(serializer)
    }
}

impl std::ops::Index<usize> for SmallPath {
    type Output = i32;

    #[inline]
    fn index(&self, idx: usize) -> &i32 {
        &self.as_slice()[idx]
    }
}

#[derive(Clone, Debug, PartialEq)]
pub(crate) enum CompactVal {
    Bool(bool),
    I32(i32),
    U32(u32),
    U64(u64),
    F32(f32),
    Vec3([f32; 3]),
    Absent,
    Other(String),
}

impl CompactVal {
    #[inline]
    pub(crate) fn from_variant(v: &Variant) -> Self {
        match v {
            Variant::Bool(b) => Self::Bool(*b),
            Variant::I32(x) => Self::I32(*x),
            Variant::U32(x) => Self::U32(*x),
            Variant::U64(x) => Self::U64(*x),
            Variant::F32(x) => Self::F32(*x),
            Variant::VecXYZ(x) => Self::Vec3(*x),
            other => Self::Other(format!("{other:?}")),
        }
    }

    pub(crate) fn from_debug_str(s: &str) -> Self {
        if s == "<absent/default>" {
            return Self::Absent;
        }
        if s == "Bool(true)" {
            return Self::Bool(true);
        }
        if s == "Bool(false)" {
            return Self::Bool(false);
        }
        if let Some(inner) = s.strip_prefix("U32(").and_then(|v| v.strip_suffix(')')) {
            if let Ok(x) = inner.parse() {
                return Self::U32(x);
            }
        }
        if let Some(inner) = s.strip_prefix("I32(").and_then(|v| v.strip_suffix(')')) {
            if let Ok(x) = inner.parse() {
                return Self::I32(x);
            }
        }
        if let Some(inner) = s.strip_prefix("U64(").and_then(|v| v.strip_suffix(')')) {
            if let Ok(x) = inner.parse() {
                return Self::U64(x);
            }
        }
        if let Some(inner) = s.strip_prefix("F32(").and_then(|v| v.strip_suffix(')')) {
            if let Ok(x) = inner.parse() {
                return Self::F32(x);
            }
        }
        if let Some(inner) = s
            .strip_prefix("VecXYZ([")
            .or_else(|| s.strip_prefix('['))
            .and_then(|v| v.strip_suffix("])").or_else(|| v.strip_suffix(']')))
        {
            let mut parts = inner.split(',').map(|p| p.trim().parse::<f32>());
            if let (Some(Ok(x)), Some(Ok(y)), Some(Ok(z))) =
                (parts.next(), parts.next(), parts.next())
            {
                return Self::Vec3([x, y, z]);
            }
        }
        Self::Other(s.to_owned())
    }

    #[inline]
    pub(crate) fn as_u32(&self) -> Option<u32> {
        match *self {
            Self::U32(v) => Some(v),
            Self::U64(v) => Some(v as u32),
            Self::I32(v) => Some(v as u32),
            _ => None,
        }
    }

    #[inline]
    pub(crate) fn as_u64(&self) -> Option<u64> {
        match *self {
            Self::U64(v) => Some(v),
            Self::U32(v) => Some(u64::from(v)),
            Self::I32(v) => u64::try_from(v).ok(),
            _ => None,
        }
    }

    #[inline]
    pub(crate) fn as_i32(&self) -> Option<i32> {
        match *self {
            Self::I32(v) => Some(v),
            Self::U32(v) => Some(v as i32),
            _ => None,
        }
    }

    #[inline]
    pub(crate) fn as_f32(&self) -> Option<f32> {
        match *self {
            Self::F32(v) => Some(v),
            _ => None,
        }
    }

    #[inline]
    pub(crate) fn as_bool(&self) -> Option<bool> {
        match *self {
            Self::Bool(b) => Some(b),
            _ => None,
        }
    }

    #[inline]
    pub(crate) fn as_vec3(&self) -> Option<[f32; 3]> {
        match *self {
            Self::Vec3(v) => Some(v),
            _ => None,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Ag2FieldKind {
    Other,
    PlayerPawn,
    ItemDefIndex,
    SubclassId,
    InReload,
    PinPulled,
    ThrowStrength,
    StartedArming,
    SilencerOn,
    TimeSilencerSwitchComplete,
    FireAttackType,
    WeaponState,
    OwnerEntity,
    Clip1,
    InStealthReload,
    MagazineRemoved,
}

impl Ag2FieldKind {
    #[inline]
    pub(crate) fn from_bare(bare: &str) -> Self {
        match bare {
            "m_hPlayerPawn" => Self::PlayerPawn,
            "m_iItemDefinitionIndex" => Self::ItemDefIndex,
            "m_nSubclassID" => Self::SubclassId,
            "m_bInReload" => Self::InReload,
            "m_bPinPulled" => Self::PinPulled,
            "m_flThrowStrength" => Self::ThrowStrength,
            "m_bStartedArming" => Self::StartedArming,
            "m_bSilencerOn" => Self::SilencerOn,
            "m_flTimeSilencerSwitchComplete" => Self::TimeSilencerSwitchComplete,
            "m_ePlayerFireEventAttackType" => Self::FireAttackType,
            "m_iState" => Self::WeaponState,
            "m_hOwnerEntity" => Self::OwnerEntity,
            "m_iClip1" => Self::Clip1,
            "m_bIsInStealthReload" => Self::InStealthReload,
            "m_bMagazineRemoved" => Self::MagazineRemoved,
            _ => Self::Other,
        }
    }

    #[inline]
    pub(crate) fn from_full_name(name: &str) -> Self {
        Self::from_bare(name.rsplit('.').next().unwrap_or(name))
    }
}

#[derive(Clone, Debug)]
pub(crate) struct CompactFieldWrite {
    pub(crate) tick: i32,
    pub(crate) entity: i32,
    pub(crate) kind: Ag2FieldKind,
    pub(crate) value: CompactVal,
    pub(crate) path: SmallPath,
}

/// Precomputed AG2 field classification lookup for one serializer class to avoid per-field
/// string splitting and hash lookups during the unified scan.
pub(crate) struct ClassAg2FieldLookup {
    depth1: Vec<Option<Option<Ag2FieldKind>>>,
    static_paths: ahash::AHashMap<SmallPath, Option<Ag2FieldKind>>,
}

impl ClassAg2FieldLookup {
    pub(crate) fn from_serializer(
        serializer: &Serializer,
        wanted: &ahash::AHashSet<&str>,
    ) -> Self {
        fn populate_nested(
            fields: &[Field],
            prefix: &mut Vec<i32>,
            wanted: &ahash::AHashSet<&str>,
            out: &mut ahash::AHashMap<SmallPath, Option<Ag2FieldKind>>,
        ) {
            if prefix.len() >= 7 {
                return;
            }
            for (i, field) in fields.iter().enumerate() {
                prefix.push(i as i32);
                match field {
                    Field::Value(v) => {
                        let name = v.full_name.as_str();
                        let bare = name.rsplit('.').next().unwrap_or(name);
                        let kind = wanted.contains(bare).then(|| Ag2FieldKind::from_bare(bare));
                        out.insert(SmallPath::from_slice(prefix), kind);
                    }
                    Field::Serializer(inner) => {
                        populate_nested(&inner.serializer.fields, prefix, wanted, out);
                    }
                    Field::Pointer(inner) => {
                        populate_nested(&inner.serializer.fields, prefix, wanted, out);
                    }
                    Field::Array(_) | Field::Vector(_) | Field::None => {}
                }
                prefix.pop();
            }
        }

        let mut depth1 = Vec::with_capacity(serializer.fields.len());
        let mut static_paths = ahash::AHashMap::new();
        let mut prefix = Vec::with_capacity(7);
        for (i, field) in serializer.fields.iter().enumerate() {
            match field {
                Field::Value(v) => {
                    let name = v.full_name.as_str();
                    let bare = name.rsplit('.').next().unwrap_or(name);
                    let kind = wanted.contains(bare).then(|| Ag2FieldKind::from_bare(bare));
                    depth1.push(Some(kind));
                }
                Field::Serializer(inner) => {
                    depth1.push(None);
                    prefix.push(i as i32);
                    populate_nested(&inner.serializer.fields, &mut prefix, wanted, &mut static_paths);
                    prefix.pop();
                }
                Field::Pointer(inner) => {
                    depth1.push(None);
                    prefix.push(i as i32);
                    populate_nested(&inner.serializer.fields, &mut prefix, wanted, &mut static_paths);
                    prefix.pop();
                }
                Field::Array(_) | Field::Vector(_) | Field::None => {
                    depth1.push(None);
                }
            }
        }
        Self {
            depth1,
            static_paths,
        }
    }

    #[inline]
    pub(crate) fn classify(
        &self,
        fp: &FieldPath,
        field: &Field,
        wanted: &ahash::AHashSet<&str>,
    ) -> Option<Ag2FieldKind> {
        let slice = &fp.path[..=fp.last];
        if slice.len() == 1 {
            if let Some(Some(cached)) = self.depth1.get(slice[0] as usize) {
                return *cached;
            }
        } else if let Some(&cached) = self.static_paths.get(&SmallPath::from_fp(fp)) {
            return cached;
        }
        let name_ref = field_name_ref(field);
        let bare = name_ref.rsplit('.').next().unwrap_or(name_ref);
        wanted.contains(bare).then(|| Ag2FieldKind::from_bare(bare))
    }
}

#[derive(Clone)]
struct Entity {
    class: u32,
    serial: u32,
    unknown: u32,
    values: BTreeMap<SmallPath, Bits>,
}

/// A binary-block field's payload, as the bytes actually on the wire.
///
/// The parser hands these back through `String::from_utf8_lossy`, which replaces every byte that
/// is not valid UTF-8 — fine for names, destructive for a field that is not text at all. The bits
/// are already captured verbatim for re-encoding, so the bytes are recovered from those instead:
/// a binary block is a varint length followed by that many bytes.
/// The bytes behind a census value rendered as `Bytes(<hex>)`.
///
/// The census formats a binary block for a person to read, so anything consuming it programmatically
/// has to turn it back. Kept next to the encoder it mirrors.
pub fn binary_block_of(value: &str) -> Option<Vec<u8>> {
    let inner = value.strip_prefix("Bytes(")?.strip_suffix(')')?;
    if inner.len() % 2 != 0 {
        return None;
    }
    (0..inner.len())
        .step_by(2)
        .map(|at| u8::from_str_radix(inner.get(at..at + 2)?, 16).ok())
        .collect()
}

/// How far from a discharge a restart may land and still be the shot's own animation. The overlay
/// is retriggered as the shot is fired, and entity updates and discharges do not always share a
/// tick exactly.
/// How far off the wanted yaw a recorded direction may be and still be considered, so that one
/// continuous in pitch can be preferred instead. At a turn a second this is under a tick's worth of
/// rotation, and a wider choice of candidates is what keeps the pitch from jumping.
/// Attribute definition of the first sticker slot's id. Each slot takes four definitions — id,
/// wear, scale, rotation — so slot n's id is this plus four n.
const STICKER_SLOT_BASE: u32 = 113;

/// The aim field's neutral setting, and the bounds a recording actually uses. Writing outside these
/// crashed the client during playback, so a requested setting is mapped inside them.
const AIM_NEUTRAL: u32 = 32768;
const AIM_OBSERVED_MIN: u32 = 676;
const AIM_OBSERVED_MAX: u32 = 58020;

#[allow(dead_code)]
const SPIN_YAW_SLACK: f32 = 4.0;

const OVERLAY_SHOT_SLACK: i32 = 2;

/// How long after a discharge the overlay stays pinned. An attack animation outlives the shot that
/// started it, so releasing it the moment the discharge passes lets the tail play.
const OVERLAY_HOLD_AFTER: i32 = 24;

/// The normalised time an overlay is held at: the very end of its clip, which has nothing left to
/// play. Writing zero would instead hold it on its first frame, which is the muzzle flash.
const OVERLAY_HELD_TIME: u32 = u16::MAX as u32;

/// The sixteen bit time field at `time_at`, if the payload is long enough to hold it.
#[allow(dead_code)]
fn read_time(payload: &[u8], time_at: u32) -> Option<u32> {
    if time_at as usize + 16 > payload.len() * 8 {
        return None;
    }
    let mut value = 0u32;
    for step in 0..16u32 {
        let at = time_at + step;
        value |= (((payload[(at / 8) as usize] >> (at % 8)) & 1) as u32) << step;
    }
    Some(value)
}

fn binary_block(bits: &Bits) -> Option<Vec<u8>> {
    let bytes = &bits.bytes;
    let mut at = 0usize;
    let mut length = 0usize;
    for shift in (0..35).step_by(7) {
        let byte = *bytes.get(at)?;
        at += 1;
        length |= ((byte & 0x7f) as usize) << shift;
        if byte & 0x80 == 0 {
            return bytes.get(at..at + length).map(<[u8]>::to_vec);
        }
    }
    None
}
/// The payload buffer's size in bits, for reporting how much of it a recipe occupies.
pub const PAYLOAD_BITS: u32 = crate::poserecipe::PAYLOAD_BYTES as u32 * 8;

/// The inverse of [`binary_block`]: a varint length followed by the bytes.
///
/// Needed because appending a task makes the topology blob *longer*, and every edit before this one
/// replaced a field's value without changing its size. A `Bits` carries its own bit count, so a
/// replacement of a different length is legal as long as it is encoded the way the reader expects.
fn encode_binary_block(blob: &[u8]) -> Bits {
    let mut bytes = smallvec::SmallVec::new();
    let mut length = blob.len();
    loop {
        let mut byte = (length & 0x7f) as u8;
        length >>= 7;
        if length != 0 {
            byte |= 0x80;
        }
        bytes.push(byte);
        if length == 0 {
            break;
        }
    }
    bytes.extend_from_slice(blob);
    let len = bytes.len() * 8;
    Bits { bytes, len }
}

#[derive(Clone, Copy)]
pub(crate) enum WriteFilter<'a> {
    None,
    All,
    OnlyNames(&'a [&'a str]),
    OnlyResourceHandles,
    #[allow(dead_code)]
    NamesOrResourceHandles(&'a ahash::AHashSet<&'a str>),
}

impl<'a> WriteFilter<'a> {
    fn from_legacy(only_fields: Option<&'a [&'a str]>, only_resource_handles: bool) -> Self {
        match (only_fields, only_resource_handles) {
            (Some(names), false) => Self::OnlyNames(names),
            (None, true) => Self::OnlyResourceHandles,
            _ => Self::All,
        }
    }

    fn matches(&self, field: &Field) -> bool {
        let is_resource = || {
            field_schema_type_ref(field).is_some_and(|s| {
                let outer = s.trim().split(['<', '[', '*', ' ']).next().unwrap_or("");
                outer == "CStrongHandle" || outer == "ResourceId_t"
            })
        };
        let bare = || {
            let name_ref = field_name_ref(field);
            name_ref.rsplit('.').next().unwrap_or(name_ref)
        };
        match self {
            Self::None => false,
            Self::All => true,
            Self::OnlyNames(wanted) => wanted.contains(&bare()),
            Self::OnlyResourceHandles => is_resource(),
            Self::NamesOrResourceHandles(wanted) => is_resource() || wanted.contains(bare()),
        }
    }
}

struct State<'a> {
    non_transmitted: BTreeSet<i32>,
    entities: ahash::AHashMap<i32, Entity>,
    classes: &'a [Class],
    qf: &'a QfMapper,
    huf: &'a [(u8, u8)],
    baselines: BTreeMap<u32, Vec<u8>>,
    baseline_entries: Vec<Vec<u8>>,
    alternate_baselines: BTreeMap<i32, i32>,
    template: Option<CsvcMsgPacketEntities>,
    decoded_class_baselines: ahash::AHashMap<u32, BTreeMap<SmallPath, Bits>>,
}

fn paths_into(reader: &mut Bitreader, huf: &[(u8, u8)], out: &mut Vec<FieldPath>) -> Result<()> {
    out.clear();
    let mut fp = generate_fp();
    loop {
        if reader.bits_left < 17 {
            reader.refill();
        }
        let (symbol, length) = huf[reader.peek(17) as usize];
        reader.consume(length as u32);
        if symbol == 39 {
            break;
        }
        do_op(symbol, reader, &mut fp)?;
        ensure!(out.len() < 100_000, "too many field paths");
        out.push(fp);
    }
    Ok(())
}

fn paths(reader: &mut Bitreader, huf: &[(u8, u8)]) -> Result<Vec<FieldPath>> {
    let mut result = Vec::new();
    paths_into(reader, huf, &mut result)?;
    Ok(result)
}

pub(crate) type FieldDecoderCache<'a> = ahash::AHashMap<(u32, SmallPath), (&'a Field, Decoder)>;

#[inline]
fn fast_single_segment_field<'a>(serializer: &'a Serializer, fp: &FieldPath) -> Option<&'a Field> {
    if fp.last == 0 {
        usize::try_from(fp.path[0])
            .ok()
            .and_then(|idx| serializer.fields.get(idx))
    } else {
        None
    }
}

#[inline]
fn resolve_field_and_decoder<'a>(
    cache: Option<&mut FieldDecoderCache<'a>>,
    class_id: u32,
    serializer: &'a Serializer,
    fp: &FieldPath,
) -> Result<(&'a Field, Decoder)> {
    if let Some(field) = fast_single_segment_field(serializer, fp) {
        return Ok((field, get_decoder_from_field(field)?));
    }
    if fp.last > 0 {
        if let Some(map) = cache {
            let key = (class_id, SmallPath::from_fp(fp));
            if let Some(&pair) = map.get(&key) {
                return Ok(pair);
            }
            let field = find_field(fp, serializer)?;
            let dec = get_decoder_from_field(field)?;
            map.insert(key, (field, dec));
            return Ok((field, dec));
        }
    }
    let field = find_field(fp, serializer)?;
    let dec = get_decoder_from_field(field)?;
    Ok((field, dec))
}

fn skip_entity_fields(
    reader: &mut Bitreader,
    serializer: &Serializer,
    qf: &QfMapper,
    huf: &[(u8, u8)],
    paths_buf: &mut Vec<FieldPath>,
) -> Result<()> {
    paths_into(reader, huf, paths_buf)?;
    for fp in paths_buf.iter() {
        let field = find_field(fp, serializer)?;
        reader.skip_value(&get_decoder_from_field(field)?, qf)?;
    }
    Ok(())
}

fn skip_entity_fields_cached<'a>(
    reader: &mut Bitreader,
    class_id: u32,
    serializer: &'a Serializer,
    qf: &QfMapper,
    huf: &[(u8, u8)],
    paths_buf: &mut Vec<FieldPath>,
    mut cache: Option<&mut FieldDecoderCache<'a>>,
) -> Result<()> {
    paths_into(reader, huf, paths_buf)?;
    for fp in paths_buf.iter() {
        let (_, dec) = resolve_field_and_decoder(cache.as_deref_mut(), class_id, serializer, fp)?;
        reader.skip_value(&dec, qf)?;
    }
    Ok(())
}

fn skip_entity_fields_dec_cached(
    reader: &mut Bitreader,
    class_id: u32,
    serializer: &Serializer,
    qf: &QfMapper,
    huf: &[(u8, u8)],
    paths_buf: &mut Vec<FieldPath>,
    cache: &mut ahash::AHashMap<(u32, SmallPath), Decoder>,
) -> Result<()> {
    paths_into(reader, huf, paths_buf)?;
    for fp in paths_buf.iter() {
        let dec = if let Some(field) = fast_single_segment_field(serializer, fp) {
            get_decoder_from_field(field)?
        } else if fp.last > 0 {
            let key = (class_id, SmallPath::from_fp(fp));
            if let Some(&dec) = cache.get(&key) {
                dec
            } else {
                let field = find_field(fp, serializer)?;
                let dec = get_decoder_from_field(field)?;
                cache.insert(key, dec);
                dec
            }
        } else {
            let field = find_field(fp, serializer)?;
            get_decoder_from_field(field)?
        };
        reader.skip_value(&dec, qf)?;
    }
    Ok(())
}

pub(crate) struct SerializedEntityLengths<'a> {
    bytes: &'a [u8],
    ptr: usize,
    active: bool,
}

impl<'a> SerializedEntityLengths<'a> {
    #[inline]
    pub(crate) fn from_bytes(bytes: &'a [u8]) -> Self {
        Self {
            bytes,
            ptr: 0,
            active: !bytes.is_empty(),
        }
    }

    #[inline]
    fn new(msg: &'a CsvcMsgPacketEntities) -> Self {
        Self::from_bytes(msg.serialized_entities())
    }

    #[inline]
    pub(crate) fn next_bit_len(&mut self, has_fields: bool) -> Option<u32> {
        if !self.active || !has_fields {
            return None;
        }
        match parser::first_pass::read_bits::read_varint(self.bytes, &mut self.ptr) {
            Ok(bits) => Some(bits),
            Err(_) => {
                self.active = false;
                None
            }
        }
    }
}

#[inline]
fn skip_entity_fields_or_len(
    reader: &mut Bitreader,
    bit_len: Option<u32>,
    serializer: &Serializer,
    qf: &QfMapper,
    huf: &[(u8, u8)],
    paths_buf: &mut Vec<FieldPath>,
) -> Result<()> {
    if let Some(n) = bit_len {
        if reader.bits_remaining().unwrap_or(0) >= n as usize {
            reader.skip(n);
            return Ok(());
        }
    }
    skip_entity_fields(reader, serializer, qf, huf, paths_buf)
}

#[inline]
fn skip_entity_fields_or_len_cached<'a>(
    reader: &mut Bitreader,
    bit_len: Option<u32>,
    class_id: u32,
    serializer: &'a Serializer,
    qf: &QfMapper,
    huf: &[(u8, u8)],
    paths_buf: &mut Vec<FieldPath>,
    cache: Option<&mut FieldDecoderCache<'a>>,
) -> Result<()> {
    if let Some(n) = bit_len {
        if reader.bits_remaining().unwrap_or(0) >= n as usize {
            reader.skip(n);
            return Ok(());
        }
    }
    skip_entity_fields_cached(reader, class_id, serializer, qf, huf, paths_buf, cache)
}

#[inline]
fn skip_entity_fields_or_len_dec_cached(
    reader: &mut Bitreader,
    bit_len: Option<u32>,
    class_id: u32,
    serializer: &Serializer,
    qf: &QfMapper,
    huf: &[(u8, u8)],
    paths_buf: &mut Vec<FieldPath>,
    cache: &mut ahash::AHashMap<(u32, SmallPath), Decoder>,
) -> Result<()> {
    if let Some(n) = bit_len {
        if reader.bits_remaining().unwrap_or(0) >= n as usize {
            reader.skip(n);
            return Ok(());
        }
    }
    skip_entity_fields_dec_cached(reader, class_id, serializer, qf, huf, paths_buf, cache)
}
pub(crate) enum ValueTracking<'a> {
    None,
    All,
    /// Only populate baselines and store `entity.values` on `command == 2` creates for classes where `mask[class_id]` is true.
    CreateForClasses(&'a [bool]),
}

impl<'a> State<'a> {
    /// Apply one entity packet, reporting what it wrote to one entity inside a tick range.
    ///
    /// Deliberately a second path rather than a flag on `apply`: the trim writer's accumulation
    /// must stay exactly as it is, and a census that silently changed it would be the worst kind
    /// of diagnostic.
    #[allow(dead_code)]
    fn observe(
        &mut self,
        msg: &CsvcMsgPacketEntities,
        tick: i32,
        entity_id: i32,
        from_tick: i32,
        to_tick: i32,
        only_fields: Option<&[&str]>,
        out: &mut Vec<FieldWrite>,
        events: &mut Vec<EntityEvent>,
        checkpoint: bool,
    ) -> Result<()> {
        self.observe_audited(
            msg,
            tick,
            entity_id,
            from_tick,
            to_tick,
            only_fields,
            out,
            events,
            checkpoint,
            None,
        )
    }
    fn observe_audited(
        &mut self,
        msg: &CsvcMsgPacketEntities,
        tick: i32,
        entity_id: i32,
        from_tick: i32,
        to_tick: i32,
        only_fields: Option<&[&str]>,
        out: &mut Vec<FieldWrite>,
        events: &mut Vec<EntityEvent>,
        checkpoint: bool,
        audit: Option<&mut ag2_audit::Audit>,
    ) -> Result<()> {
        self.observe_audited_ordered(msg, tick, entity_id, from_tick, to_tick,
            only_fields, out, events, checkpoint, audit, None)
    }
    fn observe_audited_ordered(
        &mut self,
        msg: &CsvcMsgPacketEntities,
        tick: i32,
        entity_id: i32,
        from_tick: i32,
        to_tick: i32,
        only_fields: Option<&[&str]>,
        out: &mut Vec<FieldWrite>,
        events: &mut Vec<EntityEvent>,
        checkpoint: bool,
        audit: Option<&mut ag2_audit::Audit>,
        ordered: Option<&mut Vec<ordered_lifecycle::RawEntry>>,
    ) -> Result<()> {
        let need_values = ordered.is_none() || audit.is_some();
        self.observe_inner(
            msg,
            tick,
            0,
            if checkpoint { CMD_FULL_PACKET } else { CMD_PACKET },
            entity_id,
            from_tick,
            to_tick,
            only_fields,
            out,
            events,
            checkpoint,
            audit,
            ordered,
            need_values,
            false,
        )
    }

    fn observe_inner(
        &mut self,
        msg: &CsvcMsgPacketEntities,
        tick: i32,
        frame_ordinal: usize,
        frame_command: u32,
        entity_id: i32,
        from_tick: i32,
        to_tick: i32,
        only_fields: Option<&[&str]>,
        out: &mut Vec<FieldWrite>,
        events: &mut Vec<EntityEvent>,
        checkpoint: bool,
        audit: Option<&mut ag2_audit::Audit>,
        ordered: Option<&mut Vec<ordered_lifecycle::RawEntry>>,
        need_values: bool,
        only_resource_handles: bool,
    ) -> Result<()> {
        self.observe_inner_filtered(
            msg,
            tick,
            frame_ordinal,
            frame_command,
            entity_id,
            from_tick,
            to_tick,
            WriteFilter::from_legacy(only_fields, only_resource_handles),
            out,
            events,
            checkpoint,
            audit,
            ordered,
            need_values,
        )
    }

    fn observe_inner_filtered(
        &mut self,
        msg: &CsvcMsgPacketEntities,
        tick: i32,
        frame_ordinal: usize,
        frame_command: u32,
        entity_id: i32,
        from_tick: i32,
        to_tick: i32,
        write_filter: WriteFilter<'_>,
        out: &mut Vec<FieldWrite>,
        events: &mut Vec<EntityEvent>,
        checkpoint: bool,
        audit: Option<&mut ag2_audit::Audit>,
        ordered: Option<&mut Vec<ordered_lifecycle::RawEntry>>,
        need_values: bool,
    ) -> Result<()> {
        let tracking = if need_values {
            ValueTracking::All
        } else {
            ValueTracking::None
        };
        self.observe_inner_filtered_with_ag2(
            msg,
            tick,
            frame_ordinal,
            frame_command,
            entity_id,
            from_tick,
            to_tick,
            write_filter,
            out,
            None,
            None,
            None,
            events,
            checkpoint,
            audit,
            ordered,
            tracking,
        )
    }

    pub(crate) fn observe_inner_filtered_with_ag2(
        &mut self,
        msg: &CsvcMsgPacketEntities,
        tick: i32,
        frame_ordinal: usize,
        frame_command: u32,
        entity_id: i32,
        from_tick: i32,
        to_tick: i32,
        write_filter: WriteFilter<'_>,
        out: &mut Vec<FieldWrite>,
        compact_ag2: Option<(
            &ahash::AHashSet<&str>,
            &[bool],
            Option<&[Option<ClassAg2FieldLookup>]>,
            &mut Vec<CompactFieldWrite>,
        )>,
        resource_handle_class_mask: Option<&[bool]>,
        extra_watch: Option<(
            Option<u32>,
            Option<&mut ahash::AHashSet<i32>>,
            Option<(u32, &[i32], u32, &mut Vec<(i32, i32, u32, u32, bool)>)>,
        )>,
        events: &mut Vec<EntityEvent>,
        checkpoint: bool,
        audit: Option<&mut ag2_audit::Audit>,
        ordered: Option<&mut Vec<ordered_lifecycle::RawEntry>>,
        tracking: ValueTracking<'_>,
    ) -> Result<()> {
        let view = PacketEntitiesView::from_prost(msg);
        let mut paths_buf = Vec::new();
        self.observe_inner_filtered_with_ag2_view(
            &view,
            tick,
            frame_ordinal,
            frame_command,
            entity_id,
            from_tick,
            to_tick,
            write_filter,
            out,
            compact_ag2,
            resource_handle_class_mask,
            extra_watch,
            events,
            checkpoint,
            audit,
            ordered,
            tracking,
            &mut paths_buf,
            None,
        )
    }

    pub(crate) fn observe_inner_filtered_with_ag2_view(
        &mut self,
        view: &PacketEntitiesView<'_>,
        tick: i32,
        frame_ordinal: usize,
        frame_command: u32,
        entity_id: i32,
        from_tick: i32,
        to_tick: i32,
        write_filter: WriteFilter<'_>,
        out: &mut Vec<FieldWrite>,
        mut compact_ag2: Option<(
            &ahash::AHashSet<&str>,
            &[bool],
            Option<&[Option<ClassAg2FieldLookup>]>,
            &mut Vec<CompactFieldWrite>,
        )>,
        resource_handle_class_mask: Option<&[bool]>,
        mut extra_watch: Option<(
            Option<u32>,
            Option<&mut ahash::AHashSet<i32>>,
            Option<(u32, &[i32], u32, &mut Vec<(i32, i32, u32, u32, bool)>)>,
        )>,
        events: &mut Vec<EntityEvent>,
        checkpoint: bool,
        mut audit: Option<&mut ag2_audit::Audit>,
        mut ordered: Option<&mut Vec<ordered_lifecycle::RawEntry>>,
        tracking: ValueTracking<'_>,
        paths_buf: &mut Vec<FieldPath>,
        mut field_cache: Option<&mut FieldDecoderCache<'a>>,
    ) -> Result<()> {
        let watching = tick >= from_tick && tick <= to_tick;
        let data = view.entity_data;
        let mut reader = Bitreader::new(data);
        let mut ser_lengths =
            SerializedEntityLengths::from_bytes(view.serialized_entities.unwrap_or(&[]));
        let has_pvs = view.has_pvs_vis_bits_deprecated != 0;
        let mut id = -1;
        let class_bits = (self.classes.len() as f32).log2().ceil() as u32;
        for command_ordinal in 0..view.updated_entries {
            id += 1 + reader.read_u_bit_var()? as i32;
            let command = reader.read_nbits(2)?;
            if command & 1 != 0 {
                if let Some(rows) = ordered.as_deref_mut() {
                    let prior = self.entities.get(&id);
                    rows.push(ordered_lifecycle::RawEntry {
                        entity: id, command, entry_ordinal: command_ordinal,
                        class_id: prior.map(|e| e.class), serial: prior.map(|e| e.serial),
                    });
                }
                if let Some(audit) = audit.as_deref_mut() {
                    audit.deleted(id, command_ordinal);
                }
                if let Some(entity) = self.entities.get(&id) {
                    if let Some((Some(dcid), Some(ref mut dticks), _)) = extra_watch {
                        if entity.class == dcid {
                            dticks.insert(tick);
                        }
                    }
                    events.push(EntityEvent {
                        tick,
                        entity: id,
                        class_id: entity.class,
                        class_name: self.classes[entity.class as usize].name.clone(),
                        serial: entity.serial,
                        kind: "delete",
                        checkpoint,
                        frame_ordinal,
                        frame_command,
                    });
                }
                self.entities.remove(&id);
                if command == 3 && !self.alternate_baselines.is_empty() {
                    self.alternate_baselines.remove(&id);
                }
                continue;
            }
            let entity_bit_len = if command == 2 {
                let class = reader.read_nbits(class_bits)?;
                let serial = reader.read_nbits(17)?;
                let mut entity = Entity {
                    class,
                    serial,
                    unknown: reader.read_varint()?,
                    values: BTreeMap::new(),
                };
                if let Some((Some(dcid), Some(ref mut dticks), _)) = extra_watch {
                    if class == dcid {
                        dticks.insert(tick);
                    }
                }
                events.push(EntityEvent {
                    tick,
                    entity: id,
                    class_id: class,
                    class_name: self.classes[class as usize].name.clone(),
                    serial,
                    kind: "create",
                    checkpoint,
                    frame_ordinal,
                    frame_command,
                });
                if let Some(rows) = ordered.as_deref_mut() {
                    rows.push(ordered_lifecycle::RawEntry {
                        entity: id, command, entry_ordinal: command_ordinal,
                        class_id: Some(class), serial: Some(serial),
                    });
                }
                let track_create_values = match tracking {
                    ValueTracking::None => false,
                    ValueTracking::All => true,
                    ValueTracking::CreateForClasses(mask) => {
                        mask.get(class as usize).copied().unwrap_or(false)
                    }
                };
                if track_create_values {
                    self.populate_entity_baseline(id, class, &mut entity)?;
                }
                if let Some(audit) = audit.as_deref_mut() {
                    audit.created(
                        id,
                        command_ordinal,
                        &entity,
                        &self.classes[class as usize].serializer,
                        self.qf,
                    )?;
                }
                self.entities.insert(id, entity);
                ser_lengths.next_bit_len(true)
            } else if has_pvs {
                let pvs = reader.read_nbits(2)?;
                ensure!(
                    pvs == 0 || pvs == 2,
                    "entity {id} has dormant PVS bits {pvs}"
                );
                ser_lengths.next_bit_len((pvs & 1) == 0)
            } else {
                ser_lengths.next_bit_len(true)
            };
            let entity = self
                .entities
                .get_mut(&id)
                .with_context(|| format!("tick {tick} entity {id}: update before entity create"))?;
            let entity_class = entity.class;
            if command == 0 {
                if let Some((Some(dcid), Some(ref mut dticks), _)) = extra_watch {
                    if entity_class == dcid {
                        dticks.insert(tick);
                    }
                }
            }
            let serializer = &self.classes[entity_class as usize].serializer;
            let store_values = match tracking {
                ValueTracking::None => false,
                ValueTracking::All => true,
                ValueTracking::CreateForClasses(mask) => {
                    command == 2 && mask.get(entity_class as usize).copied().unwrap_or(false)
                }
            };
            let class_idx = entity_class as usize;
            let check_ag2 = compact_ag2
                .as_ref()
                .is_some_and(|(_, mask, _, _)| mask.get(class_idx).copied().unwrap_or(false));
            let check_vec_cap = extra_watch
                .as_ref()
                .and_then(|(_, _, v)| v.as_ref())
                .is_some_and(|(cid, _, _, _)| entity_class == *cid);
            let check_writes = match write_filter {
                WriteFilter::None => false,
                WriteFilter::OnlyResourceHandles => resource_handle_class_mask
                    .is_none_or(|mask| mask.get(class_idx).copied().unwrap_or(false)),
                _ => true,
            };
            // A negative index means every entity, which is how a class is found when its index
            // is not known in advance.
            if watching && (id == entity_id || entity_id < 0) {
                if !check_writes
                    && !check_ag2
                    && !store_values
                    && !check_vec_cap
                    && audit.is_none()
                {
                    skip_entity_fields_or_len_cached(
                        &mut reader,
                        entity_bit_len,
                        entity_class,
                        serializer,
                        self.qf,
                        self.huf,
                        paths_buf,
                        field_cache.as_deref_mut(),
                    )?;
                    continue;
                }
                // Decode the paths and values in step, recording each, then merge when audited so
                // the accumulated audit state stays correct while non-audited observers skip `values`.
                paths_into(&mut reader, self.huf, paths_buf)?;
                for (field_ordinal, fp) in paths_buf.iter().enumerate() {
                    let (field, decoder) = resolve_field_and_decoder(
                        field_cache.as_deref_mut(),
                        entity_class,
                        serializer,
                        fp,
                    )?;
                    let want_emit = check_writes && write_filter.matches(field);
                    let ag2_kind = if check_ag2 {
                        compact_ag2.as_ref().and_then(|(set, _, lookups_opt, _)| {
                            if let Some(lookup) =
                                lookups_opt.and_then(|ls| ls.get(class_idx)).and_then(|o| o.as_ref())
                            {
                                lookup.classify(fp, field, set)
                            } else {
                                let name_ref = field_name_ref(field);
                                let bare = name_ref.rsplit('.').next().unwrap_or(name_ref);
                                set.contains(bare).then(|| Ag2FieldKind::from_bare(bare))
                            }
                        })
                    } else {
                        None
                    };
                    let want_vec_cap = check_vec_cap
                        && matches!(field, Field::Vector(_))
                        && extra_watch
                            .as_ref()
                            .and_then(|(_, _, v)| v.as_ref())
                            .is_some_and(|(_, path, _, _)| &fp.path[..=fp.last] == *path);
                    if !want_emit && ag2_kind.is_none() && !store_values && !want_vec_cap && audit.is_none() {
                        reader.skip_value(&decoder, self.qf)?;
                        continue;
                    }
                    let need_bits = want_emit || store_values;
                    let begin = if need_bits { reader.bit_pos() } else { 0 };
                    let value = reader.decode(&decoder, self.qf)?;
                    let end = if need_bits { reader.bit_pos() } else { 0 };
                    if want_vec_cap {
                        if let Variant::U32(len) = value {
                            if let Some((_, _, Some((_, _, cap, ref mut vec_out)))) = extra_watch {
                                if len > cap {
                                    vec_out.push((
                                        tick,
                                        id,
                                        entity.class,
                                        entity.serial,
                                        command == 2,
                                    ));
                                }
                            }
                        }
                    }
                    if let Some(audit) = audit.as_deref_mut() {
                        audit.field(
                            id,
                            command_ordinal,
                            field_ordinal,
                            entity,
                            serializer,
                            self.qf,
                            &fp.path[..=fp.last],
                            field,
                            &value,
                        )?;
                    }
                    if let Some(kind) = ag2_kind {
                        if let Some((_, _, _, ag2_out)) = compact_ag2.as_mut() {
                            ag2_out.push(CompactFieldWrite {
                                tick,
                                entity: id,
                                kind,
                                value: CompactVal::from_variant(&value),
                                path: SmallPath::from_fp(fp),
                            });
                        }
                    }
                    let mut bits = if need_bits {
                        Some(slice_bits(data, begin, end))
                    } else {
                        None
                    };
                    if want_emit {
                        let bits_val = bits.as_ref().expect("bits computed for emit").clone();
                        out.push(FieldWrite {
                            tick,
                            entity: id,
                            class_id: entity.class,
                            serial: entity.serial,
                            name: field_name(field),
                            schema_type: field_schema_type(field),
                            value: match &value {
                                // A binary block is not text; show the bytes that were sent.
                                Variant::String(_) => binary_block(&bits_val)
                                    .map(|raw| {
                                        format!(
                                            "Bytes({})",
                                            raw.iter()
                                                .map(|b| format!("{b:02x}"))
                                                .collect::<String>()
                                        )
                                    })
                                    .unwrap_or_else(|| format!("{value:?}")),
                                _ => format!("{value:?}"),
                            },
                            path: fp.path[..=fp.last].to_vec(),
                            bits: if store_values {
                                bits_val
                            } else {
                                bits.take().expect("bits computed for emit");
                                bits_val
                            },
                        });
                    }
                    if store_values {
                        let bits_val = bits.expect("bits computed for store_values");
                        let key = SmallPath::from_fp(fp);
                        // Match `update`: a watched field walk must not retain
                        // children removed by a vector shrink or pointer clear.
                        match (field, &value) {
                            (Field::Vector(_), Variant::U32(size)) => {
                                entity.values.retain(|path, _| {
                                    !path.starts_with(key.as_slice())
                                        || path.len() <= key.len()
                                        || path[key.len()] < *size as i32
                                })
                            }
                            (Field::Pointer(_), Variant::Bool(false)) => entity
                                .values
                                .retain(|path, _| !path.starts_with(key.as_slice()) || path.len() <= key.len()),
                            _ => {}
                        }
                        entity.values.insert(key, bits_val);
                    }
                }
            } else if store_values {
                update(&mut reader, data, entity, serializer, self.qf, self.huf)?;
            } else {
                skip_entity_fields_or_len_cached(
                    &mut reader,
                    entity_bit_len,
                    entity_class,
                    serializer,
                    self.qf,
                    self.huf,
                    paths_buf,
                    field_cache.as_deref_mut(),
                )?;
            }
        }
        Ok(())
    }
}

fn field_name_ref(field: &Field) -> &str {
    match field {
        Field::Value(value) => value.full_name.as_str(),
        Field::Vector(_) => "<vector length>",
        Field::Pointer(_) => "<pointer>",
        Field::Array(_) => "<array>",
        Field::Serializer(_) => "<serializer>",
        Field::None => "<none>",
    }
}

/// The schema name of a field, for a census a person reads.
fn field_name(field: &Field) -> String {
    field_name_ref(field).to_owned()
}

fn update(
    reader: &mut Bitreader,
    data: &[u8],
    entity: &mut Entity,
    serializer: &Serializer,
    qf: &QfMapper,
    huf: &[(u8, u8)],
) -> Result<()> {
    let mut paths_buf = Vec::new();
    update_with_paths(reader, data, entity, serializer, qf, huf, &mut paths_buf)
}

fn update_with_paths(
    reader: &mut Bitreader,
    data: &[u8],
    entity: &mut Entity,
    serializer: &Serializer,
    qf: &QfMapper,
    huf: &[(u8, u8)],
    paths_buf: &mut Vec<FieldPath>,
) -> Result<()> {
    paths_into(reader, huf, paths_buf)?;
    for fp in paths_buf.iter() {
        let field = find_field(fp, serializer)?;
        let begin = data.len() * 8 - reader.bits_remaining().context("missing bit offset")?;
        let value = reader.decode(&get_decoder_from_field(field)?, qf)?;
        let end = data.len() * 8 - reader.bits_remaining().context("missing bit offset")?;
        let key = SmallPath::from_fp(fp);
        // A shrink or cleared pointer discards its old children; later growth cannot
        // resurrect values which no longer belong to the source entity state.
        match (field, &value) {
            (Field::Vector(_), Variant::U32(size)) => entity.values.retain(|path, _| {
                !path.starts_with(key.as_slice()) || path.len() <= key.len() || path[key.len()] < *size as i32
            }),
            (Field::Pointer(_), Variant::Bool(false)) => entity
                .values
                .retain(|path, _| !path.starts_with(key.as_slice()) || path.len() <= key.len()),
            _ => {}
        }
        entity.values.insert(key, slice_bits(data, begin, end));
    }
    Ok(())
}

impl<'a> State<'a> {
    fn tables(&mut self, tables: &CDemoStringTables) {
        for table in &tables.tables {
            if table.table_name() == "instancebaseline" {
                // Full-packet checkpoints may carry an empty string-table
                // snapshot. That means no table replacement, not that the
                // signon class baselines ceased to exist.
                self.baselines.clear();
                self.baseline_entries.clear();
                self.decoded_class_baselines.clear();
                for item in &table.items {
                    self.baseline_entries.push(item.data().to_vec());
                    if let Ok(id) = item.str().parse() {
                        self.baselines.insert(id, item.data().to_vec());
                    }
                }
            }
        }
    }
    fn populate_entity_baseline(&mut self, id: i32, class: u32, entity: &mut Entity) -> Result<()> {
        if let Some(&index) = self.alternate_baselines.get(&id) {
            let baseline = self
                .baseline_entries
                .get(index as usize)
                .context("alternate baseline table entry is missing")?
                .as_slice();
            return update(
                &mut Bitreader::new(baseline),
                baseline,
                entity,
                &self.classes[class as usize].serializer,
                self.qf,
                self.huf,
            );
        }
        if let Some(cached) = self.decoded_class_baselines.get(&class) {
            entity.values = cached.clone();
            return Ok(());
        }
        if let Some(baseline) = self.baselines.get(&class).map(Vec::as_slice) {
            let mut decoded_entity = Entity {
                class,
                serial: 0,
                unknown: 0,
                values: BTreeMap::new(),
            };
            update(
                &mut Bitreader::new(baseline),
                baseline,
                &mut decoded_entity,
                &self.classes[class as usize].serializer,
                self.qf,
                self.huf,
            )?;
            entity.values = decoded_entity.values.clone();
            self.decoded_class_baselines.insert(class, decoded_entity.values);
        }
        Ok(())
    }

    fn baseline(&self, id: i32, class: u32) -> Result<Option<&[u8]>> {
        if let Some(&index) = self.alternate_baselines.get(&id) {
            Ok(Some(
                self.baseline_entries
                    .get(index as usize)
                    .context("alternate baseline table entry is missing")?
                    .as_slice(),
            ))
        } else {
            Ok(self.baselines.get(&class).map(Vec::as_slice))
        }
    }
    fn packet(&mut self, payload: &[u8]) -> Result<()> {
        let msg = CsvcMsgPacketEntities::decode(payload)?;
        ensure!(
            msg.outofpvs_entity_updates
                .as_ref()
                .is_none_or(|x| x.count() == 0),
            "unsupported extended entity encoding"
        );
        // These are persistent entity-to-string-table indices, not class ids or
        // suffixes in the table keys. A later recreation may omit the assignment.
        for alternate in &msg.alternate_baselines {
            ensure!(
                (0..32768).contains(&alternate.entity_index()),
                "invalid alternate baseline entity"
            );
            if alternate.baseline_index() == -1 {
                self.alternate_baselines.remove(&alternate.entity_index());
            } else {
                ensure!(
                    alternate.baseline_index() >= 0,
                    "invalid alternate baseline index"
                );
                self.alternate_baselines
                    .insert(alternate.entity_index(), alternate.baseline_index());
            }
        }
        let data = msg.entity_data();
        let mut reader = Bitreader::new(data);
        let mut id = -1;
        let class_bits = (self.classes.len() as f32).log2().ceil() as u32;
        let mut paths_buf = Vec::new();
        for _ in 0..msg.updated_entries() {
            id += 1 + reader.read_u_bit_var()? as i32;
            let command = reader.read_nbits(2)?;
            if command & 1 != 0 {
                self.entities.remove(&id);
                // A leave is absent from the full transmitted snapshot, but may
                // re-enter using the same alternate baseline. Only deletion
                // releases that persistent assignment.
                if command == 3 {
                    self.alternate_baselines.remove(&id);
                }
                continue;
            }
            if command == 2 {
                let class = reader.read_nbits(class_bits)?;
                let mut entity = Entity {
                    class,
                    serial: reader.read_nbits(17)?,
                    unknown: reader.read_varint()?,
                    values: BTreeMap::new(),
                };
                self.populate_entity_baseline(id, class, &mut entity)?;
                self.entities.insert(id, entity);
            } else if msg.has_pvs_vis_bits_deprecated() != 0 {
                let pvs = reader.read_nbits(2)?;
                ensure!(
                    pvs == 0 || pvs == 2,
                    "entity {id} has dormant PVS bits {pvs}"
                );
            }
            let entity = self
                .entities
                .get_mut(&id)
                .context("update before entity create")?;
            update_with_paths(
                &mut reader,
                data,
                entity,
                &self.classes[entity.class as usize].serializer,
                self.qf,
                self.huf,
                &mut paths_buf,
            )?;
        }
        if let Some(non_transmitted) = &msg.non_transmitted_entities {
            let mut reader = Bitreader::new(non_transmitted.data());
            let mut id = -1i32;
            for _ in 0..non_transmitted.header_count() {
                id = id
                    .checked_add(1 + reader.read_u_bit_var()? as i32)
                    .context("non-transmitted entity index overflow")?;
                ensure!(
                    (0..32768).contains(&id),
                    "invalid non-transmitted entity index"
                );
                if reader.read_boolean()? {
                    self.non_transmitted.insert(id);
                } else {
                    self.non_transmitted.remove(&id);
                }
            }
            ensure!(
                reader.bits_remaining().unwrap_or(0) < 8,
                "unexpected non-transmitted entity payload"
            );
        }
        self.template = Some(msg);
        Ok(())
    }
    fn encode(&mut self) -> Result<Vec<u8>> {
        let mut writer = BitWriter::with_capacity(self.entities.len() * 64);
        let mut lengths = BitWriter::with_capacity(self.entities.len() * 2);
        let class_bits = (self.classes.len() as f32).log2().ceil() as u32;
        let mut previous = -1;
        let mut paths_buf = Vec::new();
        let empty_baseline = BTreeMap::new();
        let mut entity_ids: Vec<i32> = self.entities.keys().copied().collect();
        entity_ids.sort_unstable();
        for id in entity_ids {
            let entity = &self.entities[&id];
            writer.write_u_bit_var((id - previous - 1) as u32);
            previous = id;
            writer.write_nbits(2, 2);
            writer.write_nbits(entity.class, class_bits);
            writer.write_nbits(entity.serial, 17);
            writer.write_varint(entity.unknown);
            if !self.decoded_class_baselines.contains_key(&entity.class) {
                if let Some(baseline) = self.baselines.get(&entity.class) {
                    let mut baseline_entity = Entity {
                        class: entity.class,
                        serial: entity.serial,
                        unknown: entity.unknown,
                        values: BTreeMap::new(),
                    };
                    update_with_paths(
                        &mut Bitreader::new(baseline),
                        baseline,
                        &mut baseline_entity,
                        &self.classes[entity.class as usize].serializer,
                        self.qf,
                        self.huf,
                        &mut paths_buf,
                    )?;
                    self.decoded_class_baselines
                        .insert(entity.class, baseline_entity.values);
                }
            }
            let baseline_values = self
                .decoded_class_baselines
                .get(&entity.class)
                .unwrap_or(&empty_baseline);
            let has_dropped_baseline = baseline_values
                .keys()
                .any(|path| !entity.values.contains_key(path));
            let resets: BTreeSet<SmallPath> = if has_dropped_baseline {
                baseline_values
                    .keys()
                    .filter(|path| !entity.values.contains_key(*path))
                    .flat_map(|path| {
                        (1..path.len()).map(|len| SmallPath::from_slice(&path.as_slice()[..len]))
                    })
                    .filter(|path| entity.values.contains_key(path))
                    .collect()
            } else {
                BTreeSet::new()
            };
            let changed = entity
                .values
                .iter()
                .filter(|(key, bits)| {
                    baseline_values
                        .get(*key)
                        .is_none_or(|b| b.len != bits.len || b.bytes != bits.bytes)
                        // Repeating a vector length or cleared pointer also
                        // removes baseline children. Equal scalar bits alone
                        // do not prove that this update can be omitted.
                        || (!resets.is_empty() && resets.contains(*key))
                })
                .collect::<Vec<_>>();
            let start = writer.bits_written();
            encode_paths(&mut writer, changed.iter().map(|(k, _)| *k), self.huf)?;
            for (_, value) in changed {
                append_bits(&mut writer, value);
            }
            lengths.write_varint((writer.bits_written() - start) as u32);
        }
        let mut msg = self.template.clone().context("no entity packets")?;
        msg.updated_entries = Some(self.entities.len() as i32);
        msg.legacy_is_delta = Some(false);
        msg.delta_from = None;
        msg.update_baseline = Some(false);
        // Flatten the current fields against the ordinary class baseline. An
        // alternate assigned since this entity was created may contain additional
        // owner-only fields which must not be injected into its present state.
        // Restore those future-create assignments in the first live entity packet.
        msg.alternate_baselines.clear();
        msg.has_pvs_vis_bits_deprecated = Some(0);
        msg.entity_data = Some(writer.finish().into());
        msg.serialized_entities = Some(lengths.finish().into());
        let mut headers = BitWriter::new();
        let mut previous = -1;
        for &id in &self.non_transmitted {
            headers.write_u_bit_var((id - previous - 1) as u32);
            headers.write_nbits(1, 1);
            previous = id;
        }
        msg.non_transmitted_entities = Some(
            csgoproto::csvc_msg_packet_entities::NonTransmittedEntitiesT {
                header_count: Some(self.non_transmitted.len() as i32),
                data: Some(headers.finish().into()),
            },
        );
        Ok(msg.encode_to_vec())
    }
}
fn shared_encode_table() -> &'static [Option<(u32, u8)>; 40] {
    static ENCODE: std::sync::OnceLock<[Option<(u32, u8)>; 40]> = std::sync::OnceLock::new();
    ENCODE.get_or_init(|| {
        let mut table = [None; 40];
        for (bits, &(sym, len)) in crate::rounds::shared_huffman_table().iter().enumerate() {
            let idx = sym as usize;
            if idx < table.len() && table[idx].is_none() {
                table[idx] = Some((bits as u32, len));
            }
        }
        table
    })
}
#[inline(always)]
fn emit_symbol_cached(
    writer: &mut BitWriter,
    sym: u8,
    fast_table: Option<&'static [Option<(u32, u8)>; 40]>,
    huf: &[(u8, u8)],
) -> Result<()> {
    if let Some(table) = fast_table {
        if let Some(Some((bits, len))) = table.get(sym as usize) {
            writer.write_nbits(*bits, *len as u32);
            return Ok(());
        }
        anyhow::bail!("missing huffman symbol");
    }
    let (bits, (_, len)) = huf
        .iter()
        .enumerate()
        .find(|(_, (s, _))| *s == sym)
        .context("missing huffman symbol")?;
    writer.write_nbits(bits as u32, *len as u32);
    Ok(())
}
fn fp_uint(writer: &mut BitWriter, n: u32) {
    for bits in [2, 4, 10, 17] {
        if n < (1 << bits) {
            writer.write_nbits(1, 1);
            writer.write_nbits(n, bits);
            return;
        }
        writer.write_nbits(0, 1);
    }
    writer.write_nbits(n, 31);
}
fn signed(writer: &mut BitWriter, n: i32) {
    writer.write_varint(((n as u32) << 1) ^ ((n >> 31) as u32));
}
fn encode_paths<'a, P: AsRef<[i32]> + 'a>(
    writer: &mut BitWriter,
    paths: impl Iterator<Item = &'a P>,
    huf: &[(u8, u8)],
) -> Result<()> {
    let fast_table = std::ptr::eq(huf, crate::rounds::shared_huffman_table().as_slice())
        .then(shared_encode_table);
    let mut current = [-1i32; 7];
    let mut cur_len = 1usize;
    for target in paths {
        let target = target.as_ref();
        ensure!(
            target.len() <= 7,
            "field path depth {} exceeds 7",
            target.len()
        );
        if target.len() < cur_len {
            let pop = cur_len - target.len();
            emit_symbol_cached(writer, 35, fast_table, huf)?;
            fp_uint(writer, pop as u32);
            cur_len = target.len();
            for (old, new) in current[..cur_len].iter_mut().zip(target) {
                writer.write_nbits(u32::from(*old != *new), 1);
                if *old != *new {
                    signed(writer, *new - *old);
                }
                *old = *new;
            }
        } else if target.len() == cur_len {
            let last = cur_len - 1;
            if current[..last] == target[..last] && target[last] > current[last] {
                let d = target[last] - current[last];
                match d {
                    1 => emit_symbol_cached(writer, 0, fast_table, huf)?,
                    2 => emit_symbol_cached(writer, 1, fast_table, huf)?,
                    3 => emit_symbol_cached(writer, 2, fast_table, huf)?,
                    4 => emit_symbol_cached(writer, 3, fast_table, huf)?,
                    _ => {
                        emit_symbol_cached(writer, 4, fast_table, huf)?;
                        fp_uint(writer, (d - 5) as u32);
                    }
                }
                current[last] = target[last];
            } else {
                emit_symbol_cached(writer, 36, fast_table, huf)?;
                for (old, new) in current[..cur_len].iter_mut().zip(target) {
                    writer.write_nbits(u32::from(*old != *new), 1);
                    if *old != *new {
                        signed(writer, *new - *old);
                    }
                    *old = *new;
                }
            }
        } else {
            emit_symbol_cached(writer, 26, fast_table, huf)?;
            for (old, new) in current[..cur_len].iter_mut().zip(target) {
                writer.write_nbits(u32::from(*old != *new), 1);
                if *old != *new {
                    signed(writer, *new - *old - 1);
                }
                *old = *new;
            }
            writer.write_u_bit_var((target.len() - cur_len) as u32);
            for &item in &target[cur_len..] {
                fp_uint(writer, item as u32);
            }
            cur_len = target.len();
            current[..cur_len].copy_from_slice(target);
        }
    }
    emit_symbol_cached(writer, 39, fast_table, huf)
}

fn encode_varint_u64(mut value: u64) -> Bits {
    let mut bytes = smallvec::SmallVec::new();
    loop {
        let mut byte = (value & 0x7f) as u8;
        value >>= 7;
        if value != 0 {
            byte |= 0x80;
        }
        bytes.push(byte);
        if value == 0 {
            break;
        }
    }
    Bits {
        len: bytes.len() * 8,
        bytes,
    }
}

/// Experimental restoration probe: append one scalar field to an instance
/// baseline while retaining every existing decoded value bit for bit.
pub fn append_baseline_scalar(
    demo: &[u8],
    baseline: &[u8],
    class_id: usize,
    path: &[i32],
    value: u32,
) -> Result<Vec<u8>> {
    append_baseline_encoded(demo, baseline, class_id, path, &encode_varint(value))
}

pub fn append_baseline_raw(
    demo: &[u8],
    baseline: &[u8],
    class_id: usize,
    path: &[i32],
    bytes: &[u8],
) -> Result<Vec<u8>> {
    append_baseline_bits(demo, baseline, class_id, path, bytes, bytes.len() * 8)
}

pub fn append_baseline_bits(
    demo: &[u8],
    baseline: &[u8],
    class_id: usize,
    path: &[i32],
    bytes: &[u8],
    bit_length: usize,
) -> Result<Vec<u8>> {
    ensure!(
        !bytes.is_empty() && bit_length > 0 && bit_length <= bytes.len() * 8,
        "invalid encoded field bit length"
    );
    append_baseline_encoded(
        demo,
        baseline,
        class_id,
        path,
        &Bits {
            bytes: smallvec::SmallVec::from_slice(bytes),
            len: bit_length,
        },
    )
}

fn append_baseline_encoded(
    demo: &[u8],
    baseline: &[u8],
    class_id: usize,
    path: &[i32],
    encoded_value: &Bits,
) -> Result<Vec<u8>> {
    ensure!(!path.is_empty() && path.len() <= 7, "invalid field path");
    let idx = index::DemoIndex::build(demo)?;
    let builder = BoundaryBuilder::new(demo, &idx)?;
    let serializer = &builder
        .classes
        .get(class_id)
        .context("class not present")?
        .serializer;
    let mut target = generate_fp();
    target.last = path.len() - 1;
    target.path[..path.len()].copy_from_slice(path);
    let target_field = find_field(&target, serializer).context("resolve injected field")?;
    let mut reader = Bitreader::new(baseline);
    let original_paths = paths(&mut reader, &builder.huf).context("decode baseline paths")?;
    ensure!(
        !original_paths
            .iter()
            .any(|fp| fp.last == target.last && fp.path[..=fp.last] == *path),
        "target field already in baseline"
    );
    let values_start = baseline.len() * 8 - reader.bits_remaining().context("no field values")?;
    for fp in &original_paths {
        let field = find_field(fp, serializer).context("resolve existing baseline field")?;
        reader
            .decode(&get_decoder_from_field(field)?, &builder.qf)
            .context("decode existing baseline field")?;
    }
    let values_end = baseline.len() * 8 - reader.bits_remaining().context("no field end")?;
    ensure!(
        baseline.len() * 8 - values_end < 8,
        "unexpected trailing baseline bits"
    );
    let mut value_check = Bitreader::new(&encoded_value.bytes);
    let proposed = value_check.decode(&get_decoder_from_field(target_field)?, &builder.qf)?;
    ensure!(
        encoded_value.bytes.len() * 8 - value_check.bits_remaining().unwrap_or(0)
            == encoded_value.len,
        "injected field did not consume all encoded bits"
    );
    let mut writer = BitWriter::new();
    let all_paths = original_paths
        .iter()
        .map(|fp| fp.path[..=fp.last].to_vec())
        .chain(std::iter::once(path.to_vec()))
        .collect::<Vec<_>>();
    encode_paths(&mut writer, all_paths.iter(), &builder.huf)?;
    for bit in values_start..values_end {
        writer.write_nbits(((baseline[bit / 8] >> (bit % 8)) & 1) as u32, 1);
    }
    append_bits(&mut writer, encoded_value);
    let output = writer.finish();
    let mut verify = Bitreader::new(&output);
    let decoded_paths = paths(&mut verify, &builder.huf)?;
    ensure!(
        decoded_paths.len() == all_paths.len(),
        "baseline path count changed"
    );
    for (at, (decoded, expected)) in decoded_paths.iter().zip(&all_paths).enumerate() {
        ensure!(
            decoded.path[..=decoded.last] == *expected,
            "baseline path changed"
        );
        let field = find_field(decoded, serializer)?;
        let decoded_value = verify.decode(&get_decoder_from_field(field)?, &builder.qf)?;
        if at + 1 == all_paths.len() {
            ensure!(
                decoded_value == proposed,
                "injected scalar did not round-trip"
            );
        }
    }
    ensure!(
        verify.bits_remaining().unwrap_or(8) < 8,
        "unexpected baseline remainder"
    );
    Ok(output)
}

/// Replace one existing model resource ID in a class baseline. Field paths and
/// every other encoded value are preserved exactly, including non-byte-aligned
/// values that a raw byte search cannot safely reach.
pub fn replace_baseline_model_id(
    demo: &[u8],
    baseline: &[u8],
    class_id: usize,
    path: &[i32],
    old: u64,
    new: u64,
) -> Result<Vec<u8>> {
    let idx = index::DemoIndex::build(demo)?;
    let builder = BoundaryBuilder::new(demo, &idx)?;
    replace_baseline_model_id_with_builder(&builder, baseline, class_id, path, old, new)
}

pub(crate) fn replace_baseline_model_id_with_builder(
    builder: &BoundaryBuilder,
    baseline: &[u8],
    class_id: usize,
    path: &[i32],
    old: u64,
    new: u64,
) -> Result<Vec<u8>> {
    let serializer = &builder
        .classes
        .get(class_id)
        .context("class not present")?
        .serializer;
    let mut reader = Bitreader::new(baseline);
    let field_paths = paths(&mut reader, &builder.huf)?;
    let replacement = encode_varint_u64(new);
    let mut values = Vec::with_capacity(field_paths.len());
    let mut replaced = 0usize;
    let mut target_span = None;
    for fp in &field_paths {
        let field = find_field(fp, serializer)?;
        let begin = baseline.len() * 8 - reader.bits_remaining().context("baseline value start")?;
        let value = reader.decode(&get_decoder_from_field(field)?, &builder.qf)?;
        let end = baseline.len() * 8 - reader.bits_remaining().context("baseline value end")?;
        let mut bits = slice_bits(baseline, begin, end);
        if fp.path[..=fp.last] == *path {
            ensure!(
                field_name(field).rsplit('.').next() == Some("m_hModel"),
                "target is not a model field"
            );
            ensure!(
                value == Variant::U64(old),
                "baseline model ID did not match expected old ID"
            );
            target_span = Some((begin, end));
            bits = replacement.clone();
            replaced += 1;
        }
        values.push(bits);
    }
    ensure!(
        replaced == 1,
        "expected exactly one baseline model field, found {replaced}"
    );
    ensure!(
        reader.bits_remaining().unwrap_or(8) < 8,
        "unexpected baseline remainder"
    );
    let (begin, end) = target_span.context("target model bit span missing")?;
    let output = if end - begin == replacement.len {
        let mut out = baseline.to_vec();
        for bit in 0..replacement.len {
            let position = begin + bit;
            let mask = 1u8 << (position % 8);
            if (replacement.bytes[bit / 8] >> (bit % 8)) & 1 != 0 {
                out[position / 8] |= mask;
            } else {
                out[position / 8] &= !mask;
            }
        }
        out
    } else {
        let mut writer = BitWriter::new();
        let path_keys = field_paths
            .iter()
            .map(|fp| fp.path[..=fp.last].to_vec())
            .collect::<Vec<_>>();
        encode_paths(&mut writer, path_keys.iter(), &builder.huf)?;
        for bits in &values {
            append_bits(&mut writer, bits);
        }
        writer.finish()
    };
    let mut verify = Bitreader::new(&output);
    let decoded = paths(&mut verify, &builder.huf)?;
    ensure!(
        decoded.len() == field_paths.len(),
        "baseline path count changed"
    );
    for ((actual, expected), bits) in decoded.iter().zip(&field_paths).zip(&values) {
        ensure!(
            actual.path[..=actual.last] == expected.path[..=expected.last],
            "baseline path changed"
        );
        let field = find_field(actual, serializer)?;
        let begin = output.len() * 8
            - verify
                .bits_remaining()
                .context("verification value start")?;
        verify.decode(&get_decoder_from_field(field)?, &builder.qf)?;
        let end = output.len() * 8 - verify.bits_remaining().context("verification value end")?;
        let actual_bits = slice_bits(&output, begin, end);
        ensure!(
            actual_bits == *bits,
            "baseline value bits changed unexpectedly"
        );
    }
    ensure!(
        verify.bits_remaining().unwrap_or(8) < 8,
        "unexpected rewritten baseline remainder"
    );
    Ok(output)
}

pub(crate) fn remap_baseline_models_with_builder(
    builder: &BoundaryBuilder,
    baseline: &[u8],
    class_id: usize,
    old_to_new: &ahash::AHashMap<u64, u64>,
) -> Result<Option<Vec<u8>>> {
    if baseline.is_empty() || old_to_new.is_empty() {
        return Ok(None);
    }
    let Some(class) = builder.classes.get(class_id) else {
        return Ok(None);
    };
    let serializer = &class.serializer;
    let mut reader = Bitreader::new(baseline);
    let field_paths = paths(&mut reader, &builder.huf)?;
    let mut values = Vec::with_capacity(field_paths.len());
    let mut changed = false;
    for fp in &field_paths {
        let field = find_field(fp, serializer)?;
        let begin = baseline.len() * 8 - reader.bits_remaining().context("baseline value start")?;
        let value = reader.decode(&get_decoder_from_field(field)?, &builder.qf)?;
        let end = baseline.len() * 8 - reader.bits_remaining().context("baseline value end")?;
        let mut bits = slice_bits(baseline, begin, end);
        if field_name(field).rsplit('.').next() == Some("m_hModel") {
            if let Variant::U64(old_id) = value {
                if let Some(&new_id) = old_to_new.get(&old_id) {
                    if new_id != old_id {
                        bits = encode_varint_u64(new_id);
                        changed = true;
                    }
                }
            }
        }
        values.push(bits);
    }
    if !changed {
        return Ok(None);
    }
    let mut writer = BitWriter::new();
    let path_keys = field_paths
        .iter()
        .map(|fp| fp.path[..=fp.last].to_vec())
        .collect::<Vec<_>>();
    encode_paths(&mut writer, path_keys.iter(), &builder.huf)?;
    for bits in &values {
        append_bits(&mut writer, bits);
    }
    Ok(Some(writer.finish()))
}

/// Inspect the exact encoded fields in one class's instance baseline.
pub fn inspect_restore_baseline(demo: &[u8], baseline: &[u8], class_id: usize) -> Result<String> {
    let idx = index::DemoIndex::build(demo)?;
    let builder = BoundaryBuilder::new(demo, &idx)?;
    let serializer = &builder
        .classes
        .get(class_id)
        .context("class not present")?
        .serializer;
    let mut reader = Bitreader::new(baseline);
    let field_paths = paths(&mut reader, &builder.huf)?;
    let mut result = Vec::new();
    for fp in field_paths {
        let path = &fp.path[..=fp.last];
        let field = find_field(&fp, serializer)
            .with_context(|| format!("resolve baseline field path {path:?}"))?;
        let begin = baseline.len() * 8 - reader.bits_remaining().context("missing value start")?;
        let value = reader
            .decode(&get_decoder_from_field(field)?, &builder.qf)
            .with_context(|| format!("decode baseline field path {path:?}"))?;
        let end = baseline.len() * 8 - reader.bits_remaining().context("missing value end")?;
        let bits = slice_bits(baseline, begin, end);
        result.push(serde_json::json!({
            "path": fp.path[..=fp.last], "name": field_name(field),
            "value": format!("{value:?}"), "bits": bits.bytes.iter().map(|b| format!("{b:02x}")).collect::<String>(),
            "bit_length": bits.len,
        }));
    }
    Ok(serde_json::to_string_pretty(&result)?)
}
fn payload(demo: &[u8], frame: &FrameRef) -> Result<Vec<u8>> {
    Ok(if frame.compressed {
        snap::raw::Decoder::new().decompress_vec(frame.payload(demo))?
    } else {
        frame.payload(demo).to_vec()
    })
}
/// One entity field an update actually wrote, named and decoded.
#[derive(Clone)]
pub struct FieldWrite {
    pub tick: i32,
    pub entity: i32,
    pub class_id: u32,
    pub serial: u32,
    pub name: String,
    pub schema_type: Option<String>,
    pub value: String,
    /// The field path the engine addressed. For an array field the trailing element is the index,
    /// which is the only way to tell one element of a serialized blob from another.
    pub path: Vec<i32>,
    /// The value exactly as it sat on the wire.
    ///
    /// There is no value encoder here, so writing a value means reusing bits already seen carrying
    /// one. That is hopeless for something like an item index, where only one exact value will do,
    /// and works well for a continuous quantity like an angle: a round contains thousands of
    /// distinct look directions, so the nearest available encoding is never far from the wanted one.
    pub bits: Bits,
}

/// Body rotation inherited when this entity is created. A later packet write
/// to `m_angRotation` takes precedence over this instancebaseline value.
pub struct BodyYawCreate {
    pub tick: i32,
    pub value: Option<f32>,
}

/// Entity lifecycle command observed on the wire. A create in a full packet
/// restores a snapshot and does not establish the original spawn tick.
pub struct EntityEvent {
    pub tick: i32,
    pub entity: i32,
    pub class_id: u32,
    pub class_name: String,
    pub serial: u32,
    pub kind: &'static str,
    pub checkpoint: bool,
    pub frame_ordinal: usize,
    pub frame_command: u32,
}

/// Every view direction one player was seen looking in, with the bits that encoded it.
///
/// `m_angEyeAngles` arrives as a rendered vector rather than a number, so the pitch and yaw are
/// read back out of the text. Only the entity asked about is collected; its own history is the
/// richest source of encodings for it.
#[allow(dead_code)]
pub fn eye_angle_encodings(
    demo: &[u8],
    idx: &index::DemoIndex,
    entity: i32,
) -> Result<Vec<(f32, f32, Bits)>> {
    let mut out = Vec::new();
    for write in field_writes(demo, idx, entity, i32::MIN, i32::MAX)? {
        if !write.name.ends_with("m_angEyeAngles") {
            continue;
        }
        let Some(inner) = write
            .value
            .split_once('[')
            .and_then(|(_, rest)| rest.split_once(']'))
            .map(|(inner, _)| inner)
        else {
            continue;
        };
        let parts = inner
            .split(',')
            .map(|p| p.trim().parse::<f32>())
            .collect::<std::result::Result<Vec<_>, _>>();
        if let Ok(parts) = parts {
            if parts.len() >= 2 {
                out.push((parts[0], parts[1], write.bits));
            }
        }
    }
    Ok(out)
}

/// Every field written to one entity over a tick range.
///
/// This is the census behind a suppression: a shot is only removable from the entity stream once
/// it is known which fields it writes, and that is a property of the demo rather than something to
/// be assumed from field names. It re-walks the packets with the real serializers, so the names
/// and values are the ones the engine wrote, not a guess at the schema.
///
/// Entity state is cumulative, so the walk starts at the demo's first checkpoint and runs forward;
/// it cannot begin at the range of interest.
pub fn field_writes(
    demo: &[u8],
    idx: &index::DemoIndex,
    entity_id: i32,
    from_tick: i32,
    to_tick: i32,
) -> Result<Vec<FieldWrite>> {
    Ok(scan_entity_stream(demo, idx, entity_id, from_tick, to_tick, None)?.0)
}

/// Packet writes plus the actual class/alternate-baseline body rotation at
/// each create. Kept separate so `fields` still means packet writes only.
#[allow(dead_code)]
pub fn field_writes_with_body_yaw_creates(
    demo: &[u8],
    idx: &index::DemoIndex,
    entity_id: i32,
    from_tick: i32,
    to_tick: i32,
) -> Result<(Vec<FieldWrite>, Vec<BodyYawCreate>)> {
    let (writes, _, creates) = scan_entity_stream(demo, idx, entity_id, from_tick, to_tick, None)?;
    Ok((writes, creates))
}

/// Like [`field_writes`], but stores only the named leaf fields. The parser
/// still applies every write so sparse values and checkpoint state remain valid.
pub fn field_writes_matching(
    demo: &[u8],
    idx: &index::DemoIndex,
    entity_id: i32,
    from_tick: i32,
    to_tick: i32,
    bare_names: &[&str],
) -> Result<Vec<FieldWrite>> {
    Ok(scan_entity_stream(demo, idx, entity_id, from_tick, to_tick, Some(bare_names))?.0)
}

pub fn field_writes_resource_handles(
    demo: &[u8],
    idx: &index::DemoIndex,
) -> Result<Vec<FieldWrite>> {
    Ok(scan_entity_stream_inner(demo, idx, -1, i32::MIN, i32::MAX, None, false, false, true, None, None)?.0)
}

fn walk_serializer_field_paths(
    fields: &[Field],
    prefix: &mut Vec<i32>,
    out: &mut Vec<(String, Vec<i32>)>,
) {
    for (i, field) in fields.iter().enumerate() {
        prefix.push(i as i32);
        match field {
            Field::Value(value) => out.push((value.full_name.clone(), prefix.clone())),
            Field::Serializer(inner) => walk_serializer_field_paths(&inner.serializer.fields, prefix, out),
            Field::Pointer(inner) => walk_serializer_field_paths(&inner.serializer.fields, prefix, out),
            Field::Vector(_) => out.push(("<vector>".to_string(), prefix.clone())),
            Field::Array(array) => {
                for element in 0..array.length {
                    prefix.push(element as i32);
                    match array.field_enum.as_ref() {
                        Field::Value(value) => {
                            out.push((value.full_name.clone(), prefix.clone()))
                        }
                        Field::Serializer(inner) => {
                            walk_serializer_field_paths(&inner.serializer.fields, prefix, out)
                        }
                        _ => out.push(("<array element>".to_string(), prefix.clone())),
                    }
                    prefix.pop();
                }
            }
            Field::None => {}
        }
        prefix.pop();
    }
}

impl BoundaryBuilder {
    /// Every field of one class's serializer with its path, as `fields` would name a write to it.
    pub fn class_field_paths(&self, class_name: &str) -> Result<Vec<(String, Vec<i32>)>> {
        let class = self
            .classes
            .iter()
            .find(|c| c.name == class_name)
            .with_context(|| format!("class {class_name} is not in this demo's class table"))?;
        let mut out = Vec::new();
        walk_serializer_field_paths(&class.serializer.fields, &mut Vec::new(), &mut out);
        Ok(out)
    }

    /// Batch field path resolution reusing an existing `BoundaryBuilder`.
    pub fn class_field_paths_batch(
        &self,
        class_names: &[&str],
    ) -> Result<BTreeMap<String, Vec<(String, Vec<i32>)>>> {
        let wanted: ahash::AHashSet<&str> = class_names.iter().copied().collect();
        let mut out = BTreeMap::new();
        for class in &self.classes {
            if wanted.contains(class.name.as_str()) {
                let mut fields = Vec::new();
                walk_serializer_field_paths(&class.serializer.fields, &mut Vec::new(), &mut fields);
                out.insert(class.name.clone(), fields);
            }
        }
        Ok(out)
    }
}

/// Every field of one class's serializer with its path, as `fields` would name a write to it.
/// Vectors list the vector itself, not its dynamic elements; arrays list each element.
pub fn class_field_paths(
    demo: &[u8],
    _idx: &index::DemoIndex,
    class_name: &str,
) -> Result<Vec<(String, Vec<i32>)>> {
    BoundaryBuilder::new_schema_only(demo)?.class_field_paths(class_name)
}

/// Batch variant constructing `BoundaryBuilder` once across all requested classes.
pub fn class_field_paths_batch(
    demo: &[u8],
    _idx: &index::DemoIndex,
    class_names: &[&str],
) -> Result<BTreeMap<String, Vec<(String, Vec<i32>)>>> {
    BoundaryBuilder::new_schema_only(demo)?.class_field_paths_batch(class_names)
}

fn walk_matching_schema_field_paths(
    fields: &[Field],
    prefix: &mut Vec<i32>,
    matches_type: fn(&str) -> bool,
    out: &mut Vec<Vec<i32>>,
) {
    for (i, field) in fields.iter().enumerate() {
        prefix.push(i as i32);
        match field {
            Field::Value(value) => {
                if value.schema_type.as_deref().is_some_and(matches_type) {
                    out.push(prefix.clone());
                }
            }
            Field::Serializer(inner) => {
                walk_matching_schema_field_paths(&inner.serializer.fields, prefix, matches_type, out);
            }
            Field::Pointer(inner) => {
                walk_matching_schema_field_paths(&inner.serializer.fields, prefix, matches_type, out);
            }
            Field::Array(array) => {
                for element in 0..array.length {
                    prefix.push(element as i32);
                    match array.field_enum.as_ref() {
                        Field::Value(value) => {
                            if value.schema_type.as_deref().is_some_and(matches_type) {
                                out.push(prefix.clone());
                            }
                        }
                        Field::Serializer(inner) => {
                            walk_matching_schema_field_paths(&inner.serializer.fields, prefix, matches_type, out);
                        }
                        _ => {}
                    }
                    prefix.pop();
                }
            }
            Field::Vector(_) | Field::None => {}
        }
        prefix.pop();
    }
}

pub fn class_matching_schema_field_paths(
    demo: &[u8],
    _idx: &index::DemoIndex,
    matches_type: fn(&str) -> bool,
) -> Result<std::collections::HashMap<u32, Vec<Vec<i32>>>> {
    let builder = BoundaryBuilder::new_schema_only(demo)?;
    let mut out = std::collections::HashMap::new();
    for (class_id, class) in builder.classes.iter().enumerate() {
        let mut paths = Vec::new();
        walk_matching_schema_field_paths(&class.serializer.fields, &mut Vec::new(), matches_type, &mut paths);
        if !paths.is_empty() {
            out.insert(class_id as u32, paths);
        }
    }
    Ok(out)
}

pub fn entity_events(demo: &[u8], idx: &index::DemoIndex) -> Result<Vec<EntityEvent>> {
    Ok(scan_entity_stream(demo, idx, -1, i32::MAX, i32::MIN, None)?.1)
}

#[allow(dead_code)]
pub fn entity_events_and_ordinary_lifecycle(
    demo: &[u8],
    idx: &index::DemoIndex,
) -> Result<(Vec<EntityEvent>, std::collections::HashSet<(i32, i32)>)> {
    let mut ordinary_lifecycle = std::collections::HashSet::new();
    let (_, events, _) = scan_entity_stream_inner(
        demo,
        idx,
        -1,
        i32::MAX,
        i32::MIN,
        None,
        false,
        false,
        false,
        Some(&mut ordinary_lifecycle),
        None,
    )?;
    Ok((events, ordinary_lifecycle))
}

#[allow(dead_code)]
pub(crate) fn entity_events_ordinary_and_server_info(
    demo: &[u8],
    idx: &index::DemoIndex,
) -> Result<(
    Vec<EntityEvent>,
    std::collections::HashSet<(i32, i32)>,
    ahash::AHashSet<usize>,
)> {
    let mut ordinary_lifecycle = std::collections::HashSet::new();
    let mut server_info_frames = ahash::AHashSet::new();
    let (_, events, _) = scan_entity_stream_inner(
        demo,
        idx,
        -1,
        i32::MAX,
        i32::MIN,
        None,
        false,
        false,
        false,
        Some(&mut ordinary_lifecycle),
        Some(&mut server_info_frames),
    )?;
    Ok((events, ordinary_lifecycle, server_info_frames))
}

fn scan_entity_stream(
    demo: &[u8],
    idx: &index::DemoIndex,
    entity_id: i32,
    from_tick: i32,
    to_tick: i32,
    only_fields: Option<&[&str]>,
) -> Result<(Vec<FieldWrite>, Vec<EntityEvent>, Vec<BodyYawCreate>)> {
    scan_entity_stream_inner(demo, idx, entity_id, from_tick, to_tick, only_fields, false, false, false, None, None)
}

fn scan_entity_stream_with_pose_baselines(
    demo: &[u8],
    idx: &index::DemoIndex,
    entity_id: i32,
    from_tick: i32,
    to_tick: i32,
    only_fields: Option<&[&str]>,
    include_pose_baselines: bool,
) -> Result<(Vec<FieldWrite>, Vec<EntityEvent>, Vec<BodyYawCreate>)> {
    scan_entity_stream_inner(
        demo,
        idx,
        entity_id,
        from_tick,
        to_tick,
        only_fields,
        include_pose_baselines,
        include_pose_baselines,
        false,
        None,
        None,
    )
}

fn scan_entity_stream_inner(
    demo: &[u8],
    idx: &index::DemoIndex,
    entity_id: i32,
    from_tick: i32,
    to_tick: i32,
    only_fields: Option<&[&str]>,
    include_pose_baselines: bool,
    track_values: bool,
    only_resource_handles: bool,
    mut collect_ordinary_lifecycle: Option<&mut std::collections::HashSet<(i32, i32)>>,
    mut collect_server_info_frames: Option<&mut ahash::AHashSet<usize>>,
) -> Result<(Vec<FieldWrite>, Vec<EntityEvent>, Vec<BodyYawCreate>)> {
    let builder = BoundaryBuilder::new(demo, idx)?;
    let mut state = State {
        classes: &builder.classes,
        qf: &builder.qf,
        huf: &builder.huf,
        entities: ahash::AHashMap::new(),
        baselines: BTreeMap::new(),
        baseline_entries: Vec::new(),
        alternate_baselines: BTreeMap::new(),
        non_transmitted: BTreeSet::new(),
        template: None,
        decoded_class_baselines: ahash::AHashMap::new(),
    };
    let mut written = Vec::new();
    let mut events = Vec::new();
    let mut body_yaw_creates = Vec::new();
    let mut ordered_buf = Vec::new();
    for (frame_ordinal, frame) in idx.frames.iter().enumerate() {
        let tick = frame.tick();
        match frame.cmd {
            CMD_STRING_TABLES => state.tables(&CDemoStringTables::decode(
                payload(demo, frame)?.as_slice(),
            )?),
            CMD_FULL_PACKET => {
                let full = CDemoFullPacket::decode(payload(demo, frame)?.as_slice())?;
                if let Some(snapshot) = full.string_table {
                    state.tables(&snapshot);
                }
                if let Some(packet) = full.packet {
                    for message in read_messages(packet.data())? {
                        if message.msg_type == 55 {
                            let msg = CsvcMsgPacketEntities::decode(message.payload.as_slice())?;
                            let previous_events = events.len();
                            let previous_writes = written.len();
                            state.observe_inner(
                                &msg,
                                tick,
                                frame_ordinal,
                                frame.cmd,
                                entity_id,
                                from_tick,
                                to_tick,
                                only_fields,
                                &mut written,
                                &mut events,
                                true,
                                None,
                                None,
                                track_values,
                                only_resource_handles,
                            )?;
                            if include_pose_baselines && tick >= from_tick && tick <= to_tick {
                                pose_baseline::prepend_create_baselines(&state, &events[previous_events..],
                                    entity_id, tick, previous_writes, &mut written)?;
                            }
                            collect_body_yaw_creates(
                                &state,
                                &events[previous_events..],
                                entity_id,
                                tick,
                                &mut body_yaw_creates,
                            )?;
                        }
                    }
                }
            }
            CMD_SIGNON_PACKET | CMD_PACKET => {
                let packet = CDemoPacket::decode(payload(demo, frame)?.as_slice())?;
                for message in read_messages(packet.data())? {
                    if message.msg_type == 40 {
                        if let Some(si_frames) = collect_server_info_frames.as_deref_mut() {
                            si_frames.insert(frame.index);
                        }
                    }
                    if message.msg_type == 55 {
                        let msg = CsvcMsgPacketEntities::decode(message.payload.as_slice())?;
                        let previous_events = events.len();
                        let previous_writes = written.len();
                        let ord_ref = if collect_ordinary_lifecycle.is_some() {
                            ordered_buf.clear();
                            Some(&mut ordered_buf)
                        } else {
                            None
                        };
                        state.observe_inner(
                            &msg,
                            tick,
                            frame_ordinal,
                            frame.cmd,
                            entity_id,
                            from_tick,
                            to_tick,
                            only_fields,
                            &mut written,
                            &mut events,
                            false,
                            None,
                            ord_ref,
                            track_values,
                            only_resource_handles,
                        )?;
                        if let Some(ord_set) = collect_ordinary_lifecycle.as_deref_mut() {
                            for row in ordered_buf.drain(..) {
                                ord_set.insert((row.entity, tick));
                            }
                        }
                        if include_pose_baselines && tick >= from_tick && tick <= to_tick {
                            pose_baseline::prepend_create_baselines(&state, &events[previous_events..],
                                entity_id, tick, previous_writes, &mut written)?;
                        }
                        collect_body_yaw_creates(
                            &state,
                            &events[previous_events..],
                            entity_id,
                            tick,
                            &mut body_yaw_creates,
                        )?;
                    }
                }
            }
            _ => {}
        }
    }
    Ok((written, events, body_yaw_creates))
}

fn collect_body_yaw_creates(
    state: &State<'_>,
    events: &[EntityEvent],
    entity_id: i32,
    tick: i32,
    output: &mut Vec<BodyYawCreate>,
) -> Result<()> {
    for event in events {
        if event.entity != entity_id || event.kind != "create" {
            continue;
        }
        let baseline = state.baseline(entity_id, event.class_id)?;
        let value = baseline
            .map(|data| {
                let serializer = &state.classes[event.class_id as usize].serializer;
                baseline_body_yaw(data, serializer, state.qf, state.huf)
            })
            .transpose()?
            .flatten();
        output.push(BodyYawCreate { tick, value });
    }
    Ok(())
}

fn baseline_body_yaw(
    baseline: &[u8],
    serializer: &Serializer,
    qf: &QfMapper,
    huf: &[(u8, u8)],
) -> Result<Option<f32>> {
    let mut reader = Bitreader::new(baseline);
    for path in paths(&mut reader, huf)? {
        let field = find_field(&path, serializer)?;
        let value = reader.decode(&get_decoder_from_field(field)?, qf)?;
        if field_name(field).ends_with(".CBodyComponentBaseAnimGraph.m_angRotation") {
            return Ok(match value {
                Variant::VecXYZ(angles) => Some(angles[1]),
                _ => None,
            });
        }
    }
    Ok(None)
}

/// The pawn fields a discharge writes, as the census on a real shot found them.
///
/// Not a guess at the schema: every name here was observed being written on the tick a player
/// fired and on no quiet tick around it. Only `m_SerializePoseRecipeAG2Dynamic` is deliberately
/// absent, because it carries the whole body's animation as opaque bytes and dropping it would
/// freeze the player rather than stop them firing.
pub const SHOT_PAWN_FIELDS: [&str; 12] = [
    // Playback of an earlier build showed an automatic burst collapsing to a single fire
    // animation rather than none, which says the animation is driven by networked state and not
    // only by the pose payload. This is the weapon services' own timing channel and the most
    // likely remaining trigger; it is an array under `CCSPlayer_WeaponServices` rather than part
    // of the whole-body pose, so dropping it should not freeze the player.
    "CCSPlayerPawn.CCSPlayer_WeaponServices.m_networkAnimTiming",
    "CCSPlayerPawn.m_iShotsFired",
    "CCSPlayerPawn.CCSPlayer_CameraServices.m_vecCsViewPunchAngle",
    "CCSPlayerPawn.CCSPlayer_CameraServices.m_nCsViewPunchAngleTick",
    "CCSPlayerPawn.CCSPlayer_CameraServices.m_flCsViewPunchAngleTickRatio",
    "CCSPlayerPawn.CCSPlayer_AimPunchServices.m_predictableBaseAngle",
    "CCSPlayerPawn.CCSPlayer_AimPunchServices.m_predictableBaseAngleVel",
    "CCSPlayerPawn.CCSPlayer_AimPunchServices.m_predictableBaseTick",
    "CCSPlayerPawn.CCSPlayer_AimPunchServices.m_predictableBaseTickInterpAmount",
    "CCSPlayerPawn.CCSPlayer_WeaponServices.m_bBlockInspectUntilNextGraphUpdate",
    // Hits landed, counted on the shooter rather than on whoever was hit — which is why dropping
    // it from the victim's fields missed it entirely. The client watches this to decide it landed
    // a bullet, and draws the blood and the spark from that: those two effects survive removing
    // every particle the demo sends, because the demo never sends them.
    "CCSPlayerPawn.CCSPlayer_BulletServices.m_totalHitsOnServer",
    "CCSPlayerPawn.m_bRagdollDamageHeadshot",
];

/// One entity's contribution to a rewritten packet, kept so the result can be read back.
struct RewrittenEntity {
    id: i32,
    step: u32,
    command: u32,
    create: Option<(u32, u32, u32)>,
    pvs: Option<u32>,
    fields: Vec<(Vec<i32>, Bits)>,
    raw_fields: Option<Bits>,
}

/// Decode a rewritten entity stream and check it says what the editor meant it to say.
///
/// Byte identity is the wrong test here. `encode_paths` emits the three general field-path
/// opcodes, while the engine picks from forty specialised ones, so a faithful re-encoding of an
/// unedited packet is routinely a different — usually longer — byte string. What has to hold is
/// that reading the result back yields the same field paths, in the same order, carrying the same
/// value bits. That is checked on every packet, edited or not, because an encoder that is wrong
/// on an untouched packet is wrong on an edited one too.
fn reader_matches_bits(reader: &mut Bitreader, bits: &Bits) -> Result<bool> {
    if reader.bits_remaining().is_none_or(|rem| rem < bits.len) {
        return Ok(false);
    }
    let mut bit_idx = 0usize;
    while bit_idx < bits.len {
        let take = (bits.len - bit_idx).min(24);
        let byte_idx = bit_idx / 8;
        let expected = match take {
            1..=8 => u32::from(bits.bytes[byte_idx]),
            9..=16 => u32::from(bits.bytes[byte_idx]) | (u32::from(bits.bytes[byte_idx + 1]) << 8),
            17..=24 => {
                u32::from(bits.bytes[byte_idx])
                    | (u32::from(bits.bytes[byte_idx + 1]) << 8)
                    | (u32::from(bits.bytes[byte_idx + 2]) << 16)
            }
            _ => unreachable!(),
        };
        let mask = (1u32 << take) - 1;
        let actual = reader.read_nbits(take as u32)?;
        if actual != (expected & mask) {
            return Ok(false);
        }
        bit_idx += take;
    }
    Ok(true)
}

fn verify_rebuilt(
    rebuilt: &[u8],
    entries: &[RewrittenEntity],
    class_bits: u32,
    huf: &[(u8, u8)],
) -> Result<bool> {
    let mut reader = Bitreader::new(rebuilt);
    let mut paths_buf = Vec::new();
    for entry in entries {
        if reader.read_u_bit_var()? != entry.step {
            return Ok(false);
        }
        if reader.read_nbits(2)? != entry.command {
            return Ok(false);
        }
        if entry.command & 1 != 0 {
            continue;
        }
        if let Some((class, serial, unknown)) = entry.create {
            if reader.read_nbits(class_bits)? != class
                || reader.read_nbits(17)? != serial
                || reader.read_varint()? != unknown
            {
                return Ok(false);
            }
        }
        if let Some(pvs) = entry.pvs {
            if reader.read_nbits(2)? != pvs {
                return Ok(false);
            }
        }
        if let Some(raw) = &entry.raw_fields {
            if !reader_matches_bits(&mut reader, raw)? {
                return Ok(false);
            }
            continue;
        }
        paths_into(&mut reader, huf, &mut paths_buf)?;
        if paths_buf.len() != entry.fields.len() {
            return Ok(false);
        }
        for (fp, (key, bits)) in paths_buf.iter().zip(&entry.fields) {
            if &fp.path[..=fp.last] != key.as_slice() {
                return Ok(false);
            }
            if !reader_matches_bits(&mut reader, bits)? {
                return Ok(false);
            }
        }
    }
    Ok(true)
}

/// The weapon fields a discharge writes, from the census of the weapon entity a shot names.
///
/// Written without a class prefix on purpose: the schema names these per weapon class
/// (`CWeaponHKP2000.m_iClip1`, `CAK47.m_iClip1`), so a prefixed list would silently stop matching
/// the moment the player picked up something else.
pub const SHOT_WEAPON_FIELDS: [&str; 11] = [
    // The weapon carries no pose recipe of its own — a census of a MAC-10 while it was being fired
    // shows only a transform under its CBodyComponentBaseAnimGraph — so its attack animation is
    // driven entirely by these two fields. The timestamp advances once per shot and retriggers the
    // animation, which was already dropped; the state is what moves the weapon from idle into
    // firing, and it is written once at the start of a burst rather than per shot. Dropping only
    // the timestamp therefore removed every repeat but left the first animation of each burst,
    // which is exactly the single shot seen during playback. Both have to go.
    "m_iWeaponGameplayAnimState",
    "m_iClip1",
    "m_fLastShotTime",
    "m_flRecoilIndex",
    "m_fAccuracyPenalty",
    "m_nNextPrimaryAttackTick",
    "m_flNextPrimaryAttackTickRatio",
    "m_nNextSecondaryAttackTick",
    "m_flNextSecondaryAttackTickRatio",
    "m_flWeaponGameplayAnimStateTimestamp",
    "m_flWatTickOffset",
];

/// The magazine's arithmetic across a suppression.
///
/// Every other suppressed weapon field is state that decays or is overwritten — an accuracy
/// penalty, a next-attack tick — and simply holding it is right. `m_iClip1` is the one that
/// carries arithmetic: a shot that did not happen leaves the magazine one round richer for the
/// rest of that magazine's life, and the field is transmitted as an absolute count rather than as
/// a decrement. Dropping the writes alone would therefore be wrong twice over — a reload inside
/// the window would be swallowed with them, and the first shot after the window would snap the
/// count back down to what was really there.
///
/// So the credit is tracked, and later counts are rewritten to carry it. Rewriting needs no
/// encoder: a magazine only counts down between reloads, so the value wanted now is one this
/// field already held a few ticks ago, and its exact bits were recorded when it did. A value that
/// was never observed is left alone and counted, rather than guessed at.
#[derive(Default)]
struct ClipCredit {
    /// Rounds owed back to this magazine.
    credit: i64,
    /// The last count the source transmitted, which is what distinguishes a shot from a reload.
    last_source: Option<i64>,
    /// Exact encodings this field has been seen carrying, keyed by the value they encode.
    seen: BTreeMap<i64, Bits>,
    /// Counts that had to be left as recorded because that value had never been observed.
    misses: usize,
}

/// Whether a field is the magazine count, whatever weapon class owns it.
/// What a weapon writes about itself when it is brought out.
///
/// Dropping the pawn's active-weapon handle stops a weapon being *selected*, but the weapon also
/// announces its own deploy, and a weapon that deploys is drawn whether or not anything points at
/// it. Skipping a switch cleanly means silencing both halves — otherwise the old gun stays in the
/// pawn's hand while the new one appears anyway, which is a worse picture than either.
pub const WEAPON_DEPLOY_FIELDS: [&str; 4] = [
    "m_iWeaponGameplayAnimState",
    "m_flWeaponGameplayAnimStateTimestamp",
    "m_nDeployTick",
    "m_flWatTickOffset",
];

/// Whether a field is the pawn's active weapon handle.
fn is_active_weapon_field(field: &Field) -> bool {
    let full = field_name(field);
    full.rsplit('.').next().unwrap_or(full.as_str()) == "m_hActiveWeapon"
}

/// The value `m_iWeaponGameplayAnimState` carries while a weapon is being fired.
///
/// The same field also carries holstering and deploying, so dropping it wholesale stops a weapon
/// ever leaving the hand — which shows up as the old gun still drawn while the next one appears.
/// Only the firing value is ours to remove.
const WEAPON_STATE_FIRING: i64 = 100;

fn is_weapon_state_field(field: &Field) -> bool {
    let full = field_name(field);
    full.rsplit('.').next().unwrap_or(full.as_str()) == "m_iWeaponGameplayAnimState"
}

fn is_clip_field(field: &Field) -> bool {
    let full = field_name(field);
    full.rsplit('.').next().unwrap_or(full.as_str()) == "m_iClip1"
}

fn as_integer(value: &Variant) -> Option<i64> {
    match value {
        Variant::U32(v) => Some(i64::from(*v)),
        Variant::I32(v) => Some(i64::from(*v)),
        Variant::U64(v) => Some(*v as i64),
        _ => None,
    }
}

/// What to do with one magazine count.
enum ClipAction {
    /// Pass the recorded bits through unchanged.
    Keep,
    /// Drop the write; the client keeps the fuller magazine it already has.
    Drop,
    /// Write a different count, using bits this field was seen carrying earlier.
    Rewrite(Bits),
}

impl ClipCredit {
    fn decide(&mut self, value: i64, bits: &Bits, suppressing: bool) -> ClipAction {
        self.seen.entry(value).or_insert_with(|| bits.clone());
        let previous = self.last_source.replace(value);

        // A count that went up is a reload or a pickup: the magazine is authoritative again and
        // owes nothing. This is what keeps a reload inside the suppressed window visible.
        if previous.is_some_and(|last| value > last) {
            self.credit = 0;
            return ClipAction::Keep;
        }

        if suppressing {
            self.credit += 1;
            return ClipAction::Drop;
        }

        if self.credit == 0 {
            return ClipAction::Keep;
        }

        match self.seen.get(&(value + self.credit)) {
            Some(bits) => ClipAction::Rewrite(bits.clone()),
            None => {
                self.misses += 1;
                ClipAction::Keep
            }
        }
    }
}

/// The reaction a hit writes on the player who took it.
///
/// Measured the same way as the shooter's fields — every field the victim's pawn wrote on a
/// `player_hurt` tick — and deliberately excluding health and armour, which are the damage itself
/// rather than the reaction to it. Suppressing these asks a narrow question: does the visible
/// flinch come from networked state, or from the animation payload that also moves on that tick?
pub const HIT_REACTION_FIELDS: [&str; 9] = [
    "m_flFlinchStack",
    "m_flTimeOfLastInjury",
    "m_nForceBone",
    "m_unpredictableBaseAngle",
    "m_unpredictableBaseTick",
    // The blood mist and the impact spark are drawn by the client, not sent by the demo: every
    // particle create can be removed and they still appear. This counter is what the client
    // watches — it ticks up once per bullet that landed — along with the bone and force describing
    // where. Health and armour are deliberately not here: the wound stays, only its decoration
    // goes, so the round still ends the way it was recorded.
    "m_totalHitsOnServer",
    "m_nRagdollDamageBone",
    "m_vRagdollDamageForce",
    "m_szRagdollDamageWeaponName",
];

/// The animation payload, withheld only on the ticks a discharge lands.
///
/// These carry the graph's own state as opaque bytes, so they cannot be edited — only withheld.
/// Withholding all of them for a single tick crashed CS2 (POSE_DECODE_PLAN §9), which pointed at
/// element zero: it is a per-tick counter, and a gap in it is evidently not something the client
/// will accept. So element zero is exempted by [`KEEPS_FIRST_ELEMENT`] and only the parameters
/// are withheld — the sequence keeps advancing while the values hold for one tick.
#[allow(dead_code)]
pub const SHOT_TICK_POSE_FIELDS: [&str; 3] = [
    "m_SerializePoseRecipeAG2Dynamic",
    "m_nSerializePoseRecipeAG2ActiveSlot",
    "m_topology",
];

/// Fields whose element zero is never withheld, because it is a sequence counter rather than data.
pub const KEEPS_FIRST_ELEMENT: [&str; 1] = ["m_SerializePoseRecipeAG2Dynamic"];

/// Which entity fields to stop transmitting, and when.
///
/// Several entities at once, because one shot is written to two of them: the shooter's pawn holds
/// the counter and the punch, and the weapon it names holds the magazine and the fire timing.
#[derive(Clone, Default)]
pub struct EntityEdit {
    /// Entity index to the fields to drop on it. A name matches either the field's full schema
    /// name or its bare name after the class prefix.
    pub targets: BTreeMap<i32, Vec<String>>,
    /// Resource IDs for player models moved between game builds.
    pub model_remap: BTreeMap<u64, u64>,
    /// Record explicit model writes by resource and exact entity generation.
    pub audit_model_generations: bool,
    /// Model-guarded remaps of explicitly transmitted pawn mesh-group masks.
    pub pawn_mesh_group_remaps: Vec<PawnMeshGroupRemap>,
    /// Experimental AG2 recipe sent on a pawn's create update, after its empty baseline.
    pub pose_seed: Option<RestorePoseSeed>,
    /// Diagnostic 14184 HUD pilot: copy one pawn's packet controller handle
    /// into the newly appended default-controller field on create updates.
    pub default_controller_seed: Option<DefaultControllerSeed>,
    /// Diagnostic 14184 HUD timing vector seeded at one verified weapon switch.
    pub weapon_timing_seed: Option<WeaponTimingSeed>,
    /// Diagnostic-only, exact-lifetime AK gameplay-state write.
    pub hud_weapon_state_seed: Option<HudWeaponStateSeed>,
    /// Caller-supplied scalar writes at exact ticks and entity lifetimes.
    pub scheduled_writes: Vec<ScheduledFieldWrite>,
    /// Optional per-write flag (	rue = create-only, alse = delta/synthetic ordinary write)
    /// when combining create and ordinary scheduled writes into a single pass.
    pub scheduled_write_is_create: Vec<bool>,
    /// Read-only decoded snapshots of selected entity fields at exact lifetimes.
    pub audit_entity_fields: Vec<EntityFieldAuditQuery>,
    /// Explicit opt-in for placing scheduled writes inside matching create entries.
    /// Missing entities are still never created from a schedule.
    pub allow_scheduled_create_writes: bool,
    /// Explicitly replace an already transmitted delta leaf at the exact
    /// scheduled class/serial/path. Default callers still refuse overlap.
    pub replace_scheduled_delta_writes: bool,
    /// Apply scheduled rows only to matching existing create entries, never to
    /// same-tick deltas or synthetic update entries. Used for create-boundary repairs.
    pub create_only_scheduled_writes: bool,
    pub from_tick: i32,
    pub to_tick: i32,
    /// Fields dropped only on the exact ticks a discharge happened, keyed by entity.
    ///
    /// The animation payload is rewritten every tick, so holding it across a whole window would
    /// leave the player stuck in one pose. Skipping it for the single tick a discharge lands on
    /// costs about sixteen milliseconds of held pose and the next tick resumes normally — while
    /// the state that tick was carrying never reaches the client at all.
    pub pulse_targets: BTreeMap<i32, Vec<String>>,
    /// The ticks `pulse_targets` applies on.
    pub pulse_ticks: BTreeSet<i32>,
    /// Entities whose weapon attack overlay should be held still.
    ///
    /// The firing animation is not a clip that can be dropped: it is a permanent overlay whose
    /// playback time restarts on each trigger pull. Freezing it means writing the time back to
    /// what it already was, so the overlay simply keeps playing out instead of starting again.
    /// Nothing is withheld and no length changes anywhere, which matters — withholding payload
    /// bytes crashed the client twice.
    pub freeze_overlay: BTreeSet<i32>,
    /// Stickers to put on a weapon, per weapon entity: `(slot, sticker id)`.
    ///
    /// A weapon's econ attributes are a networked list whose length is itself a field, so slots
    /// beyond the four the game offers are a matter of writing a longer list.
    ///
    /// Slot zero begins at attribute definition **113** and each slot takes four: id, wear, scale
    /// and rotation. Definition 80 is *not* a sticker — it is the StatTrak kill counter, which is
    /// what a MAC-10 carrying 1507 of them was really saying.
    pub add_stickers: BTreeMap<i32, Vec<(u32, u32)>>,
    /// Repaint a weapon, per weapon entity: the paint kit to give it.
    ///
    /// The kit is the first econ attribute on the item, alongside its seed and wear. Unlike the
    /// item definition — which crashed the client, because the attributes beside it then described
    /// an item that cannot exist — a different kit on the same knife is an ordinary combination.
    pub swap_paint: BTreeMap<i32, f32>,
    /// Weapon entities a player should never be seen switching to.
    ///
    /// The active weapon is a handle on the pawn, and it is delta encoded like anything else: drop
    /// the write that selects a weapon and the client simply keeps holding the previous one until
    /// the next switch it is told about. So a switch is removed by omission, with no need to
    /// invent a handle for something else — which matters, because there is no value encoder here.
    ///
    /// The weapon entity itself is left in the world. Nothing draws it while it is not in anyone's
    /// hands, and removing it would mean unpicking every reference the demo makes to it.
    pub skip_weapons: BTreeSet<i32>,
    /// Turn one player's view steadily, at this many degrees per tick.
    ///
    /// Nothing validates a look direction against anything else, which is what makes this reachable
    /// where a model swap was not: angles have no consistency partner to contradict.
    pub spin: Option<(i32, f32)>,
    /// Pitch to hold the view at while it turns. Level by default.
    pub spin_pitch: Option<f32>,
    /// Hold the aim task's two values at fixed settings, as a fraction of their usable range.
    ///
    /// Sweeping the raw field across its full sixteen bits crashed the client about half a minute
    /// into playback — the load survives, the edited ticks do not. In a recording the field only
    /// ever spans roughly 676 to 58020, and those bounds are evidently not decoration: the
    /// animation system will not accept an aim it considers unreachable. So a setting is given as
    /// -1..1 and mapped inside the observed range rather than written raw.
    pub aim_hold: Option<(i32, f32, f32)>,
    /// Nudge the aim task's two values away from what was recorded, rather than replacing them.
    ///
    /// Holding the field at a constant contorts the model: in a recording it moves every tick, and
    /// a rig asked to solve toward one fixed offset for a whole round does not stay well behaved —
    /// pinned at the recorded maximum the body collapses, and past the recorded range the client
    /// crashes outright. Shifting the value it already had keeps the motion underneath intact.
    pub aim_offset: Option<(i32, f32, f32)>,
    /// Set the aim task's three eight bit weights, per entity. `None` leaves one as recorded.
    ///
    /// They are not continuous: in a recording the first sits at 255 almost always and the other
    /// two at 0, which is the shape of chain links being switched in rather than dialled. If one
    /// of the idle two is the neck's share of the turn, enabling it is what moves the head — and
    /// unlike the angles, both 0 and 255 are values the recording already visits, so it is inside
    /// the range the solver has been shown to accept.
    pub aim_weights: Option<(i32, [Option<u32>; 3])>,
    /// Which of the aim task's five routines runs, per entity.
    ///
    /// The three bit field after the weights is a mode selector, not a magnitude: the execute
    /// function dispatches on it to one of five different solves. A recording sits on mode 2
    /// almost always, so the others are whole behaviours this player never exercised — which makes
    /// this the most direct control over *how* the aim is applied rather than how far.
    pub aim_mode: Option<(i32, u32)>,
    /// Sweep one of the aim task's two values across its range, to learn what it steers.
    ///
    /// Both are angle-shaped and both move in a recording, but correlating them against the eye
    /// angles gave weak coefficients, so they are an offset relative to something rather than an
    /// absolute direction. Ramping one while holding the other neutral shows which axis it drives
    /// and how far, which is cheaper than guessing at a mapping.
    pub aim_sweep: Option<(i32, u8)>,
    /// Clips to substitute in the pose recipe, per entity: the clip played becomes the clip
    /// mapped to it.
    ///
    /// This is how a weapon swap gets the hands right. The pose is recorded, so a player handed a
    /// different weapon keeps the old grip — unless the sampler clips themselves are changed. It
    /// only works where both weapons build the same task list: a clip index can be rewritten in
    /// place, but there is no way to add a sampler that is not there, which is why a knife cannot
    /// be turned into a rifle this way.
    pub swap_clips: BTreeMap<i32, BTreeMap<u32, u32>>,
    /// Per entity: a clip to append to the recipe, the blend weight it comes in at, and the bone
    /// mask to confine it to, if any. Unlike every other pose edit this adds tasks rather than
    /// changing values, so it is the one that needs the topology rewritten.
    pub append_clip: BTreeMap<i32, (u32, u32, Option<u32>)>,
    /// The attack overlay clip to hold still, per entity.
    ///
    /// Rewriting only the tick an overlay restarts does not stop it: the next update carries the
    /// animation playing on from where it restarted, so the restart is merely moved. The clip is
    /// therefore pinned to its end for as long as the player is firing.
    pub overlay_clip: BTreeMap<i32, BTreeSet<u32>>,
    /// Entity class IDs whose creates/updates/deletes should be stripped from `svc_PacketEntities`.
    pub drop_class_ids: ahash::AHashSet<u32>,
    /// Ticks on which `drop_class_ids` entities appear in `svc_PacketEntities`.
    pub drop_class_ticks: ahash::AHashSet<i32>,
    /// Skip per-packet `verify_rebuilt` Huffman readback when the caller runs end-to-end verification.
    pub skip_verify_rebuilt: bool,
}

impl EntityEdit {
    pub(crate) fn is_pure_scheduled_writes(&self) -> bool {
        let Self {
            targets,
            model_remap,
            audit_model_generations,
            pawn_mesh_group_remaps,
            pose_seed,
            default_controller_seed,
            weapon_timing_seed,
            hud_weapon_state_seed,
            scheduled_writes: _,
            scheduled_write_is_create: _,
            audit_entity_fields,
            allow_scheduled_create_writes: _,
            replace_scheduled_delta_writes: _,
            create_only_scheduled_writes: _,
            from_tick: _,
            to_tick: _,
            pulse_targets,
            pulse_ticks,
            freeze_overlay,
            add_stickers,
            swap_paint,
            skip_weapons,
            spin,
            spin_pitch,
            aim_hold,
            aim_offset,
            aim_weights,
            aim_mode,
            aim_sweep,
            swap_clips,
            append_clip,
            overlay_clip,
            drop_class_ids: _,
            drop_class_ticks: _,
            skip_verify_rebuilt: _,
        } = self;
        targets.is_empty()
            && model_remap.is_empty()
            && !*audit_model_generations
            && pawn_mesh_group_remaps.is_empty()
            && pose_seed.is_none()
            && default_controller_seed.is_none()
            && weapon_timing_seed.is_none()
            && hud_weapon_state_seed.is_none()
            && audit_entity_fields.is_empty()
            && pulse_targets.is_empty()
            && pulse_ticks.is_empty()
            && freeze_overlay.is_empty()
            && add_stickers.is_empty()
            && swap_paint.is_empty()
            && skip_weapons.is_empty()
            && spin.is_none()
            && spin_pitch.is_none()
            && aim_hold.is_none()
            && aim_offset.is_none()
            && aim_weights.is_none()
            && aim_mode.is_none()
            && aim_sweep.is_none()
            && swap_clips.is_empty()
            && append_clip.is_empty()
            && overlay_clip.is_empty()
    }

    fn is_read_only_audit(&self) -> bool {
        let Self {
            targets,
            model_remap,
            audit_model_generations,
            pawn_mesh_group_remaps,
            pose_seed,
            default_controller_seed,
            weapon_timing_seed,
            hud_weapon_state_seed,
            scheduled_writes,
            scheduled_write_is_create: _,
            audit_entity_fields: _,
            allow_scheduled_create_writes: _,
            replace_scheduled_delta_writes: _,
            create_only_scheduled_writes: _,
            from_tick: _,
            to_tick: _,
            pulse_targets,
            pulse_ticks,
            freeze_overlay,
            add_stickers,
            swap_paint,
            skip_weapons,
            spin,
            spin_pitch,
            aim_hold,
            aim_offset,
            aim_weights,
            aim_mode,
            aim_sweep,
            swap_clips,
            append_clip,
            overlay_clip,
            drop_class_ids,
            drop_class_ticks,
            skip_verify_rebuilt: _,
        } = self;
        targets.is_empty()
            && model_remap.is_empty()
            && !*audit_model_generations
            && pawn_mesh_group_remaps.is_empty()
            && pose_seed.is_none()
            && default_controller_seed.is_none()
            && weapon_timing_seed.is_none()
            && hud_weapon_state_seed.is_none()
            && scheduled_writes.is_empty()
            && drop_class_ids.is_empty()
            && drop_class_ticks.is_empty()
            && pulse_targets.is_empty()
            && pulse_ticks.is_empty()
            && freeze_overlay.is_empty()
            && add_stickers.is_empty()
            && swap_paint.is_empty()
            && skip_weapons.is_empty()
            && spin.is_none()
            && spin_pitch.is_none()
            && aim_hold.is_none()
            && aim_offset.is_none()
            && aim_weights.is_none()
            && aim_mode.is_none()
            && aim_sweep.is_none()
            && swap_clips.is_empty()
            && append_clip.is_empty()
            && overlay_clip.is_empty()
    }
}

fn decode_stored_variant(bits: &Bits, decoder: &Decoder, qf: &QfMapper) -> Result<Variant> {
    let mut reader = Bitreader::new(&bits.bytes);
    let value = reader
        .decode(decoder, qf)
        .context("decode stored entity field")?;
    ensure!(
        bits.bytes.len() * 8 - reader.bits_remaining().context("stored field bit length")?
            == bits.len,
        "stored entity field did not consume its complete bit span"
    );
    Ok(value)
}

fn decode_stored_u64(bits: &Bits, decoder: &Decoder, qf: &QfMapper) -> Result<u64> {
    let value = decode_stored_variant(bits, decoder, qf)?;
    match value {
        Variant::U64(value) => Ok(value),
        _ => anyhow::bail!("stored model field is not an unsigned 64-bit resource handle"),
    }
}

fn model_handle_matches_guard(model_handle: Option<u64>, expected: u64) -> bool {
    model_handle == Some(expected)
}

fn stored_entity_model_handle(
    entity: &Entity,
    path: &[i32],
    serializer: &Serializer,
    qf: &QfMapper,
) -> Result<Option<u64>> {
    let Some(bits) = entity.values.get(&SmallPath::from_slice(path)) else {
        return Ok(None);
    };
    let mut fp = generate_fp();
    fp.last = path
        .len()
        .checked_sub(1)
        .context("empty model guard path")?;
    fp.path[..path.len()].copy_from_slice(path);
    let field = find_field(&fp, serializer).context("resolve stored model guard field")?;
    ensure!(
        field_name(field).rsplit('.').next() == Some("m_hModel"),
        "stored model guard path does not name m_hModel"
    );
    decode_stored_u64(bits, &get_decoder_from_field(field)?, qf).map(Some)
}

/// A narrowly scoped mesh-group correction. The model guard is the decoded
/// unsigned resource handle in the specified field path; both it and the
/// current mask must match before the new mask is written.
#[derive(Clone, Debug, serde::Deserialize, serde::Serialize)]
#[serde(deny_unknown_fields)]
pub struct PawnMeshGroupRemap {
    pub entity_id: i32,
    #[serde(default)]
    pub serial: Option<u32>,
    pub class_name: String,
    pub model_field_path: Vec<i32>,
    pub model_handle: u64,
    pub mask_path: Vec<i32>,
    pub old_mask: u64,
    pub new_mask: u64,
    /// Optional semantic selection bits to carry from `old_mask` into `new_mask`.
    /// Only set bits whose meaning is confirmed for both models.
    #[serde(default)]
    pub preserve_mask_bits: u64,
}

#[derive(Clone)]
pub struct DefaultControllerSeed {
    pub entity_id: i32,
    pub class_id: u32,
    pub source_path: i32,
    pub target_path: i32,
    pub expected_handle: u32,
}

#[derive(Clone)]
pub struct WeaponTimingSeed {
    pub entity_id: i32,
    pub class_id: u32,
    pub service_path: i32,
    pub active_field: i32,
    pub timing_field: i32,
    pub switch_tick: i32,
    pub end_tick: i32,
    pub expected_handle: u32,
}

#[derive(Clone)]
pub struct HudWeaponStateSeed {
    pub entity_id: i32,
    pub class_id: u32,
    pub serial: u32,
    pub tick: i32,
    pub field_path: i32,
    pub value: u32,
}

/// One explicitly scheduled scalar write, guarded by the entity's class and serial lifetime.
#[derive(Clone, Debug)]
pub enum ScheduledScalar {
    /// Exact one-bit schema BooleanDecoder value; no numeric coercion.
    Bool(bool),
    U32(u32),
    U64(u64),
    I32(i32),
    F32(f32),
    /// Explicitly opt in to this field's schema-selected quantizer and error bound.
    /// Ordinary F32 writes continue to reject quantized schema decoders.
    QuantizedF32 { value: f32, max_abs_error: f32 },
    /// Exact wire ticks, with no seconds conversion; simulation-time decoder only.
    TimeTicks(u32),
    String(String),
    /// Explicit bytes for the schema's length-prefixed binary block decoder.
    BinaryBlock(Vec<u8>),
    /// Replace a byte vector's length and all elements in one schedule entry.
    ByteVector(Vec<u8>),
    /// Explicit three-component QAnglePres write checked against the real decoder.
    QAnglePres { angles: [f32; 3], max_abs_error: f32 },
    /// Created only by a baseline-aware donor sampler after schema compatibility checks.
    BorrowedBody(BorrowedBodyValue),
}

#[derive(Clone, Debug, serde::Serialize)]
pub struct QuantizedScalarEncodingAudit {
    pub mapper_index: u8,
    pub requested: f32,
    pub decoded: f32,
    pub absolute_error: f64,
    pub max_abs_error: f32,
    pub effective_low: f32,
    pub effective_high: f32,
    pub bit_count: u32,
    pub round_down: bool,
    pub round_up: bool,
    pub encode_zero: bool,
    pub wire_bits: String,
}

/// Preserve the existing floor-code rule for successful schedules. For exact
/// copies, invert the real decoder if f32 rounding puts a representable value
/// just below its original code. Never substitute quantize's float result for
/// decoder readback or increase the caller's error bound.
fn encode_scheduled_quantized_f32(
    value: f32,
    max_abs_error: f32,
    decoder: &Decoder,
    qf: &QfMapper,
) -> Result<(Bits, QuantizedScalarEncodingAudit)> {
    let Decoder::QuantalizedFloatDecoder(index) = decoder else {
        anyhow::bail!("scheduled QuantizedF32 does not match schema decoder {decoder:?}");
    };
    ensure!(value.is_finite(), "scheduled quantized value must be finite");
    ensure!(
        max_abs_error.is_finite() && max_abs_error >= 0.0,
        "scheduled quantized max_abs_error must be finite and nonnegative"
    );
    let quantizer = qf.map.get(&u32::from(*index))
        .context("scheduled schema quantizer is absent from QfMapper")?;
    let layout = quantizer.encoding_layout();
    ensure!(
        !layout.no_scale && (1..32).contains(&layout.bit_count)
            && layout.low.is_finite() && layout.high.is_finite() && layout.low < layout.high
            && layout.high_low_mul.is_finite() && layout.high_low_mul > 0.0,
        "scheduled quantized field has unsupported effective quantizer parameters"
    );
    ensure!(
        value >= layout.low && value <= layout.high,
        "scheduled quantized value {value} is outside effective range {}..{}",
        layout.low, layout.high
    );
    let mut writer = BitWriter::new();
    let mut special = false;
    // The decoder reads these predicates in exactly this order and returns at
    // the first true predicate; no later prefixes/code bits belong to that value.
    for (enabled, selected) in [
        (layout.round_down, value == layout.low),
        (layout.round_up, value == layout.high),
        (layout.encode_zero, value == 0.0),
    ] {
        if enabled {
            writer.write_nbits(u32::from(selected), 1);
            if selected {
                special = true;
                break;
            }
        }
    }
    if !special {
        let scaled = (value - layout.low) * layout.high_low_mul;
        ensure!(scaled.is_finite() && scaled >= 0.0, "invalid quantized floor-code operand");
        let max_code = (1u32 << layout.bit_count) - 1;
        let floor_code = scaled as u32;
        // At large widths max_code itself rounds upward as f32. Only the
        // exact-copy path may start at the last legal code and verify it.
        let code = if max_abs_error == 0.0 { floor_code.min(max_code) } else { floor_code };
        ensure!(code <= max_code, "quantized floor code exceeds schema width");
        writer.write_nbits(code, layout.bit_count);
    }
    let len = writer.bits_written();
    let mut bits = Bits { bytes: smallvec::SmallVec::from_vec(writer.finish()), len };
    let decode = |bits: &Bits| -> Result<f32> {
        let mut reader = Bitreader::new(&bits.bytes);
        let before = reader.bits_remaining().context("quantized readback bit length")?;
        let Variant::F32(decoded) = reader.decode(decoder, qf)? else {
            anyhow::bail!("quantized readback returned a non-float value");
        };
        let consumed = before - reader.bits_remaining().context("quantized readback remainder")?;
        ensure!(consumed == bits.len && decoded.is_finite(), "quantized readback length/value mismatch");
        Ok(decoded)
    };
    let mut decoded = decode(&bits)?;
    if max_abs_error == 0.0 && decoded != value && !special {
        let code_bits = |code: u32| {
            let mut writer = BitWriter::new();
            for enabled in [layout.round_down, layout.round_up, layout.encode_zero] {
                if enabled { writer.write_nbits(0, 1); }
            }
            writer.write_nbits(code, layout.bit_count);
            let len = writer.bits_written();
            Bits { bytes: smallvec::SmallVec::from_vec(writer.finish()), len }
        };
        // Decoder output is monotone for the checked positive finite range.
        // Search the full code domain: f32 rounding can span multiple codes
        // at high bit counts, so a guessed +/-1 repair is insufficient.
        let end = 1u64 << layout.bit_count;
        let (mut low, mut high) = (0u64, end);
        while low < high {
            let middle = low + (high - low) / 2;
            if decode(&code_bits(middle as u32))? < value {
                low = middle + 1;
            } else {
                high = middle;
            }
        }
        if low < end {
            let exact_bits = code_bits(low as u32);
            let exact_value = decode(&exact_bits)?;
            if exact_value.to_bits() == value.to_bits() {
                bits = exact_bits;
                decoded = exact_value;
            }
        }
    }
    let absolute_error = (f64::from(decoded) - f64::from(value)).abs();
    ensure!(
        absolute_error <= f64::from(max_abs_error),
        "quantized decoded error {absolute_error} exceeds requested max_abs_error {max_abs_error}"
    );
    let audit = QuantizedScalarEncodingAudit {
        mapper_index: *index, requested: value, decoded, absolute_error, max_abs_error,
        effective_low: layout.low, effective_high: layout.high, bit_count: layout.bit_count,
        round_down: layout.round_down, round_up: layout.round_up, encode_zero: layout.encode_zero,
        wire_bits: bits.wire_hex(),
    };
    Ok((bits, audit))
}

#[derive(Clone, Debug, serde::Serialize)]
pub struct ScheduledQuantizedEncodingAudit {
    pub tick: i32,
    pub entity_id: i32,
    pub class_id: u32,
    pub serial: u32,
    pub field_path: Vec<i32>,
    pub field_name: String,
    pub encoding: QuantizedScalarEncodingAudit,
}

/// Schema-only encoding preflight. This does not establish entity presence or
/// lifetime at the requested tick; applying uses the normal schedule guards.
pub fn inspect_scheduled_quantized_encodings(
    demo: &[u8], writes: &[ScheduledFieldWrite],
) -> Result<Vec<ScheduledQuantizedEncodingAudit>> {
    ensure!(!writes.is_empty(), "quantized encoding request is empty");
    let idx = index::DemoIndex::build(demo)?;
    let schema = BoundaryBuilder::new(demo, &idx)?;
    let mut keys = BTreeSet::new();
    let mut audits = Vec::new();
    for write in writes {
        let ScheduledScalar::QuantizedF32 { value, max_abs_error } = &write.value else {
            anyhow::bail!("quantized preflight accepts only explicit QuantizedF32 requests");
        };
        ensure!((0..32768).contains(&write.entity_id) && write.serial < (1 << 17), "invalid requested entity/generation");
        ensure!(!write.field_path.is_empty() && write.field_path.len() <= 6
            && write.field_path.iter().all(|i| *i >= 0), "invalid quantized field path");
        ensure!(keys.insert((write.tick, write.entity_id, write.field_path.clone())), "duplicate quantized request cell");
        let class = schema.classes.get(write.class_id as usize).context("quantized requested class is absent")?;
        let mut fp = generate_fp();
        fp.path[..write.field_path.len()].copy_from_slice(&write.field_path);
        fp.last = write.field_path.len() - 1;
        let field = find_field(&fp, &class.serializer)?;
        ensure!(matches!(field, Field::Value(_)), "quantized request is not a scalar field");
        let decoder = get_decoder_from_field(field)?;
        let (_, encoding) = encode_scheduled_quantized_f32(*value, *max_abs_error, &decoder, &schema.qf)?;
        audits.push(ScheduledQuantizedEncodingAudit {
            tick: write.tick, entity_id: write.entity_id, class_id: write.class_id,
            serial: write.serial, field_path: write.field_path.to_vec(), field_name: field_name(field), encoding,
        });
    }
    Ok(audits)
}

#[path = "boundary_scalar_encoding_audit.rs"]
mod scalar_encoding_audit;
pub use scalar_encoding_audit::{inspect_scheduled_scalar_encodings, ScheduledScalarEncodingAudit};

#[cfg(test)]
#[path = "boundary_quantized_scalar_tests.rs"]
mod quantized_scalar_tests;

fn encode_scheduled_bool(value: bool, decoder: &Decoder) -> Result<Bits> {
    ensure!(
        matches!(decoder, Decoder::BooleanDecoder),
        "scheduled Bool does not match schema decoder {decoder:?}"
    );
    Ok(Bits {
        bytes: smallvec::smallvec![u8::from(value)],
        len: 1,
    })
}

fn encode_scheduled_time_ticks(value: u32, decoder: &Decoder) -> Result<Bits> {
    ensure!(
        matches!(decoder, Decoder::FloatSimulationTimeDecoder),
        "scheduled TimeTicks does not match schema decoder {decoder:?}"
    );
    Ok(encode_varint(value))
}

fn encode_scheduled_u64(value: u64, decoder: &Decoder) -> Result<Bits> {
    ensure!(
        matches!(decoder, Decoder::Unsigned64Decoder),
        "scheduled U64 does not match schema decoder {decoder:?}"
    );
    Ok(encode_varint_u64(value))
}

// StringDecoder reads eight-bit UTF-8 bytes to the first NUL. The normal entity
// serializer writes these bits at their actual stream offset without alignment.
fn encode_scheduled_string(value: &str) -> Result<Bits> {
    ensure!(
        !value.as_bytes().contains(&0),
        "scheduled String contains an embedded NUL"
    );
    ensure!(
        value.len() <= 1024,
        "scheduled String exceeds 1024 UTF-8 bytes"
    );
    let mut bytes = smallvec::SmallVec::with_capacity(value.len() + 1);
    bytes.extend_from_slice(value.as_bytes());
    bytes.push(0);
    let len = bytes.len() * 8;
    Ok(Bits { bytes, len })
}

#[derive(Clone, Debug)]
pub struct ScheduledFieldWrite {
    pub tick: i32,
    pub entity_id: i32,
    pub class_id: u32,
    pub serial: u32,
    pub field_path: SmallPath,
    pub value: ScheduledScalar,
}

type ScheduledPacketField = (u32, u32, SmallPath, Bits, Option<usize>);

#[derive(Clone, Debug, serde::Deserialize, serde::Serialize)]
pub struct EntityFieldAuditQuery {
    pub tick: i32,
    pub entity_id: i32,
    pub class_id: u32,
    pub serial: u32,
    pub field_paths: Vec<Vec<i32>>,
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
pub struct AuditedEntityField {
    pub tick: i32,
    pub entity_id: i32,
    pub class_id: u32,
    pub serial: u32,
    pub field_path: Vec<i32>,
    pub field_name: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub schema_type: Option<String>,
    pub value: String,
}

fn field_schema_type_ref(field: &Field) -> Option<&str> {
    match field {
        Field::Value(value) => value.schema_type.as_deref(),
        _ => None,
    }
}

fn field_schema_type(field: &Field) -> Option<String> {
    field_schema_type_ref(field).map(str::to_owned)
}

/// Select resident audit targets from the state after a complete entity message.
/// Checking class and serial here prevents a deleted pawn/weapon or a reused
/// entity index from producing a stale snapshot.
fn matching_entity_field_audits<'a>(
    queries: &'a [EntityFieldAuditQuery],
    entities: &'a ahash::AHashMap<i32, Entity>,
    tick: i32,
    last_entity_message: bool,
) -> Vec<(&'a EntityFieldAuditQuery, &'a Entity)> {
    if !last_entity_message {
        return Vec::new();
    }
    queries
        .iter()
        .filter_map(|query| {
            if query.tick != tick {
                return None;
            }
            let entity = entities.get(&query.entity_id)?;
            (entity.class == query.class_id && entity.serial == query.serial)
                .then_some((query, entity))
        })
        .collect()
}

fn scheduled_create_copy_matches(
    scheduled: &ScheduledFieldWrite,
    tick: i32,
    entity: i32,
    class_id: u32,
    serial: u32,
) -> bool {
    scheduled.tick == tick
        && scheduled.entity_id == entity
        && scheduled.class_id == class_id
        && scheduled.serial == serial
}

fn scheduled_write_targets_entry(
    allow_create_writes: bool,
    create_only: bool,
    command: u32,
) -> bool {
    if create_only {
        command == 2
    } else {
        command == 0 || (allow_create_writes && command == 2)
    }
}

/// 24-byte AK vector observed on the current 14184 Phoenix control's simple
/// deploy segment. Only the first 32 ticks are calibrated; later state changes
/// have different clocks and must not be inferred from this function.
fn simple_ak_timing_vector(elapsed: u32) -> Result<[u8; 24]> {
    ensure!(
        elapsed < 32,
        "AK timing pilot exceeds calibrated 32-tick segment"
    );
    let now = ((elapsed + 1) * 1024) as u16;
    let prior = (elapsed * 1024) as u16;
    let mut data = [0u8; 24];
    data[7..11].copy_from_slice(&[1, 0xc7, 0, 0]);
    data[16..24].copy_from_slice(&[2, 0x17, 0, 0x80, 0x19, 0, 0, 0]);
    for offset in [1, 4, 14] {
        data[offset..offset + 2].copy_from_slice(&now.to_le_bytes());
    }
    data[11..13].copy_from_slice(&prior.to_le_bytes());
    Ok(data)
}

#[derive(Clone)]
pub struct RestorePoseSeed {
    pub entity_id: i32,
    pub class_id: u32,
    /// Optional exact entity lifetime guard for bounded donor replacement.
    pub serial: Option<u32>,
    pub body_path: i32,
    pub slots_field: i32,
    pub active_slot_field: i32,
    pub dynamic_field: i32,
    pub version_field: i32,
    pub context_field: i32,
    pub topology: Vec<u8>,
    pub dynamic: Vec<u8>,
    pub emit_shape: bool,
    pub emit_topology: bool,
    pub emit_version: bool,
    pub emit_context: bool,
    /// Preserve an existing current-build entity's creation recipe in values-only trials.
    pub seed_on_create: bool,
    pub recipe_version: u32,
    pub context_iteration: u32,
    /// For current AG2 payloads, write the target demo's server tick into bytes 0..4.
    pub dynamic_tick_offset: Option<i32>,
    /// Refresh the dynamic recipe on delta updates as well as entity creation.
    pub refresh_dynamic_on_update: bool,
    /// Optional inclusive demo-tick window for refreshes; create seeds are unaffected.
    pub refresh_window: Option<(i32, i32)>,
    /// For sparse donor schedules, refresh only ticks with an explicit payload.
    pub donor_ticks_only: bool,
    /// Experimental sampler-time advance during a bounded delta refresh.
    /// (time bit offset, base demo tick, units per tick)
    pub sampler_advance: Option<(u32, i32, u32)>,
    /// Per-tick AG2 payloads sampled from a same-build donor recipe stream.
    pub donor_dynamic_by_tick: BTreeMap<i32, Vec<u8>>,
    /// Fixed slot pool and active-slot selection from a current-build donor.
    pub donor_topologies: Vec<Vec<u8>>,
    pub donor_slot_by_tick: BTreeMap<i32, u32>,
    /// Prefix of an already-authored slot pool. Verify it on every create and
    /// append only the later slots, preserving all existing slot indices.
    pub preserved_slot_topologies: Vec<Vec<u8>>,
    /// Slot-stream mode: the donor's full slot table at each tick where it changes. When
    /// non-empty, the seed acts only on scheduled donor ticks, writes only changed slots on
    /// updates and the whole table on creates, reproducing a same-build slot pool that the
    /// server reassigns over time.
    pub donor_slot_tables: BTreeMap<i32, Vec<Vec<u8>>>,
    pub suppress_legacy_predicted: bool,
}

impl EntityEdit {
    pub fn for_model_remap(model_remap: BTreeMap<u64, u64>) -> Self {
        Self {
            model_remap,
            from_tick: i32::MIN,
            to_tick: i32::MAX,
            ..Self::default()
        }
    }
}

impl EntityEdit {
    fn drops(&self, entity: i32, field: &Field, tick: i32, key: &[i32]) -> bool {
        let full = field_name(field);
        let bare = full.rsplit('.').next().unwrap_or(full.as_str());
        let matches = |fields: &Vec<String>| {
            fields
                .iter()
                .any(|wanted| wanted == &full || wanted == bare)
        };
        if self.targets.get(&entity).is_some_and(matches) {
            return true;
        }
        if !self.pulse_ticks.contains(&tick)
            || !self.pulse_targets.get(&entity).is_some_and(matches)
        {
            return false;
        }

        // Element zero of the animation payload is a sequence counter, not a parameter. Holding
        // it back is what the client refused; holding back the rest leaves the sequence intact.
        !(KEEPS_FIRST_ELEMENT.contains(&bare) && key.last() == Some(&0))
    }
}

#[derive(Debug, Default)]
pub struct EntityEditStats {
    pub fields_dropped: usize,
    pub packets_rewritten: usize,
    pub models_rewritten: usize,
    /// Explicit pawn mesh masks corrected, keyed by pawn entity index.
    pub pawn_mesh_group_masks_rewritten: BTreeMap<i32, usize>,
    /// Explicit guarded mask fields seen, including masks already at target value.
    pub pawn_mesh_group_masks_matched: BTreeMap<i32, usize>,
    /// Nonzero model resources written by entity packets, including creates.
    pub packet_model_ids: BTreeMap<u64, usize>,
    /// Model resource, class, entity index, serial and explicit write count.
    pub packet_model_generations: BTreeMap<(u64, u32, i32, u32), usize>,
    pub audited_entity_fields: Vec<AuditedEntityField>,
    pub pose_seeds: usize,
    /// Distinct donor ticks actually applied to a matching pawn lifetime.
    pub donor_pose_ticks: BTreeSet<i32>,
    pub default_controller_seeds: usize,
    pub weapon_timing_ticks: usize,
    pub weapon_timing_fields: usize,
    pub hud_weapon_state_writes: usize,
    pub scheduled_writes: usize,
    pub checkpoints_crossed: usize,
    /// Packets whose re-encoded entity stream did not read back as the editor meant it.
    ///
    /// Every packet is checked, edited or not, because an encoder that is wrong on an untouched
    /// packet is wrong on an edited one too. A non-zero count means the output cannot be trusted.
    pub identity_failures: usize,
    pub identity_checks: usize,
    /// Attack overlay restarts held still.
    pub overlays_frozen: usize,
    /// Restarts that could not be held because a byte value had never been seen encoded.
    pub overlays_missed: usize,
    /// Aim values written.
    pub aim_written: usize,
    /// Paint kits rewritten, and stickers appended.
    pub paints_swapped: usize,
    pub stickers_added: usize,
    /// Payload byte values whose observed encoding is a plain varint, and those where it is not.
    ///
    /// Appending a task needs byte values the demo may never have carried, so the encoding has to
    /// be synthesised rather than copied from a sample. This counts the agreement between what the
    /// demo actually wrote and what `encode_varint` would write, which is the evidence for whether
    /// synthesising is safe.
    pub byte_encoding_varint: usize,
    pub byte_encoding_other: usize,
    pub append_written: usize,
    pub append_no_room: usize,
    /// Ticks skipped because a slot other than the pinned one was active.
    pub append_wrong_slot: usize,
    /// Slots handed back their original topology as the append moved off them.
    pub append_restored: usize,
    /// Field writes actually pushed into the update, as opposed to appends merely attempted.
    pub append_paths_emitted: usize,
    /// The furthest any recipe's payload reached, in bits — the measured occupancy of the buffer.
    pub append_worst_end: u32,
    /// View directions rewritten, and how many the editor was offered at all. A gap between the
    /// two means the field is reaching the output by a path this edit never sees.
    pub angles_rewritten: usize,
    pub angles_seen: usize,
    /// View directions added on ticks the recording had none.
    pub angles_injected: usize,
    /// Sampler clips substituted, and those that could not be reached.
    pub clips_swapped: usize,
    pub clips_missed: usize,
}

/// Removes entity field updates from a demo as it is walked forward, frame by frame.
///
/// Suppressing a field means omitting it from the update rather than writing a new value: entity
/// data is a delta against the previous tick, so a field the server stops mentioning keeps
/// whatever it last held on the client. That is why no value encoder is needed — every surviving
/// value is copied verbatim as bits, and only the field-path list is rebuilt around the gap.
///
/// Entity state is cumulative, so frames must be handed over in order from the start of the demo.
enum ScheduledWritesStore<'a> {
    Owned,
    Shared(&'a [ScheduledFieldWrite], &'a [bool]),
}

fn check_scheduled_replace_allowed(
    all_writes: &[ScheduledFieldWrite],
    all_is_create: &[bool],
    allow_create_default: bool,
    replace_delta_default: bool,
    write_idx: u32,
    command: u32,
    id: i32,
    tick: i32,
    path: &[i32],
) -> Result<()> {
    let idx = write_idx as usize;
    let allow_create = all_is_create
        .get(idx)
        .copied()
        .unwrap_or(allow_create_default);
    let replace_delta = all_is_create
        .get(idx)
        .map(|&is_c| !is_c)
        .unwrap_or(replace_delta_default);
    let borrowed_body_delta = command == 0
        && matches!(&all_writes[idx].value, ScheduledScalar::BorrowedBody(_));
    ensure!(
        (command == 2 && allow_create)
            || (command == 0 && replace_delta)
            || borrowed_body_delta,
        "scheduled field {:?} already appears in entity {id} update at tick {tick}",
        path
    );
    Ok(())
}

fn prune_small_vector_delta_from(
    fields: &mut Vec<(SmallPath, PureFieldBits)>,
    start: usize,
    vector: &[i32],
    len: usize,
) {
    let mut write_ptr = start;
    for read_ptr in start..fields.len() {
        if vector_child_in_bounds(fields[read_ptr].0.as_slice(), vector, len) {
            if write_ptr != read_ptr {
                fields.swap(write_ptr, read_ptr);
            }
            write_ptr += 1;
        }
    }
    fields.truncate(write_ptr);
}

enum PureFieldBits {
    Borrowed(usize, usize),
    Owned(Bits),
}

struct PureScheduledEntry {
    id: i32,
    step: u32,
    command: u32,
    create: Option<(u32, u32, u32)>,
    pvs: Option<u32>,
    fields_range: (usize, usize),
    raw_fields_span: Option<(usize, usize)>,
}

pub(crate) struct PacketEntitiesView<'a> {
    pub(crate) updated_entries: i32,
    pub(crate) legacy_is_delta: bool,
    pub(crate) has_pvs_vis_bits_deprecated: u32,
    pub(crate) entity_data: &'a [u8],
    pub(crate) serialized_entities: Option<&'a [u8]>,
    pub(crate) non_transmitted_none: bool,
}

impl<'a> PacketEntitiesView<'a> {
    pub(crate) fn from_prost(msg: &'a CsvcMsgPacketEntities) -> Self {
        Self {
            updated_entries: msg.updated_entries(),
            legacy_is_delta: msg.legacy_is_delta(),
            has_pvs_vis_bits_deprecated: msg.has_pvs_vis_bits_deprecated(),
            entity_data: msg.entity_data(),
            serialized_entities: msg.serialized_entities.as_deref(),
            non_transmitted_none: msg.non_transmitted_entities.is_none(),
        }
    }
}

pub(crate) struct RawPacketEntitiesWire<'a> {
    pub(crate) view: PacketEntitiesView<'a>,
    pub(crate) updated_entries_span: Option<(usize, usize)>,
    pub(crate) entity_data_span: Option<(usize, usize)>,
    pub(crate) serialized_entities_span: Option<(usize, usize)>,
}

pub(crate) fn parse_packet_entities_wire(payload: &[u8]) -> Option<RawPacketEntitiesWire<'_>> {
    use crate::upgrader::wire::read_varint;

    let mut pos = 0usize;
    let mut updated_entries: Option<i32> = None;
    let mut updated_entries_span: Option<(usize, usize)> = None;
    let mut legacy_is_delta: Option<bool> = None;
    let mut has_pvs: Option<u32> = None;
    let mut entity_data: Option<&[u8]> = None;
    let mut entity_data_span: Option<(usize, usize)> = None;
    let mut serialized_entities: Option<&[u8]> = None;
    let mut serialized_entities_span: Option<(usize, usize)> = None;
    let mut non_transmitted_none = true;

    while pos < payload.len() {
        let field_start = pos;
        let key = read_varint(payload, &mut pos).ok()?;
        let field = (key >> 3) as u32;
        if field == 0 {
            return None;
        }
        let wire_type = (key & 7) as u8;
        match wire_type {
            0 => {
                let v = read_varint(payload, &mut pos).ok()?;
                match field {
                    2 => {
                        if updated_entries.is_some() {
                            return None;
                        }
                        updated_entries = Some(i32::try_from(v).ok()?);
                        updated_entries_span = Some((field_start, pos));
                    }
                    3 => {
                        if legacy_is_delta.is_some() {
                            return None;
                        }
                        legacy_is_delta = Some(v != 0);
                    }
                    16 => {
                        if has_pvs.is_some() {
                            return None;
                        }
                        has_pvs = Some(u32::try_from(v).ok()?);
                    }
                    _ => {}
                }
            }
            1 => {
                pos = pos.checked_add(8)?;
                if pos > payload.len() {
                    return None;
                }
            }
            2 => {
                let len_offset = pos;
                let sz = usize::try_from(read_varint(payload, &mut pos).ok()?).ok()?;
                let end = pos.checked_add(sz)?;
                if end > payload.len() {
                    return None;
                }
                match field {
                    7 => {
                        if entity_data.is_some() {
                            return None;
                        }
                        entity_data = Some(&payload[pos..end]);
                        entity_data_span = Some((len_offset, end));
                    }
                    13 => {
                        if serialized_entities.is_some() {
                            return None;
                        }
                        serialized_entities = Some(&payload[pos..end]);
                        serialized_entities_span = Some((len_offset, end));
                    }
                    19 => {
                        non_transmitted_none = false;
                    }
                    _ => {}
                }
                pos = end;
            }
            5 => {
                pos = pos.checked_add(4)?;
                if pos > payload.len() {
                    return None;
                }
            }
            _ => return None,
        }
    }

    Some(RawPacketEntitiesWire {
        view: PacketEntitiesView {
            updated_entries: updated_entries.unwrap_or(0),
            legacy_is_delta: legacy_is_delta.unwrap_or(false),
            has_pvs_vis_bits_deprecated: has_pvs.unwrap_or(0),
            entity_data: entity_data.unwrap_or(&[]),
            serialized_entities,
            non_transmitted_none,
        },
        updated_entries_span,
        entity_data_span,
        serialized_entities_span,
    })
}

fn splice_packet_entities_wire_into(
    payload: &[u8],
    wire: &RawPacketEntitiesWire<'_>,
    new_updated_entries: i32,
    new_entity_data: &[u8],
    new_serialized_entities: Option<&[u8]>,
    out: &mut Vec<u8>,
) -> Option<()> {
    #[derive(Clone, Copy)]
    enum PatchKind {
        UpdatedEntries,
        EntityData,
        SerializedEntities,
    }
    let ue_span = wire.updated_entries_span?;
    let ed_span = wire.entity_data_span?;
    let mut patches = [(0usize, 0usize, PatchKind::UpdatedEntries); 3];
    let mut patch_len = 2usize;
    patches[0] = (ue_span.0, ue_span.1, PatchKind::UpdatedEntries);
    patches[1] = (ed_span.0, ed_span.1, PatchKind::EntityData);
    if new_serialized_entities.is_some() {
        let se_span = wire.serialized_entities_span?;
        patches[2] = (se_span.0, se_span.1, PatchKind::SerializedEntities);
        patch_len = 3;
    }
    patches[..patch_len].sort_unstable_by_key(|p| p.0);

    let old_ed = ed_span.1 - ed_span.0;
    let old_se = if new_serialized_entities.is_some() {
        wire.serialized_entities_span.map_or(0, |(a, b)| b - a)
    } else {
        0
    };
    let se_len = new_serialized_entities.map_or(0, |s| s.len() + 10);
    let cap = payload
        .len()
        .saturating_sub(old_ed + old_se)
        + new_entity_data.len()
        + se_len
        + 24;
    out.clear();
    out.reserve(cap);
    let mut cursor = 0usize;
    for &(start, end, kind) in &patches[..patch_len] {
        out.extend_from_slice(&payload[cursor..start]);
        match kind {
            PatchKind::UpdatedEntries => {
                out.push((2u8 << 3) | 0);
                prost::encoding::encode_varint(u64::try_from(new_updated_entries).ok()?, out);
            }
            PatchKind::EntityData => {
                prost::encoding::encode_varint(new_entity_data.len() as u64, out);
                out.extend_from_slice(new_entity_data);
            }
            PatchKind::SerializedEntities => {
                let ser = new_serialized_entities?;
                prost::encoding::encode_varint(ser.len() as u64, out);
                out.extend_from_slice(ser);
            }
        }
        cursor = end;
    }
    out.extend_from_slice(&payload[cursor..]);
    Some(())
}

#[cfg(test)]
fn splice_packet_entities_wire(
    payload: &[u8],
    wire: &RawPacketEntitiesWire<'_>,
    new_updated_entries: i32,
    new_entity_data: &[u8],
    new_serialized_entities: Option<&[u8]>,
) -> Option<Vec<u8>> {
    let mut out = Vec::new();
    splice_packet_entities_wire_into(
        payload,
        wire,
        new_updated_entries,
        new_entity_data,
        new_serialized_entities,
        &mut out,
    )?;
    Some(out)
}

pub struct EntityEditor<'a> {
    state: State<'a>,
    edit: EntityEdit,
    /// Last explicitly written model handle for each entity/model field.
    model_handles: BTreeMap<(i32, Vec<i32>), u64>,
    /// Slot-stream mode: the slot table as last written for the seeded pawn.
    pose_slots_written: Option<Vec<Vec<u8>>>,
    scheduled_applied: Vec<bool>,
    scheduled_by_tick_entity: ScheduledWriteIndex,
    clips: BTreeMap<i32, ClipCredit>,
    /// The pose recipe as it stands for each entity whose overlay is being frozen.
    poses: BTreeMap<i32, crate::poserecipe::PoseTracker>,
    /// The topology as the *game* last sent it, per entity and slot.
    ///
    /// The tracker holds what the client will believe, which after an append is our modified
    /// version. Appending to that again each tick stacks two more tasks every tick until the count
    /// overflows its width. The append has to be computed from the recording's own recipe, so the
    /// original is kept separately and refreshed whenever the game sends a new one.
    append_base: BTreeMap<(i32, u32), Vec<u8>>,
    /// Every slot an entity's append has modified, so they can be handed back.
    ///
    /// A modified topology stays in the client until something replaces it. Without this the effect
    /// does not stop at the end of its window — measured at 17 units of pose difference thirty
    /// ticks past the last appended tick — and modified recipes pile up across slots, which is the
    /// state a long range eventually crashes in.
    append_touched: BTreeMap<i32, BTreeSet<u32>>,
    /// The one slot an entity's append is made against.
    ///
    /// A recipe is several topology slots sharing a single payload buffer, and the payload is only
    /// meaningful under whichever slot is active. Appending to whatever happens to be active leaves
    /// a modified topology behind in every slot it touched, and the first rotation back to one of
    /// them reads our two extra tasks against a payload that no longer describes them. Pinning to
    /// one slot makes the effect intermittent — it applies only while that slot is active — and
    /// makes it correct.
    append_slot: BTreeMap<i32, u32>,
    /// The field path the body's own rotation sits at.
    ///
    /// Third person shows the model, and the model is turned by this rather than by the view. In a
    /// recording its yaw is simply the eye yaw with the pitch flattened, which is why the body
    /// normally follows the head — and why spinning only the view leaves the body facing the way it
    /// really did.
    spin_body_path: Option<Vec<i32>>,
    /// The field path a view angle sits at, learned from the first one seen.
    ///
    /// Needed to *add* an angle on a tick that never had one. The demo only carries an update when
    /// the player actually turned, so a spin built by replacing existing writes stalls wherever
    /// they held still — up to two hundred ticks in one stretch here. Injecting fills those gaps.
    spin_path: Option<Vec<i32>>,
    /// Whether the packet being walked had a value replaced rather than removed.
    ///
    /// A packet used to be re-emitted only when it *lost* a field, so every edit that substitutes
    /// — a spun view angle, a swapped pose clip, a pinned overlay — was silently discarded unless
    /// that same packet happened to drop something too. The edits landed intermittently and looked
    /// like they were failing at random.
    substituted: bool,
    /// Bit patterns observed for each payload byte value.
    ///
    /// Writing a byte back needs its encoding, and there is no value encoder here. There does not
    /// need to be: every payload byte is the same field type, so a pattern seen for a value once
    /// is the pattern for that value anywhere. A value never yet observed is left alone rather
    /// than guessed at.
    byte_bits: BTreeMap<u8, Bits>,
    weapon_timing_previous: Option<Vec<u8>>,
    weapon_timing_switch_seen: bool,
    static_audit_ids: Option<BTreeSet<i32>>,
    pkt_entities_scratch: CsvcMsgPacketEntities,
    paths_buf: Vec<FieldPath>,
    scheduled_entity_buf: Vec<ScheduledPacketField>,
    scheduled_store: ScheduledWritesStore<'a>,
    pure_entries_buf: Vec<PureScheduledEntry>,
    pure_fields_arena: Vec<(SmallPath, PureFieldBits)>,
    pure_kept_buf: Vec<(SmallPath, PureFieldBits)>,
    pure_prune_buf: Vec<(SmallPath, usize)>,
    pure_synth_fields_buf: Vec<ScheduledPacketField>,
    rebuilt_buf: Vec<u8>,
    lengths_buf: Vec<u8>,
    decoder_cache: ahash::AHashMap<(u32, SmallPath), Decoder>,
    scheduled_field_cache:
        ahash::AHashMap<(u32, SmallPath), (&'a Field, Option<Decoder>, Option<Decoder>)>,
    pure_entity_meta: Vec<Option<(u32, u32)>>,
    pure_meta_synced: bool,
    state_entities_dirty_for_pure: bool,
    pub stats: EntityEditStats,
}

#[inline]
fn pure_meta_get(meta: &[Option<(u32, u32)>], id: i32) -> Option<(u32, u32)> {
    usize::try_from(id)
        .ok()
        .and_then(|idx| meta.get(idx).copied().flatten())
}

#[inline]
fn pure_meta_set(meta: &mut Vec<Option<(u32, u32)>>, id: i32, class: u32, serial: u32) {
    if let Ok(idx) = usize::try_from(id) {
        if idx >= meta.len() {
            meta.resize(idx + 1, None);
        }
        meta[idx] = Some((class, serial));
    }
}

#[inline]
fn pure_meta_remove(meta: &mut [Option<(u32, u32)>], id: i32) {
    if let Ok(idx) = usize::try_from(id) {
        if let Some(slot) = meta.get_mut(idx) {
            *slot = None;
        }
    }
}

/// One pose-relevant field seen while walking an entity update.
enum PoseWrite {
    Topology { slot: u32, blob: Vec<u8> },
    Byte { index: usize, value: u8 },
    Active { slot: u32 },
}

struct ScheduledWriteIndex {
    entries: Vec<(i32, u32)>,
    by_tick: ahash::AHashMap<i32, (usize, usize, usize)>,
    max_tick: Option<i32>,
}

impl ScheduledWriteIndex {
    fn build(writes: &[ScheduledFieldWrite]) -> Self {
        assert!(
            writes.len() <= u32::MAX as usize,
            "scheduled writes count exceeds u32::MAX"
        );
        let mut sorted: Vec<(i32, i32, u32)> = writes
            .iter()
            .enumerate()
            .map(|(idx, w)| (w.tick, w.entity_id, idx as u32))
            .collect();
        sorted.sort_unstable();
        Self::from_presorted_keys(&sorted)
    }

    fn from_presorted_keys(sorted: &[(i32, i32, u32)]) -> Self {
        let mut entries = Vec::with_capacity(sorted.len());
        let mut by_tick: ahash::AHashMap<i32, (usize, usize, usize)> = ahash::AHashMap::new();
        let mut i = 0usize;
        let mut max_tick: Option<i32> = None;
        while i < sorted.len() {
            let tick = sorted[i].0;
            max_tick = Some(max_tick.map_or(tick, |m| m.max(tick)));
            let start = entries.len();
            let mut distinct = 0usize;
            let mut last_ent: Option<i32> = None;
            while i < sorted.len() && sorted[i].0 == tick {
                let (_, ent, pos) = sorted[i];
                if last_ent != Some(ent) {
                    distinct += 1;
                    last_ent = Some(ent);
                }
                entries.push((ent, pos));
                i += 1;
            }
            let end = entries.len();
            by_tick.insert(tick, (start, end, distinct));
        }
        Self {
            entries,
            by_tick,
            max_tick,
        }
    }

    #[inline]
    fn contains_tick(&self, tick: i32) -> bool {
        self.by_tick.contains_key(&tick)
    }

    #[inline]
    fn entity_count(&self, tick: i32) -> usize {
        self.by_tick.get(&tick).map_or(0, |&(_, _, c)| c)
    }

    #[inline]
    fn entries_for_tick_with_offset(&self, tick: i32) -> (usize, &[(i32, u32)]) {
        match self.by_tick.get(&tick) {
            Some(&(start, end, _)) => (start, &self.entries[start..end]),
            None => (0, &[]),
        }
    }

    #[cfg(test)]
    #[inline]
    fn entries_for_tick(&self, tick: i32) -> &[(i32, u32)] {
        self.entries_for_tick_with_offset(tick).1
    }

    #[inline]
    fn indices_for_tick_entity_with_offset(
        &self,
        tick: i32,
        entity_id: i32,
    ) -> (usize, &[(i32, u32)]) {
        let (tick_start, slice) = self.entries_for_tick_with_offset(tick);
        let start = slice.partition_point(|&(ent, _)| ent < entity_id);
        let mut end = start;
        while end < slice.len() && slice[end].0 == entity_id {
            end += 1;
        }
        (tick_start + start, &slice[start..end])
    }

    #[cfg(test)]
    #[inline]
    fn indices_for_tick_entity(&self, tick: i32, entity_id: i32) -> &[(i32, u32)] {
        self.indices_for_tick_entity_with_offset(tick, entity_id).1
    }
}

#[cfg(test)]
mod scheduled_index_tests {
    use super::*;

    #[test]
    fn indexing_retains_input_positions_for_interleaved_ticks_and_entities() {
        let make = |tick, entity_id, offset| ScheduledFieldWrite {
            tick, entity_id, class_id: 38, serial: 21,
            field_path: SmallPath::from_slice(&[9, 33, offset]), value: ScheduledScalar::U32(offset as u32),
        };
        let writes = vec![make(20, 177, 0), make(10, 302, 1), make(20, 302, 2), make(20, 177, 3)];
        let index = ScheduledWriteIndex::build(&writes);
        let pos_for = |t, e| index.indices_for_tick_entity(t, e).iter().map(|&(_, p)| p as usize).collect::<Vec<_>>();
        assert_eq!(pos_for(20, 177), vec![0, 3]);
        assert_eq!(pos_for(20, 302), vec![2]);
        assert_eq!(pos_for(10, 302), vec![1]);
        assert!(!index.contains_tick(30));
        let mut positions = index.entries_for_tick(20).iter().map(|&(_, p)| p as usize).collect::<Vec<_>>();
        positions.sort_unstable();
        assert_eq!(positions, vec![0, 2, 3]);

        // Verify from_presorted_keys matches build identically on filtered/chunked presorted keys
        let mut keys = vec![(20, 177, 0u32), (10, 302, 1u32), (20, 302, 2u32), (20, 177, 3u32)];
        keys.sort_unstable();
        let presorted = ScheduledWriteIndex::from_presorted_keys(&keys);
        assert_eq!(presorted.entries, index.entries);
        assert_eq!(presorted.max_tick, index.max_tick);
        assert_eq!(presorted.entries_for_tick(20), index.entries_for_tick(20));
        assert_eq!(presorted.entries_for_tick(10), index.entries_for_tick(10));
    }
}

impl<'a> EntityEditor<'a> {
    #[inline]
    fn scheduled_writes(&self) -> &[ScheduledFieldWrite] {
        match self.scheduled_store {
            ScheduledWritesStore::Owned => &self.edit.scheduled_writes,
            ScheduledWritesStore::Shared(writes, _) => writes,
        }
    }

    #[inline]
    fn scheduled_write_is_create(&self) -> &[bool] {
        match self.scheduled_store {
            ScheduledWritesStore::Owned => &self.edit.scheduled_write_is_create,
            ScheduledWritesStore::Shared(_, is_create) => is_create,
        }
    }

    fn with_store(
        builder: &'a BoundaryBuilder,
        edit: EntityEdit,
        scheduled_by_tick_entity: ScheduledWriteIndex,
        scheduled_store: ScheduledWritesStore<'a>,
    ) -> Self {
        let scheduled_applied = vec![false; scheduled_by_tick_entity.entries.len()];
        let static_audit_ids = (edit.is_read_only_audit() && !edit.audit_entity_fields.is_empty())
            .then(|| {
                edit.audit_entity_fields
                    .iter()
                    .map(|q| q.entity_id)
                    .collect()
            });
        Self {
            state: State {
                classes: &builder.classes,
                qf: &builder.qf,
                huf: &builder.huf,
                entities: ahash::AHashMap::new(),
                baselines: BTreeMap::new(),
                baseline_entries: Vec::new(),
                alternate_baselines: BTreeMap::new(),
                non_transmitted: BTreeSet::new(),
                template: None,
                decoded_class_baselines: ahash::AHashMap::new(),
            },
            edit,
            model_handles: BTreeMap::new(),
            scheduled_applied,
            scheduled_by_tick_entity,
            clips: BTreeMap::new(),
            poses: BTreeMap::new(),
            append_base: BTreeMap::new(),
            append_slot: BTreeMap::new(),
            append_touched: BTreeMap::new(),
            substituted: false,
            spin_path: None,
            spin_body_path: None,
            byte_bits: BTreeMap::new(),
            weapon_timing_previous: None,
            weapon_timing_switch_seen: false,
            static_audit_ids,
            pkt_entities_scratch: CsvcMsgPacketEntities::default(),
            paths_buf: Vec::new(),
            scheduled_entity_buf: Vec::new(),
            scheduled_store,
            pure_entries_buf: Vec::new(),
            pure_fields_arena: Vec::new(),
            pure_kept_buf: Vec::new(),
            pure_prune_buf: Vec::new(),
            pure_synth_fields_buf: Vec::new(),
            rebuilt_buf: Vec::new(),
            lengths_buf: Vec::new(),
            decoder_cache: ahash::AHashMap::new(),
            scheduled_field_cache: ahash::AHashMap::new(),
            pure_entity_meta: Vec::new(),
            pure_meta_synced: true,
            state_entities_dirty_for_pure: false,
            stats: EntityEditStats::default(),
            pose_slots_written: None,
        }
    }

    fn sync_state_entities_from_pure_meta(&mut self) {
        if self.pure_meta_synced {
            return;
        }
        self.state.entities.clear();
        for (id, slot) in self.pure_entity_meta.iter().enumerate() {
            if let Some((class, serial)) = *slot {
                self.state.entities.insert(
                    id as i32,
                    Entity {
                        class,
                        serial,
                        unknown: 0,
                        values: BTreeMap::new(),
                    },
                );
            }
        }
        self.pure_meta_synced = true;
        self.state_entities_dirty_for_pure = false;
    }

    fn sync_pure_meta_from_state_entities(&mut self) {
        if !self.state_entities_dirty_for_pure {
            return;
        }
        self.pure_entity_meta.fill(None);
        for (&id, ent) in &self.state.entities {
            pure_meta_set(&mut self.pure_entity_meta, id, ent.class, ent.serial);
        }
        self.pure_meta_synced = true;
        self.state_entities_dirty_for_pure = false;
    }

    pub fn new(builder: &'a BoundaryBuilder, edit: EntityEdit) -> Self {
        let scheduled_by_tick_entity = ScheduledWriteIndex::build(&edit.scheduled_writes);
        Self::with_store(
            builder,
            edit,
            scheduled_by_tick_entity,
            ScheduledWritesStore::Owned,
        )
    }

    pub(crate) fn new_shared_scheduled(
        builder: &'a BoundaryBuilder,
        edit: EntityEdit,
        writes: &'a [ScheduledFieldWrite],
        is_create: &'a [bool],
        presorted_keys: &[(i32, i32, u32)],
    ) -> Self {
        let scheduled_by_tick_entity = ScheduledWriteIndex::from_presorted_keys(presorted_keys);
        Self::with_store(
            builder,
            edit,
            scheduled_by_tick_entity,
            ScheduledWritesStore::Shared(writes, is_create),
        )
    }

    pub(crate) fn is_pure_scheduled_writes(&self) -> bool {
        self.edit.is_pure_scheduled_writes()
    }

    pub(crate) fn is_read_only_audit(&self) -> bool {
        self.edit.is_read_only_audit()
    }

    pub(crate) fn seed_entities(&mut self, live: &[(i32, u32, u32)]) {
        if self.is_pure_scheduled_writes() {
            self.sync_pure_meta_from_state_entities();
            for &(id, class, serial) in live {
                pure_meta_set(&mut self.pure_entity_meta, id, class, serial);
            }
            self.pure_meta_synced = false;
            return;
        }
        self.sync_state_entities_from_pure_meta();
        for &(id, class, serial) in live {
            pure_meta_set(&mut self.pure_entity_meta, id, class, serial);
            self.state.entities.insert(
                id,
                Entity {
                    class,
                    serial,
                    unknown: 0,
                    values: BTreeMap::new(),
                },
            );
        }
    }

    #[allow(dead_code)]
    pub(crate) fn has_scheduled_writes_at_tick(&self, tick: i32) -> bool {
        self.scheduled_by_tick_entity.contains_tick(tick)
    }

    pub(crate) fn has_work_at_tick(&self, tick: i32) -> bool {
        self.scheduled_by_tick_entity.contains_tick(tick)
            || (!self.edit.drop_class_ids.is_empty() && self.edit.drop_class_ticks.contains(&tick))
    }

    pub(crate) fn max_work_tick(&self) -> Option<i32> {
        let sched = self.max_scheduled_tick();
        let drops = if self.edit.drop_class_ids.is_empty() {
            None
        } else {
            self.edit.drop_class_ticks.iter().copied().max()
        };
        match (sched, drops) {
            (Some(a), Some(b)) => Some(a.max(b)),
            (a, b) => a.or(b),
        }
    }

    pub(crate) fn apply_lifecycle_event(&mut self, ev: &EntityEvent) {
        if self.is_pure_scheduled_writes() {
            self.sync_pure_meta_from_state_entities();
            if ev.kind == "create" {
                pure_meta_set(&mut self.pure_entity_meta, ev.entity, ev.class_id, ev.serial);
            } else {
                pure_meta_remove(&mut self.pure_entity_meta, ev.entity);
            }
            self.pure_meta_synced = false;
            return;
        }
        self.sync_state_entities_from_pure_meta();
        if ev.kind == "create" {
            pure_meta_set(&mut self.pure_entity_meta, ev.entity, ev.class_id, ev.serial);
            self.state.entities.insert(
                ev.entity,
                Entity {
                    class: ev.class_id,
                    serial: ev.serial,
                    unknown: 0,
                    values: BTreeMap::new(),
                },
            );
        } else {
            pure_meta_remove(&mut self.pure_entity_meta, ev.entity);
            self.state.entities.remove(&ev.entity);
        }
    }

    pub(crate) fn max_scheduled_tick(&self) -> Option<i32> {
        self.scheduled_by_tick_entity.max_tick
    }

    pub(crate) fn max_audit_tick(&self) -> Option<i32> {
        self.edit.audit_entity_fields.iter().map(|q| q.tick).max()
    }

    /// Counts the magazine could not be rewritten to, because that value had never been seen.
    #[allow(dead_code)]
    pub fn clip_misses(&self) -> usize {
        self.clips.values().map(|clip| clip.misses).sum()
    }

    /// Feed one entity message. Returns a replacement payload when this packet lost a field, or
    /// `None` when it is unchanged and the original bytes should be kept.
    #[allow(dead_code)]
    pub fn packet_entities(&mut self, message: &NetMessage, tick: i32) -> Result<Option<Vec<u8>>> {
        self.packet_entities_with_packet_end(message, tick, true)
    }

    /// Feed an entity message while allowing scheduled writes to wait for a later entity message
    /// in the same outer packet before synthesizing an otherwise absent delta entry.
    pub fn packet_entities_with_packet_end(
        &mut self,
        message: &NetMessage,
        tick: i32,
        last_entity_message: bool,
    ) -> Result<Option<Vec<u8>>> {
        self.packet_entities_slice_with_packet_end(&message.payload, tick, last_entity_message)
    }

    pub fn packet_entities_slice_with_packet_end(
        &mut self,
        payload: &[u8],
        tick: i32,
        last_entity_message: bool,
    ) -> Result<Option<Vec<u8>>> {
        let mut out = Vec::new();
        let changed = self.packet_entities_slice_with_packet_end_into(
            payload,
            tick,
            last_entity_message,
            &mut out,
        )?;
        Ok(changed.then_some(out))
    }

    pub fn packet_entities_slice_with_packet_end_into(
        &mut self,
        payload: &[u8],
        tick: i32,
        last_entity_message: bool,
        out: &mut Vec<u8>,
    ) -> Result<bool> {
        if self.is_pure_scheduled_writes() {
            if let Some(wire) = parse_packet_entities_wire(payload) {
                let has_work = self.has_work_at_tick(tick);
                let can_splice =
                    wire.updated_entries_span.is_some() && wire.entity_data_span.is_some();
                if !has_work {
                    self.substituted = false;
                    self.rewrite_pure_scheduled_unscheduled_tick_view(&wire.view, tick)?;
                    return Ok(false);
                } else if can_splice {
                    self.substituted = false;
                    let Some((entries_len, has_lengths, verify_failed)) =
                        self.rewrite_pure_scheduled_tick_view(&wire.view, tick, last_entity_message)?
                    else {
                        return Ok(false);
                    };
                    if verify_failed {
                        self.stats.identity_failures += 1;
                    }
                    self.stats.packets_rewritten += 1;
                    let lengths_slice = has_lengths.then_some(self.lengths_buf.as_slice());
                    if splice_packet_entities_wire_into(
                        payload,
                        &wire,
                        entries_len as i32,
                        &self.rebuilt_buf,
                        lengths_slice,
                        out,
                    )
                    .is_some()
                    {
                        return Ok(true);
                    }
                    let mut msg = std::mem::take(&mut self.pkt_entities_scratch);
                    msg.clear();
                    let rebuilt = self.rebuilt_buf.clone();
                    let lengths_opt = has_lengths.then(|| self.lengths_buf.clone());
                    let encode_res = (|| -> Result<bool> {
                        msg.merge(payload)?;
                        msg.entity_data = Some(rebuilt.into());
                        msg.updated_entries = Some(entries_len as i32);
                        if let Some(lengths) = lengths_opt {
                            msg.serialized_entities = Some(lengths.into());
                        }
                        out.clear();
                        out.reserve(msg.encoded_len());
                        msg.encode(out)?;
                        Ok(true)
                    })();
                    self.pkt_entities_scratch = msg;
                    return encode_res;
                }
            }
        }
        let mut msg = std::mem::take(&mut self.pkt_entities_scratch);
        msg.clear();
        let res = (|| -> Result<bool> {
            msg.merge(payload)?;
            self.substituted = false;
            let dropped = self.rewrite(&mut msg, tick, last_entity_message)?;
            if dropped == 0 && !self.substituted {
                return Ok(false);
            }
            self.stats.fields_dropped += dropped;
            self.stats.packets_rewritten += 1;
            out.clear();
            out.reserve(msg.encoded_len());
            msg.encode(out)?;
            Ok(true)
        })();
        self.pkt_entities_scratch = msg;
        res
    }

    pub fn string_tables(&mut self, tables: &CDemoStringTables) {
        self.state.tables(tables);
    }

    pub(crate) fn set_resident_audit_queries(&mut self, queries: Vec<EntityFieldAuditQuery>) {
        self.sync_state_entities_from_pure_meta();
        self.edit.audit_entity_fields = queries;
        if self.edit.audit_entity_fields.is_empty() {
            self.sync_pure_meta_from_state_entities();
        }
    }

    pub(crate) fn set_watched_audit_ids(&mut self, ids: BTreeSet<i32>) {
        self.static_audit_ids = Some(ids);
    }

    /// A checkpoint inside the edited range restores absolute state, so the caller is told when
    /// one is crossed rather than left to assume the edit held for the whole range.
    #[allow(dead_code)]
    pub fn targets(&self) -> usize {
        self.edit.targets.len()
    }

    pub fn note_checkpoint(&mut self, tick: i32) {
        if tick >= self.edit.from_tick && tick <= self.edit.to_tick {
            self.stats.checkpoints_crossed += 1;
        }
    }

    fn resolve_scheduled_field_from(
        classes: &'a [Class],
        class_id: u32,
        field_path: &[i32],
    ) -> Result<(&'a Field, Option<Decoder>, Option<Decoder>)> {
        ensure!(
            !field_path.is_empty() && field_path.len() <= 6,
            "scheduled field path must contain 1 to 6 indices"
        );
        ensure!(
            field_path.iter().all(|index| *index >= 0),
            "scheduled field path contains a negative index"
        );
        let class = classes
            .get(class_id as usize)
            .context("scheduled write class id is outside the schema")?;
        let mut fp = generate_fp();
        for (slot, index) in field_path.iter().enumerate() {
            fp.path[slot] = *index;
        }
        fp.last = field_path.len() - 1;
        let field = find_field(&fp, &class.serializer)?;
        let (val_dec, vec_dec) = match field {
            Field::Value(_) => (Some(get_decoder_from_field(field)?), None),
            Field::Vector(vector) => (
                None,
                if matches!(vector.field_enum.as_ref(), Field::Value(_)) {
                    Some(get_decoder_from_field(&vector.field_enum)?)
                } else {
                    None
                },
            ),
            _ => (None, None),
        };
        Ok((field, val_dec, vec_dec))
    }

    fn encode_scheduled_field_bits_resolved(
        field: &Field,
        val_dec: Option<Decoder>,
        qf: &QfMapper,
        value: &ScheduledScalar,
    ) -> Result<Bits> {
        // A vector's own path carries its length as a plain varint (as the pose-slot writer
        // encodes it); its elements are ordinary value fields one level deeper.
        if matches!(field, Field::Vector(_)) {
            return match value {
                ScheduledScalar::U32(length) if *length <= 1024 => Ok(encode_varint(*length)),
                _ => anyhow::bail!("scheduled vector length must be a U32 of at most 1024"),
            };
        }
        ensure!(
            matches!(field, Field::Value(_)),
            "scheduled writes require a scalar value field"
        );
        let decoder = val_dec.context("missing value decoder")?;
        match (value, decoder) {
            (ScheduledScalar::Bool(value), decoder) => encode_scheduled_bool(*value, &decoder),
            (ScheduledScalar::BorrowedBody(value), decoder) => {
                value.for_target(field, &decoder, qf)
            }
            (ScheduledScalar::TimeTicks(value), decoder) => {
                encode_scheduled_time_ticks(*value, &decoder)
            }
            (ScheduledScalar::QuantizedF32 { value, max_abs_error }, decoder) => {
                encode_scheduled_quantized_f32(*value, *max_abs_error, &decoder, qf)
                    .map(|(bits, _)| bits)
            }
            (ScheduledScalar::QAnglePres { angles, max_abs_error }, decoder) => {
                encode_scheduled_qangle_pres(*angles, *max_abs_error, &decoder, qf)
            }
            (ScheduledScalar::U64(value), decoder) => encode_scheduled_u64(*value, &decoder),
            (
                ScheduledScalar::U32(value),
                Decoder::UnsignedDecoder | Decoder::BaseDecoder | Decoder::CentityHandleDecoder,
            ) => Ok(encode_varint(*value)),
            (ScheduledScalar::U32(value), Decoder::FixedUnsignedDecoder(width)) => {
                ensure!(
                    (1..=32).contains(&width) && u64::from(*value) < (1u64 << width),
                    "scheduled U32 does not fit fixed unsigned width {width}"
                );
                Ok(Bits {
                    bytes: smallvec::SmallVec::from_slice(&value.to_le_bytes()[..usize::from(width).div_ceil(8)]),
                    len: usize::from(width),
                })
            }
            // zigzag, as read_varint32 decodes it
            (ScheduledScalar::I32(value), Decoder::SignedDecoder) => {
                Ok(encode_varint(((*value << 1) ^ (*value >> 31)) as u32))
            }
            (ScheduledScalar::F32(value), Decoder::NoscaleDecoder) => {
                ensure!(value.is_finite(), "scheduled float must be finite");
                Ok(encode_f32_noscale(*value))
            }
            (ScheduledScalar::F32(value), Decoder::FloatSimulationTimeDecoder) => {
                ensure!(
                    value.is_finite() && *value >= 0.0,
                    "scheduled GameTime float must be finite and nonnegative"
                );
                let ticks = (*value * 30.0).round();
                ensure!(
                    (ticks / 30.0 - *value).abs() <= 0.00001,
                    "scheduled GameTime value {value} is not representable at 30 Hz"
                );
                ensure!(
                    ticks <= u32::MAX as f32,
                    "scheduled GameTime value overflows wire varint"
                );
                Ok(encode_varint(ticks as u32))
            }
            (ScheduledScalar::String(value), Decoder::StringDecoder) => {
                encode_scheduled_string(value)
            }
            (ScheduledScalar::BinaryBlock(value), Decoder::BinaryBlockDecoder) => {
                ensure!(value.len() <= 512, "scheduled binary block exceeds 512 bytes");
                Ok(encode_binary_block(value))
            }
            (ScheduledScalar::BinaryBlock(_), decoder) => {
                anyhow::bail!("scheduled binary block does not match schema decoder {decoder:?}")
            }
            (ScheduledScalar::ByteVector(_), decoder) => {
                anyhow::bail!("scheduled byte vector does not match scalar decoder {decoder:?}")
            }
            (ScheduledScalar::String(_), decoder) => {
                anyhow::bail!("scheduled String does not match schema decoder {decoder:?}")
            }
            (ScheduledScalar::I32(_), decoder) => {
                anyhow::bail!("scheduled I32 does not match schema decoder {decoder:?}")
            }
            (ScheduledScalar::U32(_), decoder) => {
                anyhow::bail!("scheduled U32 does not match schema decoder {decoder:?}")
            }
            (ScheduledScalar::F32(_), decoder) => {
                anyhow::bail!("scheduled F32 does not match schema decoder {decoder:?}")
            }
        }
    }

    fn scheduled_field_bits(&mut self, write: &ScheduledFieldWrite) -> Result<Bits> {
        Self::scheduled_field_bits_from(self.state.classes, self.state.qf, write)
    }

    fn scheduled_field_bits_from(
        classes: &'a [Class],
        qf: &QfMapper,
        write: &ScheduledFieldWrite,
    ) -> Result<Bits> {
        let (field, val_dec, _) =
            Self::resolve_scheduled_field_from(classes, write.class_id, &write.field_path)?;
        Self::encode_scheduled_field_bits_resolved(field, val_dec, qf, &write.value)
    }

    fn resolve_scheduled_field_from_cached(
        cache: &mut ahash::AHashMap<(u32, SmallPath), (&'a Field, Option<Decoder>, Option<Decoder>)>,
        classes: &'a [Class],
        class_id: u32,
        field_path: SmallPath,
    ) -> Result<(&'a Field, Option<Decoder>, Option<Decoder>)> {
        let key = (class_id, field_path);
        if let Some(&entry) = cache.get(&key) {
            return Ok(entry);
        }
        let resolved = Self::resolve_scheduled_field_from(classes, class_id, field_path.as_slice())?;
        cache.insert(key, resolved);
        Ok(resolved)
    }

    fn scheduled_packet_fields_from(
        classes: &'a [Class],
        qf: &QfMapper,
        write: &ScheduledFieldWrite,
        applied_idx: u32,
        write_idx: u32,
        fields: &mut Vec<ScheduledPacketField>,
    ) -> Result<()> {
        let (field, val_dec, vec_dec) =
            Self::resolve_scheduled_field_from(classes, write.class_id, write.field_path.as_slice())?;
        Self::push_scheduled_packet_fields_resolved(
            qf, write, field, val_dec, vec_dec, applied_idx, write_idx, fields,
        )
    }

    fn scheduled_packet_fields_from_cached(
        cache: &mut ahash::AHashMap<(u32, SmallPath), (&'a Field, Option<Decoder>, Option<Decoder>)>,
        classes: &'a [Class],
        qf: &QfMapper,
        write: &ScheduledFieldWrite,
        applied_idx: u32,
        write_idx: u32,
        fields: &mut Vec<ScheduledPacketField>,
    ) -> Result<()> {
        let (field, val_dec, vec_dec) = Self::resolve_scheduled_field_from_cached(
            cache,
            classes,
            write.class_id,
            write.field_path,
        )?;
        Self::push_scheduled_packet_fields_resolved(
            qf, write, field, val_dec, vec_dec, applied_idx, write_idx, fields,
        )
    }

    fn push_scheduled_packet_fields_resolved(
        qf: &QfMapper,
        write: &ScheduledFieldWrite,
        field: &'a Field,
        val_dec: Option<Decoder>,
        vec_dec: Option<Decoder>,
        applied_idx: u32,
        write_idx: u32,
        fields: &mut Vec<ScheduledPacketField>,
    ) -> Result<()> {
        let ScheduledScalar::ByteVector(bytes) = &write.value else {
            let bits = Self::encode_scheduled_field_bits_resolved(
                field,
                val_dec,
                qf,
                &write.value,
            )?;
            let vector_len = if matches!(field, Field::Vector(_)) {
                match &write.value {
                    ScheduledScalar::U32(length) if *length <= 1024 => Some(*length as usize),
                    _ => anyhow::bail!("scheduled vector length must be a U32 of at most 1024"),
                }
            } else {
                None
            };
            fields.push((
                applied_idx,
                write_idx,
                write.field_path,
                bits,
                vector_len,
            ));
            return Ok(());
        };
        let Field::Vector(vector) = field else {
            anyhow::bail!("scheduled byte vector requires a vector field");
        };
        ensure!(
            write.field_path.len() < 6 && bytes.len() <= 512,
            "scheduled byte vector exceeds path or length limit"
        );
        let _ = vector;
        let decoder = vec_dec.filter(|d| {
            matches!(
                d,
                Decoder::FixedUnsignedDecoder(8) | Decoder::UnsignedDecoder
            )
        }).context("scheduled byte vector requires an unsigned byte element decoder")?;
        fields.push((
            applied_idx,
            write_idx,
            write.field_path,
            encode_varint(bytes.len() as u32),
            Some(bytes.len()),
        ));
        for (at, &byte) in bytes.iter().enumerate() {
            let mut path = write.field_path;
            path.push(at as i32);
            let bits = match decoder {
                Decoder::FixedUnsignedDecoder(8) => Bits { bytes: smallvec::smallvec![byte], len: 8 },
                _ => encode_varint(u32::from(byte)),
            };
            fields.push((applied_idx, write_idx, path, bits, None));
        }
        Ok(())
    }

    /// Walk one entity packet, dropping the edited fields and re-encoding what remains.
    /// Hold a weapon's attack overlay still for one entity update.
    ///
    /// The overlay is found rather than named, because its clip differs per weapon: it is the
    /// sampler whose normalised time runs *backwards*, which only happens when the animation is
    /// retriggered. Holding it means writing that time back to what it was a tick ago, so the
    /// overlay carries on playing out instead of starting over.
    ///
    /// Only bytes this update already carried are rewritten. A byte the update did not mention
    /// cannot be reached without adding a field to the delta, and one it did mention is exactly
    /// the one that moved.
    /// Returns the entries of `kept` to replace, so the caller can apply them to the update and
    /// to the accumulated state together. The entity itself is not borrowed here: it is already
    /// held mutably by the walk this is called from.
    fn freeze_overlay(
        &mut self,
        id: i32,
        tick: i32,
        pose: &[(usize, PoseWrite)],
    ) -> Result<Vec<(usize, Bits)>> {
        let tracker = self.poses.entry(id).or_default();
        let before = tracker.payload().to_vec();
        for (_, write) in pose {
            match write {
                PoseWrite::Topology { slot, blob } => tracker.set_topology(*slot, blob.clone()),
                PoseWrite::Byte { index, value } => tracker.set_byte(*index, *value),
                PoseWrite::Active { slot } => tracker.set_active(*slot),
            }
        }
        let swaps = self.edit.swap_clips.get(&id).cloned().unwrap_or_default();
        // Only this player's own attack overlay is touched. Every looping animation restarts, and
        // holding them all would lock the player's legs as surely as it stops the gun.
        let sweeping = matches!(self.edit.aim_sweep, Some((swept, _)) if swept == id)
            || matches!(self.edit.aim_hold, Some((held, _, _)) if held == id)
            || matches!(self.edit.aim_offset, Some((nudged, _, _)) if nudged == id)
            || matches!(self.edit.aim_weights, Some((weighted, _)) if weighted == id)
            || matches!(self.edit.aim_mode, Some((moded, _)) if moded == id);
        let overlay = match self.edit.overlay_clip.get(&id) {
            Some(overlay) => overlay.clone(),
            None if swaps.is_empty() && !sweeping => return Ok(Vec::new()),
            None => Default::default(),
        };
        let firing = self
            .edit
            .pulse_ticks
            .range(tick - OVERLAY_SHOT_SLACK..=tick + OVERLAY_HOLD_AFTER)
            .next()
            .is_some();
        let found = tracker.samplers().unwrap_or_default();
        tracker.step();
        let in_range = tick >= self.edit.from_tick && tick <= self.edit.to_tick;
        // Pin the overlay to the end of its clip on every firing tick, not merely where it
        // restarts. An animation held at its last frame has nothing left to show.
        // The overlay is pinned only while firing; a clip substitution applies whenever the clip
        // is on screen, which is most of the time and nowhere near a shot.
        let restarts: Vec<crate::poserecipe::Restart> = if firing && in_range {
            found
                .iter()
                .filter(|s| overlay.contains(&s.clip) && s.time != OVERLAY_HELD_TIME)
                .map(|s| crate::poserecipe::Restart {
                    clip: s.clip,
                    was: Some(OVERLAY_HELD_TIME),
                    now: s.time,
                    time_at: s.time_at,
                })
                .collect()
        } else {
            Vec::new()
        };
        // The aim sweep applies on every tick, not only where an overlay restarts — it is a
        // continuous steer rather than a reaction to a shot.
        if restarts.is_empty() && (swaps.is_empty() || !in_range) && !(sweeping && in_range) {
            return Ok(Vec::new());
        }
        let mut patches: Vec<(usize, Bits)> = Vec::new();

        // Where each payload byte index was written in this update, so a rewrite lands on the
        // right entry rather than appending a second write for the same path.
        let written: BTreeMap<usize, usize> = pose
            .iter()
            .filter_map(|(at, write)| match write {
                PoseWrite::Byte { index, .. } => Some((*index, *at)),
                _ => None,
            })
            .collect();

        let mut payload = tracker.payload().to_vec();

        // The aim sweep, written before anything else so the offsets below are still the ones the
        // walk computed.
        if let Some((moded, mode)) = self.edit.aim_mode {
            if moded == id {
                if let Some(sequence) = tracker.sequence() {
                    if let Some((first, _)) = crate::poserecipe::aim_fields(&sequence, &payload) {
                        // Two sixteen bit angles, then four bytes, then the three bit mode.
                        let at = first + 64;
                        let mut patched = payload.clone();
                        if crate::poserecipe::write_bits(&mut patched, at, 3, mode).is_ok() {
                            let touched = (at / 8) as usize..((at + 2) / 8) as usize + 1;
                            let reachable = touched.clone().all(|index| {
                                patched.get(index) == payload.get(index)
                                    || (written.contains_key(&index)
                                        && patched
                                            .get(index)
                                            .is_some_and(|v| self.byte_bits.contains_key(v)))
                            });
                            if reachable {
                                for index in touched {
                                    if patched.get(index) == payload.get(index) {
                                        continue;
                                    }
                                    let (Some(&at), Some(&value)) =
                                        (written.get(&index), patched.get(index))
                                    else {
                                        continue;
                                    };
                                    if let Some(bits) = self.byte_bits.get(&value) {
                                        patches.push((at, bits.clone()));
                                    }
                                }
                                payload = patched;
                                self.stats.aim_written += 1;
                            }
                        }
                    }
                }
            }
        }

        if let Some((weighted, wanted)) = self.edit.aim_weights {
            if weighted == id {
                if let Some(sequence) = tracker.sequence() {
                    if let Some((first, _)) = crate::poserecipe::aim_fields(&sequence, &payload) {
                        // The weights follow the two sixteen bit angles.
                        let base = first + 32;
                        let mut patched = payload.clone();
                        let mut ok = true;
                        for (slot, value) in wanted.iter().enumerate() {
                            if let Some(value) = value {
                                let at = base + (slot as u32 * 8);
                                if crate::poserecipe::write_u8(&mut patched, at, *value).is_err() {
                                    ok = false;
                                }
                            }
                        }
                        if ok {
                            let touched = (base / 8) as usize..((base + 23) / 8) as usize + 1;
                            let reachable = touched.clone().all(|index| {
                                patched.get(index) == payload.get(index)
                                    || (written.contains_key(&index)
                                        && patched
                                            .get(index)
                                            .is_some_and(|v| self.byte_bits.contains_key(v)))
                            });
                            if reachable {
                                for index in touched {
                                    if patched.get(index) == payload.get(index) {
                                        continue;
                                    }
                                    let (Some(&at), Some(&value)) =
                                        (written.get(&index), patched.get(index))
                                    else {
                                        continue;
                                    };
                                    if let Some(bits) = self.byte_bits.get(&value) {
                                        patches.push((at, bits.clone()));
                                    }
                                }
                                payload = patched;
                                self.stats.aim_written += 1;
                            }
                        }
                    }
                }
            }
        }

        if let Some((nudged, first_delta, second_delta)) = self.edit.aim_offset {
            if nudged == id {
                if let Some(sequence) = tracker.sequence() {
                    if let Some((first, second)) =
                        crate::poserecipe::aim_fields(&sequence, &payload)
                    {
                        let shift = |at: u32, delta: f32| -> Option<u32> {
                            let now = crate::poserecipe::read_u16(&payload, at)?;
                            let span = if delta >= 0.0 {
                                (AIM_OBSERVED_MAX - AIM_NEUTRAL) as f32
                            } else {
                                (AIM_NEUTRAL - AIM_OBSERVED_MIN) as f32
                            };
                            let moved = now as f32 + delta * span;
                            Some(
                                moved.clamp(AIM_OBSERVED_MIN as f32, AIM_OBSERVED_MAX as f32)
                                    as u32,
                            )
                        };
                        let mut patched = payload.clone();
                        let ok = shift(first, first_delta)
                            .zip(shift(second, second_delta))
                            .is_some_and(|(a, b)| {
                                crate::poserecipe::write_u16(&mut patched, first, a).is_ok()
                                    && crate::poserecipe::write_u16(&mut patched, second, b).is_ok()
                            });
                        if ok {
                            let touched = (first.min(second) / 8) as usize
                                ..((first.max(second) + 15) / 8) as usize + 1;
                            let reachable = touched.clone().all(|index| {
                                patched.get(index) == payload.get(index)
                                    || (written.contains_key(&index)
                                        && patched
                                            .get(index)
                                            .is_some_and(|v| self.byte_bits.contains_key(v)))
                            });
                            if reachable {
                                for index in touched {
                                    if patched.get(index) == payload.get(index) {
                                        continue;
                                    }
                                    let (Some(&at), Some(&value)) =
                                        (written.get(&index), patched.get(index))
                                    else {
                                        continue;
                                    };
                                    if let Some(bits) = self.byte_bits.get(&value) {
                                        patches.push((at, bits.clone()));
                                    }
                                }
                                payload = patched;
                                self.stats.aim_written += 1;
                            }
                        }
                    }
                }
            }
        }

        if let Some((held, first_setting, second_setting)) = self.edit.aim_hold {
            if held == id {
                if let Some(sequence) = tracker.sequence() {
                    if let Some((first, second)) =
                        crate::poserecipe::aim_fields(&sequence, &payload)
                    {
                        let map = |setting: f32| {
                            let clamped = setting.clamp(-1.0, 1.0);
                            let span = if clamped >= 0.0 {
                                (AIM_OBSERVED_MAX - AIM_NEUTRAL) as f32
                            } else {
                                (AIM_NEUTRAL - AIM_OBSERVED_MIN) as f32
                            };
                            (AIM_NEUTRAL as f32 + clamped * span).round() as u32
                        };
                        let mut patched = payload.clone();
                        let ok =
                            crate::poserecipe::write_u16(&mut patched, first, map(first_setting))
                                .is_ok()
                                && crate::poserecipe::write_u16(
                                    &mut patched,
                                    second,
                                    map(second_setting),
                                )
                                .is_ok();
                        if ok {
                            let touched = (first.min(second) / 8) as usize
                                ..((first.max(second) + 15) / 8) as usize + 1;
                            let reachable = touched.clone().all(|index| {
                                patched.get(index) == payload.get(index)
                                    || (written.contains_key(&index)
                                        && patched
                                            .get(index)
                                            .is_some_and(|v| self.byte_bits.contains_key(v)))
                            });
                            if reachable {
                                for index in touched {
                                    if patched.get(index) == payload.get(index) {
                                        continue;
                                    }
                                    let (Some(&at), Some(&value)) =
                                        (written.get(&index), patched.get(index))
                                    else {
                                        continue;
                                    };
                                    if let Some(bits) = self.byte_bits.get(&value) {
                                        patches.push((at, bits.clone()));
                                    }
                                }
                                payload = patched;
                                self.stats.aim_written += 1;
                            }
                        }
                    }
                }
            }
        }

        if let Some((swept, which)) = self.edit.aim_sweep {
            if swept == id {
                if let Some(sequence) = tracker.sequence() {
                    if let Some((first, second)) =
                        crate::poserecipe::aim_fields(&sequence, &payload)
                    {
                        // One full ramp every four seconds, so a single viewing shows the whole
                        // range without waiting.
                        let phase = (tick.rem_euclid(256) as f32) / 256.0;
                        let value = (phase * 65535.0) as u32;
                        let (at, held) = if which == 0 {
                            (first, second)
                        } else {
                            (second, first)
                        };
                        let mut patched = payload.clone();
                        let ok = crate::poserecipe::write_u16(&mut patched, at, value).is_ok()
                            && crate::poserecipe::write_u16(&mut patched, held, 32768).is_ok();
                        if ok {
                            let touched =
                                (at.min(held) / 8) as usize..((at.max(held) + 15) / 8) as usize + 1;
                            let reachable = touched.clone().all(|index| {
                                patched.get(index) == payload.get(index)
                                    || (written.contains_key(&index)
                                        && patched
                                            .get(index)
                                            .is_some_and(|v| self.byte_bits.contains_key(v)))
                            });
                            if reachable {
                                for index in touched {
                                    if patched.get(index) == payload.get(index) {
                                        continue;
                                    }
                                    let (Some(&at), Some(&value)) =
                                        (written.get(&index), patched.get(index))
                                    else {
                                        continue;
                                    };
                                    if let Some(bits) = self.byte_bits.get(&value) {
                                        patches.push((at, bits.clone()));
                                    }
                                }
                                payload = patched;
                                self.stats.aim_written += 1;
                            }
                        }
                    }
                }
            }
        }

        // Clip substitutions first: they change no length and do not disturb where anything sits,
        // so the overlay pin below still reads the offsets it computed.
        for sampler in &found {
            let Some(&want) = swaps.get(&sampler.clip) else {
                continue;
            };
            let mut patched = payload.clone();
            if crate::poserecipe::write_clip(&mut patched, sampler.time_at, want).is_err() {
                continue;
            }
            let touched = crate::poserecipe::clip_bytes(sampler.time_at);
            let reachable = touched.clone().all(|index| {
                patched.get(index) == payload.get(index)
                    || (written.contains_key(&index)
                        && patched
                            .get(index)
                            .is_some_and(|value| self.byte_bits.contains_key(value)))
            });
            if !reachable {
                self.stats.clips_missed += 1;
                continue;
            }
            for index in touched {
                if patched.get(index) == payload.get(index) {
                    continue;
                }
                let (Some(&at), Some(&value)) = (written.get(&index), patched.get(index)) else {
                    continue;
                };
                let Some(bits) = self.byte_bits.get(&value) else {
                    continue;
                };
                patches.push((at, bits.clone()));
            }
            payload = patched;
            self.stats.clips_swapped += 1;
        }

        for restart in &restarts {
            // A rewind goes back to the time it held; an overlay that was just added to the recipe
            // has no earlier time, so it is written as already finished instead. Either way the
            // animation has nothing left to play.
            let was = match restart.was {
                Some(was) => was,
                None => u16::MAX as u32,
            };
            let _ = &before;
            let touched = crate::poserecipe::time_bytes(restart.time_at);
            let mut patched = payload.clone();
            if crate::poserecipe::write_time(&mut patched, restart.time_at, was).is_err() {
                self.stats.overlays_missed += 1;
                continue;
            }
            // Every byte that has to change must be one this update carried, and its new value
            // must be one already seen encoded. Otherwise leave the restart alone rather than
            // emit something unverifiable.
            let reachable = touched.clone().all(|index| {
                patched.get(index) == payload.get(index)
                    || (written.contains_key(&index)
                        && patched
                            .get(index)
                            .is_some_and(|value| self.byte_bits.contains_key(value)))
            });
            if !reachable {
                self.stats.overlays_missed += 1;
                continue;
            }
            for index in touched {
                if patched.get(index) == payload.get(index) {
                    continue;
                }
                let (Some(&at), Some(&value)) = (written.get(&index), patched.get(index)) else {
                    continue;
                };
                let Some(bits) = self.byte_bits.get(&value) else {
                    continue;
                };
                patches.push((at, bits.clone()));
            }
            payload = patched;
            self.stats.overlays_frozen += 1;
        }

        // The tracker must believe what the client will now believe, or the next tick compares
        // against a state that was never sent.
        let tracker = self.poses.entry(id).or_default();
        for (index, value) in payload.iter().enumerate() {
            tracker.set_byte(index, *value);
        }
        Ok(patches)
    }

    /// Append a sampled clip and a blend onto the active slot's recipe, as new field writes.
    ///
    /// This is the first edit in this file that changes a recipe's *shape* rather than a value
    /// inside it. It works by appending, which is what makes it safe: dependency indices only name
    /// earlier tasks, so every existing entry keeps its meaning, and the two new tasks' payload
    /// fields land past the end of the existing ones rather than displacing them.
    ///
    /// The blend consumes the previous last task and the new sample, so it becomes the recipe's
    /// result — appending is how a task takes effect as well as how it is added.
    fn append_clip_writes(&mut self, id: i32, tick: i32) -> Result<Vec<(Vec<i32>, Bits)>> {
        let Some(&(clip, weight, mask)) = self.edit.append_clip.get(&id) else {
            return Ok(Vec::new());
        };
        if tick < self.edit.from_tick || tick > self.edit.to_tick {
            // Past the window, give every slot we modified its original topology back. Leaving them
            // means the appended tasks keep being evaluated long after the beat is over.
            let touched = self.append_touched.remove(&id).unwrap_or_default();
            let mut writes = Vec::new();
            for slot in touched {
                if let Some(original) = self.append_base.get(&(id, slot)) {
                    writes.push((vec![9, 32, slot as i32, 0], encode_binary_block(original)));
                    self.stats.append_restored += 1;
                }
            }
            return Ok(writes);
        }

        let from = self.edit.from_tick;
        let tracker = self.poses.entry(id).or_default();
        let Some(active) = tracker.active_slot() else {
            return Ok(Vec::new());
        };
        let Some(current) = tracker.topology_blob(active).map(<[u8]>::to_vec) else {
            return Ok(Vec::new());
        };

        // Follow the active slot. Pinning to one was tried, to avoid leaving modified topologies
        // in slots the client might come back to, and it does stop the crashes — but measurement
        // at verified ticks shows a pinned append never reaches the rendered pose at all, because
        // the pinned slot is rarely the one being drawn. Following the active slot drives the pose
        // on every tick, which is the point.
        //
        // The cost is that a long range eventually crashes: modified topologies accumulate across
        // slots and one is read against a payload that has moved on. A short window survives a full
        // playthrough, and a short window is what a choreographed beat wants anyway. Restoring
        // vacated slots was tried and does not help, so the envelope is the window length, not a
        // cleverer write pattern.
        self.append_slot.insert(id, active);
        self.append_touched.entry(id).or_default().insert(active);
        let restore: Option<(u32, Vec<u8>)> = None;
        // Whatever the game last sent for this slot, never our own output.
        let blob = self
            .append_base
            .entry((id, active))
            .or_insert(current)
            .clone();
        let Some(original) = crate::poserecipe::parse_topology(&blob) else {
            return Ok(Vec::new());
        };
        let sequence: Vec<u32> = original.tasks.iter().map(|task| task.type_id).collect();
        let tracker = self.poses.entry(id).or_default();

        let mut payload = tracker.payload().to_vec();
        payload.resize(crate::poserecipe::PAYLOAD_BYTES, 0);
        let Some(end) = crate::poserecipe::payload_end(&sequence, &payload) else {
            return Ok(Vec::new());
        };

        // Refuse rather than corrupt when the two tasks would not fit. The payload is a fixed
        // buffer and running past it is the one mistake here that the client would read as
        // plausible data rather than as an error.
        // A reference pose task carries no payload at all and takes no dependencies, so it costs
        // only the blend. It is also the most visible thing that can be appended: blended in at
        // full weight the character snaps to its bind pose, which cannot be mistaken for a subtle
        // difference or for nothing happening.
        // Three shapes, chosen so the failure can be bisected: a clip sample, a bare reference
        // pose, or no new producer at all — just a blend of two tasks the recipe already has. The
        // last one adds a task without adding anything that produces a pose from nothing, which is
        // the difference that matters if the crash is about uninitialised task state.
        let reference_pose = clip == u32::MAX;
        let blend_only = clip == u32::MAX - 1;
        // 0x8000_0000 | (deps << 8) | type_id — a candidate task class to probe. See
        // append_unknown_task: eight of the seventeen classes never occur in a recipe, so their
        // ids are unknown, and trying one is the only way to find out which is which.
        // The ref and blend sentinels are u32::MAX and u32::MAX - 1, which also have the high bit
        // set, so a probe has to exclude them explicitly or `ref` is read as type id 255.
        let probe = (clip & 0x8000_0000) != 0 && !reference_pose && !blend_only;
        let probe_type = clip & 0xFF;
        let probe_deps = (clip >> 8) & 0xFF;
        let sample_bits = if reference_pose || blend_only || probe {
            0
        } else {
            crate::poserecipe::CLIP_ID_BITS + 16
        };
        let needed = sample_bits + 8 + 1 + if mask.is_some() { 12 } else { 0 };
        if end + needed > (crate::poserecipe::PAYLOAD_BYTES as u32) * 8 {
            self.stats.append_no_room += 1;
            self.stats.append_worst_end = self.stats.append_worst_end.max(end);
            return Ok(Vec::new());
        }
        self.stats.append_written += 1;
        self.stats.append_worst_end = self.stats.append_worst_end.max(end);

        let mut topology = original.clone();
        let (first, second) = if blend_only {
            // No new producer: blend the recipe's result with the task feeding it.
            let last = topology.tasks.len() as u32 - 1;
            if last == 0 {
                return Ok(Vec::new());
            }
            (last - 1, last)
        } else {
            let added = if probe {
                let last = topology.tasks.len() as u32 - 1;
                let deps = (0..probe_deps).map(|n| last.saturating_sub(n)).collect();
                crate::poserecipe::append_unknown_task(&mut topology, probe_type, deps)?
            } else if reference_pose {
                crate::poserecipe::append_task(&mut topology, 6, vec![])?
            } else {
                crate::poserecipe::append_task(&mut topology, 1, vec![])?
            };
            (added - 1, added)
        };
        crate::poserecipe::append_task(&mut topology, 7, vec![first, second])?;
        let new_blob = crate::poserecipe::encode_topology(&topology)?;

        // A sixteen bit normalised time, advanced so the clip plays rather than holding its first
        // frame. The rate is arbitrary until a real clip's duration is known; what matters here is
        // that the value moves, because a still pose and a broken append look identical.
        const TIME_PER_TICK: u32 = 600;
        let time = (tick.saturating_sub(from) as u32).wrapping_mul(TIME_PER_TICK) & 0xFFFF;

        let before = payload.clone();
        let after_added = if reference_pose || blend_only || probe {
            end
        } else {
            crate::poserecipe::append_sample_payload(&mut payload, end, clip, time)?
        };
        crate::poserecipe::append_blend_payload(&mut payload, after_added, weight, mask)?;

        let mut writes = Vec::new();
        if let Some((slot, original)) = restore {
            writes.push((vec![9, 32, slot as i32, 0], encode_binary_block(&original)));
            self.stats.append_restored += 1;
        }
        writes.push((
            vec![9, 32, active as i32, 0],
            encode_binary_block(&new_blob),
        ));
        for (index, (old, new)) in before.iter().zip(payload.iter()).enumerate() {
            if old != new {
                writes.push((vec![9, 33, index as i32], encode_varint(u32::from(*new))));
            }
        }

        // The tracker must believe what the client will now believe, or the next tick is computed
        // against a state that was never sent.
        tracker.set_topology(active, new_blob);
        for (index, value) in payload.iter().enumerate() {
            tracker.set_byte(index, *value);
        }
        Ok(writes)
    }

    fn record_matching_entity_field_audits(
        &mut self,
        tick: i32,
        last_entity_message: bool,
    ) -> Result<()> {
        for (query, current) in matching_entity_field_audits(
            &self.edit.audit_entity_fields,
            &self.state.entities,
            tick,
            last_entity_message,
        ) {
            let serializer = &self.state.classes[current.class as usize].serializer;
            let field_paths = if query.field_paths.is_empty() {
                current.values.keys().map(|p| p.to_vec()).collect::<Vec<_>>()
            } else {
                query.field_paths.clone()
            };
            for path in field_paths {
                ensure!(path.len() <= 7, "audited field path exceeds max length");
                let mut fp = generate_fp();
                fp.last = path
                    .len()
                    .checked_sub(1)
                    .context("empty audited field path")?;
                fp.path[..path.len()].copy_from_slice(&path);
                let field = find_field(&fp, serializer)
                    .with_context(|| format!("resolve audited field path {path:?}"))?;
                let value = if let Some(bits) = current.values.get(&SmallPath::from_slice(&path)) {
                    format!(
                        "{:?}",
                        decode_stored_variant(
                            bits,
                            &get_decoder_from_field(field)?,
                            self.state.qf,
                        )?
                    )
                } else {
                    "<absent/default>".to_owned()
                };
                self.stats.audited_entity_fields.push(AuditedEntityField {
                    tick,
                    entity_id: query.entity_id,
                    class_id: current.class,
                    serial: current.serial,
                    field_path: path,
                    field_name: field_name(field),
                    schema_type: field_schema_type(field),
                    value,
                });
            }
        }
        Ok(())
    }

    fn rewrite_pure_scheduled_unscheduled_tick_view(
        &mut self,
        view: &PacketEntitiesView<'_>,
        tick: i32,
    ) -> Result<usize> {
        self.sync_pure_meta_from_state_entities();
        self.pure_meta_synced = false;
        let data = view.entity_data;
        let has_pvs = view.has_pvs_vis_bits_deprecated != 0;
        let class_bits = (self.state.classes.len() as f32).log2().ceil() as u32;
        let has_alt_baselines = !self.state.alternate_baselines.is_empty();
        let mut paths_buf = std::mem::take(&mut self.paths_buf);
        let mut decoder_cache = std::mem::take(&mut self.decoder_cache);
        let mut pure_meta = std::mem::take(&mut self.pure_entity_meta);

        let res = (|| -> Result<usize> {
            let mut reader = Bitreader::new(data);
            let mut ser_lengths =
                SerializedEntityLengths::from_bytes(view.serialized_entities.unwrap_or(&[]));
            let mut id = -1;
            for _ in 0..view.updated_entries {
                let step = reader.read_u_bit_var()?;
                id += 1 + step as i32;
                let command = reader.read_nbits(2)?;
                if command & 1 != 0 {
                    pure_meta_remove(&mut pure_meta, id);
                    if command == 3 && has_alt_baselines {
                        self.state.alternate_baselines.remove(&id);
                    }
                    continue;
                }
                let (cur_class, entity_bit_len) = if command == 2 {
                    let class = reader.read_nbits(class_bits)?;
                    let serial = reader.read_nbits(17)?;
                    let _unknown = reader.read_varint()?;
                    pure_meta_set(&mut pure_meta, id, class, serial);
                    (class, ser_lengths.next_bit_len(true))
                } else {
                    let bit_len = if has_pvs {
                        let pvs = reader.read_nbits(2)?;
                        ser_lengths.next_bit_len((pvs & 1) == 0)
                    } else {
                        ser_lengths.next_bit_len(true)
                    };
                    let (class, _) = pure_meta_get(&pure_meta, id)
                        .with_context(|| format!("tick {tick} entity {id}: update before entity create"))?;
                    (class, bit_len)
                };
                let serializer = &self.state.classes[cur_class as usize].serializer;
                skip_entity_fields_or_len_dec_cached(
                    &mut reader,
                    entity_bit_len,
                    cur_class,
                    serializer,
                    self.state.qf,
                    self.state.huf,
                    &mut paths_buf,
                    &mut decoder_cache,
                )?;
            }
            Ok(0)
        })();
        self.paths_buf = paths_buf;
        self.decoder_cache = decoder_cache;
        self.pure_entity_meta = pure_meta;
        res
    }

    fn rewrite_pure_scheduled_unscheduled_tick(
        &mut self,
        msg: &CsvcMsgPacketEntities,
        tick: i32,
    ) -> Result<usize> {
        let view = PacketEntitiesView::from_prost(msg);
        self.rewrite_pure_scheduled_unscheduled_tick_view(&view, tick)
    }

    fn rewrite_read_only_audit(
        &mut self,
        msg: &CsvcMsgPacketEntities,
        tick: i32,
        last_entity_message: bool,
    ) -> Result<usize> {
        self.sync_state_entities_from_pure_meta();
        self.state_entities_dirty_for_pure = true;
        let data = msg.entity_data();
        let mut reader = Bitreader::new(data);
        let mut ser_lengths = SerializedEntityLengths::new(msg);
        let has_pvs = msg.has_pvs_vis_bits_deprecated() != 0;
        let mut id = -1;
        let class_bits = (self.state.classes.len() as f32).log2().ceil() as u32;
        let mut paths_buf = Vec::new();
        for _ in 0..msg.updated_entries() {
            let step = reader.read_u_bit_var()?;
            id += 1 + step as i32;
            let command = reader.read_nbits(2)?;
            if command & 1 != 0 {
                self.state.entities.remove(&id);
                if command == 3 {
                    self.state.alternate_baselines.remove(&id);
                }
                continue;
            }
            let track_values = self
                .static_audit_ids
                .as_ref()
                .is_none_or(|ids| ids.contains(&id));
            let entity_bit_len = if command == 2 {
                let class = reader.read_nbits(class_bits)?;
                let serial = reader.read_nbits(17)?;
                let unknown = reader.read_varint()?;
                let mut entity = Entity {
                    class,
                    serial,
                    unknown,
                    values: BTreeMap::new(),
                };
                if track_values {
                    if let Some(baseline) = self.state.baseline(id, class)? {
                        update_with_paths(
                            &mut Bitreader::new(baseline),
                            baseline,
                            &mut entity,
                            &self.state.classes[class as usize].serializer,
                            self.state.qf,
                            self.state.huf,
                            &mut paths_buf,
                        )?;
                    }
                }
                self.state.entities.insert(id, entity);
                ser_lengths.next_bit_len(true)
            } else if has_pvs {
                let pvs = reader.read_nbits(2)?;
                ser_lengths.next_bit_len((pvs & 1) == 0)
            } else {
                ser_lengths.next_bit_len(true)
            };
            let entity = self
                .state
                .entities
                .get_mut(&id)
                .with_context(|| format!("tick {tick} entity {id}: update before entity create"))?;
            let serializer = &self.state.classes[entity.class as usize].serializer;
            if track_values {
                update_with_paths(
                    &mut reader,
                    data,
                    entity,
                    serializer,
                    self.state.qf,
                    self.state.huf,
                    &mut paths_buf,
                )?;
            } else {
                skip_entity_fields_or_len(
                    &mut reader,
                    entity_bit_len,
                    serializer,
                    self.state.qf,
                    self.state.huf,
                    &mut paths_buf,
                )?;
            }
        }
        self.record_matching_entity_field_audits(tick, last_entity_message)?;
        Ok(0)
    }

    fn rewrite_pure_scheduled_tick_view(
        &mut self,
        view: &PacketEntitiesView<'_>,
        tick: i32,
        last_entity_message: bool,
    ) -> Result<Option<(usize, bool, bool)>> {
        self.sync_pure_meta_from_state_entities();
        self.pure_meta_synced = false;
        let class_bits = (self.state.classes.len() as f32).log2().ceil() as u32;
        let has_pvs = view.has_pvs_vis_bits_deprecated != 0;
        let non_transmitted_none = view.non_transmitted_none;
        let has_serialized_entities = view.serialized_entities.is_some();
        let updated_entries = view.updated_entries as usize;
        let scheduled_count = self.scheduled_by_tick_entity.entity_count(tick);
        let has_alt_baselines = !self.state.alternate_baselines.is_empty();

        let mut paths_buf_reused = std::mem::take(&mut self.paths_buf);
        let mut scheduled_entity_buf_reused = std::mem::take(&mut self.scheduled_entity_buf);
        let mut entries = std::mem::take(&mut self.pure_entries_buf);
        let mut fields_arena = std::mem::take(&mut self.pure_fields_arena);
        let mut kept_buf = std::mem::take(&mut self.pure_kept_buf);
        let mut prune_buf = std::mem::take(&mut self.pure_prune_buf);
        let mut synthetic_fields = std::mem::take(&mut self.pure_synth_fields_buf);
        let mut rebuilt_buf = std::mem::take(&mut self.rebuilt_buf);
        let mut lengths_buf = std::mem::take(&mut self.lengths_buf);
        let mut decoder_cache = std::mem::take(&mut self.decoder_cache);
        let mut scheduled_field_cache = std::mem::take(&mut self.scheduled_field_cache);
        let mut pure_meta = std::mem::take(&mut self.pure_entity_meta);

        entries.clear();
        fields_arena.clear();
        entries.reserve(updated_entries + scheduled_count);

        let res = (|| -> Result<Option<(usize, bool, bool)>> {
            let data = view.entity_data;
            let mut reader = Bitreader::new(data);
            let mut ser_lengths = SerializedEntityLengths::from_bytes(view.serialized_entities.unwrap_or(&[]));
            let mut id = -1;
            let mut sched_cur = 0usize;
            let paths_buf = &mut paths_buf_reused;
            let scheduled_for_entity = &mut scheduled_entity_buf_reused;

            for _ in 0..updated_entries {
                let step = reader.read_u_bit_var()?;
                id += 1 + step as i32;
                let command = reader.read_nbits(2)?;
                let mut entry = PureScheduledEntry {
                    id,
                    step,
                    command,
                    create: None,
                    pvs: None,
                    fields_range: (0, 0),
                    raw_fields_span: None,
                };
                if command & 1 != 0 {
                    let drop_entry = !self.edit.drop_class_ids.is_empty()
                        && pure_meta_get(&pure_meta, id)
                            .is_some_and(|(class, _)| self.edit.drop_class_ids.contains(&class));
                    if drop_entry {
                        self.substituted = true;
                    } else {
                        entries.push(entry);
                    }
                    pure_meta_remove(&mut pure_meta, id);
                    if command == 3 && has_alt_baselines {
                        self.state.alternate_baselines.remove(&id);
                    }
                    continue;
                }
                let entity_bit_len = if command == 2 {
                    let class = reader.read_nbits(class_bits)?;
                    let serial = reader.read_nbits(17)?;
                    let unknown = reader.read_varint()?;
                    entry.create = Some((class, serial, unknown));
                    pure_meta_set(&mut pure_meta, id, class, serial);
                    let bit_len = ser_lengths.next_bit_len(true);
                    if !self.edit.drop_class_ids.is_empty()
                        && self.edit.drop_class_ids.contains(&class)
                    {
                        let serializer = &self.state.classes[class as usize].serializer;
                        skip_entity_fields_or_len_dec_cached(
                            &mut reader,
                            bit_len,
                            class,
                            serializer,
                            self.state.qf,
                            self.state.huf,
                            paths_buf,
                            &mut decoder_cache,
                        )?;
                        self.substituted = true;
                        continue;
                    }
                    bit_len
                } else if has_pvs {
                    let pvs = reader.read_nbits(2)?;
                    entry.pvs = Some(pvs);
                    ser_lengths.next_bit_len((pvs & 1) == 0)
                } else {
                    ser_lengths.next_bit_len(true)
                };

                if command == 0 && !self.edit.drop_class_ids.is_empty() {
                    if let Some((class, _)) = pure_meta_get(&pure_meta, id) {
                        if self.edit.drop_class_ids.contains(&class) {
                            let serializer = &self.state.classes[class as usize].serializer;
                            skip_entity_fields_or_len_dec_cached(
                                &mut reader,
                                entity_bit_len,
                                class,
                                serializer,
                                self.state.qf,
                                self.state.huf,
                                paths_buf,
                                &mut decoder_cache,
                            )?;
                            self.substituted = true;
                            continue;
                        }
                    }
                }

                let (tick_base, tick_sched) =
                    self.scheduled_by_tick_entity.entries_for_tick_with_offset(tick);
                while sched_cur < tick_sched.len() && tick_sched[sched_cur].0 < id {
                    sched_cur += 1;
                }
                let sched_start = sched_cur;
                while sched_cur < tick_sched.len() && tick_sched[sched_cur].0 == id {
                    sched_cur += 1;
                }
                scheduled_for_entity.clear();
                let current_meta = pure_meta_get(&pure_meta, id);
                if sched_start < sched_cur {
                    let all_writes = self.scheduled_writes();
                    let all_is_create = self.scheduled_write_is_create();
                    for rel in sched_start..sched_cur {
                        let write_idx = tick_sched[rel].1;
                        let applied_idx = (tick_base + rel) as u32;
                        let scheduled = &all_writes[write_idx as usize];
                        let (allow_create, create_only) =
                            if let Some(&is_c) = all_is_create.get(write_idx as usize) {
                                (is_c, is_c)
                            } else {
                                (
                                    self.edit.allow_scheduled_create_writes,
                                    self.edit.create_only_scheduled_writes,
                                )
                            };
                        let create_copy = (allow_create || create_only) && command == 2;
                        if scheduled.tick != tick
                            || scheduled.entity_id != id
                            || !scheduled_write_targets_entry(allow_create, create_only, command)
                            || (!last_entity_message && !create_copy)
                            || (!create_copy && self.scheduled_applied[applied_idx as usize])
                        {
                            continue;
                        }
                        ensure!(
                            command == 0 || create_copy,
                            "scheduled write at tick {tick} for entity {id} requires an existing delta entry; create writes require explicit opt-in"
                        );
                        let (cur_class, cur_serial) = current_meta.with_context(|| {
                            format!("scheduled target entity {id} is not alive at tick {tick}")
                        })?;
                        if create_copy
                            && !scheduled_create_copy_matches(
                                scheduled,
                                tick,
                                id,
                                cur_class,
                                cur_serial,
                            )
                        {
                            continue;
                        }
                        ensure!(
                            cur_class == scheduled.class_id && cur_serial == scheduled.serial,
                            "scheduled target entity {id} lifetime differs at tick {tick}"
                        );
                        Self::scheduled_packet_fields_from_cached(
                            &mut scheduled_field_cache,
                            self.state.classes,
                            self.state.qf,
                            scheduled,
                            applied_idx,
                            write_idx,
                            scheduled_for_entity,
                        )?;
                    }
                }

                let (cur_class, _) = current_meta.context("update before entity create")?;
                let serializer = &self.state.classes[cur_class as usize].serializer;

                if scheduled_for_entity.is_empty() {
                    let fields_start = reader.bit_pos();
                    skip_entity_fields_or_len_dec_cached(
                        &mut reader,
                        entity_bit_len,
                        cur_class,
                        serializer,
                        self.state.qf,
                        self.state.huf,
                        paths_buf,
                        &mut decoder_cache,
                    )?;
                    let fields_end = reader.bit_pos();
                    entry.raw_fields_span = Some((fields_start, fields_end));
                    entries.push(entry);
                    continue;
                }

                paths_into(&mut reader, self.state.huf, paths_buf)?;
                kept_buf.clear();
                kept_buf.reserve(paths_buf.len() + scheduled_for_entity.len());
                for fp in paths_buf.iter() {
                    let spath = SmallPath::from_fp(fp);
                    let key = (cur_class, spath);
                    let dec = if let Some(&dec) = decoder_cache.get(&key) {
                        dec
                    } else {
                        let field = find_field(fp, serializer)?;
                        let dec = get_decoder_from_field(field)?;
                        decoder_cache.insert(key, dec);
                        dec
                    };
                    let begin = reader.bit_pos();
                    reader.skip_value(&dec, self.state.qf)?;
                    let end = reader.bit_pos();
                    kept_buf.push((spath, PureFieldBits::Borrowed(begin, end)));
                }

                scheduled_for_entity.sort_by(|a, b| a.2.cmp(&b.2));
                let fstart = fields_arena.len();
                if kept_buf.windows(2).all(|w| w[0].0 < w[1].0) {
                    fields_arena.reserve(kept_buf.len() + scheduled_for_entity.len());
                    prune_buf.clear();
                    let mut kept_iter = kept_buf.drain(..).peekable();
                    for (applied_idx, write_idx, path, bits, vector_len) in
                        scheduled_for_entity.drain(..)
                    {
                        while let Some(old) = kept_iter.peek() {
                            if old.0 < path {
                                fields_arena.push(kept_iter.next().unwrap());
                            } else {
                                break;
                            }
                        }
                        if kept_iter.peek().is_some_and(|old| old.0 == path) {
                            let (old_path, _) = kept_iter.next().unwrap();
                            check_scheduled_replace_allowed(
                                self.scheduled_writes(),
                                self.scheduled_write_is_create(),
                                self.edit.allow_scheduled_create_writes,
                                self.edit.replace_scheduled_delta_writes,
                                write_idx,
                                command,
                                id,
                                tick,
                                old_path.as_slice(),
                            )?;
                            fields_arena.push((old_path, PureFieldBits::Owned(bits)));
                        } else {
                            fields_arena.push((path, PureFieldBits::Owned(bits)));
                        }
                        if let Some(length) = vector_len {
                            prune_buf.push((path, length));
                        }
                        if !self.scheduled_applied[applied_idx as usize] {
                            self.scheduled_applied[applied_idx as usize] = true;
                            self.stats.scheduled_writes += 1;
                        }
                        self.substituted = true;
                    }
                    fields_arena.extend(kept_iter);
                    if !prune_buf.is_empty() {
                        for (path, length) in prune_buf.drain(..) {
                            prune_small_vector_delta_from(
                                &mut fields_arena,
                                fstart,
                                path.as_slice(),
                                length,
                            );
                        }
                    }
                    entry.fields_range = (fstart, fields_arena.len());
                } else {
                    for (applied_idx, write_idx, path, bits, vector_len) in
                        scheduled_for_entity.drain(..)
                    {
                        if let Some((_, current_bits)) =
                            kept_buf.iter_mut().find(|(old, _)| *old == path)
                        {
                            check_scheduled_replace_allowed(
                                self.scheduled_writes(),
                                self.scheduled_write_is_create(),
                                self.edit.allow_scheduled_create_writes,
                                self.edit.replace_scheduled_delta_writes,
                                write_idx,
                                command,
                                id,
                                tick,
                                path.as_slice(),
                            )?;
                            *current_bits = PureFieldBits::Owned(bits);
                        } else {
                            let at = kept_buf
                                .iter()
                                .position(|(old, _)| *old > path)
                                .unwrap_or(kept_buf.len());
                            kept_buf.insert(at, (path, PureFieldBits::Owned(bits)));
                        }
                        if let Some(length) = vector_len {
                            prune_small_vector_delta_from(
                                &mut kept_buf,
                                0,
                                path.as_slice(),
                                length,
                            );
                        }
                        if !self.scheduled_applied[applied_idx as usize] {
                            self.scheduled_applied[applied_idx as usize] = true;
                            self.stats.scheduled_writes += 1;
                        }
                        self.substituted = true;
                    }
                    fields_arena.extend(kept_buf.drain(..));
                    entry.fields_range = (fstart, fields_arena.len());
                }

                entries.push(entry);
            }

            let trailing_span = if non_transmitted_none {
                let end_pos = reader.bit_pos();
                (end_pos < data.len() * 8).then_some((end_pos, data.len() * 8))
            } else {
                None
            };

            if last_entity_message {
                let orig_len = entries.len();
                let (tick_base, tick_sched) =
                    self.scheduled_by_tick_entity.entries_for_tick_with_offset(tick);
                let mut i = 0usize;
                while i < tick_sched.len() {
                    let ent_id = tick_sched[i].0;
                    let group_start = i;
                    while i < tick_sched.len() && tick_sched[i].0 == ent_id {
                        i += 1;
                    }
                    kept_buf.clear();
                    let mut any_for_ent = false;
                    let mut current_meta: Option<(u32, u32)> = None;
                    for rel in group_start..i {
                        let write_idx = tick_sched[rel].1;
                        let applied_idx = (tick_base + rel) as u32;
                        if self.scheduled_applied[applied_idx as usize] {
                            continue;
                        }
                        let is_create_only = self
                            .scheduled_write_is_create()
                            .get(write_idx as usize)
                            .copied()
                            .unwrap_or(self.edit.create_only_scheduled_writes);
                        if is_create_only {
                            continue;
                        }
                        let scheduled = &self.scheduled_writes()[write_idx as usize];
                        if current_meta.is_none() {
                            ensure!(
                                entries[..orig_len]
                                    .binary_search_by_key(&scheduled.entity_id, |entry| entry.id)
                                    .is_err(),
                                "scheduled write at tick {tick} targets a create/delete entry for entity {}",
                                scheduled.entity_id
                            );
                            let meta = pure_meta_get(&pure_meta, scheduled.entity_id)
                                .with_context(|| {
                                    format!(
                                        "scheduled target entity {} is not alive at tick {tick}",
                                        scheduled.entity_id
                                    )
                                })?;
                            current_meta = Some(meta);
                        }
                        let (cur_class, cur_serial) = current_meta.unwrap();
                        ensure!(
                            cur_class == scheduled.class_id && cur_serial == scheduled.serial,
                            "scheduled target entity {} lifetime differs at tick {tick}",
                            scheduled.entity_id
                        );
                        any_for_ent = true;
                        synthetic_fields.clear();
                        Self::scheduled_packet_fields_from_cached(
                            &mut scheduled_field_cache,
                            self.state.classes,
                            self.state.qf,
                            scheduled,
                            applied_idx,
                            write_idx,
                            &mut synthetic_fields,
                        )?;
                        let packed = matches!(&scheduled.value, ScheduledScalar::ByteVector(_));
                        let ent_for_err = scheduled.entity_id;
                        for (_, _, spath, bits, vector_len) in synthetic_fields.drain(..) {
                            if kept_buf.last().is_none_or(|(last, _)| *last < spath) {
                                kept_buf.push((spath, PureFieldBits::Owned(bits)));
                            } else {
                                match kept_buf.binary_search_by(|(old, _)| old.cmp(&spath)) {
                                    Ok(_) => anyhow::bail!(
                                        "duplicate scheduled field {spath:?} for entity {ent_for_err} at tick {tick}"
                                    ),
                                    Err(at) => {
                                        kept_buf.insert(at, (spath, PureFieldBits::Owned(bits)))
                                    }
                                }
                            }
                            if let Some(length) = vector_len.filter(|_| packed) {
                                prune_small_vector_delta_from(
                                    &mut kept_buf,
                                    0,
                                    spath.as_slice(),
                                    length,
                                );
                            }
                        }
                        self.scheduled_applied[applied_idx as usize] = true;
                        self.stats.scheduled_writes += 1;
                        self.substituted = true;
                    }
                    if any_for_ent {
                        let fstart = fields_arena.len();
                        fields_arena.extend(kept_buf.drain(..));
                        entries.push(PureScheduledEntry {
                            id: ent_id,
                            step: 0,
                            command: 0,
                            create: None,
                            pvs: has_pvs.then_some(0),
                            fields_range: (fstart, fields_arena.len()),
                            raw_fields_span: None,
                        });
                    }
                }
                if entries.len() > orig_len {
                    entries.sort_by_key(|entry| entry.id);
                }
            }

            if !self.substituted {
                return Ok(None);
            }

            let mut writer = BitWriter::from_buf(std::mem::take(&mut rebuilt_buf));
            writer.reserve(data.len() + 256);
            let mut lengths = BitWriter::from_buf(std::mem::take(&mut lengths_buf));
            if has_serialized_entities {
                lengths.reserve(entries.len() * 2 + 8);
            }
            let mut previous = -1;
            for entry in &mut entries {
                let step = u32::try_from(entry.id - previous - 1)
                    .context("entity index gap is negative or overflows")?;
                entry.step = step;
                previous = entry.id;
                writer.write_u_bit_var(step);
                writer.write_nbits(entry.command, 2);
                if entry.command & 1 != 0 {
                    continue;
                }
                if let Some((class, serial, unknown)) = entry.create {
                    writer.write_nbits(class, class_bits);
                    writer.write_nbits(serial, 17);
                    writer.write_varint(unknown);
                }
                if let Some(pvs) = entry.pvs {
                    writer.write_nbits(pvs, 2);
                }
                let start = if has_serialized_entities {
                    writer.bits_written()
                } else {
                    0
                };
                if let Some((rs, re)) = entry.raw_fields_span {
                    writer.write_bit_slice(data, rs, re);
                } else {
                    let entry_fields = &fields_arena[entry.fields_range.0..entry.fields_range.1];
                    encode_paths(
                        &mut writer,
                        entry_fields.iter().map(|(key, _)| key),
                        self.state.huf,
                    )?;
                    for (_, fb) in entry_fields {
                        match fb {
                            PureFieldBits::Borrowed(s, e) => writer.write_bit_slice(data, *s, *e),
                            PureFieldBits::Owned(bits) => append_bits(&mut writer, bits),
                        }
                    }
                }
                if has_serialized_entities {
                    lengths.write_varint((writer.bits_written() - start) as u32);
                }
            }

            if let Some((ts, te)) = trailing_span {
                writer.write_bit_slice(data, ts, te);
            }
            rebuilt_buf = writer.finish();
            lengths_buf = lengths.finish();
            let verify_failed = if !self.edit.skip_verify_rebuilt {
                self.stats.identity_checks += 1;
                let check_entries: Vec<RewrittenEntity> = entries
                    .iter()
                    .map(|e| RewrittenEntity {
                        id: e.id,
                        step: e.step,
                        command: e.command,
                        create: e.create,
                        pvs: e.pvs,
                        fields: fields_arena[e.fields_range.0..e.fields_range.1]
                            .iter()
                            .map(|(p, fb)| {
                                let bits = match fb {
                                    PureFieldBits::Borrowed(s, end) => slice_bits(data, *s, *end),
                                    PureFieldBits::Owned(b) => b.clone(),
                                };
                                (p.to_vec(), bits)
                            })
                            .collect(),
                        raw_fields: e.raw_fields_span.map(|(s, end)| slice_bits(data, s, end)),
                    })
                    .collect();
                !verify_rebuilt(&rebuilt_buf, &check_entries, class_bits, self.state.huf)?
            } else {
                false
            };
            Ok(Some((entries.len(), has_serialized_entities, verify_failed)))
        })();
        self.paths_buf = paths_buf_reused;
        self.scheduled_entity_buf = scheduled_entity_buf_reused;
        self.pure_entries_buf = entries;
        self.pure_fields_arena = fields_arena;
        self.pure_kept_buf = kept_buf;
        self.pure_prune_buf = prune_buf;
        self.pure_synth_fields_buf = synthetic_fields;
        self.rebuilt_buf = rebuilt_buf;
        self.lengths_buf = lengths_buf;
        self.decoder_cache = decoder_cache;
        self.scheduled_field_cache = scheduled_field_cache;
        self.pure_entity_meta = pure_meta;
        res
    }

    fn rewrite_pure_scheduled_tick(
        &mut self,
        msg: &mut CsvcMsgPacketEntities,
        tick: i32,
        last_entity_message: bool,
    ) -> Result<usize> {
        let view = PacketEntitiesView::from_prost(msg);
        let Some((entries_len, has_lengths, verify_failed)) =
            self.rewrite_pure_scheduled_tick_view(&view, tick, last_entity_message)?
        else {
            return Ok(0);
        };
        if verify_failed {
            self.stats.identity_failures += 1;
        }
        msg.entity_data = Some(self.rebuilt_buf.clone().into());
        msg.updated_entries = Some(entries_len as i32);
        if has_lengths {
            msg.serialized_entities = Some(self.lengths_buf.clone().into());
        }
        Ok(0)
    }

    fn rewrite(
        &mut self,
        msg: &mut CsvcMsgPacketEntities,
        tick: i32,
        last_entity_message: bool,
    ) -> Result<usize> {
        if self.is_read_only_audit() {
            return self.rewrite_read_only_audit(msg, tick, last_entity_message);
        }
        let pure_scheduled = self.is_pure_scheduled_writes();
        if pure_scheduled {
            if !self.has_work_at_tick(tick) {
                return self.rewrite_pure_scheduled_unscheduled_tick(msg, tick);
            }
            return self.rewrite_pure_scheduled_tick(msg, tick, last_entity_message);
        }
        self.sync_state_entities_from_pure_meta();
        self.state_entities_dirty_for_pure = true;
        let watching = tick >= self.edit.from_tick && tick <= self.edit.to_tick;
        let data = msg.entity_data().to_vec();
        let mut reader = Bitreader::new(&data);
        let mut id = -1;
        let class_bits = (self.state.classes.len() as f32).log2().ceil() as u32;
        let mut dropped = 0usize;
        let mut entries: Vec<RewrittenEntity> =
            Vec::with_capacity(msg.updated_entries() as usize + self.scheduled_by_tick_entity.entity_count(tick));

        for _ in 0..msg.updated_entries() {
            let step = reader.read_u_bit_var()?;
            id += 1 + step as i32;
            let command = reader.read_nbits(2)?;
            let mut entry = RewrittenEntity {
                id,
                step,
                command,
                create: None,
                pvs: None,
                fields: Vec::new(),
                raw_fields: None,
            };
            if command & 1 != 0 {
                entries.push(entry);
                self.state.entities.remove(&id);
                self.model_handles
                    .retain(|(entity_id, _), _| *entity_id != id);
                if command == 3 {
                    self.state.alternate_baselines.remove(&id);
                }
                continue;
            }
            if command == 2 {
                let class = reader.read_nbits(class_bits)?;
                let serial = reader.read_nbits(17)?;
                let unknown = reader.read_varint()?;
                entry.create = Some((class, serial, unknown));
                let mut entity = Entity {
                    class,
                    serial,
                    unknown,
                    values: BTreeMap::new(),
                };
                if !pure_scheduled {
                    if let Some(baseline) = self.state.baseline(id, class)? {
                        update(
                            &mut Bitreader::new(baseline),
                            baseline,
                            &mut entity,
                            &self.state.classes[class as usize].serializer,
                            self.state.qf,
                            self.state.huf,
                        )?;
                    }
                }
                self.state.entities.insert(id, entity);
                self.model_handles
                    .retain(|(entity_id, _), _| *entity_id != id);
            } else if msg.has_pvs_vis_bits_deprecated() != 0 {
                let pvs = reader.read_nbits(2)?;
                entry.pvs = Some(pvs);
            }

            let mut scheduled_for_entity = Vec::new();
            let (ent_base, ent_entries) = self
                .scheduled_by_tick_entity
                .indices_for_tick_entity_with_offset(tick, id);
            for (rel, &(_, write_idx)) in ent_entries.iter().enumerate() {
                let applied_idx = (ent_base + rel) as u32;
                let scheduled = &self.scheduled_writes()[write_idx as usize];
                let create_only = self.edit.create_only_scheduled_writes;
                let create_copy =
                    (self.edit.allow_scheduled_create_writes || create_only) && command == 2;
                if scheduled.tick != tick
                    || scheduled.entity_id != id
                    || !scheduled_write_targets_entry(
                        self.edit.allow_scheduled_create_writes, create_only, command,
                    )
                    || (!last_entity_message
                        && !create_copy)
                    // Create writes are repeated in every checkpoint/ordinary copy. Delta
                    // writes retain their historical once-per-schedule-row behavior.
                    || (!create_copy && self.scheduled_applied[applied_idx as usize])
                {
                    continue;
                }
                ensure!(command == 0 || create_copy,
                    "scheduled write at tick {tick} for entity {id} requires an existing delta entry; create writes require explicit opt-in");
                let current = self.state.entities.get(&id).with_context(|| {
                    format!("scheduled target entity {id} is not alive at tick {tick}")
                })?;
                if create_copy
                    && !scheduled_create_copy_matches(
                        scheduled,
                        tick,
                        id,
                        current.class,
                        current.serial,
                    )
                {
                    // The same numeric index can occur in another create at this tick. Only
                    // matching class/serial copies receive this schedule row.
                    continue;
                }
                ensure!(
                    current.class == scheduled.class_id && current.serial == scheduled.serial,
                    "scheduled target entity {id} lifetime differs at tick {tick}"
                );
                Self::scheduled_packet_fields_from(
                    self.state.classes,
                    self.state.qf,
                    scheduled,
                    applied_idx,
                    write_idx,
                    &mut scheduled_for_entity,
                )?;
            }

            let entity = self
                .state
                .entities
                .get_mut(&id)
                .context("update before entity create")?;
            let serializer = &self.state.classes[entity.class as usize].serializer;
            let editing = watching;

            let mut kept: Vec<(Vec<i32>, Bits)> = Vec::new();
            let mut saw_angle = false;
            let mut saw_body = false;
            // Where appended attributes start, set when the list length is grown.
            let mut sticker_base: Option<i32> = None;
            // Pose writes have to be collected for anything that edits the recipe, not only for
            // an overlay freeze — an append needs the tracker current for the same reason.
            let freezing =
                self.edit.freeze_overlay.contains(&id) || self.edit.append_clip.contains_key(&id);
            // Index into `kept` alongside what the write means for the recipe, so the payload can
            // be reconsidered once the whole update is known rather than field by field.
            let mut pose: Vec<(usize, PoseWrite)> = Vec::new();
            for fp in paths(&mut reader, self.state.huf)? {
                let field = find_field(&fp, serializer)?;
                let begin =
                    data.len() * 8 - reader.bits_remaining().context("missing bit offset")?;
                let value = reader.decode(&get_decoder_from_field(field)?, self.state.qf)?;
                let end = data.len() * 8 - reader.bits_remaining().context("missing bit offset")?;
                let key = fp.path[..=fp.last].to_vec();

                let bits = slice_bits(&data, begin, end);

                if key.as_slice() == [12, 17] {
                    let applicable = self
                        .edit
                        .pawn_mesh_group_remaps
                        .iter()
                        .filter(|map| {
                            map.entity_id == id
                                && map.serial.is_none_or(|serial| serial == entity.serial)
                        })
                        .collect::<Vec<_>>();
                    if !applicable.is_empty() {
                        let class_name = &self.state.classes[entity.class as usize].name;
                        ensure!(class_name == "CCSPlayerPawn",
                            "mesh-group remap target entity {id} is schema class {class_name}, expected CCSPlayerPawn (runtime RTTI C_CSPlayerPawn)");
                        let map = applicable[0];
                        ensure!(
                            applicable.len() == 1,
                            "multiple mesh-group remaps apply to pawn entity {id}"
                        );
                        ensure!(
                            map.class_name == *class_name,
                            "mesh-group manifest class {:?} differs from entity {id} class {:?}",
                            map.class_name,
                            class_name
                        );
                        ensure!(
                            map.mask_path == key,
                            "mesh-group manifest mask path {:?} differs from observed path {:?}",
                            map.mask_path,
                            key
                        );
                        let model_handle = if let Some(&handle) =
                            self.model_handles.get(&(id, map.model_field_path.clone()))
                        {
                            Some(handle)
                        } else {
                            stored_entity_model_handle(
                                entity,
                                &map.model_field_path,
                                serializer,
                                self.state.qf,
                            )?
                        };
                        ensure!(model_handle_matches_guard(model_handle, map.model_handle),
                            "pawn {id} mesh mask model guard mismatch at path {:?}: expected {}, decoded {:?}",
                            map.model_field_path, map.model_handle, model_handle);
                        let old_value = match &value {
                            Variant::U64(value) => *value,
                            _ => anyhow::bail!("pawn {id} mesh-group mask at [12,17] is not an unsigned 64-bit value"),
                        };
                        let restored_mask = (map.new_mask & !map.preserve_mask_bits)
                            | (map.old_mask & map.preserve_mask_bits);
                        ensure!(old_value == map.old_mask || old_value == restored_mask,
                            "pawn {id} mesh-group mask {old_value} is neither expected old mask {} nor already-restored mask {}",
                            map.old_mask, restored_mask);
                        *self
                            .stats
                            .pawn_mesh_group_masks_matched
                            .entry(id)
                            .or_default() += 1;
                        if old_value != restored_mask {
                            let replacement = encode_varint_u64(restored_mask);
                            entity.values.insert(SmallPath::from_slice(&key), replacement.clone());
                            kept.push((key, replacement));
                            *self
                                .stats
                                .pawn_mesh_group_masks_rewritten
                                .entry(id)
                                .or_default() += 1;
                            self.substituted = true;
                            continue;
                        }
                    }
                }

                if field_name(field).rsplit('.').next() == Some("m_hModel") {
                    if let Variant::U64(old_id) = &value {
                        self.model_handles.insert((id, key.clone()), *old_id);
                        if *old_id != 0 {
                            *self.stats.packet_model_ids.entry(*old_id).or_default() += 1;
                            if self.edit.audit_model_generations {
                                *self.stats.packet_model_generations.entry((*old_id, entity.class, id, entity.serial)).or_default() += 1;
                            }
                        }
                        if editing {
                            if let Some(&new_id) = self.edit.model_remap.get(old_id) {
                                let replacement = encode_varint_u64(new_id);
                                entity.values.insert(SmallPath::from_slice(&key), replacement.clone());
                                kept.push((key, replacement));
                                self.stats.models_rewritten += 1;
                                self.substituted = true;
                                continue;
                            }
                        }
                    }
                }

                // The magazine is decided rather than simply dropped: it is an absolute count,
                // and a suppressed shot changes what every later count should say.
                if self.edit.targets.contains_key(&id) && is_clip_field(field) {
                    if let Some(number) = as_integer(&value) {
                        let action = self
                            .clips
                            .entry(id)
                            .or_default()
                            .decide(number, &bits, editing);
                        let carried = match action {
                            ClipAction::Drop => {
                                dropped += 1;
                                continue;
                            }
                            ClipAction::Keep => bits,
                            ClipAction::Rewrite(replacement) => {
                                dropped += 1;
                                replacement
                            }
                        };
                        entity.values.insert(SmallPath::from_slice(&key), carried.clone());
                        kept.push((key, carried));
                        continue;
                    }
                }

                // A steady sweep, written from whichever recorded direction is closest to the one
                // wanted. The residual is a fraction of a degree, because a round holds thousands
                // of distinct directions to choose from.
                if editing {
                    if let Some((spun, per_tick)) = self.edit.spin {
                        let name = field_name(field);
                        let is_view = name.ends_with("m_angEyeAngles");
                        let is_body = name.ends_with("m_angRotation");
                        if spun == id && is_view {
                            self.stats.angles_seen += 1;
                        }
                        if spun == id && (is_view || is_body) {
                            // Straight off the tick, not an offset from the range start: that
                            // start defaults to i32::MIN, and subtracting it overflows into a
                            // target angle that wanders instead of sweeping. Wrapping makes the
                            // absolute tick perfectly good as a phase.
                            let wanted = tick as f32 * per_tick;
                            let wrap = |a: f32| {
                                let mut d = a % 360.0;
                                if d > 180.0 {
                                    d -= 360.0;
                                } else if d < -180.0 {
                                    d += 360.0;
                                }
                                d
                            };
                            let target = wrap(wanted);
                            // Written exactly rather than chosen from what was recorded. The
                            // component encoding is a plain linear quantisation, so the wanted
                            // angle can simply be encoded — which removes both the yaw error and
                            // the pitch jitter that picking a nearby recorded direction caused.
                            let pitch = self.edit.spin_pitch.unwrap_or(0.0);
                            let replacement = encode_qangle_pres([pitch, target, 0.0]);
                            if is_body {
                                self.spin_body_path = Some(key.clone());
                                saw_body = true;
                            } else {
                                self.spin_path = Some(key.clone());
                                saw_angle = true;
                            }
                            entity.values.insert(SmallPath::from_slice(&key), replacement.clone());
                            kept.push((key, replacement));
                            self.stats.angles_rewritten += 1;
                            self.substituted = true;
                            continue;
                        }
                    }
                }

                // The attribute list's own length. Growing it is what makes room for stickers the
                // recording never had; the entries themselves are appended below.
                if editing {
                    if let Some(extra) = self.edit.add_stickers.get(&id) {
                        if key.as_slice() == [90] && !extra.is_empty() {
                            if let Some(current) = as_integer(&value) {
                                let grown = current as u32 + (extra.len() as u32 * 2);
                                let bits = encode_varint(grown);
                                entity.values.insert(SmallPath::from_slice(&key), bits.clone());
                                kept.push((key, bits));
                                sticker_base = Some(current as i32);
                                self.substituted = true;
                                continue;
                            }
                        }
                    }
                }

                // The paint kit, rewritten in place. Attribute zero of the econ list is the kit;
                // one is the seed and two the wear, and those are left alone so the pattern and
                // condition stay as recorded.
                if editing {
                    if let Some(&kit) = self.edit.swap_paint.get(&id) {
                        let bare = field_name(field);
                        let bare = bare.rsplit('.').next().unwrap_or(bare.as_str());
                        let is_attribute_value =
                            bare == "m_iRawValue32" || bare == "m_flInitialValue";
                        if is_attribute_value && key.len() == 3 && key[0] == 90 && key[1] == 0 {
                            let bits = encode_f32_noscale(kit);
                            entity.values.insert(SmallPath::from_slice(&key), bits.clone());
                            kept.push((key, bits));
                            self.stats.paints_swapped += 1;
                            self.substituted = true;
                            continue;
                        }
                    }
                }

                // A switch to a skipped weapon is dropped outright, so the previous one stays in
                // hand. Value-aware, because the field is the same one for every weapon and only
                // the handle it carries says which.
                if editing
                    && !self.edit.skip_weapons.is_empty()
                    && is_active_weapon_field(field)
                    && as_integer(&value).is_some_and(|handle| {
                        self.edit
                            .skip_weapons
                            .contains(&crate::suppress::entity_index(handle as u32))
                    })
                {
                    dropped += 1;
                    continue;
                }

                // Holstering and deploying share this field with firing, and only firing is ours.
                if editing
                    && is_weapon_state_field(field)
                    && as_integer(&value) != Some(WEAPON_STATE_FIRING)
                {
                    entity.values.insert(SmallPath::from_slice(&key), bits.clone());
                    kept.push((key, bits));
                    continue;
                }

                if editing && self.edit.drops(id, field, tick, &key) {
                    // Dropped from the wire and from the accumulated state together, so a
                    // checkpoint later rebuilt from this state carries the suppressed value too.
                    dropped += 1;
                    continue;
                }

                match (field, &value) {
                    (Field::Vector(_), Variant::U32(size)) => entity.values.retain(|path, _| {
                        !path.starts_with(&key)
                            || path.len() <= key.len()
                            || path[key.len()] < *size as i32
                    }),
                    (Field::Pointer(_), Variant::Bool(false)) => entity
                        .values
                        .retain(|path, _| !path.starts_with(&key) || path.len() <= key.len()),
                    _ => {}
                }
                if freezing {
                    let bare = field_name(field);
                    let bare = bare.rsplit('.').next().unwrap_or(bare.as_str()).to_string();
                    let note = match (bare.as_str(), &value) {
                        ("m_topology", _) => binary_block(&bits).and_then(|blob| {
                            key.get(2).map(|slot| PoseWrite::Topology {
                                slot: *slot as u32,
                                blob,
                            })
                        }),
                        ("m_SerializePoseRecipeAG2Dynamic", value) => {
                            as_integer(value).zip(key.last()).and_then(|(byte, index)| {
                                (*index >= 0).then_some(PoseWrite::Byte {
                                    index: *index as usize,
                                    value: byte as u8,
                                })
                            })
                        }
                        ("m_nSerializePoseRecipeAG2ActiveSlot", value) => {
                            as_integer(value).map(|slot| PoseWrite::Active { slot: slot as u32 })
                        }
                        _ => None,
                    };
                    if let Some(note) = note {
                        if let PoseWrite::Byte { value, .. } = &note {
                            if encode_varint(*value as u32) == bits {
                                self.stats.byte_encoding_varint += 1;
                            } else {
                                self.stats.byte_encoding_other += 1;
                            }
                            self.byte_bits.entry(*value).or_insert_with(|| bits.clone());
                        }
                        pose.push((kept.len(), note));
                    }
                }
                entity.values.insert(SmallPath::from_slice(&key), bits.clone());
                kept.push((key, bits));
            }

            if freezing && !pose.is_empty() {
                for (at, bits) in self.freeze_overlay(id, tick, &pose)? {
                    self.substituted = true;
                    kept[at].1 = bits.clone();
                    let entity = self
                        .state
                        .entities
                        .get_mut(&id)
                        .context("update before entity create")?;
                    entity.values.insert(SmallPath::from_slice(&kept[at].0), bits);
                }
            }

            // A topology the game itself sent replaces our recorded original, so a real animation
            // change is picked up rather than being masked by a stale base.
            for (_, write) in &pose {
                if let PoseWrite::Topology { slot, blob } = write {
                    self.append_base.insert((id, *slot), blob.clone());
                }
            }

            // Appending tasks to the recipe. This runs after the pose writes above have been
            // folded into the tracker, so it appends onto the recipe as the client will hold it
            // rather than onto a stale copy.
            if !pose.is_empty() {
                for (path, bits) in self.append_clip_writes(id, tick)? {
                    self.stats.append_paths_emitted += 1;
                    self.substituted = true;
                    if let Some(entity) = self.state.entities.get_mut(&id) {
                        entity.values.insert(SmallPath::from_slice(&path), bits.clone());
                    }
                    // A path already present is replaced in place; only a genuinely new one is
                    // added, or the update would carry the same field twice.
                    //
                    // A new one is *inserted in order*, not appended. Field paths are encoded as
                    // deltas from the previous path, so a list that is not ascending encodes to
                    // something the reader decodes as different paths entirely — which is exactly
                    // what happened when these were pushed onto the end: 916 writes were emitted
                    // and not one of them could be read back.
                    if let Some(slot) = kept.iter_mut().find(|(key, _)| *key == path) {
                        slot.1 = bits;
                    } else {
                        let at = kept
                            .iter()
                            .position(|(key, _)| *key > path)
                            .unwrap_or(kept.len());
                        kept.insert(at, (path, bits));
                    }
                }
            }

            // The appended attributes themselves, written on the update that made room for them.
            if let (Some(base), Some(extra)) = (sticker_base, self.edit.add_stickers.get(&id)) {
                for (offset, (slot, sticker)) in extra.iter().enumerate() {
                    let at = base + (offset as i32 * 2);
                    // Slot zero begins at 113; each slot takes four definitions, of which the id
                    // and the wear are the two that matter. Scale and rotation are left for the
                    // game to default, exactly as an item with no explicit placement does.
                    for (index, (definition, raw)) in [
                        (at, (STICKER_SLOT_BASE + slot * 4, *sticker)),
                        (at + 1, (STICKER_SLOT_BASE + 1 + slot * 4, 0u32)),
                    ] {
                        for (leaf, bits) in [
                            (0, encode_varint(definition)),
                            (1, encode_raw_u32(raw)),
                            (2, encode_raw_u32(raw)),
                        ] {
                            let path = vec![90, index, leaf];
                            if let Some(entity) = self.state.entities.get_mut(&id) {
                                entity.values.insert(SmallPath::from_slice(&path), bits.clone());
                            }
                            kept.push((path, bits));
                        }
                    }
                }
                self.stats.stickers_added += extra.len();
                self.substituted = true;
            }

            // A spin needs a new direction every tick, and the recording only supplies one when
            // the player turned. Where this entry has none, add it: the entity is already in the
            // packet, so this appends a field to an update rather than inventing an update.
            if let Some((spun, per_tick)) = self.edit.spin {
                if spun == id
                    && !saw_angle
                    && watching
                    && tick >= self.edit.from_tick
                    && tick <= self.edit.to_tick
                {
                    if let Some(path) = self.spin_path.clone() {
                        let wrap = |a: f32| {
                            let mut d = a % 360.0;
                            if d > 180.0 {
                                d -= 360.0;
                            } else if d < -180.0 {
                                d += 360.0;
                            }
                            d
                        };
                        let target = wrap(tick as f32 * per_tick);
                        let pitch = self.edit.spin_pitch.unwrap_or(0.0);
                        let bits = encode_qangle_pres([pitch, target, 0.0]);
                        let at = kept
                            .iter()
                            .position(|(key, _)| *key > path)
                            .unwrap_or(kept.len());
                        if let Some(entity) = self.state.entities.get_mut(&id) {
                            entity.values.insert(SmallPath::from_slice(&path), bits.clone());
                        }
                        kept.insert(at, (path, bits));
                        self.stats.angles_injected += 1;
                        self.substituted = true;
                    }
                }
                // The model's own rotation needs filling on the same ticks, or the body stutters
                // while the view turns smoothly.
                if spun == id
                    && !saw_body
                    && watching
                    && tick >= self.edit.from_tick
                    && tick <= self.edit.to_tick
                {
                    if let Some(path) = self.spin_body_path.clone() {
                        let wrap = |a: f32| {
                            let mut d = a % 360.0;
                            if d > 180.0 {
                                d -= 360.0;
                            } else if d < -180.0 {
                                d += 360.0;
                            }
                            d
                        };
                        let bits = encode_qangle_pres([0.0, wrap(tick as f32 * per_tick), 0.0]);
                        let at = kept
                            .iter()
                            .position(|(key, _)| *key > path)
                            .unwrap_or(kept.len());
                        if let Some(entity) = self.state.entities.get_mut(&id) {
                            entity.values.insert(SmallPath::from_slice(&path), bits.clone());
                        }
                        kept.insert(at, (path, bits));
                        self.stats.angles_injected += 1;
                        self.substituted = true;
                    }
                }
            }

            if let Some(seed) = &self.edit.pose_seed {
                let is_create = command == 2;
                let in_refresh_window = if seed.donor_ticks_only {
                    seed.donor_dynamic_by_tick.contains_key(&tick)
                } else {
                    seed.refresh_window
                        .is_none_or(|(from, to)| tick >= from && tick <= to)
                };
                let slot_stream = !seed.donor_slot_tables.is_empty();
                if slot_stream
                    && id == seed.entity_id
                    && self.state.entities.get(&id).is_some_and(|entity| {
                        entity.class == seed.class_id
                            && seed.serial.is_none_or(|serial| entity.serial == serial)
                    })
                {
                    observe_slot_pool_input(
                        &mut self.pose_slots_written,
                        &kept,
                        seed.body_path,
                        seed.slots_field,
                        is_create,
                    );
                }
                if ((seed.seed_on_create && is_create)
                    || (seed.refresh_dynamic_on_update && command == 0 && in_refresh_window))
                    && (!slot_stream || seed.donor_dynamic_by_tick.contains_key(&tick))
                    && id == seed.entity_id
                    && self.state.entities.get(&id).is_some_and(|entity| {
                        entity.class == seed.class_id
                            && seed.serial.is_none_or(|serial| entity.serial == serial)
                    })
                {
                    let body = seed.body_path;
                    let mut writes = Vec::new();
                    let scheduled_dynamic = seed.donor_dynamic_by_tick.contains_key(&tick);
                    let mut wrote_scheduled_dynamic = false;
                    if seed.emit_shape {
                        if is_create && !seed.preserved_slot_topologies.is_empty() {
                            let preserved = &seed.preserved_slot_topologies;
                            ensure!(
                                seed.donor_topologies.starts_with(preserved),
                                "pinned AG2 slot pool does not begin with preserved slots"
                            );
                            ensure!(
                                seed.donor_topologies.len() > preserved.len(),
                                "pinned AG2 slot pool appends no topology"
                            );
                            let size_path = vec![body, seed.slots_field];
                            let existing_size = kept
                                .iter()
                                .find(|(path, _)| *path == size_path)
                                .context("pinned AG2 create lacks existing slot-vector length")?;
                            ensure!(
                                existing_size.1 == encode_varint(preserved.len() as u32),
                                "pinned AG2 create has a different existing slot count"
                            );
                            for (slot, expected) in preserved.iter().enumerate() {
                                let path = vec![body, seed.slots_field, slot as i32, 0];
                                let existing = kept
                                    .iter()
                                    .find(|(candidate, _)| *candidate == path)
                                    .with_context(|| {
                                        format!("pinned AG2 create lacks slot {slot}")
                                    })?;
                                ensure!(
                                    binary_block(&existing.1).as_deref()
                                        == Some(expected.as_slice()),
                                    "pinned AG2 create slot {slot} topology differs"
                                );
                            }
                            writes.push((
                                size_path,
                                encode_varint(seed.donor_topologies.len() as u32),
                            ));
                            for (slot, topology) in seed
                                .donor_topologies
                                .iter()
                                .enumerate()
                                .skip(preserved.len())
                            {
                                let path = vec![body, seed.slots_field, slot as i32, 0];
                                ensure!(
                                    !kept.iter().any(|(existing, _)| *existing == path),
                                    "pinned AG2 create already contains appended slot {slot}"
                                );
                                writes.push((path, encode_binary_block(topology)));
                            }
                        }
                        // Preserve an unscheduled creation recipe. A full-packet
                        // checkpoint can recreate the entity on a scheduled
                        // donor tick; grow the pool and write that tick's
                        // authored active slot/dynamic on the same create.
                        if !is_create
                            || seed.preserved_slot_topologies.is_empty()
                            || scheduled_dynamic
                        {
                            let mut dynamic = seed
                                .donor_dynamic_by_tick
                                .get(&tick)
                                .cloned()
                                .unwrap_or_else(|| seed.dynamic.clone());
                            if let Some(offset) = seed.dynamic_tick_offset {
                                let server_tick = tick
                                    .checked_add(offset)
                                    .context("pose seed server tick overflow")?;
                                ensure!(
                                    dynamic.len() >= 4,
                                    "pose seed payload has no server-tick word"
                                );
                                dynamic[..4].copy_from_slice(&server_tick.to_le_bytes());
                            }
                            if !is_create && in_refresh_window {
                                if let Some((time_at, base_tick, units_per_tick)) =
                                    seed.sampler_advance
                                {
                                    let elapsed = u32::try_from(
                                        tick.checked_sub(base_tick)
                                            .context("sampler advance tick difference overflow")?,
                                    )
                                    .context("sampler advance precedes base tick")?;
                                    let base = crate::poserecipe::samplers(
                                        &crate::poserecipe::topology(&seed.topology)
                                            .context("invalid seed topology")?,
                                        &dynamic,
                                    )
                                    .context("invalid seed sampler values")?
                                    .into_iter()
                                    .find(|sampler| sampler.time_at == time_at)
                                    .context("sampler time offset not found")?
                                    .time;
                                    let advanced = elapsed
                                        .checked_mul(units_per_tick)
                                        .and_then(|delta| base.checked_add(delta))
                                        .context("sampler advance overflow")?;
                                    ensure!(
                                        advanced <= u16::MAX as u32,
                                        "advanced sampler time exceeds 16 bits"
                                    );
                                    crate::poserecipe::write_time(&mut dynamic, time_at, advanced)?;
                                }
                            }
                            if seed.emit_topology
                                && is_create
                                && seed.preserved_slot_topologies.is_empty()
                            {
                                let topologies = if seed.donor_topologies.is_empty() {
                                    vec![seed.topology.clone()]
                                } else {
                                    seed.donor_topologies.clone()
                                };
                                writes.push((
                                    vec![body, seed.slots_field],
                                    encode_varint(topologies.len() as u32),
                                ));
                                for (slot, topology) in topologies.iter().enumerate() {
                                    writes.push((
                                        vec![body, seed.slots_field, slot as i32, 0],
                                        encode_binary_block(topology),
                                    ));
                                }
                            }
                            if slot_stream {
                                let desired = seed
                                    .donor_slot_tables
                                    .range(..=tick)
                                    .next_back()
                                    .map(|(_, table)| table.clone())
                                    .context("slot-stream tick precedes the first slot table")?;
                                let previous = if is_create {
                                    None
                                } else {
                                    self.pose_slots_written.as_deref()
                                };
                                writes.extend(slot_pool_writes(
                                    &desired,
                                    previous,
                                    body,
                                    seed.slots_field,
                                ));
                                self.pose_slots_written = Some(desired);
                            }
                            if !seed.donor_slot_by_tick.is_empty() {
                                let slot = seed.donor_slot_by_tick.get(&tick).copied().unwrap_or(0);
                                writes.push((
                                    vec![body, seed.active_slot_field],
                                    encode_varint(slot),
                                ));
                            }
                            writes.push((
                                vec![body, seed.dynamic_field],
                                encode_varint(dynamic.len() as u32),
                            ));
                            for (index, byte) in dynamic.iter().enumerate() {
                                let write = ScheduledFieldWrite {
                                    tick,
                                    entity_id: id,
                                    class_id: seed.class_id,
                                    serial: self.state.entities[&id].serial,
                                    field_path: SmallPath::from_slice(&[body, seed.dynamic_field, index as i32]),
                                    value: ScheduledScalar::U32(u32::from(*byte)),
                                };
                                let bits = Self::scheduled_field_bits_from(
                                    self.state.classes,
                                    self.state.qf,
                                    &write,
                                )?;
                                writes.push((write.field_path.to_vec(), bits));
                            }
                            wrote_scheduled_dynamic = scheduled_dynamic;
                        }
                    }
                    // Both signed fields use ZigZag varints on the wire.
                    if seed.emit_version && is_create {
                        writes.push((
                            vec![body, seed.version_field],
                            encode_varint(seed.recipe_version * 2),
                        ));
                    }
                    if seed.emit_context && is_create {
                        writes.push((
                            vec![body, seed.context_field],
                            encode_varint(seed.context_iteration * 2),
                        ));
                    }
                    let dynamic_len = seed
                        .donor_dynamic_by_tick
                        .get(&tick)
                        .map_or(seed.dynamic.len(), Vec::len);
                    for (path, bits) in writes {
                        let resized_len = if path == vec![body, seed.dynamic_field] {
                            Some(dynamic_len)
                        } else if slot_stream && path == vec![body, seed.slots_field] {
                            Some(self.pose_slots_written.as_ref().map_or(0, Vec::len))
                        } else {
                            None
                        };
                        if let Some(len) = resized_len {
                            prune_vector_delta(&mut kept, &path, len);
                        }
                        if let Some(slot) = kept.iter_mut().find(|(key, _)| *key == path) {
                            slot.1 = bits.clone();
                        } else {
                            let at = kept
                                .iter()
                                .position(|(key, _)| *key > path)
                                .unwrap_or(kept.len());
                            kept.insert(at, (path.clone(), bits.clone()));
                        }
                        if let Some(entity) = self.state.entities.get_mut(&id) {
                            if let Some(len) = resized_len {
                                entity
                                    .values
                                    .retain(|child, _| vector_child_in_bounds(child.as_slice(), &path, len));
                            }
                            entity.values.insert(SmallPath::from_slice(&path), bits);
                        }
                    }
                    self.stats.pose_seeds += 1;
                    if wrote_scheduled_dynamic {
                        self.stats.donor_pose_ticks.insert(tick);
                    }
                    self.substituted = true;
                }
            }

            if watching && command == 2 {
                if let Some(seed) = &self.edit.default_controller_seed {
                    if id == seed.entity_id
                        && self
                            .state
                            .entities
                            .get(&id)
                            .is_some_and(|entity| entity.class == seed.class_id)
                    {
                        let source = kept
                            .iter()
                            .find(|(path, _)| path.as_slice() == [seed.source_path]);
                        if let Some((_, bits)) = source {
                            // CHandle fields use unsigned varint wire encoding here. The
                            // 32-bit *length* of this particular value is four varint bytes,
                            // not a little-endian u32. Match the exact source encoding before
                            // copying it to the equivalent current-build descriptor.
                            ensure!(
                                *bits == encode_varint(seed.expected_handle),
                                "source controller wire value {} differs from expected {}",
                                bits.wire_hex(),
                                seed.expected_handle
                            );
                            let path = vec![seed.target_path];
                            ensure!(
                                !kept.iter().any(|(key, _)| *key == path),
                                "default controller already written on create"
                            );
                            let copied = bits.clone();
                            let at = kept
                                .iter()
                                .position(|(key, _)| *key > path)
                                .unwrap_or(kept.len());
                            kept.insert(at, (path.clone(), copied.clone()));
                            if let Some(entity) = self.state.entities.get_mut(&id) {
                                entity.values.insert(SmallPath::from_slice(&path), copied);
                            }
                            self.stats.default_controller_seeds += 1;
                            self.substituted = true;
                        }
                    }
                }
            }

            // Isolated 14184 timing pilot. The exact old active-handle write
            // starts the calibrated AK phase; no donor tick supplies a dynamic
            // byte. Append to the old service at its new field index so every
            // pre-existing path keeps its old meaning.
            if let Some(seed) = self.edit.weapon_timing_seed.clone() {
                if id == seed.entity_id && tick >= seed.switch_tick && tick <= seed.end_tick {
                    ensure!(
                        self.state
                            .entities
                            .get(&id)
                            .is_some_and(|current| current.class == seed.class_id),
                        "timing pilot pawn class changed at tick {tick}"
                    );
                    if tick == seed.switch_tick {
                        let path = [seed.service_path, seed.active_field];
                        let active = kept.iter().find(|(key, _)| key.as_slice() == path);
                        let Some((_, bits)) = active else {
                            anyhow::bail!(
                                "timing pilot expected active-weapon switch at tick {tick}"
                            );
                        };
                        ensure!(
                            *bits == encode_varint(seed.expected_handle),
                            "timing pilot switch handle differs from source proof at tick {tick}"
                        );
                        ensure!(
                            !self.weapon_timing_switch_seen,
                            "duplicate timing pilot switch update at tick {tick}"
                        );
                        self.weapon_timing_switch_seen = true;
                    }
                    ensure!(
                        self.weapon_timing_switch_seen,
                        "timing pilot reached AK window without verified switch"
                    );
                    let elapsed = u32::try_from(tick - seed.switch_tick)?;
                    let timing = simple_ak_timing_vector(elapsed)?;
                    let previous = self.weapon_timing_previous.as_deref();
                    let mut writes = Vec::new();
                    if previous.is_none() {
                        writes.push((
                            vec![seed.service_path, seed.timing_field],
                            encode_varint(timing.len() as u32),
                        ));
                    }
                    for (index, byte) in timing.iter().enumerate() {
                        if previous.is_none_or(|old| old[index] != *byte) {
                            writes.push((
                                vec![seed.service_path, seed.timing_field, index as i32],
                                encode_varint(*byte as u32),
                            ));
                        }
                    }
                    for (path, bits) in writes {
                        ensure!(
                            !kept.iter().any(|(existing, _)| *existing == path),
                            "timing pilot path already written by source at tick {tick}"
                        );
                        let at = kept
                            .iter()
                            .position(|(existing, _)| *existing > path)
                            .unwrap_or(kept.len());
                        kept.insert(at, (path.clone(), bits.clone()));
                        if let Some(current) = self.state.entities.get_mut(&id) {
                            current.values.insert(SmallPath::from_slice(&path), bits);
                        }
                        self.stats.weapon_timing_fields += 1;
                    }
                    self.weapon_timing_previous = Some(timing.to_vec());
                    self.stats.weapon_timing_ticks += 1;
                    self.substituted = true;
                }
            }

            if let Some(seed) = &self.edit.hud_weapon_state_seed {
                if id == seed.entity_id && tick == seed.tick {
                    let current = self
                        .state
                        .entities
                        .get(&id)
                        .context("HUD weapon state target was not created")?;
                    ensure!(
                        current.class == seed.class_id && current.serial == seed.serial,
                        "HUD weapon state target lifetime differs at tick {tick}"
                    );
                    ensure!(
                        command == 0,
                        "HUD weapon state target is not a delta update"
                    );
                    ensure!(
                        kept.iter()
                            .any(|(path, bits)| path.as_slice() == [101]
                                && *bits == encode_varint(2)),
                        "HUD weapon state seed did not coincide with old m_iState=2"
                    );
                    let path = vec![seed.field_path];
                    ensure!(
                        !kept.iter().any(|(old, _)| *old == path),
                        "HUD weapon state field already written"
                    );
                    let bits = encode_varint(seed.value);
                    let at = kept
                        .iter()
                        .position(|(old, _)| *old > path)
                        .unwrap_or(kept.len());
                    kept.insert(at, (path.clone(), bits.clone()));
                    self.state
                        .entities
                        .get_mut(&id)
                        .unwrap()
                        .values
                        .insert(SmallPath::from_slice(&path), bits);
                    self.stats.hud_weapon_state_writes += 1;
                    self.substituted = true;
                }
            }

            let mut scheduled_state_updates = Vec::new();
            scheduled_for_entity.sort_by(|a, b| a.2.cmp(&b.2));
            for (applied_idx, write_idx, path, bits, vector_len) in scheduled_for_entity {
                if let Some((_, current_bits)) = kept.iter_mut().find(|(old, _)| *old == path.as_slice()) {
                    // Replacements require explicit create/delta opt-in or privately
                    // descriptor-qualified generated body Bits. The target class/serial
                    // was checked above before this lookup.
                    let borrowed_body_delta = command == 0
                        && matches!(
                            &self.scheduled_writes()[write_idx as usize].value,
                            ScheduledScalar::BorrowedBody(_)
                        );
                    ensure!(
                        (command == 2 && self.edit.allow_scheduled_create_writes)
                            || (command == 0 && self.edit.replace_scheduled_delta_writes)
                            || borrowed_body_delta,
                        "scheduled field {:?} already appears in entity {id} update at tick {tick}",
                        path
                    );
                    *current_bits = bits.clone();
                } else {
                    let at = kept
                        .iter()
                        .position(|(old, _)| old.as_slice() > path.as_slice())
                        .unwrap_or(kept.len());
                    kept.insert(at, (path.to_vec(), bits.clone()));
                }
                if let Some(length) = vector_len {
                    prune_vector_delta(&mut kept, &path, length);
                }
                scheduled_state_updates.push((path, bits, vector_len));
                if !self.scheduled_applied[applied_idx as usize] {
                    self.scheduled_applied[applied_idx as usize] = true;
                    self.stats.scheduled_writes += 1;
                }
                self.substituted = true;
            }

            entry.fields = kept;
            entries.push(entry);
            for (path, bits, vector_len) in scheduled_state_updates {
                let values = &mut self.state.entities.get_mut(&id).unwrap().values;
                if let Some(length) = vector_len {
                    values.retain(|child, _| vector_child_in_bounds(child.as_slice(), &path, length));
                }
                values.insert(SmallPath::from_slice(&path), bits);
            }
        }
        let trailing_entity_bits = if msg.non_transmitted_entities.is_none() {
            let end_pos = data.len() * 8 - reader.bits_remaining().context("missing bit offset")?;
            (end_pos < data.len() * 8).then(|| slice_bits(&data, end_pos, data.len() * 8))
        } else {
            None
        };

        // A scheduled delta can name an entity that had no entry in this packet. Keep the
        // entity command stream sorted and let the same encoder rebuild all index gaps below.
        let (tick_base, tick_entries) = self
            .scheduled_by_tick_entity
            .entries_for_tick_with_offset(tick);
        let mut remaining_indices: Vec<(usize, u32)> =
            if last_entity_message && !self.edit.create_only_scheduled_writes {
                tick_entries
                    .iter()
                    .enumerate()
                    .map(|(rel, &(_, write_idx))| (tick_base + rel, write_idx))
                    .filter(|&(applied_idx, _)| !self.scheduled_applied[applied_idx])
                    .collect()
            } else {
                Vec::new()
            };
        // Preserve the caller's order, including interleaved entity schedules.
        remaining_indices.sort_unstable_by_key(|&(_, write_idx)| write_idx);
        let remaining = remaining_indices
            .into_iter()
            .map(|(applied_idx, write_idx)| (applied_idx, write_idx, self.scheduled_writes()[write_idx as usize].clone()))
            .collect::<Vec<_>>();
        let mut synthetic: BTreeMap<i32, RewrittenEntity> = BTreeMap::new();
        let mut synthetic_fields = Vec::new();
        for (applied_idx, write_idx, scheduled) in remaining
            .into_iter()
            .filter(|_| last_entity_message && !self.edit.create_only_scheduled_writes)
        {
            ensure!(
                !entries.iter().any(|entry| entry.id == scheduled.entity_id),
                "scheduled write at tick {tick} targets a create/delete entry for entity {}",
                scheduled.entity_id
            );
            let current = self
                .state
                .entities
                .get(&scheduled.entity_id)
                .with_context(|| {
                    format!(
                        "scheduled target entity {} is not alive at tick {tick}",
                        scheduled.entity_id
                    )
                })?;
            ensure!(
                current.class == scheduled.class_id && current.serial == scheduled.serial,
                "scheduled target entity {} lifetime differs at tick {tick}",
                scheduled.entity_id
            );
            Self::scheduled_packet_fields_from(
                self.state.classes,
                self.state.qf,
                &scheduled,
                applied_idx as u32,
                write_idx,
                &mut synthetic_fields,
            )?;
            let entry = synthetic
                .entry(scheduled.entity_id)
                .or_insert_with(|| RewrittenEntity {
                    id: scheduled.entity_id,
                    step: 0,
                    command: 0,
                    create: None,
                    pvs: (msg.has_pvs_vis_bits_deprecated() != 0).then_some(0),
                    fields: Vec::new(),
                    raw_fields: None,
                });
            let values = &mut self.state.entities.get_mut(&scheduled.entity_id).unwrap().values;
            let packed = matches!(&scheduled.value, ScheduledScalar::ByteVector(_));
            for (_, _, path, bits, vector_len) in synthetic_fields.drain(..) {
                let path_vec = path.to_vec();
                match entry.fields.binary_search_by(|(old, _)| old.cmp(&path_vec)) {
                    Ok(_) => anyhow::bail!("duplicate scheduled field {path:?} for entity {} at tick {tick}", scheduled.entity_id),
                    Err(at) => entry.fields.insert(at, (path_vec, bits.clone())),
                }
                if let Some(length) = vector_len.filter(|_| packed) {
                    prune_vector_delta(&mut entry.fields, &path, length);
                    values.retain(|child, _| vector_child_in_bounds(child.as_slice(), &path, length));
                }
                values.insert(path, bits);
            }
            self.scheduled_applied[applied_idx] = true;
            self.stats.scheduled_writes += 1;
            self.substituted = true;
        }
        entries.extend(synthetic.into_values());
        entries.sort_by_key(|entry| entry.id);

        // Audit only after every entity entry and scheduled write in the final
        // entity message has updated resident state. This also exports unchanged
        // entities that have no entry in this packet.
        self.record_matching_entity_field_audits(tick, last_entity_message)?;

        // Dropping is not the only reason the rebuilt data differs from the original. Anything
        // that substitutes a value or adds a field changes it too, and returning early here threw
        // that work away: the caller re-emitted the packet because `substituted` was set, but the
        // packet still carried the original bytes. An append is invisible in exactly that way —
        // the writes are made, counted, and discarded.
        if dropped == 0 && !self.substituted {
            return Ok(0);
        }

        let mut writer = BitWriter::new();
        let mut lengths = BitWriter::new();
        let mut previous = -1;
        for entry in &mut entries {
            let step = u32::try_from(entry.id - previous - 1)
                .context("entity index gap is negative or overflows")?;
            entry.step = step;
            previous = entry.id;
            writer.write_u_bit_var(step);
            writer.write_nbits(entry.command, 2);
            if entry.command & 1 != 0 {
                continue;
            }
            if let Some((class, serial, unknown)) = entry.create {
                writer.write_nbits(class, class_bits);
                writer.write_nbits(serial, 17);
                writer.write_varint(unknown);
            }
            if let Some(pvs) = entry.pvs {
                writer.write_nbits(pvs, 2);
            }
            let start = writer.bits_written();
            if let Some(raw) = &entry.raw_fields {
                append_bits(&mut writer, raw);
            } else {
                encode_paths(
                    &mut writer,
                    entry.fields.iter().map(|(key, _)| key),
                    self.state.huf,
                )?;
                for (_, bits) in &entry.fields {
                    append_bits(&mut writer, bits);
                }
            }
            lengths.write_varint((writer.bits_written() - start) as u32);
        }

        if let Some(trailing) = &trailing_entity_bits {
            append_bits(&mut writer, trailing);
        }
        let rebuilt = writer.finish();
        if !self.edit.skip_verify_rebuilt {
            self.stats.identity_checks += 1;
            if !verify_rebuilt(&rebuilt, &entries, class_bits, self.state.huf)? {
                self.stats.identity_failures += 1;
            }
        }

        msg.entity_data = Some(rebuilt.into());
        msg.updated_entries = Some(entries.len() as i32);
        if msg.serialized_entities.is_some() {
            msg.serialized_entities = Some(lengths.finish().into());
        }
        Ok(dropped)
    }
}

/// The animation payload as it stood at one tick, with the state needed to label it.
pub struct PoseSample {
    pub tick: i32,
    pub slot: Option<u32>,
    /// The active slot's accumulated AG2 task topology, when transmitted.
    pub topology: Option<Vec<u8>>,
    /// The accumulated recipe. `None` for an element never yet transmitted.
    pub bytes: Vec<Option<u8>>,
    /// Dynamic vector length transmitted by the recipe's vector field.
    pub payload_len: Option<usize>,
    pub position: (f32, f32, f32),
    /// Both horizontal body-component position fields have been observed.
    pub position_valid: bool,
    /// The body-component world-height field has been observed.
    pub position_z_valid: bool,
    /// The body-component world-height field was written on this tick.
    pub position_z_written: bool,
    pub body_yaw: Option<f32>,
    /// `instancebaseline` until a packet `m_angRotation` write overrides it.
    pub body_yaw_provenance: Option<&'static str>,
    pub eye_pitch: Option<f32>,
    pub eye_yaw: Option<f32>,
    pub aim_punch_angle: Option<(f32, f32)>,
    pub aim_punch_velocity: Option<(f32, f32)>,
    pub aim_punch_tick: Option<i32>,
    pub aim_punch_fraction: Option<f32>,
    pub view_punch_angle: Option<(f32, f32)>,
    pub active_weapon_handle: Option<u32>,
    pub flags: Option<u32>,
    pub ground_handle: Option<u32>,
    pub duck_amount: Option<f32>,
    pub desires_duck: Option<bool>,
    pub walking: Option<bool>,
    pub life_state: Option<u32>,
    /// Elements rewritten on this tick, which is itself a signal worth correlating.
    pub writes: usize,
}

/// The pose recipe as it stood on every tick of a range, accumulated rather than sampled.
///
/// The writes are sparse — a tick rewrites a handful of the payload elements — so a census of
/// writes alone cannot say what the payload *was* at a tick. Correlating the payload against what
/// the player was doing needs its full state, which means carrying it forward.
pub fn pose_samples(
    demo: &[u8],
    idx: &index::DemoIndex,
    entity_id: i32,
    from_tick: i32,
    to_tick: i32,
) -> Result<Vec<PoseSample>> {
    const RECIPE: &str = "m_SerializePoseRecipeAG2Dynamic";
    const SLOT: &str = "m_nSerializePoseRecipeAG2ActiveSlot";
    const TOPOLOGY: &str = "m_topology";

    // A requested window still needs the preceding writes to establish its
    // active slot, weapon and position. Emit only the requested ticks below.
    let (writes, body_yaw_creates) =
        { let (writes, _, creates) = scan_entity_stream_with_pose_baselines(
            demo, idx, entity_id, i32::MIN, to_tick, None, true)?;
          (writes, creates) };
    let mut bytes: Vec<Option<u8>> = vec![None; pose_baseline::MAX_EXPORT_BYTES];
    let recipe_path = writes
        .iter()
        .find(|write| write.name.rsplit('.').next() == Some(RECIPE))
        .and_then(|write| write.path.split_last().map(|(_, parent)| parent.to_vec()));
    let mut payload_len = None;
    let mut slot = None;
    let mut topologies: BTreeMap<u32, Vec<u8>> = BTreeMap::new();
    let mut position = (0f32, 0f32, 0f32);
    let mut seen_x = false;
    let mut seen_y = false;
    let mut seen_z = false;
    let mut body_yaw = None;
    let mut body_yaw_provenance = None;
    let mut next_body_yaw_create = 0;
    let mut eye_pitch = None;
    let mut eye_yaw = None;
    let mut aim_punch_angle = None;
    let mut aim_punch_velocity = None;
    let mut aim_punch_tick = None;
    let mut aim_punch_fraction = None;
    let mut view_punch_angle = None;
    let mut active_weapon_handle = None;
    let mut flags = None;
    let mut ground_handle = None;
    let mut duck_amount = None;
    let mut desires_duck = None;
    let mut walking = None;
    let mut life_state = None;
    let mut samples: Vec<PoseSample> = Vec::new();
    let mut current: Option<i32> = None;
    let mut touched = 0usize;
    let mut touched_z = false;

    for write in &writes {
        if current != Some(write.tick) {
            if let Some(tick) = current {
                if tick >= from_tick {
                    samples.push(PoseSample {
                        tick,
                        slot,
                        topology: slot.and_then(|active| topologies.get(&active).cloned()),
                        bytes: bytes.clone(),
                        payload_len,
                        position,
                        position_valid: seen_x && seen_y,
                        position_z_valid: seen_z,
                        position_z_written: touched_z,
                        body_yaw,
                        body_yaw_provenance,
                        eye_pitch,
                        eye_yaw,
                        aim_punch_angle,
                        aim_punch_velocity,
                        aim_punch_tick,
                        aim_punch_fraction,
                        view_punch_angle,
                        active_weapon_handle,
                        flags,
                        ground_handle,
                        duck_amount,
                        desires_duck,
                        walking,
                        life_state,
                        writes: touched,
                    });
                }
            }
            current = Some(write.tick);
            touched = 0;
            touched_z = false;
        }

        while let Some(create) = body_yaw_creates.get(next_body_yaw_create) {
            if create.tick > write.tick {
                break;
            }
            body_yaw = create.value;
            body_yaw_provenance = create.value.map(|_| "instancebaseline");
            next_body_yaw_create += 1;
        }

        if write.name == pose_baseline::CREATE_MARKER {
            // A checkpoint or reused entity starts from its own baseline, never
            // the preceding lifetime's slot pool or partially retained payload.
            pose_baseline::reset_recipe(&mut bytes, &mut payload_len, &mut slot, &mut topologies);
            continue;
        }

        let bare = write.name.rsplit('.').next().unwrap_or(write.name.as_str());
        // Values arrive already formatted for a human, as `U32(90)` or `F32(611.2)`; take what
        // the parentheses hold. Anything that is not a lone scalar simply does not parse.
        let number = write
            .value
            .split_once('(')
            .and_then(|(_, rest)| rest.strip_suffix(')'))
            .and_then(|inner| inner.parse::<f64>().ok());

        let vector = || -> Option<Vec<f32>> {
            let inner = write.value.strip_prefix("VecXYZ([")?.strip_suffix("])")?;
            inner
                .split(',')
                .map(|part| part.trim().parse::<f32>().ok())
                .collect()
        };
        let body = write.name.contains(".CBodyComponentBaseAnimGraph.");
        if write.name == "<vector length>" && recipe_path.as_deref() == Some(write.path.as_slice())
        {
            if let Some(size) = number.and_then(|value| usize::try_from(value as u64).ok()) {
                ensure!(size <= bytes.len(), "pose recipe exceeds bounded export capacity");
                payload_len = Some(size);
                bytes[size..].fill(None);
            }
        }
        match bare {
            TOPOLOGY => {
                let decoded = write
                    .value
                    .strip_prefix("Bytes(")
                    .and_then(|value| value.strip_suffix(')'))
                    .filter(|hex| hex.len() % 2 == 0)
                    .and_then(|hex| {
                        (0..hex.len())
                            .step_by(2)
                            .map(|at| u8::from_str_radix(&hex[at..at + 2], 16).ok())
                            .collect::<Option<Vec<_>>>()
                    })
                    .or_else(|| {
                        write
                            .value
                            .strip_prefix("Binary([")
                            .and_then(|value| value.strip_suffix("])"))
                            .and_then(|values| {
                                values
                                    .split(',')
                                    .map(|value| value.trim().parse::<u8>().ok())
                                    .collect::<Option<Vec<_>>>()
                            })
                    });
                if let (Some(&slot_index), Some(decoded)) =
                    (write.path.get(write.path.len().saturating_sub(2)), decoded)
                {
                    if slot_index >= 0 {
                        topologies.insert(slot_index as u32, decoded);
                    }
                }
            }
            RECIPE => {
                // The element index is the last step of the field path.
                if let (Some(&index), Some(value)) = (write.path.last(), number) {
                    if index >= 0 && (index as usize) < bytes.len() {
                        bytes[index as usize] = Some(value as u8);
                        touched += 1;
                    }
                }
            }
            SLOT => slot = number.map(|v| v as u32),
            "m_vecX" if body => {
                if let Some(value) = number {
                    position.0 = value as f32;
                    seen_x = true;
                }
            }
            "m_vecY" if body => {
                if let Some(value) = number {
                    position.1 = value as f32;
                    seen_y = true;
                }
            }
            "m_vecZ" if body => {
                if let Some(value) = number {
                    position.2 = value as f32;
                    seen_z = true;
                    touched_z = true;
                }
            }
            "m_angRotation" if body => {
                body_yaw = vector().and_then(|v| v.get(1).copied());
                body_yaw_provenance = body_yaw.map(|_| "packet");
            }
            "m_angEyeAngles" => {
                if let Some(v) = vector() {
                    eye_pitch = v.first().copied();
                    eye_yaw = v.get(1).copied();
                }
            }
            "m_aimPunchAngle" | "m_predictableBaseAngle" => {
                if let Some(v) = vector() {
                    aim_punch_angle = v.first().copied().zip(v.get(1).copied());
                }
            }
            "m_aimPunchAngleVel" | "m_predictableBaseAngleVel" => {
                if let Some(v) = vector() {
                    aim_punch_velocity = v.first().copied().zip(v.get(1).copied());
                }
            }
            "m_aimPunchTickBase" | "m_predictableBaseTick" => {
                aim_punch_tick = number.map(|v| v as i32);
            }
            "m_aimPunchTickFraction" | "m_predictableBaseTickInterpAmount" => {
                aim_punch_fraction = number.map(|v| v as f32);
            }
            "m_vecCsViewPunchAngle" => {
                if let Some(v) = vector() {
                    view_punch_angle = v.first().copied().zip(v.get(1).copied());
                }
            }
            "m_hActiveWeapon" => active_weapon_handle = number.map(|v| v as u32),
            "m_fFlags" => flags = number.map(|v| v as u32),
            "m_hGroundEntity" => ground_handle = number.map(|v| v as u32),
            "m_flDuckAmount" if write.name.contains(".CCSPlayer_MovementServices.") => {
                duck_amount = number.map(|v| v as f32);
            }
            "m_bDesiresDuck" => {
                desires_duck = match write.value.as_str() {
                    "Bool(true)" => Some(true),
                    "Bool(false)" => Some(false),
                    _ => desires_duck,
                }
            }
            "m_bIsWalking" => {
                walking = match write.value.as_str() {
                    "Bool(true)" => Some(true),
                    "Bool(false)" => Some(false),
                    _ => walking,
                }
            }
            "m_lifeState" => life_state = number.map(|v| v as u32),
            _ => {}
        }
    }

    if let Some(tick) = current {
        if tick >= from_tick {
            samples.push(PoseSample {
                tick,
                slot,
                topology: slot.and_then(|active| topologies.get(&active).cloned()),
                bytes,
                payload_len,
                position,
                position_valid: seen_x && seen_y,
                position_z_valid: seen_z,
                position_z_written: touched_z,
                body_yaw,
                body_yaw_provenance,
                eye_pitch,
                eye_yaw,
                aim_punch_angle,
                aim_punch_velocity,
                aim_punch_tick,
                aim_punch_fraction,
                view_punch_angle,
                active_weapon_handle,
                flags,
                ground_handle,
                duck_amount,
                desires_duck,
                walking,
                life_state,
                writes: touched,
            });
        }
    }
    Ok(samples)
}

impl BoundaryBuilder {
    /// Add entities that are live in the sequential stream but absent from the DEM_FullPacket
    /// checkpoint at `checkpoint_tick`. A seek rebuilds from that checkpoint, so such entities
    /// (e.g. created only in a tick-0 sign-on packet) are otherwise missing after a seek, and a
    /// later delta for one crashes the client. The checkpoint's entity message is re-encoded
    /// from decoded values (generic path opcodes, so bits differ) and decoded back to prove every
    /// entity's values are unchanged. Returns (entity, class, serial) per inserted entity.
    pub fn insert_checkpoint_entities(
        &self,
        demo: &[u8],
        idx: &index::DemoIndex,
        checkpoint_tick: i32,
        ids: &[i32],
    ) -> Result<(Vec<u8>, Vec<(i32, u32, u32)>)> {
        self.materialise_entities(demo, idx, checkpoint_tick, ids, false)
    }

    /// As `insert_checkpoint_entities`, but for the first ordinary DEM_Packet at `tick`, whose
    /// entity message must be a non-delta (full) update.
    pub fn materialise_packet_entities(
        &self,
        demo: &[u8],
        idx: &index::DemoIndex,
        tick: i32,
        ids: &[i32],
    ) -> Result<(Vec<u8>, Vec<(i32, u32, u32)>)> {
        self.materialise_entities(demo, idx, tick, ids, true)
    }

    fn materialise_entities(
        &self,
        demo: &[u8],
        idx: &index::DemoIndex,
        checkpoint_tick: i32,
        ids: &[i32],
        ordinary: bool,
    ) -> Result<(Vec<u8>, Vec<(i32, u32, u32)>)> {
        let target = if ordinary {
            idx.frames
                .iter()
                .position(|f| f.cmd == CMD_PACKET && f.tick() == checkpoint_tick)
                .with_context(|| format!("no DEM_Packet at tick {checkpoint_tick}"))?
        } else {
            *idx.full_packets
                .iter()
                .find(|&&i| idx.frames[i].tick() == checkpoint_tick)
                .with_context(|| format!("no DEM_FullPacket at tick {checkpoint_tick}"))?
        };
        let new_state = || State {
            non_transmitted: BTreeSet::new(),
            entities: ahash::AHashMap::new(),
            classes: &self.classes,
            qf: &self.qf,
            huf: &self.huf,
            baselines: BTreeMap::new(),
            baseline_entries: Vec::new(),
            alternate_baselines: BTreeMap::new(),
            template: None,
            decoded_class_baselines: ahash::AHashMap::new(),
        };
        let mut tables = Tables::default();
        let mut sequential = new_state();
        // Entity state from sign-on packets only: the checkpoint's entity message is applied on
        // top of it (it updates sign-on entities without re-creating them).
        let mut signon = new_state();
        for frame in &idx.frames[..target] {
            match frame.cmd {
                CMD_STRING_TABLES => {
                    tables.overlay(CDemoStringTables::decode(payload(demo, frame)?.as_slice())?);
                    sequential.tables(&tables.snapshot);
                    signon.tables(&tables.snapshot);
                }
                CMD_FULL_PACKET => {
                    let full = CDemoFullPacket::decode(payload(demo, frame)?.as_slice())?;
                    if let Some(snapshot) = full.string_table {
                        tables.overlay(snapshot);
                        sequential.tables(&tables.snapshot);
                    }
                }
                CMD_SIGNON_PACKET | CMD_PACKET => {
                    let packet = CDemoPacket::decode(payload(demo, frame)?.as_slice())?;
                    for message in read_messages(packet.data())? {
                        match message.msg_type {
                            44 | 45 | 51 => {
                                tables.message(&message)?;
                                sequential.tables(&tables.snapshot);
                                signon.tables(&tables.snapshot);
                            }
                            55 => {
                                sequential
                                    .packet(&message.payload)
                                    .with_context(|| format!("sequential tick {}", frame.tick()))?;
                                if frame.cmd == CMD_SIGNON_PACKET {
                                    signon
                                        .packet(&message.payload)
                                        .context("sign-on entities")?;
                                }
                            }
                            _ => {}
                        }
                    }
                }
                _ => {}
            }
        }
        let frame = &idx.frames[target];
        let full = if ordinary {
            CDemoFullPacket {
                string_table: None,
                packet: Some(CDemoPacket::decode(payload(demo, frame)?.as_slice())?),
            }
        } else {
            CDemoFullPacket::decode(payload(demo, frame)?.as_slice())?
        };
        let mut checkpoint_tables = tables.clone();
        if let Some(snapshot) = full.string_table.clone() {
            checkpoint_tables.overlay(snapshot);
        }
        // The checkpoint's entity message updates entities it never creates: the client applies
        // it over its live entity list. Materialise it over the sequential state instead, so
        // the rewritten checkpoint is a self-contained snapshot.
        drop(signon);
        let mut checkpoint = sequential;
        checkpoint.tables(&checkpoint_tables.snapshot);
        let mut messages = read_messages(full.packet.clone().context("empty checkpoint")?.data())?;
        let at = messages
            .iter()
            .position(|m| m.msg_type == 55)
            .context("checkpoint has no entity message")?;
        let original = CsvcMsgPacketEntities::decode(messages[at].payload.as_slice())?;
        ensure!(
            !ordinary || !original.legacy_is_delta(),
            "the DEM_Packet entity message is a delta; only a full update can be materialised"
        );
        ensure!(
            original.alternate_baselines.is_empty(),
            "checkpoint carries alternate baselines; re-encoding would drop them"
        );
        eprintln!("checkpoint entity message: is_delta={} delta_from={} updated_entries={} sign-on entities={}",
            original.legacy_is_delta(), original.delta_from(), original.updated_entries(), checkpoint.entities.len());
        checkpoint
            .packet(&messages[at].payload)
            .context("checkpoint entities")?;
        let mut inserted = Vec::new();
        for &id in ids {
            let entity = checkpoint
                .entities
                .get(&id)
                .with_context(|| format!("entity {id} is not alive at the checkpoint"))?;
            inserted.push((id, entity.class, entity.serial));
        }
        eprintln!(
            "materialised checkpoint: {} entities (message listed {})",
            checkpoint.entities.len(),
            original.updated_entries()
        );
        let encoded = checkpoint.encode()?;
        let mut decoded = new_state();
        decoded.baselines = checkpoint.baselines.clone();
        decoded.baseline_entries = checkpoint.baseline_entries.clone();
        decoded.packet(&encoded)?;
        ensure!(
            decoded.entities.len() == checkpoint.entities.len(),
            "re-encoded checkpoint lost entities"
        );
        ensure!(
            decoded.non_transmitted == checkpoint.non_transmitted,
            "re-encoded checkpoint changed the non-transmitted set"
        );
        for (id, entity) in &checkpoint.entities {
            let other = decoded
                .entities
                .get(id)
                .with_context(|| format!("entity {id} missing after re-encode"))?;
            ensure!(
                other.class == entity.class && other.serial == entity.serial,
                "entity {id} identity changed"
            );
            ensure!(
                other.values.len() == entity.values.len(),
                "entity {id} field count changed"
            );
            for (key, bits) in &entity.values {
                let o = other
                    .values
                    .get(key)
                    .with_context(|| format!("entity {id} lost field {key:?}"))?;
                ensure!(
                    o.len == bits.len && o.bytes == bits.bytes,
                    "entity {id} field {key:?} changed"
                );
            }
        }
        messages[at].payload = encoded;
        let packet = CDemoPacket {
            data: Some(write_messages(&messages).into()),
        };
        let (command, rebuilt) = if ordinary {
            (CMD_PACKET, packet.encode_to_vec())
        } else {
            (
                CMD_FULL_PACKET,
                CDemoFullPacket {
                    string_table: full.string_table,
                    packet: Some(packet),
                }
                .encode_to_vec(),
            )
        };
        let mut out = demo[..16].to_vec();
        let mut offsets = BTreeMap::new();
        for f in &idx.frames {
            offsets.insert(f.frame_offset, out.len() as u64);
            if f.index == target {
                out.extend_from_slice(&frame_header(
                    command,
                    false,
                    f.tick_raw,
                    rebuilt.len() as u32,
                ));
                out.extend_from_slice(&rebuilt);
            } else {
                out.extend_from_slice(f.bytes(demo));
            }
        }
        for at in [8usize, 12] {
            let old = u32::from_le_bytes(demo[at..at + 4].try_into()?) as u64;
            if old != 0 {
                let new = *offsets
                    .get(&old)
                    .context("header offset does not start a frame")?;
                out[at..at + 4].copy_from_slice(&u32::try_from(new)?.to_le_bytes());
            }
        }
        Ok((out, inserted))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn scheduled_bools_roundtrip_exactly_one_bit_through_actual_decoder() {
        let qf = QfMapper { idx: 0, map: Default::default() };
        for value in [false, true] {
            let bits = encode_scheduled_bool(value, &Decoder::BooleanDecoder).unwrap();
            assert_eq!(bits.len, 1);
            assert_eq!(bits.bytes.as_slice(), &[u8::from(value)]);
            let mut reader = Bitreader::new(&bits.bytes);
            let before = reader.bits_remaining().unwrap();
            assert!(matches!(reader.decode(&Decoder::BooleanDecoder, &qf).unwrap(),
                Variant::Bool(actual) if actual == value));
            assert_eq!(before - reader.bits_remaining().unwrap(), 1);
            assert_eq!(reader.read_nbits(7).unwrap(), 0);
        }
    }

    #[test]
    fn scheduled_bools_reject_non_boolean_schema_decoders() {
        for decoder in [
            Decoder::UnsignedDecoder, Decoder::Unsigned64Decoder, Decoder::BaseDecoder,
            Decoder::CentityHandleDecoder, Decoder::NoscaleDecoder, Decoder::SignedDecoder,
            Decoder::StringDecoder, Decoder::FloatSimulationTimeDecoder,
            Decoder::QuantalizedFloatDecoder(0),
        ] {
            for value in [false, true] {
                assert!(encode_scheduled_bool(value, &decoder).is_err());
            }
        }
    }

    #[test]
    fn scheduled_strings_roundtrip_through_the_actual_decoder() {
        for value in ["", "active_weapon", "weapon_é"] {
            let bits = encode_scheduled_string(value).unwrap();
            let mut reader = Bitreader::new(&bits.bytes);
            assert_eq!(reader.read_string().unwrap(), value);
            assert_eq!(bits.len, (value.len() + 1) * 8);
        }
    }

    #[test]
    fn scheduled_strings_roundtrip_without_byte_alignment() {
        let bits = encode_scheduled_string("active_weapon").unwrap();
        let mut writer = BitWriter::new();
        writer.write_nbits(5, 3);
        writer.write_bytes(&bits.bytes);
        writer.write_nbits(6, 3);
        let bytes = writer.finish();
        let mut reader = Bitreader::new(&bytes);
        assert_eq!(reader.read_nbits(3).unwrap(), 5);
        assert_eq!(reader.read_string().unwrap(), "active_weapon");
        assert_eq!(reader.read_nbits(3).unwrap(), 6);
    }

    #[test]
    fn scheduled_strings_reject_nul_and_excessive_byte_length() {
        assert!(encode_scheduled_string("active\0weapon").is_err());
        assert!(encode_scheduled_string(&"é".repeat(513)).is_err());
        assert!(encode_scheduled_string(&"a".repeat(1024)).is_ok());
    }

    fn audit_query(tick: i32, entity_id: i32, class_id: u32, serial: u32) -> EntityFieldAuditQuery {
        EntityFieldAuditQuery {
            tick,
            entity_id,
            class_id,
            serial,
            field_paths: vec![vec![1]],
        }
    }

    fn audit_entity(class: u32, serial: u32) -> Entity {
        Entity {
            class,
            serial,
            unknown: 0,
            values: BTreeMap::new(),
        }
    }

    #[test]
    fn entity_field_audit_includes_unchanged_resident_at_next_packet_tick() {
        let query = audit_query(34, 368, 73, 420);
        let mut entities = ahash::AHashMap::new();
        entities.insert(368, audit_entity(73, 420));

        assert!(matching_entity_field_audits(&[query.clone()], &entities, 34, false).is_empty());
        let queries = [query];
        let matches = matching_entity_field_audits(&queries, &entities, 34, true);
        assert_eq!(matches.len(), 1);
        assert_eq!(matches[0].1.serial, 420);
    }

    #[test]
    fn entity_field_audit_rejects_deleted_and_reused_entity_indices() {
        let query = audit_query(34, 368, 73, 420);
        let entities = ahash::AHashMap::new();
        assert!(matching_entity_field_audits(&[query.clone()], &entities, 34, true).is_empty());

        let mut entities = ahash::AHashMap::new();
        entities.insert(368, audit_entity(73, 421));
        assert!(matching_entity_field_audits(&[query.clone()], &entities, 34, true).is_empty());
        entities.insert(368, audit_entity(74, 420));
        assert!(matching_entity_field_audits(&[query], &entities, 34, true).is_empty());
    }

    #[test]
    fn entity_field_audit_reads_values_after_final_packet_updates() {
        let query = audit_query(34, 368, 73, 420);
        let mut entities = ahash::AHashMap::new();
        let mut current = audit_entity(73, 420);
        current.values.insert(
            SmallPath::from_slice(&[1]),
            Bits {
                bytes: smallvec::smallvec![0x2a],
                len: 8,
            },
        );
        entities.insert(368, current);

        let queries = [query];
        let matches = matching_entity_field_audits(&queries, &entities, 34, true);
        assert_eq!(matches.len(), 1);
        assert_eq!(matches[0].1.values.get(&SmallPath::from_slice(&[1])).unwrap().bytes.as_slice(), &[0x2a]);
    }

    #[test]
    fn scheduled_u64_preserves_varint_boundaries_without_narrowing() {
        let qf = QfMapper {
            idx: 0,
            map: Default::default(),
        };
        for value in [
            0,
            1,
            127,
            128,
            u32::MAX as u64,
            u32::MAX as u64 + 1,
            1u64 << 63,
            u64::MAX,
        ] {
            let bits = encode_scheduled_u64(value, &Decoder::Unsigned64Decoder).unwrap();
            assert_eq!(
                decode_stored_u64(&bits, &Decoder::Unsigned64Decoder, &qf).unwrap(),
                value
            );
        }
    }

    #[test]
    fn scheduled_u64_rejects_other_schema_decoders() {
        for decoder in [
            Decoder::UnsignedDecoder,
            Decoder::BaseDecoder,
            Decoder::CentityHandleDecoder,
            Decoder::NoscaleDecoder,
        ] {
            assert!(encode_scheduled_u64(1, &decoder).is_err());
        }
    }

    #[test]
    fn scheduled_time_ticks_preserve_exact_varint_wire_values() {
        for (value, expected) in [
            (0, vec![0x00]),
            (23356, vec![0xbc, 0xb6, 0x01]),
            (114171, vec![0xfb, 0xfb, 0x06]),
            (u32::MAX, vec![0xff, 0xff, 0xff, 0xff, 0x0f]),
        ] {
            let bits =
                encode_scheduled_time_ticks(value, &Decoder::FloatSimulationTimeDecoder).unwrap();
            assert_eq!(bits.bytes.as_slice(), expected.as_slice());
            assert_eq!(bits.len, expected.len() * 8);
            let mut reader = Bitreader::new(&bits.bytes);
            assert_eq!(reader.read_varint().unwrap(), value);
            assert_eq!(reader.bits_remaining().unwrap(), 0);
        }
    }

    #[test]
    fn scheduled_time_ticks_reject_non_time_schema_decoders() {
        for decoder in [
            Decoder::UnsignedDecoder,
            Decoder::Unsigned64Decoder,
            Decoder::BaseDecoder,
            Decoder::CentityHandleDecoder,
            Decoder::NoscaleDecoder,
            Decoder::SignedDecoder,
        ] {
            assert!(encode_scheduled_time_ticks(23356, &decoder).is_err());
        }
    }

    #[test]
    fn baseline_stored_model_handle_satisfies_only_its_exact_manifest_guard() {
        let baseline_model_handle = 0x00a1_b2c3_d4e5_u64;
        let encoded = encode_varint_u64(baseline_model_handle);
        let qf = QfMapper {
            idx: 0,
            map: Default::default(),
        };
        let decoded = decode_stored_u64(&encoded, &Decoder::Unsigned64Decoder, &qf).unwrap();
        assert_eq!(decoded, baseline_model_handle);
        assert!(model_handle_matches_guard(
            Some(decoded),
            baseline_model_handle
        ));
        assert!(!model_handle_matches_guard(
            Some(decoded),
            baseline_model_handle ^ 1
        ));
    }

    #[test]
    fn create_schedule_matches_every_exact_copy_but_never_an_absent_or_reused_serial() {
        let row = ScheduledFieldWrite {
            tick: 1550,
            entity_id: 341,
            class_id: 195,
            serial: 632,
            field_path: SmallPath::from_slice(&[101]),
            value: ScheduledScalar::U32(11),
        };
        // Ordinary packet and FullPacket checkpoint entries are two views of the
        // same extant create; each must qualify independently.
        assert!(scheduled_create_copy_matches(&row, 1550, 341, 195, 632));
        assert!(scheduled_create_copy_matches(&row, 1550, 341, 195, 632));
        // A numerically reused entity index is a different lifetime, and an absent
        // entity has no create entry to match at all.
        assert!(!scheduled_create_copy_matches(&row, 1550, 341, 195, 633));
        assert!(!scheduled_create_copy_matches(&row, 1550, 341, 196, 632));
        assert!(!scheduled_create_copy_matches(&row, 1551, 341, 195, 632));
        assert!(!scheduled_create_copy_matches(&row, 1550, 342, 195, 632));
    }

    #[test]
    fn create_only_schedule_targets_create_copy_and_preserves_same_tick_delta() {
        // A same-tick ordinary delta may legitimately write the same field after
        // the create. Create-only repairs must land on extant create copies and
        // leave that delta to the original stream unchanged.
        assert!(scheduled_write_targets_entry(false, true, 2));
        assert!(!scheduled_write_targets_entry(false, true, 0));
        assert!(!scheduled_write_targets_entry(false, true, 1));
        // Existing modes retain their established delta and opt-in create rules.
        assert!(scheduled_write_targets_entry(false, false, 0));
        assert!(!scheduled_write_targets_entry(false, false, 2));
        assert!(scheduled_write_targets_entry(true, false, 2));
    }

    fn graft_pool_test_tick(
        inherited: Vec<(Vec<i32>, Bits)>,
        desired: &[Vec<u8>],
        previous: &mut Option<Vec<Vec<u8>>>,
        checkpoint: bool,
        cached: &mut BTreeMap<Vec<i32>, Bits>,
    ) -> Vec<(Vec<i32>, Bits)> {
        let mut kept = inherited;
        observe_slot_pool_input(previous, &kept, 12, 58, checkpoint);
        let mut writes = slot_pool_writes(
            desired,
            if checkpoint {
                None
            } else {
                previous.as_deref()
            },
            12,
            58,
        );
        // Same authored dynamic and active-slot writes as the slot-stream branch.
        writes.push((vec![12, 59], encode_varint(4)));
        writes.extend((0..4).map(|i| (vec![12, 59, i], encode_varint(42 + i as u32))));
        writes.push((vec![12, 60], encode_varint(1)));
        for (path, bits) in writes {
            if path == [12, 58] || path == [12, 59] {
                let len = if path[1] == 58 { desired.len() } else { 4 };
                prune_vector_delta(&mut kept, &path, len);
            }
            if let Some(old) = kept.iter_mut().find(|(p, _)| *p == path) {
                old.1 = bits;
            } else {
                kept.push((path, bits));
            }
        }
        kept.sort_by(|a, b| a.0.cmp(&b.0));
        // Decode the outgoing wire, not the desired table, into resident state.
        let huf = create_huffman_lookup_table().to_vec();
        let mut writer = BitWriter::new();
        encode_paths(&mut writer, kept.iter().map(|(p, _)| p), &huf).unwrap();
        for (_, value) in &kept {
            append_bits(&mut writer, value);
        }
        let wire = writer.finish();
        let mut reader = Bitreader::new(&wire);
        let fps = paths(&mut reader, &huf).unwrap();
        for fp in fps {
            let path = fp.path[..=fp.last].to_vec();
            let value = if path.starts_with(&[12, 58]) && path.len() == 4 {
                let len = reader.read_varint().unwrap() as usize;
                let bytes = (0..len)
                    .map(|_| reader.read_nbits(8).unwrap() as u8)
                    .collect::<Vec<_>>();
                encode_binary_block(&bytes)
            } else {
                let value = reader.read_varint().unwrap();
                if path == [12, 58] || path == [12, 59] {
                    cached.retain(|child, _| vector_child_in_bounds(child, &path, value as usize));
                }
                encode_varint(value)
            };
            cached.insert(path, value);
        }
        *previous = Some(desired.to_vec());
        kept
    }

    #[test]
    fn unchanged_scheduled_pool_overrides_inherited_old_graft_and_checkpoint() {
        let desired = vec![vec![0xb1, 0xb2], vec![0xb3]];
        for checkpoint in [false, true] {
            let mut previous = None;
            let mut cached = BTreeMap::new();
            graft_pool_test_tick(Vec::new(), &desired, &mut previous, false, &mut cached);
            // The second scheduled tick asks for the same B table, but the base
            // demo contains an old A pool delta (including an oversized tail).
            let old = vec![
                (vec![12, 58], encode_varint(3)),
                (vec![12, 58, 0, 0], encode_binary_block(&[0xa1])),
                (vec![12, 58, 1, 0], encode_binary_block(&[0xa2])),
                (vec![12, 58, 2, 0], encode_binary_block(&[0xa3])),
                (vec![12, 59], encode_varint(8)),
                (vec![12, 59, 7], encode_varint(99)),
                (vec![12, 60], encode_varint(2)),
                (vec![99], encode_varint(123)),
            ];
            let emitted =
                graft_pool_test_tick(old, &desired, &mut previous, checkpoint, &mut cached);
            assert!(cached[&vec![12, 58]] == encode_varint(2));
            assert_eq!(
                binary_block(&cached[&vec![12, 58, 0, 0]]),
                Some(desired[0].clone())
            );
            assert_eq!(
                binary_block(&cached[&vec![12, 58, 1, 0]]),
                Some(desired[1].clone())
            );
            assert!(!cached.contains_key(&vec![12, 58, 2, 0]));
            assert!(cached[&vec![12, 59]] == encode_varint(4));
            assert!(!cached.contains_key(&vec![12, 59, 7]));
            assert!(cached[&vec![12, 60]] == encode_varint(1));
            assert!(cached[&vec![99]] == encode_varint(123));
            assert!(emitted
                .iter()
                .any(|(p, b)| *p == [12, 58] && *b == encode_varint(2)));
            assert_eq!(previous, Some(desired.clone()));
        }
    }

    #[test]
    fn unscheduled_pool_write_invalidates_cache_without_editing_input() {
        let desired = vec![vec![0xb1], vec![0xb2]];
        let mut previous = Some(desired.clone());
        let inherited = vec![(vec![12, 58, 0, 0], encode_binary_block(&[0xa1]))];
        let before = inherited.clone();
        // Observation also runs on a selected pawn's unscheduled updates, but
        // authoring remains behind the existing exact tick/class/serial guard.
        observe_slot_pool_input(&mut previous, &inherited, 12, 58, false);
        assert!(inherited == before);
        assert_eq!(previous, None);
        let next = slot_pool_writes(&desired, previous.as_deref(), 12, 58);
        assert_eq!(next.len(), 3); // complete B pool, even with no new incoming delta
        let mut other = Some(desired.clone());
        observe_slot_pool_input(&mut other, &inherited, 9, 32, false);
        assert_eq!(other, Some(desired));
    }

    #[test]
    fn unscheduled_checkpoint_without_pool_delta_invalidates_cache() {
        let desired = vec![vec![0xb1], vec![0xb2]];
        let mut previous = Some(desired.clone());
        observe_slot_pool_input(&mut previous, &[], 12, 58, true);
        assert_eq!(previous, None);
        let next = slot_pool_writes(&desired, previous.as_deref(), 12, 58);
        assert_eq!(next.len(), 3);
    }

    #[test]
    fn pose_vector_shrink_prunes_same_packet_children_on_the_wire() {
        // The original update contains all 96 bytes. Replacing only its size and
        // first 64 values used to leave 32 illegal children in the same delta.
        let vector = vec![12, 59];
        let mut fields = vec![(vector.clone(), encode_varint(64))];
        fields.extend((0..96).map(|i| (vec![12, 59, i], encode_varint(i as u32))));
        fields.push((vec![12, 60], encode_varint(7)));
        prune_vector_delta(&mut fields, &vector, 64);
        let huf = create_huffman_lookup_table().to_vec();
        let mut writer = BitWriter::new();
        writer.write_u_bit_var(152);
        writer.write_nbits(0, 2); // entity update
        encode_paths(&mut writer, fields.iter().map(|(p, _)| p), &huf).unwrap();
        for (_, value) in &fields {
            append_bits(&mut writer, value);
        }
        let message = CsvcMsgPacketEntities {
            updated_entries: Some(1),
            entity_data: Some(writer.finish().into()),
            ..Default::default()
        };
        let encoded = message.encode_to_vec();
        let decoded = CsvcMsgPacketEntities::decode(encoded.as_slice()).unwrap();
        let mut reader = Bitreader::new(decoded.entity_data());
        assert_eq!(reader.read_u_bit_var().unwrap(), 152);
        assert_eq!(reader.read_nbits(2).unwrap(), 0);
        let decoded_paths = paths(&mut reader, &huf).unwrap();
        let mut length = None;
        let mut child_count = 0;
        for fp in decoded_paths {
            let path = &fp.path[..=fp.last];
            let value = reader.read_varint().unwrap();
            if path == vector {
                length = Some(value);
            } else if path.starts_with(&vector) {
                assert!(
                    (path[2] as u32) < length.unwrap(),
                    "native out-of-bounds child"
                );
                assert_eq!(path[2] as u32, value);
                child_count += 1;
            } else {
                assert_eq!(path, &[12, 60]);
                assert_eq!(value, 7);
            }
        }
        assert_eq!(length, Some(64));
        assert_eq!(child_count, 64);
    }

    #[test]
    fn topology_vector_shrink_removes_nested_children_but_keeps_siblings() {
        let mut fields = vec![
            (vec![12, 58], encode_varint(1)),
            (vec![12, 58, 0, 0], encode_binary_block(&[1, 2])),
            (vec![12, 58, 1, 0], encode_binary_block(&[3, 4])),
            (vec![12, 59, 95], encode_varint(17)),
        ];
        prune_vector_delta(&mut fields, &[12, 58], 1);
        assert_eq!(
            fields.iter().map(|(p, _)| p.clone()).collect::<Vec<_>>(),
            vec![vec![12, 58], vec![12, 58, 0, 0], vec![12, 59, 95]]
        );
        prune_vector_delta(&mut fields, &[12, 58], 0);
        assert_eq!(fields.len(), 2);
        prune_vector_delta(&mut fields, &[12, 59], 128);
        assert_eq!(fields.len(), 2); // expansion must preserve existing values
    }

    #[test]
    fn empty_checkpoint_snapshot_preserves_signon_instancebaseline() {
        let classes = [];
        let qf = QfMapper {
            idx: 0,
            map: Default::default(),
        };
        let huf = [];
        let mut state = State {
            non_transmitted: BTreeSet::new(),
            entities: ahash::AHashMap::new(),
            classes: &classes,
            qf: &qf,
            huf: &huf,
            baselines: BTreeMap::new(),
            baseline_entries: Vec::new(),
            alternate_baselines: BTreeMap::new(),
            template: None,
            decoded_class_baselines: ahash::AHashMap::new(),
        };
        let table = |data: u8| CDemoStringTables {
            tables: vec![csgoproto::c_demo_string_tables::TableT {
                table_name: Some("instancebaseline".into()),
                items: vec![csgoproto::c_demo_string_tables::ItemsT {
                    str: Some("45".into()),
                    data: Some(vec![data].into()),
                }],
                ..Default::default()
            }],
            ..Default::default()
        };
        state.tables(&table(7));
        assert_eq!(state.baseline(421, 45).unwrap(), Some(&[7][..]));
        state.tables(&CDemoStringTables::default());
        assert_eq!(state.baseline(421, 45).unwrap(), Some(&[7][..]));
        state.tables(&table(9));
        assert_eq!(state.baseline(421, 45).unwrap(), Some(&[9][..]));
    }

    #[test]
    fn a_binary_block_round_trips_at_every_length_that_changes_the_varint() {
        // Lengths either side of the one and two byte varint boundary, plus a real topology blob,
        // because appending a task is precisely the case where the blob grows across that edge.
        let topology: &[u8] = &[
            0x15, 0x43, 0x08, 0x27, 0x88, 0x70, 0x06, 0x39, 0xa0, 0x84, 0x70, 0x0e, 0x42, 0x26,
            0x05, 0xa5, 0x56, 0x40, 0xac, 0x39, 0x57, 0x1e,
        ];
        let mut cases: Vec<Vec<u8>> = vec![
            vec![],
            vec![0xff],
            vec![7; 126],
            vec![7; 127],
            vec![7; 128],
            vec![7; 300],
            topology.to_vec(),
        ];
        // And one longer than any real blob, to be sure the length prefix is not assumed single byte.
        cases.push(vec![0xab; 1000]);

        for blob in cases {
            let bits = encode_binary_block(&blob);
            assert_eq!(
                bits.len,
                bits.bytes.len() * 8,
                "bit count disagrees with bytes"
            );
            assert_eq!(
                binary_block(&bits).as_deref(),
                Some(blob.as_slice()),
                "round trip failed at length {}",
                blob.len()
            );
        }
    }

    #[test]
    fn restoring_alternates_keeps_live_overrides_and_entity_data() {
        let mut packet = CsvcMsgPacketEntities {
            entity_data: Some(vec![1, 2, 3].into()),
            alternate_baselines: vec![csgoproto::csvc_msg_packet_entities::AlternateBaselineT {
                entity_index: Some(98),
                baseline_index: Some(42),
            }],
            ..Default::default()
        };
        restore_alternates(&mut packet, &BTreeMap::from([(98, 37), (203, 34)]));
        assert_eq!(packet.entity_data(), &[1, 2, 3]);
        assert_eq!(
            packet
                .alternate_baselines
                .iter()
                .map(|b| (b.entity_index(), b.baseline_index()))
                .collect::<Vec<_>>(),
            [(98, 42), (203, 34)]
        );
    }

    #[test]
    fn network_create_baseline_survives_unrelated_checkpoint_and_changes_on_update() {
        let mut bits = BitWriter::new();
        bits.write_nbits(1, 1); // sequential slot zero
        bits.write_nbits(1, 1); // key present
        bits.write_nbits(0, 1); // literal key
        for byte in b"45\0" { bits.write_nbits(*byte as u32, 8); }
        bits.write_nbits(1, 1); // data present
        bits.write_nbits(1, 17); // one byte
        bits.write_nbits(7, 8);
        let create = csgoproto::CsvcMsgCreateStringTable {
            name: Some("instancebaseline".into()), num_entries: Some(1),
            string_data: Some(bits.finish().into()), ..Default::default()
        };
        let mut tables = Tables::default();
        tables.message(&NetMessage { msg_type: 44, payload: create.encode_to_vec() }).unwrap();
        assert_eq!(tables.snapshot.tables[0].items[0].str(), "45");
        assert_eq!(tables.snapshot.tables[0].items[0].data(), &[7]);
        tables.overlay(CDemoStringTables { tables: vec![csgoproto::c_demo_string_tables::TableT {
            table_name: Some("unrelated".into()), ..Default::default()
        }], ..Default::default() });
        assert_eq!(tables.snapshot.tables.iter().find(|t| t.table_name() == "instancebaseline").unwrap().items[0].data(), &[7]);

        let mut update_bits = BitWriter::new();
        update_bits.write_nbits(1, 1); // slot zero
        update_bits.write_nbits(0, 1); // keep prior key
        update_bits.write_nbits(1, 1); // data present
        update_bits.write_nbits(1, 17);
        update_bits.write_nbits(9, 8);
        let update = csgoproto::CsvcMsgUpdateStringTable { table_id: Some(0), num_changed_entries: Some(1),
            string_data: Some(update_bits.finish().into()) };
        tables.message(&NetMessage { msg_type: 45, payload: update.encode_to_vec() }).unwrap();
        let item = &tables.snapshot.tables.iter().find(|t| t.table_name() == "instancebaseline").unwrap().items[0];
        assert_eq!(item.str(), "45");
        assert_eq!(item.data(), &[9]);
    }

    #[test]
    fn string_table_explicit_indices_are_absolute_and_values_can_omit_keys() {
        let mut tables = Tables::default();
        tables.formats.push(TableFormat {
            name: Some("instancebaseline".into()),
            ..Default::default()
        });
        tables
            .snapshot
            .tables
            .push(csgoproto::c_demo_string_tables::TableT {
                table_name: Some("instancebaseline".into()),
                items: (0..4)
                    .map(|i| csgoproto::c_demo_string_tables::ItemsT {
                        str: Some(i.to_string()),
                        data: Some(vec![i as u8].into()),
                    })
                    .collect(),
                ..Default::default()
            });
        let mut bits = BitWriter::new();
        // Absolute index 3, followed by absolute index 1; each retains its key.
        for (index, value) in [(3, 99), (1, 42)] {
            bits.write_nbits(0, 1);
            bits.write_varint(index - 1);
            bits.write_nbits(0, 1);
            bits.write_nbits(1, 1);
            bits.write_nbits(1, 17);
            bits.write_nbits(value, 8);
        }
        let update = csgoproto::CsvcMsgUpdateStringTable {
            table_id: Some(0),
            num_changed_entries: Some(2),
            string_data: Some(bits.finish().into()),
        };
        tables
            .message(&NetMessage {
                msg_type: 45,
                payload: update.encode_to_vec(),
            })
            .unwrap();
        let items = &tables.snapshot.tables[0].items;
        assert_eq!(items.len(), 4);
        assert_eq!(items[3].str(), "3");
        assert_eq!(items[3].data(), &[99]);
        assert_eq!(items[1].str(), "1");
        assert_eq!(items[1].data(), &[42]);
        assert_eq!(items[2].data(), &[2]);
    }

    #[test]
    fn non_transmitted_delta_accumulates_and_snapshot_roundtrips() {
        let classes = [];
        let qf = QfMapper {
            idx: 0,
            map: Default::default(),
        };
        let huf = [];
        let mut state = State {
            non_transmitted: BTreeSet::new(),
            entities: ahash::AHashMap::new(),
            classes: &classes,
            qf: &qf,
            huf: &huf,
            baselines: BTreeMap::new(),
            baseline_entries: Vec::new(),
            alternate_baselines: BTreeMap::new(),
            template: None,
            decoded_class_baselines: ahash::AHashMap::new(),
        };
        state.baselines.insert(43, vec![10]);
        state.baseline_entries = vec![vec![20], vec![30]];
        state.alternate_baselines.insert(98, 1);
        assert_eq!(state.baseline(98, 43).unwrap(), Some([30].as_slice()));
        assert_eq!(state.baseline(99, 43).unwrap(), Some([10].as_slice()));
        for command in [1, 3] {
            let mut bits = BitWriter::new();
            bits.write_u_bit_var(98);
            bits.write_nbits(command, 2);
            state
                .packet(
                    &CsvcMsgPacketEntities {
                        updated_entries: Some(1),
                        entity_data: Some(bits.finish().into()),
                        ..Default::default()
                    }
                    .encode_to_vec(),
                )
                .unwrap();
            assert_eq!(state.alternate_baselines.contains_key(&98), command == 1);
        }
        for entries in [
            vec![(67, true), (501, true)],
            vec![(67, false), (400, true)],
        ] {
            let mut bits = BitWriter::new();
            let mut previous = -1;
            for &(id, value) in &entries {
                bits.write_u_bit_var((id - previous - 1) as u32);
                bits.write_nbits(value as u32, 1);
                previous = id;
            }
            let packet = CsvcMsgPacketEntities {
                updated_entries: Some(0),
                non_transmitted_entities: Some(
                    csgoproto::csvc_msg_packet_entities::NonTransmittedEntitiesT {
                        header_count: Some(entries.len() as i32),
                        data: Some(bits.finish().into()),
                    },
                ),
                ..Default::default()
            };
            state.packet(&packet.encode_to_vec()).unwrap();
        }
        assert_eq!(state.non_transmitted, BTreeSet::from([400, 501]));
        let encoded = state.encode().unwrap();
        state.non_transmitted.clear();
        state.packet(&encoded).unwrap();
        assert_eq!(state.non_transmitted, BTreeSet::from([400, 501]));
        assert_eq!(
            CsvcMsgPacketEntities::decode(encoded.as_slice())
                .unwrap()
                .delta_from,
            None
        );
    }

    #[test]
    fn encode_paths_roundtrips_compact_opcodes_and_fallbacks() {
        let huf = create_huffman_lookup_table();
        let sample_paths: Vec<Vec<i32>> = vec![
            vec![0],
            vec![1],
            vec![3],
            vec![6],
            vec![10],
            vec![16],
            vec![16, 0],
            vec![16, 4],
            vec![17, 0],
            vec![18, 9],
            vec![21, 0],
            vec![24, 3],
            vec![24, 3, 2, 1],
            vec![24, 3, 2, 0], // non-topo fallback (36)
            vec![24, 3, 3],    // pop 1, +1 (27)
            vec![24, 3, 7],    // pop? no, same len +4 (3)
            vec![24, 5],       // pop 1, +2 (28)
            vec![25],          // pop all but one, +1 (29)
            vec![25, 1, 2],
            vec![30],          // pop all but one, +5 (30)
            vec![30, 1, 2, 3],
            vec![30, 2],       // pop 2, +1 (33)
            vec![30, 2, 1, 4],
            vec![30, 6],       // pop 2, +4 (34)
            vec![30, 5, 1],    // push fallback non-mono on same prefix (26)
            vec![30, 2],       // pop fallback decreasing (35)
        ];
        let mut writer = BitWriter::new();
        encode_paths(&mut writer, sample_paths.iter(), &huf).unwrap();
        let bytes = writer.finish();
        let mut reader = Bitreader::new(&bytes);
        let decoded: Vec<Vec<i32>> = paths(&mut reader, &huf)
            .unwrap()
            .into_iter()
            .map(|fp| fp.path[..=fp.last].to_vec())
            .collect();
        assert_eq!(decoded, sample_paths);
    }
}

#[path = "boundary_ordered_lifecycle.rs"]
mod ordered_lifecycle;
pub use ordered_lifecycle::{ordered_entity_creates_for_classes, ordered_entity_lifecycle, ordered_entity_lifecycle_class};
pub(crate) use ordered_lifecycle::{
    filter_ordered_entries_for_class, ordered_entity_lifecycle_data,
    scan_ordered_entity_lifecycle, scan_ordered_entity_lifecycle_and_packets, OrderedEntry,
};

#[path = "boundary_unified_scan.rs"]
mod unified_scan;
pub(crate) use unified_scan::{
    scan_unified_upgrader_data_using_builder, UnifiedCreateSnapshot, UnifiedScanRequest,
    UnifiedScanResult,
};
#[cfg(all(test, feature = "fixture-tests"))]
pub(crate) use unified_scan::scan_unified_upgrader_data;

#[cfg(test)]
mod pass7_smallpath_compact_tests {
    use super::*;

    #[test]
    fn small_path_orders_identically_to_vec_and_compact_val_matches() {
        let mut samples: Vec<Vec<i32>> = vec![
            vec![0],
            vec![1, 2],
            vec![1, 2, 0],
            vec![1, 3],
            vec![10, 0, 5, 7],
            vec![10, 0, 5, 7, 1, 2, 3],
        ];
        let mut smalls: Vec<SmallPath> = samples.iter().map(|s| SmallPath::from_slice(s)).collect();
        samples.sort();
        smalls.sort();
        let back: Vec<Vec<i32>> = smalls.iter().map(|s| s.to_vec()).collect();
        assert_eq!(back, samples);

        for (v, expected) in [
            (Variant::Bool(true), CompactVal::Bool(true)),
            (Variant::I32(-42), CompactVal::I32(-42)),
            (Variant::U32(99), CompactVal::U32(99)),
            (Variant::U64(0x1234_5678_9abc), CompactVal::U64(0x1234_5678_9abc)),
            (Variant::F32(1.5), CompactVal::F32(1.5)),
            (Variant::VecXYZ([1.0, -2.5, 3.25]), CompactVal::Vec3([1.0, -2.5, 3.25])),
        ] {
            let c = CompactVal::from_variant(&v);
            assert_eq!(c, expected);
            let s = format!("{v:?}");
            assert_eq!(CompactVal::from_debug_str(&s), expected);
        }
    }

    #[cfg(feature = "fixture-tests")]
    #[test]
    fn serialized_entities_o1_skip_matches_field_walk_on_test_demo() {
        let base = std::path::Path::new(env!("CARGO_MANIFEST_DIR"));
        let demo_path = [
            base.join("../src/demoparser_rust/src/parser/test_demo.dem"),
            base.join("../src/parser/test_demo.dem"),
        ]
        .into_iter()
        .find(|p| p.is_file())
        .expect("test_demo.dem present in workspace");
        let demo = std::fs::read(&demo_path).unwrap();
        let idx = index::DemoIndex::build(&demo).unwrap();
        let builder = BoundaryBuilder::new_schema_only(&demo).unwrap();

        let wanted_set: ahash::AHashSet<&str> =
            ["m_hPlayerPawn", "m_iItemDefinitionIndex", "m_iState", "m_bInReload"]
                .into_iter()
                .collect();
        let class_mask: Vec<bool> = vec![true; builder.classes.len()];
        let lookups: Vec<Option<ClassAg2FieldLookup>> = builder
            .classes
            .iter()
            .map(|c| Some(ClassAg2FieldLookup::from_serializer(&c.serializer, &wanted_set)))
            .collect();

        let mut st_ser = State {
            classes: &builder.classes,
            qf: &builder.qf,
            huf: &builder.huf,
            entities: ahash::AHashMap::new(),
            baselines: BTreeMap::new(),
            baseline_entries: Vec::new(),
            alternate_baselines: BTreeMap::new(),
            non_transmitted: BTreeSet::new(),
            template: None,
            decoded_class_baselines: ahash::AHashMap::new(),
        };
        let mut st_walk = State {
            classes: &builder.classes,
            qf: &builder.qf,
            huf: &builder.huf,
            entities: ahash::AHashMap::new(),
            baselines: BTreeMap::new(),
            baseline_entries: Vec::new(),
            alternate_baselines: BTreeMap::new(),
            non_transmitted: BTreeSet::new(),
            template: None,
            decoded_class_baselines: ahash::AHashMap::new(),
        };

        let events_list = entity_events(&demo, &idx).unwrap();
        let first_pawn = events_list
            .iter()
            .find(|e| e.class_name == "CCSPlayerPawn" && e.kind == "create")
            .unwrap();
        let hp_path = builder.classes[first_pawn.class_id as usize]
            .serializer
            .fields
            .iter()
            .position(|f| field_name_ref(f).ends_with("m_iHealth"))
            .map(|i| SmallPath::from_slice(&[i as i32]))
            .unwrap();
        let sched = vec![ScheduledFieldWrite {
            tick: first_pawn.tick + 10,
            entity_id: first_pawn.entity,
            class_id: first_pawn.class_id,
            serial: first_pawn.serial,
            field_path: hp_path,
            value: ScheduledScalar::I32(88),
        }];
        let mut ed_ser = EntityEditor::new(
            &builder,
            EntityEdit {
                scheduled_writes: sched.clone(),
                scheduled_write_is_create: vec![false],
                replace_scheduled_delta_writes: true,
                skip_verify_rebuilt: true,
                ..Default::default()
            },
        );
        let mut ed_walk = EntityEditor::new(
            &builder,
            EntityEdit {
                scheduled_writes: sched,
                scheduled_write_is_create: vec![false],
                replace_scheduled_delta_writes: true,
                skip_verify_rebuilt: true,
                ..Default::default()
            },
        );

        let mut tables = Tables::default();
        let mut decoder = snap::raw::Decoder::new();
        let mut dec_buf = Vec::new();
        let mut checked_entity_msgs = 0usize;
        let decompress_into =
            |frame: &FrameRef, decoder: &mut snap::raw::Decoder, dec_buf: &mut Vec<u8>| -> Vec<u8> {
                let raw = frame.payload(&demo);
                if frame.compressed {
                    let len = snap::raw::decompress_len(raw).unwrap();
                    if dec_buf.len() < len {
                        dec_buf.resize(len, 0);
                    }
                    let n = decoder.decompress(raw, dec_buf).unwrap();
                    dec_buf[..n].to_vec()
                } else {
                    raw.to_vec()
                }
            };

        for frame in idx.frames.iter().take(400) {
            match frame.cmd {
                CMD_STRING_TABLES => {
                    let raw = decompress_into(frame, &mut decoder, &mut dec_buf);
                    tables.overlay(CDemoStringTables::decode(raw.as_slice()).unwrap());
                    st_ser.tables(&tables.snapshot);
                    st_walk.tables(&tables.snapshot);
                    ed_ser.state.tables(&tables.snapshot);
                    ed_walk.state.tables(&tables.snapshot);
                }
                CMD_FULL_PACKET | CMD_SIGNON_PACKET | CMD_PACKET => {
                    let raw = decompress_into(frame, &mut decoder, &mut dec_buf);
                    let pkt_bytes = if frame.cmd == CMD_FULL_PACKET {
                        let full = CDemoFullPacket::decode(raw.as_slice()).unwrap();
                        if let Some(st) = full.string_table {
                            tables.overlay(st);
                            st_ser.tables(&tables.snapshot);
                            st_walk.tables(&tables.snapshot);
                            ed_ser.state.tables(&tables.snapshot);
                            ed_walk.state.tables(&tables.snapshot);
                        }
                        full.packet.map(|p| p.data().to_vec()).unwrap_or_default()
                    } else {
                        CDemoPacket::decode(raw.as_slice()).unwrap().data().to_vec()
                    };
                    let msgs = read_messages(&pkt_bytes).unwrap();
                    let last_idx = msgs.iter().rposition(|m| m.msg_type == 55);
                    for (mi, m) in msgs.iter().enumerate() {
                        if matches!(m.msg_type, 44 | 45 | 51) {
                            tables.message(m).unwrap();
                            st_ser.tables(&tables.snapshot);
                            st_walk.tables(&tables.snapshot);
                            ed_ser.state.tables(&tables.snapshot);
                            ed_walk.state.tables(&tables.snapshot);
                        } else if m.msg_type == 55 {
                            let msg_ser = CsvcMsgPacketEntities::decode(m.payload.as_slice()).unwrap();
                            let mut msg_walk = msg_ser.clone();
                            msg_walk.serialized_entities = None;

                            let mut rw_ser = Vec::new();
                            let mut rw_walk = Vec::new();
                            let mut ag2_ser = Vec::new();
                            let mut ag2_walk = Vec::new();
                            let mut ev_ser = Vec::new();
                            let mut ev_walk = Vec::new();
                            let cp = frame.cmd == CMD_FULL_PACKET;
                            st_ser
                                .observe_inner_filtered_with_ag2(
                                    &msg_ser,
                                    frame.tick(),
                                    frame.index,
                                    frame.cmd,
                                    -1,
                                    i32::MIN,
                                    i32::MAX,
                                    WriteFilter::None,
                                    &mut rw_ser,
                                    Some((&wanted_set, &class_mask, Some(&lookups), &mut ag2_ser)),
                                    None,
                                    None,
                                    &mut ev_ser,
                                    cp,
                                    None,
                                    None,
                                    ValueTracking::None,
                                )
                                .unwrap();
                            st_walk
                                .observe_inner_filtered_with_ag2(
                                    &msg_walk,
                                    frame.tick(),
                                    frame.index,
                                    frame.cmd,
                                    -1,
                                    i32::MIN,
                                    i32::MAX,
                                    WriteFilter::None,
                                    &mut rw_walk,
                                    Some((&wanted_set, &class_mask, None, &mut ag2_walk)),
                                    None,
                                    None,
                                    &mut ev_walk,
                                    cp,
                                    None,
                                    None,
                                    ValueTracking::None,
                                )
                                .unwrap();
                            assert_eq!(ev_ser.len(), ev_walk.len());
                            assert_eq!(ag2_ser.len(), ag2_walk.len());
                            for (a, b) in ag2_ser.iter().zip(ag2_walk.iter()) {
                                assert_eq!((a.tick, a.entity, a.kind, a.path), (b.tick, b.entity, b.kind, b.path));
                            }

                            let is_last = Some(mi) == last_idx;
                            let mut e_ser = msg_ser.clone();
                            let mut e_walk = msg_walk;
                            ed_ser.rewrite(&mut e_ser, frame.tick(), is_last).unwrap();
                            ed_walk.rewrite(&mut e_walk, frame.tick(), is_last).unwrap();
                            assert_eq!(e_ser.entity_data(), e_walk.entity_data());
                            assert_eq!(e_ser.updated_entries(), e_walk.updated_entries());
                            checked_entity_msgs += 1;
                        }
                    }
                }
                _ => {}
            }
        }
        assert!(checked_entity_msgs > 50);
    }

    #[test]
    fn packet_entities_wire_parser_and_splicer_match_prost_roundtrip() {
        let mut msg = CsvcMsgPacketEntities {
            max_entries: Some(2048),
            updated_entries: Some(12),
            legacy_is_delta: Some(true),
            server_tick: Some(54321),
            entity_data: Some(vec![1u8, 2, 3, 4, 5].into()),
            serialized_entities: Some(vec![8u8, 16, 24].into()),
            has_pvs_vis_bits_deprecated: Some(1),
            non_transmitted_entities: Some(
                csgoproto::csvc_msg_packet_entities::NonTransmittedEntitiesT {
                    header_count: Some(2),
                    data: Some(vec![0xAA, 0xBB].into()),
                },
            ),
            ..Default::default()
        };
        // Append fields out of canonical tag order at end too (alternate_baseline)
        msg.alternate_baselines.push(
            csgoproto::csvc_msg_packet_entities::AlternateBaselineT {
                entity_index: Some(7),
                baseline_index: Some(3),
            },
        );
        let encoded = msg.encode_to_vec();

        let wire = parse_packet_entities_wire(&encoded).unwrap();
        assert_eq!(wire.view.updated_entries, 12);
        assert_eq!(wire.view.has_pvs_vis_bits_deprecated, 1);
        assert_eq!(wire.view.entity_data, &[1u8, 2, 3, 4, 5]);
        assert_eq!(wire.view.serialized_entities, Some(&[8u8, 16, 24][..]));
        assert!(!wire.view.non_transmitted_none);

        let new_ed = vec![9u8; 300];
        let new_se = vec![10u8, 20, 30, 40];
        let spliced = splice_packet_entities_wire(&encoded, &wire, 199, &new_ed, Some(&new_se)).unwrap();
        let decoded = CsvcMsgPacketEntities::decode(spliced.as_slice()).unwrap();

        let mut expected = msg.clone();
        expected.updated_entries = Some(199);
        expected.entity_data = Some(new_ed.into());
        expected.serialized_entities = Some(new_se.into());
        assert_eq!(decoded, expected);

        // Also test serialized_entities == None case
        let mut msg2 = msg;
        msg2.serialized_entities = None;
        let encoded2 = msg2.encode_to_vec();
        let wire2 = parse_packet_entities_wire(&encoded2).unwrap();
        assert!(wire2.view.serialized_entities.is_none());
        let spliced2 = splice_packet_entities_wire(&encoded2, &wire2, 3, b"xyz", None).unwrap();
        let decoded2 = CsvcMsgPacketEntities::decode(spliced2.as_slice()).unwrap();
        let mut expected2 = msg2;
        expected2.updated_entries = Some(3);
        expected2.entity_data = Some(b"xyz".to_vec().into());
        assert_eq!(decoded2, expected2);
    }

    #[cfg(feature = "fixture-tests")]
    #[test]
    fn shared_scheduled_editor_matches_owned_editor_byte_for_byte() {
        let base = std::path::Path::new(env!("CARGO_MANIFEST_DIR"));
        let demo_path = [
            base.join("../src/demoparser_rust/src/parser/test_demo.dem"),
            base.join("../src/parser/test_demo.dem"),
        ]
        .into_iter()
        .find(|p| p.is_file())
        .expect("test_demo.dem present in workspace");
        let demo = std::fs::read(&demo_path).unwrap();
        let idx = index::DemoIndex::build(&demo).unwrap();
        let builder = BoundaryBuilder::new_schema_only(&demo).unwrap();
        let events_list = entity_events(&demo, &idx).unwrap();
        let first_pawn = events_list
            .iter()
            .find(|e| e.class_name == "CCSPlayerPawn" && e.kind == "create")
            .unwrap();
        let hp_path = builder.classes[first_pawn.class_id as usize]
            .serializer
            .fields
            .iter()
            .position(|f| field_name_ref(f).ends_with("m_iHealth"))
            .map(|i| SmallPath::from_slice(&[i as i32]))
            .unwrap();

        let sched: Vec<ScheduledFieldWrite> = (1..=12)
            .map(|dt| ScheduledFieldWrite {
                tick: first_pawn.tick + dt,
                entity_id: first_pawn.entity,
                class_id: first_pawn.class_id,
                serial: first_pawn.serial,
                field_path: hp_path,
                value: ScheduledScalar::I32(80 + dt),
            })
            .collect();
        let is_create = vec![false; sched.len()];
        let mut keys: Vec<(i32, i32, u32)> = sched
            .iter()
            .enumerate()
            .map(|(i, w)| (w.tick, w.entity_id, i as u32))
            .collect();
        keys.sort_unstable();

        let flags = EntityEdit {
            allow_scheduled_create_writes: false,
            replace_scheduled_delta_writes: true,
            create_only_scheduled_writes: false,
            skip_verify_rebuilt: true,
            ..Default::default()
        };
        let mut ed_owned = EntityEditor::new(
            &builder,
            EntityEdit {
                scheduled_writes: sched.clone(),
                scheduled_write_is_create: is_create.clone(),
                ..flags.clone()
            },
        );
        let mut ed_shared =
            EntityEditor::new_shared_scheduled(&builder, flags, &sched, &is_create, &keys);

        let mut decoder = snap::raw::Decoder::new();
        let mut dec_buf = Vec::new();
        let mut reusable_out = Vec::new();
        let mut rewritten_count = 0usize;

        for frame in idx.frames.iter().take(400) {
            if frame.tick() > first_pawn.tick + 15 {
                break;
            }
            if !matches!(frame.cmd, CMD_FULL_PACKET | CMD_SIGNON_PACKET | CMD_PACKET) {
                continue;
            }
            let raw = frame.payload(&demo);
            let dec = if frame.compressed {
                let len = snap::raw::decompress_len(raw).unwrap();
                if dec_buf.len() < len {
                    dec_buf.resize(len, 0);
                }
                let n = decoder.decompress(raw, &mut dec_buf).unwrap();
                &dec_buf[..n]
            } else {
                raw
            };
            let pkt_bytes = if frame.cmd == CMD_FULL_PACKET {
                ed_owned.note_checkpoint(frame.tick());
                ed_shared.note_checkpoint(frame.tick());
                CDemoFullPacket::decode(dec)
                    .unwrap()
                    .packet
                    .map(|p| p.data().to_vec())
                    .unwrap_or_default()
            } else {
                CDemoPacket::decode(dec).unwrap().data().to_vec()
            };
            let msgs = read_messages(&pkt_bytes).unwrap();
            let last_idx = msgs.iter().rposition(|m| m.msg_type == 55);
            for (mi, m) in msgs.iter().enumerate() {
                if m.msg_type == 55 {
                    let is_last = Some(mi) == last_idx;
                    let a = ed_owned
                        .packet_entities_slice_with_packet_end(&m.payload, frame.tick(), is_last)
                        .unwrap();
                    let changed = ed_shared
                        .packet_entities_slice_with_packet_end_into(
                            &m.payload,
                            frame.tick(),
                            is_last,
                            &mut reusable_out,
                        )
                        .unwrap();
                    assert_eq!(a.is_some(), changed);
                    if let Some(exp) = a {
                        assert_eq!(reusable_out, exp);
                        rewritten_count += 1;
                    }
                }
            }
        }
        assert_eq!(ed_owned.stats.scheduled_writes, sched.len());
        assert_eq!(ed_shared.stats.scheduled_writes, sched.len());
        assert!(rewritten_count > 0);
    }
}
