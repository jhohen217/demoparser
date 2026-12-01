//! LSB-first bit writer, the exact inverse of `parser::first_pass::read_bits::Bitreader`.
//!
//! Inner packet payloads (`CDemoPacket.data`) are a bit-packed stream of
//! `u_bit_var message type | varint size | size bytes`. Editing one message means
//! rebuilding the whole stream, so this has to round-trip byte-for-byte — see
//! `roundtrip_packet_is_identical`.

pub struct BitWriter {
    bytes: Vec<u8>,
    /// Bits already written into the byte under construction (0..8).
    bit_count: u32,
    current: u32,
}

impl Default for BitWriter {
    fn default() -> Self {
        Self::new()
    }
}

impl BitWriter {
    pub fn new() -> Self {
        BitWriter {
            bytes: Vec::new(),
            bit_count: 0,
            current: 0,
        }
    }

    pub fn with_capacity(cap: usize) -> Self {
        BitWriter {
            bytes: Vec::with_capacity(cap),
            bit_count: 0,
            current: 0,
        }
    }

    pub fn from_buf(mut bytes: Vec<u8>) -> Self {
        bytes.clear();
        BitWriter {
            bytes,
            bit_count: 0,
            current: 0,
        }
    }

    pub fn reserve(&mut self, additional: usize) {
        self.bytes.reserve(additional);
    }

    pub fn write_nbits(&mut self, value: u32, n: u32) {
        if n == 0 {
            return;
        }
        debug_assert!(n <= 32);
        let mask = if n == 32 {
            u32::MAX as u64
        } else {
            (1u64 << n) - 1
        };
        let mut acc = (self.current as u64) | ((u64::from(value) & mask) << self.bit_count);
        let mut bits = self.bit_count + n;
        while bits >= 8 {
            self.bytes.push(acc as u8);
            acc >>= 8;
            bits -= 8;
        }
        self.current = acc as u32;
        self.bit_count = bits;
    }

    /// Inverse of `read_u_bit_var`: 6 bits, where bits 4-5 select how many more follow.
    pub fn write_u_bit_var(&mut self, value: u32) {
        if value < 16 {
            self.write_nbits(value, 6);
        } else if value < (1 << 8) {
            self.write_nbits((value & 0b1111) | 0b010000, 6);
            self.write_nbits(value >> 4, 4);
        } else if value < (1 << 12) {
            self.write_nbits((value & 0b1111) | 0b100000, 6);
            self.write_nbits(value >> 4, 8);
        } else {
            self.write_nbits((value & 0b1111) | 0b110000, 6);
            self.write_nbits(value >> 4, 28);
        }
    }

    pub fn write_varint(&mut self, mut value: u32) {
        loop {
            let mut byte = value & 0x7f;
            value >>= 7;
            if value != 0 {
                byte |= 0x80;
            }
            self.write_nbits(byte, 8);
            if value == 0 {
                return;
            }
        }
    }

    pub fn write_bytes(&mut self, bytes: &[u8]) {
        if bytes.is_empty() {
            return;
        }
        self.bytes.reserve(bytes.len());
        if self.bit_count == 0 {
            self.bytes.extend_from_slice(bytes);
            return;
        }
        let shift = self.bit_count;
        let keep_shift = 8 - shift;
        let rem_shift = 64 - shift;
        let mut cur = self.current as u64;
        let mut chunks = bytes.chunks_exact(8);
        for chunk in &mut chunks {
            let word = u64::from_le_bytes(chunk.try_into().unwrap());
            let combined = cur | (word << shift);
            self.bytes.extend_from_slice(&combined.to_le_bytes());
            cur = word >> rem_shift;
        }
        let mut cur_u8 = cur as u8;
        for &b in chunks.remainder() {
            self.bytes.push(cur_u8 | (b << shift));
            cur_u8 = b >> keep_shift;
        }
        self.current = cur_u8 as u32;
    }

    /// Write bits `first..last` (MSB-within-byte-stream LSB-first bit order matching `Bitreader` / `slice_bits`)
    /// directly without heap-allocating an intermediate `Bits`.
    pub fn write_bit_slice(&mut self, data: &[u8], first: usize, last: usize) {
        let len = last.saturating_sub(first);
        if len == 0 {
            return;
        }
        let mut pos = first;
        let head = (8 - (pos & 7)) & 7;
        if head > 0 {
            let take = head.min(len);
            let val = u32::from(data[pos / 8] >> (pos & 7));
            self.write_nbits(val, take as u32);
            pos += take;
        }
        if pos < last {
            let rem_bits = last - pos;
            let full_bytes = rem_bits / 8;
            if full_bytes > 0 {
                let start_byte = pos / 8;
                self.write_bytes(&data[start_byte..start_byte + full_bytes]);
                pos += full_bytes * 8;
            }
            let tail = last - pos;
            if tail > 0 {
                self.write_nbits(u32::from(data[pos / 8]), tail as u32);
            }
        }
    }

    /// Flush the partial byte with zero padding, exactly as the source stream does.
    pub fn finish(mut self) -> Vec<u8> {
        if self.bit_count > 0 {
            self.bytes.push(self.current as u8);
        }
        self.bytes
    }

    pub fn bits_written(&self) -> usize {
        self.bytes.len() * 8 + self.bit_count as usize
    }
}

/// One message from an inner packet stream.
#[derive(Debug, Clone)]
pub struct NetMessage {
    pub msg_type: u32,
    pub payload: Vec<u8>,
}

/// Split a `CDemoPacket.data` blob into its messages.
pub fn read_messages(data: &[u8]) -> anyhow::Result<Vec<NetMessage>> {
    use parser::first_pass::read_bits::Bitreader;
    let mut bitreader = Bitreader::new(data);
    let mut out = Vec::new();
    while bitreader.bits_remaining().unwrap_or(0) > 8 {
        let msg_type = bitreader.read_u_bit_var()?;
        let size = bitreader.read_varint()?;
        let payload = bitreader.read_n_bytes(size as usize)?;
        out.push(NetMessage { msg_type, payload });
    }
    Ok(out)
}

/// Stream a `CDemoPacket.data` blob, only allocating payloads for messages where `want(msg_type)` is true.
pub fn for_each_message_filtered<W, F>(data: &[u8], want: W, mut f: F) -> anyhow::Result<()>
where
    W: FnMut(u32) -> bool,
    F: FnMut(u32, Vec<u8>) -> anyhow::Result<()>,
{
    for_each_message_filtered_indexed(data, want, |_, msg_type, payload| f(msg_type, payload))
}

#[inline]
pub(crate) fn skip_bits(bitreader: &mut parser::first_pass::read_bits::Bitreader<'_>, bits: usize) {
    let mut left = bits;
    while left > 0 {
        let step = left.min(u32::MAX as usize) as u32;
        bitreader.skip(step);
        left -= step as usize;
    }
}

#[inline]
fn skip_bytes(bitreader: &mut parser::first_pass::read_bits::Bitreader<'_>, size: usize) -> anyhow::Result<()> {
    let remaining = bitreader.bits_remaining().unwrap_or(0);
    let need_bits = size
        .checked_mul(8)
        .ok_or_else(|| anyhow::anyhow!("byte skip length overflows bit count: {size}"))?;
    anyhow::ensure!(
        need_bits <= remaining,
        "truncated packet message: {} bits left, requested {} bytes",
        remaining,
        size
    );
    skip_bits(bitreader, need_bits);
    Ok(())
}

/// Stream a `CDemoPacket.data` blob with original message ordinals, skipping unwanted payloads without allocating.
pub fn for_each_message_filtered_indexed<W, F>(
    data: &[u8],
    mut want: W,
    mut f: F,
) -> anyhow::Result<()>
where
    W: FnMut(u32) -> bool,
    F: FnMut(usize, u32, Vec<u8>) -> anyhow::Result<()>,
{
    let mut scratch = Vec::new();
    for_each_message_filtered_slice_indexed_with_scratch(
        data,
        &mut scratch,
        &mut want,
        |ordinal, msg_type, payload| f(ordinal, msg_type, payload.to_vec()),
    )
}

/// Zero-allocation message stream iterator reusing caller `scratch` when payloads cross byte boundaries.
pub fn for_each_message_filtered_slice_indexed_with_scratch<W, F>(
    data: &[u8],
    scratch: &mut Vec<u8>,
    mut want: W,
    mut f: F,
) -> anyhow::Result<()>
where
    W: FnMut(u32) -> bool,
    F: FnMut(usize, u32, &[u8]) -> anyhow::Result<()>,
{
    use parser::first_pass::read_bits::Bitreader;
    let total_bits = data.len() * 8;
    let mut bitreader = Bitreader::new(data);
    let mut ordinal = 0usize;
    while bitreader.bits_remaining().unwrap_or(0) > 8 {
        let msg_type = bitreader.read_u_bit_var()?;
        let size = bitreader.read_varint()? as usize;
        let payload_start_bit = total_bits - bitreader.bits_remaining().unwrap_or(0);
        skip_bytes(&mut bitreader, size)?;
        if want(msg_type) {
            let payload = read_payload_slice(data, payload_start_bit, size, scratch)?;
            f(ordinal, msg_type, payload)?;
        }
        ordinal += 1;
    }
    Ok(())
}

/// Stream a `CDemoPacket.data` blob reusing `payload_buf` and `rebuilt_buf` to collect selected messages
/// and verify bit-identical message-stream roundtrip with zero per-message heap allocations.
pub fn verify_message_stream_roundtrip_into<F>(
    data: &[u8],
    want_msg: u32,
    payload_buf: &mut Vec<u8>,
    rebuilt_buf: &mut Vec<u8>,
    mut on_wanted: F,
) -> anyhow::Result<bool>
where
    F: FnMut(&[u8]),
{
    use parser::first_pass::read_bits::Bitreader;
    let total_bits = data.len() * 8;
    let mut bitreader = Bitreader::new(data);
    let mut writer = BitWriter::from_buf(std::mem::take(rebuilt_buf));
    writer.bytes.reserve(data.len().saturating_sub(writer.bytes.len()));
    while bitreader.bits_remaining().unwrap_or(0) > 8 {
        let msg_type = bitreader.read_u_bit_var()?;
        let size = bitreader.read_varint()? as usize;
        let payload_start_bit = total_bits - bitreader.bits_remaining().unwrap_or(0);
        skip_bytes(&mut bitreader, size)?;
        let payload = read_payload_slice(data, payload_start_bit, size, payload_buf)?;
        if msg_type == want_msg {
            on_wanted(payload);
        }
        writer.write_u_bit_var(msg_type);
        writer.write_varint(size as u32);
        writer.write_bytes(payload);
    }
    let bits = writer.bits_written();
    let finished = writer.finish();
    let matched = streams_match(data, &finished, bits);
    *rebuilt_buf = finished;
    Ok(matched)
}

#[inline]
fn read_payload_slice<'a>(
    data: &'a [u8],
    payload_start_bit: usize,
    size: usize,
    scratch: &'a mut Vec<u8>,
) -> anyhow::Result<&'a [u8]> {
    if (payload_start_bit & 7) == 0 {
        let start_byte = payload_start_bit >> 3;
        return Ok(&data[start_byte..start_byte + size]);
    }
    let start_byte = payload_start_bit >> 3;
    let bit_off = (payload_start_bit & 7) as u32;
    let mut r = parser::first_pass::read_bits::Bitreader::new(&data[start_byte..]);
    r.skip(bit_off);
    scratch.resize(size, 0);
    r.read_n_bytes_mut(size, scratch)?;
    Ok(&scratch[..size])
}

/// Splice replacements for `SVC_PACKET_ENTITIES` (`msg_type == 55`) directly inside a bit-packed
/// `CDemoPacket.data` stream, copying all other messages untouched without allocating payloads.
pub fn splice_packet_entities<F>(
    data: &[u8],
    mut on_entity_msg: F,
) -> anyhow::Result<Option<Vec<u8>>>
where
    F: FnMut(&[u8], bool) -> anyhow::Result<Option<Vec<u8>>>,
{
    let mut payload_buf = Vec::new();
    let mut pe_out_buf = Vec::new();
    let mut out_buf = Vec::new();
    let changed = splice_packet_entities_into(
        data,
        &mut payload_buf,
        &mut pe_out_buf,
        &mut out_buf,
        |slice, is_last, pe_buf| match on_entity_msg(slice, is_last)? {
            Some(rep) => {
                *pe_buf = rep;
                Ok(true)
            }
            None => Ok(false),
        },
    )?;
    Ok(changed.then_some(out_buf))
}

/// Zero-allocation variant of `splice_packet_entities` reusing caller scratch buffers across packets.
pub fn splice_packet_entities_into<F>(
    data: &[u8],
    payload_buf: &mut Vec<u8>,
    pe_out_buf: &mut Vec<u8>,
    out_buf: &mut Vec<u8>,
    mut on_entity_msg: F,
) -> anyhow::Result<bool>
where
    F: FnMut(&[u8], bool, &mut Vec<u8>) -> anyhow::Result<bool>,
{
    use parser::first_pass::read_bits::Bitreader;
    const SVC_PACKET_ENTITIES: u32 = 55;
    let total_bits = data.len() * 8;
    let mut bitreader = Bitreader::new(data);
    let mut entity_msgs: smallvec::SmallVec<[(usize, usize, usize, usize); 2]> =
        smallvec::SmallVec::new();
    let mut last_end_bit = 0usize;

    while bitreader.bits_remaining().unwrap_or(0) > 8 {
        let start_bit = total_bits - bitreader.bits_remaining().unwrap_or(0);
        let msg_type = bitreader.read_u_bit_var()?;
        let size = bitreader.read_varint()? as usize;
        let payload_start_bit = total_bits - bitreader.bits_remaining().unwrap_or(0);
        skip_bytes(&mut bitreader, size)?;
        let end_bit = total_bits - bitreader.bits_remaining().unwrap_or(0);
        last_end_bit = end_bit;
        if msg_type == SVC_PACKET_ENTITIES {
            entity_msgs.push((start_bit, payload_start_bit, size, end_bit));
        }
    }

    if entity_msgs.is_empty() {
        return Ok(false);
    }

    if entity_msgs.len() == 1 {
        let (start_bit, payload_start_bit, size, end_bit) = entity_msgs[0];
        let slice = read_payload_slice(data, payload_start_bit, size, payload_buf)?;
        if !on_entity_msg(slice, true, pe_out_buf)? {
            return Ok(false);
        }
        let mut writer = BitWriter::from_buf(std::mem::take(out_buf));
        let cap = data.len().saturating_sub(size) + pe_out_buf.len() + 32;
        writer.bytes.reserve(cap);
        if start_bit > 0 {
            writer.write_bit_slice(data, 0, start_bit);
        }
        writer.write_u_bit_var(SVC_PACKET_ENTITIES);
        writer.write_varint(pe_out_buf.len() as u32);
        writer.write_bytes(pe_out_buf);
        if last_end_bit > end_bit {
            writer.write_bit_slice(data, end_bit, last_end_bit);
        }
        *out_buf = writer.finish();
        return Ok(true);
    }

    let count = entity_msgs.len();
    let mut any_changed = false;
    let mut replacements: smallvec::SmallVec<[Option<Vec<u8>>; 2]> =
        smallvec::SmallVec::with_capacity(count);
    for (idx, &(_, payload_start_bit, size, _)) in entity_msgs.iter().enumerate() {
        let slice = read_payload_slice(data, payload_start_bit, size, payload_buf)?;
        if on_entity_msg(slice, idx + 1 == count, pe_out_buf)? {
            any_changed = true;
            replacements.push(Some(pe_out_buf.clone()));
        } else {
            replacements.push(None);
        }
    }

    if !any_changed {
        return Ok(false);
    }

    let mut writer = BitWriter::from_buf(std::mem::take(out_buf));
    writer.bytes.reserve(data.len() + 256);
    let mut cursor = 0usize;
    for ((start_bit, _, _, end_bit), rep) in entity_msgs.into_iter().zip(replacements) {
        if start_bit > cursor {
            writer.write_bit_slice(data, cursor, start_bit);
        }
        if let Some(new_payload) = rep {
            writer.write_u_bit_var(SVC_PACKET_ENTITIES);
            writer.write_varint(new_payload.len() as u32);
            writer.write_bytes(&new_payload);
        } else {
            writer.write_bit_slice(data, start_bit, end_bit);
        }
        cursor = end_bit;
    }
    if last_end_bit > cursor {
        writer.write_bit_slice(data, cursor, last_end_bit);
    }
    *out_buf = writer.finish();
    Ok(true)
}

/// Single-pass bit-level packet stream splicer supporting:
/// - replacing `SVC_PACKET_ENTITIES (55)` messages (`on_entity_msg(payload, is_last)`),
/// - rewriting selected non-entity messages matched by `want_other(msg_type)` (`on_other_msg(msg_type, payload)`), and
/// - splicing `inject_before_net_tick` messages directly before the first `NET_TICK (4)` message.
/// Returns `Ok(None)` when no edits or insertions are needed.
pub fn splice_packet_messages<FE, FW, FM>(
    data: &[u8],
    inject_before_net_tick: &[(u32, Vec<u8>)],
    mut on_entity_msg: FE,
    mut want_other: FW,
    mut on_other_msg: FM,
) -> anyhow::Result<Option<Vec<u8>>>
where
    FE: FnMut(&[u8], bool) -> anyhow::Result<Option<Vec<u8>>>,
    FW: FnMut(u32) -> bool,
    FM: FnMut(u32, &[u8]) -> anyhow::Result<Option<Vec<u8>>>,
{
    use parser::first_pass::read_bits::Bitreader;
    const NET_TICK: u32 = 4;
    const SVC_PACKET_ENTITIES: u32 = 55;

    let total_bits = data.len() * 8;
    let mut bitreader = Bitreader::new(data);
    let mut entity_msgs: Vec<(usize, usize, usize, usize)> = Vec::new();
    let mut other_edits: Vec<(usize, usize, u32, Vec<u8>)> = Vec::new();
    let mut net_tick_start: Option<usize> = None;
    let mut first_entity_start: Option<usize> = None;
    let mut last_end_bit = 0usize;

    while bitreader.bits_remaining().unwrap_or(0) > 8 {
        let start_bit = total_bits - bitreader.bits_remaining().unwrap_or(0);
        let msg_type = bitreader.read_u_bit_var()?;
        let size = bitreader.read_varint()? as usize;
        if msg_type == NET_TICK && net_tick_start.is_none() {
            net_tick_start = Some(start_bit);
        }
        if msg_type == SVC_PACKET_ENTITIES {
            if first_entity_start.is_none() {
                first_entity_start = Some(start_bit);
            }
            let payload_start_bit = total_bits - bitreader.bits_remaining().unwrap_or(0);
            skip_bytes(&mut bitreader, size)?;
            let end_bit = total_bits - bitreader.bits_remaining().unwrap_or(0);
            last_end_bit = end_bit;
            entity_msgs.push((start_bit, payload_start_bit, size, end_bit));
        } else if want_other(msg_type) {
            let payload = bitreader.read_n_bytes(size)?;
            let end_bit = total_bits - bitreader.bits_remaining().unwrap_or(0);
            last_end_bit = end_bit;
            if let Some(new_payload) = on_other_msg(msg_type, &payload)? {
                other_edits.push((start_bit, end_bit, msg_type, new_payload));
            }
        } else {
            skip_bytes(&mut bitreader, size)?;
            last_end_bit = total_bits - bitreader.bits_remaining().unwrap_or(0);
        }
    }

    let ent_count = entity_msgs.len();
    let mut entity_edits: Vec<(usize, usize, u32, Vec<u8>)> = Vec::new();
    if ent_count > 0 {
        let mut payload_buf = Vec::new();
        for (idx, (sb, payload_start_bit, size, eb)) in entity_msgs.into_iter().enumerate() {
            let slice = read_payload_slice(data, payload_start_bit, size, &mut payload_buf)?;
            if let Some(rep) = on_entity_msg(slice, idx + 1 == ent_count)? {
                entity_edits.push((sb, eb, SVC_PACKET_ENTITIES, rep));
            }
        }
    }

    if entity_edits.is_empty() && other_edits.is_empty() && inject_before_net_tick.is_empty() {
        return Ok(None);
    }

    let mut edits = entity_edits;
    edits.extend(other_edits);
    edits.sort_unstable_by_key(|(sb, _, _, _)| *sb);

    let insert_at = if inject_before_net_tick.is_empty() {
        None
    } else {
        Some(
            net_tick_start
                .or(first_entity_start)
                .unwrap_or(last_end_bit),
        )
    };

    let extra_bytes: usize = inject_before_net_tick
        .iter()
        .map(|(_, p)| 6 + p.len())
        .sum();
    let mut writer = BitWriter::with_capacity(data.len() + extra_bytes + 256);
    let mut cursor = 0usize;
    let mut injected = false;

    for (sb, eb, msg_type, new_payload) in edits {
        if let Some(ins) = insert_at {
            if !injected && ins <= sb {
                if ins > cursor {
                    writer.write_bit_slice(data, cursor, ins);
                    cursor = ins;
                }
                for (mt, pl) in inject_before_net_tick {
                    writer.write_u_bit_var(*mt);
                    writer.write_varint(pl.len() as u32);
                    writer.write_bytes(pl);
                }
                injected = true;
            }
        }
        if sb > cursor {
            writer.write_bit_slice(data, cursor, sb);
        }
        writer.write_u_bit_var(msg_type);
        writer.write_varint(new_payload.len() as u32);
        writer.write_bytes(&new_payload);
        cursor = eb;
    }

    if let Some(ins) = insert_at {
        if !injected {
            if ins > cursor {
                writer.write_bit_slice(data, cursor, ins);
                cursor = ins;
            }
            for (mt, pl) in inject_before_net_tick {
                writer.write_u_bit_var(*mt);
                writer.write_varint(pl.len() as u32);
                writer.write_bytes(pl);
            }
        }
    }

    if last_end_bit > cursor {
        writer.write_bit_slice(data, cursor, last_end_bit);
    }
    Ok(Some(writer.finish()))
}

/// Rebuild a `CDemoPacket.data` blob from messages. Returns the bytes and how many bits
/// of the last one are meaningful — the source pads the tail with leftover encoder bits
/// rather than zeros, and the reader ignores them, so only these bits can be compared.
pub fn write_messages_with_bits(messages: &[NetMessage]) -> (Vec<u8>, usize) {
    let mut writer = BitWriter::new();
    for message in messages {
        writer.write_u_bit_var(message.msg_type);
        writer.write_varint(message.payload.len() as u32);
        writer.write_bytes(&message.payload);
    }
    let bits = writer.bits_written();
    (writer.finish(), bits)
}

pub fn write_messages(messages: &[NetMessage]) -> Vec<u8> {
    write_messages_with_bits(messages).0
}

/// Compare a rebuilt stream against the original, ignoring the padding bits.
pub fn streams_match(original: &[u8], rebuilt: &[u8], bits: usize) -> bool {
    let whole = bits / 8;
    let spare = bits % 8;
    if original.len() < whole || rebuilt.len() < whole {
        return false;
    }
    if original[..whole] != rebuilt[..whole] {
        return false;
    }
    if spare == 0 {
        return true;
    }
    let mask = ((1u16 << spare) - 1) as u8;
    match (original.get(whole), rebuilt.get(whole)) {
        (Some(a), Some(b)) => a & mask == b & mask,
        _ => false,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use parser::first_pass::read_bits::Bitreader;

    #[test]
    fn nbits_roundtrip() {
        let cases = [
            (0u32, 1u32),
            (1, 1),
            (5, 6),
            (63, 6),
            (255, 8),
            (4095, 12),
            (1 << 27, 28),
        ];
        let mut writer = BitWriter::new();
        for (value, bits) in cases {
            writer.write_nbits(value, bits);
        }
        let encoded = writer.finish();
        let mut reader = Bitreader::new(&encoded);
        for (value, bits) in cases {
            assert_eq!(reader.read_nbits(bits).unwrap(), value);
        }
    }

    #[test]
    fn u_bit_var_roundtrip() {
        // Values either side of every width boundary the encoding switches on.
        let values = [0u32, 1, 15, 16, 17, 255, 256, 4095, 4096, 40, 76, 1_000_000];
        let mut writer = BitWriter::new();
        for value in values {
            writer.write_u_bit_var(value);
        }
        let encoded = writer.finish();
        let mut reader = Bitreader::new(&encoded);
        for value in values {
            assert_eq!(reader.read_u_bit_var().unwrap(), value, "u_bit_var {value}");
        }
    }

    #[test]
    fn varint_roundtrip() {
        let values = [0u32, 1, 127, 128, 300, 16_383, 16_384, 1 << 21, u32::MAX];
        let mut writer = BitWriter::new();
        for value in values {
            writer.write_varint(value);
        }
        let encoded = writer.finish();
        let mut reader = Bitreader::new(&encoded);
        for value in values {
            assert_eq!(reader.read_varint().unwrap(), value, "varint {value}");
        }
    }

    #[test]
    fn message_stream_roundtrip() {
        let messages = vec![
            NetMessage {
                msg_type: 40,
                payload: vec![1, 2, 3, 4, 5],
            },
            NetMessage {
                msg_type: 4,
                payload: vec![],
            },
            NetMessage {
                msg_type: 300,
                payload: (0..200).map(|i| i as u8).collect(),
            },
            NetMessage {
                msg_type: 7,
                payload: vec![0xff; 3],
            },
        ];
        let encoded = write_messages(&messages);
        let decoded = read_messages(&encoded).unwrap();
        assert_eq!(decoded.len(), messages.len());
        for (a, b) in decoded.iter().zip(&messages) {
            assert_eq!(a.msg_type, b.msg_type);
            assert_eq!(a.payload, b.payload);
        }
    }

    #[test]
    fn write_nbits_and_write_bytes_match_bit_by_bit_reference() {
        fn ref_write_nbits(bytes: &mut Vec<u8>, current: &mut u32, bit_count: &mut u32, value: u32, n: u32) {
            for i in 0..n {
                let bit = (value >> i) & 1;
                *current |= bit << *bit_count;
                *bit_count += 1;
                if *bit_count == 8 {
                    bytes.push(*current as u8);
                    *current = 0;
                    *bit_count = 0;
                }
            }
        }

        for offset in 0..8u32 {
            let mut fast = BitWriter::new();
            let (mut rbytes, mut rcur, mut rcnt) = (Vec::new(), 0u32, 0u32);
            if offset > 0 {
                fast.write_nbits(0xA5, offset);
                ref_write_nbits(&mut rbytes, &mut rcur, &mut rcnt, 0xA5, offset);
            }
            for &(val, n) in &[
                (0u32, 0u32),
                (1, 1),
                (0xff, 3),
                (0x12345, 17),
                (0xDEAD_BEEF, 32),
                (0x7, 4),
            ] {
                fast.write_nbits(val, n);
                ref_write_nbits(&mut rbytes, &mut rcur, &mut rcnt, val, n);
            }
            let payload = [0x11u8, 0x22, 0x33, 0x44, 0x55];
            fast.write_bytes(&payload);
            for &b in &payload {
                ref_write_nbits(&mut rbytes, &mut rcur, &mut rcnt, b as u32, 8);
            }
            fast.write_nbits(0x13, 5);
            ref_write_nbits(&mut rbytes, &mut rcur, &mut rcnt, 0x13, 5);
            if rcnt > 0 {
                rbytes.push(rcur as u8);
            }
            assert_eq!(fast.finish(), rbytes, "mismatch at initial offset {offset}");
        }
    }

    #[test]
    fn write_bit_slice_matches_bit_by_bit_reference() {
        let src = [0xD3u8, 0xA9, 0x5E, 0x17, 0xF0, 0x42, 0x99, 0x0C, 0xAB, 0xCD, 0xEF];
        let total = src.len() * 8;
        for prefix in [0u32, 1, 3, 7, 8] {
            for first in [0usize, 1, 5, 8, 13, 24, 31] {
                for len in [0usize, 1, 3, 7, 8, 9, 16, 23, 24, 33, 47] {
                    if first + len > total {
                        continue;
                    }
                    let mut fast = BitWriter::new();
                    let mut slow = BitWriter::new();
                    if prefix > 0 {
                        fast.write_nbits(0xA5, prefix);
                        slow.write_nbits(0xA5, prefix);
                    }
                    fast.write_bit_slice(&src, first, first + len);
                    for pos in first..first + len {
                        slow.write_nbits(((src[pos / 8] >> (pos % 8)) & 1) as u32, 1);
                    }
                    assert_eq!(
                        fast.finish(),
                        slow.finish(),
                        "write_bit_slice mismatch prefix={prefix} first={first} len={len}"
                    );
                }
            }
        }
    }

    #[test]
    fn for_each_message_filtered_matches_read_messages() {
        let messages = vec![
            NetMessage {
                msg_type: 55,
                payload: vec![0xAA; 9000],
            },
            NetMessage {
                msg_type: 207,
                payload: vec![1, 2, 3, 4, 5],
            },
            NetMessage {
                msg_type: 4,
                payload: vec![0x11, 0x22],
            },
            NetMessage {
                msg_type: 207,
                payload: vec![9, 8, 7],
            },
        ];
        let encoded = write_messages(&messages);
        let all = read_messages(&encoded).unwrap();
        let expected: Vec<(u32, Vec<u8>)> = all
            .into_iter()
            .filter(|m| m.msg_type == 207)
            .map(|m| (m.msg_type, m.payload))
            .collect();
        let mut got = Vec::new();
        for_each_message_filtered(&encoded, |t| t == 207, |t, p| {
            got.push((t, p));
            Ok(())
        })
        .unwrap();
        assert_eq!(got, expected);
    }

    #[test]
    fn splice_packet_entities_matches_read_write_messages() {
        let messages = vec![
            NetMessage {
                msg_type: 4,
                payload: vec![1, 2, 3],
            },
            NetMessage {
                msg_type: 55,
                payload: vec![0xAA; 17],
            },
            NetMessage {
                msg_type: 207,
                payload: vec![7, 8, 9, 10],
            },
            NetMessage {
                msg_type: 55,
                payload: vec![0xBB; 31],
            },
            NetMessage {
                msg_type: 9,
                payload: vec![0x55],
            },
        ];
        let encoded = write_messages(&messages);
        let unchanged = splice_packet_entities(&encoded, |_, _| Ok(None)).unwrap();
        assert!(unchanged.is_none());

        let spliced = splice_packet_entities(&encoded, |payload, is_last| {
            if is_last {
                Ok(Some(vec![0xCC, 0xDD, 0xEE]))
            } else {
                assert_eq!(payload, vec![0xAA; 17].as_slice());
                Ok(None)
            }
        })
        .unwrap()
        .unwrap();

        let mut expected_msgs = messages.clone();
        expected_msgs[3].payload = vec![0xCC, 0xDD, 0xEE];
        let (expected_bytes, bits) = write_messages_with_bits(&expected_msgs);
        assert!(streams_match(&spliced, &expected_bytes, bits));
        let decoded = read_messages(&spliced).unwrap();
        assert_eq!(decoded.len(), expected_msgs.len());
        for (a, b) in decoded.iter().zip(&expected_msgs) {
            assert_eq!(a.msg_type, b.msg_type);
            assert_eq!(a.payload, b.payload);
        }
    }

    #[test]
    fn splice_packet_entities_handles_aligned_and_unaligned_payloads() {
        // Choose preceding message bit lengths so the first SVC_PACKET_ENTITIES (55) payload
        // starts unaligned and the second starts byte-aligned.
        let mut w = BitWriter::new();
        // msg 1: u_bit_var(4)=6 bits, varint(1)=8 bits, payload=8 bits => total 22 bits.
        w.write_u_bit_var(4);
        w.write_varint(1);
        w.write_bytes(&[0x11]);
        // msg 2: SVC_PACKET_ENTITIES(55): u_bit_var(55)=10 bits, varint(5)=8 bits => payload starts at bit 40 (aligned)
        w.write_u_bit_var(55);
        w.write_varint(5);
        w.write_bytes(&[0xA1, 0xA2, 0xA3, 0xA4, 0xA5]);
        // msg 3: u_bit_var(1)=6 bits, varint(1)=8 bits, payload=8 bits => 22 bits => total 102 bits (6 mod 8)
        w.write_u_bit_var(1);
        w.write_varint(1);
        w.write_bytes(&[0x22]);
        // msg 4: SVC_PACKET_ENTITIES(55): u_bit_var(55)=10 bits, varint(4)=8 bits => payload starts at bit 120 (aligned)
        // Insert a 12-bit u_bit_var(200)=14 bits message first to shift payload start off byte boundary.
        w.write_u_bit_var(200);
        w.write_varint(1);
        w.write_bytes(&[0x33]); // +30 bits => total 132 bits (4 mod 8)
        w.write_u_bit_var(55);
        w.write_varint(6);
        // 132 + 10 + 8 = 150 bits (6 mod 8 -> unaligned!)
        w.write_bytes(&[0xB1, 0xB2, 0xB3, 0xB4, 0xB5, 0xB6]);
        let encoded = w.finish();

        let mut seen = Vec::new();
        let spliced = splice_packet_entities(&encoded, |payload, is_last| {
            seen.push((payload.to_vec(), is_last));
            if is_last {
                Ok(Some(vec![0xDE, 0xAD, 0xBE]))
            } else {
                Ok(None)
            }
        })
        .unwrap()
        .unwrap();

        assert_eq!(seen.len(), 2);
        assert_eq!(seen[0], (vec![0xA1, 0xA2, 0xA3, 0xA4, 0xA5], false));
        assert_eq!(seen[1], (vec![0xB1, 0xB2, 0xB3, 0xB4, 0xB5, 0xB6], true));

        let decoded = read_messages(&spliced).unwrap();
        assert_eq!(decoded.len(), 5);
        assert_eq!(decoded[1].payload, vec![0xA1, 0xA2, 0xA3, 0xA4, 0xA5]);
        assert_eq!(decoded[4].payload, vec![0xDE, 0xAD, 0xBE]);
    }

    #[test]
    fn splice_packet_entities_into_reuses_buffers_and_matches_allocating_splicer() {
        // Packet 1: single byte-aligned SVC_PACKET_ENTITIES
        let pkt_aligned = write_messages(&[
            NetMessage {
                msg_type: 55,
                payload: vec![0x10, 0x20, 0x30, 0x40],
            },
        ]);
        // Packet 2: single unaligned SVC_PACKET_ENTITIES
        let mut w = BitWriter::new();
        w.write_u_bit_var(4);
        w.write_varint(1);
        w.write_bytes(&[0x77]);
        w.write_u_bit_var(55);
        w.write_varint(4);
        w.write_bytes(&[0xAA, 0xBB, 0xCC, 0xDD]);
        let pkt_unaligned = w.finish();
        // Packet 3: multi SVC_PACKET_ENTITIES + trailing msg
        let pkt_multi = write_messages(&[
            NetMessage { msg_type: 4, payload: vec![1, 2] },
            NetMessage { msg_type: 55, payload: vec![0x11; 9] },
            NetMessage { msg_type: 207, payload: vec![9, 8] },
            NetMessage { msg_type: 55, payload: vec![0x22; 12] },
            NetMessage { msg_type: 9, payload: vec![0x33] },
        ]);

        let mut payload_buf = Vec::new();
        let mut pe_out_buf = Vec::new();
        let mut out_buf = Vec::new();

        // 1) Unchanged packet leaves out_buf false
        let ch = splice_packet_entities_into(
            &pkt_aligned,
            &mut payload_buf,
            &mut pe_out_buf,
            &mut out_buf,
            |_, _, _| Ok(false),
        )
        .unwrap();
        assert!(!ch);

        // 2) Aligned edit
        let ch = splice_packet_entities_into(
            &pkt_aligned,
            &mut payload_buf,
            &mut pe_out_buf,
            &mut out_buf,
            |p, is_last, pe| {
                assert!(is_last);
                assert_eq!(p, &[0x10, 0x20, 0x30, 0x40]);
                pe.clear();
                pe.extend_from_slice(&[0x99, 0x88]);
                Ok(true)
            },
        )
        .unwrap();
        assert!(ch);
        let exp = splice_packet_entities(&pkt_aligned, |_, _| Ok(Some(vec![0x99, 0x88])))
            .unwrap()
            .unwrap();
        assert_eq!(out_buf, exp);

        // 3) Unaligned edit reusing exact same scratch buffers
        let ch = splice_packet_entities_into(
            &pkt_unaligned,
            &mut payload_buf,
            &mut pe_out_buf,
            &mut out_buf,
            |p, is_last, pe| {
                assert!(is_last);
                assert_eq!(p, &[0xAA, 0xBB, 0xCC, 0xDD]);
                pe.clear();
                pe.extend_from_slice(&[0xFE, 0xED, 0xFA, 0xCE, 0x01]);
                Ok(true)
            },
        )
        .unwrap();
        assert!(ch);
        let exp = splice_packet_entities(&pkt_unaligned, |_, _| {
            Ok(Some(vec![0xFE, 0xED, 0xFA, 0xCE, 0x01]))
        })
        .unwrap()
        .unwrap();
        assert_eq!(out_buf, exp);

        // 4) Multi-message edit (edit only second) reusing exact same scratch buffers
        let ch = splice_packet_entities_into(
            &pkt_multi,
            &mut payload_buf,
            &mut pe_out_buf,
            &mut out_buf,
            |_, is_last, pe| {
                if is_last {
                    pe.clear();
                    pe.extend_from_slice(&[0xDE, 0xAD]);
                    Ok(true)
                } else {
                    Ok(false)
                }
            },
        )
        .unwrap();
        assert!(ch);
        let exp = splice_packet_entities(&pkt_multi, |_, is_last| {
            Ok(is_last.then(|| vec![0xDE, 0xAD]))
        })
        .unwrap()
        .unwrap();
        assert_eq!(out_buf, exp);
    }

    #[test]
    fn filtered_slice_and_roundtrip_into_match_aligned_and_unaligned() {
        let mut w = BitWriter::new();
        // msg 0: type 4 (6 bits) + size 1 (8 bits) + payload 1 byte = 22 bits (unaligned next)
        w.write_u_bit_var(4);
        w.write_varint(1);
        w.write_bytes(&[0x11]);
        // msg 1: type 207 (starts unaligned at bit 22)
        w.write_u_bit_var(207);
        w.write_varint(3);
        w.write_bytes(&[0xAA, 0xBB, 0xCC]);
        w.write_u_bit_var(55);
        w.write_varint(2);
        w.write_bytes(&[0xDD, 0xEE]);
        let stream = w.finish();

        let mut expected = Vec::new();
        for_each_message_filtered_indexed(
            &stream,
            |t| t == 207 || t == 55,
            |ord, ty, p| {
                expected.push((ord, ty, p));
                Ok(())
            },
        )
        .unwrap();

        let mut scratch = Vec::new();
        let mut got = Vec::new();
        for_each_message_filtered_slice_indexed_with_scratch(
            &stream,
            &mut scratch,
            |t| t == 207 || t == 55,
            |ord, ty, p| {
                got.push((ord, ty, p.to_vec()));
                Ok(())
            },
        )
        .unwrap();
        assert_eq!(got, expected);

        let mut p_buf = Vec::new();
        let mut r_buf = Vec::new();
        let mut evs = Vec::new();
        let ok = verify_message_stream_roundtrip_into(&stream, 207, &mut p_buf, &mut r_buf, |p| {
            evs.push(p.to_vec());
        })
        .unwrap();
        assert!(ok);
        assert_eq!(evs, vec![vec![0xAA, 0xBB, 0xCC]]);
    }
}
