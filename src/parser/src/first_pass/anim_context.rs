//! Linear capture of the two AG2 lookup string tables.
//!
//! This is deliberately separate from the legacy first/second-pass string-table
//! vectors: those vectors are used for baseline/user-info decoding and do not
//! model keyless updates or persistent table slots.

use crate::first_pass::read_bits::{Bitreader, DemoParserError};
use csgoproto::{CDemoStringTables, CsvcMsgCreateStringTable, CsvcMsgUpdateStringTable};
use prost::Message;
use snap::raw::{decompress_len, Decoder};

pub const ANIM_TASK_TYPES: u8 = 1;
pub const ANIM_ASSET_DATA: u8 = 2;
pub const NO_TABLE_ID: u32 = u32::MAX;
const MAX_TABLES: usize = 4096;
const MAX_ENTRIES: usize = 4096;
const MAX_KEY_BYTES: usize = 4096;
const MAX_SNAPSHOTS: usize = 100_000;
const MAX_ENTRY_BYTES: usize = 4 * 1024 * 1024;
const MAX_CAPTURE_BYTES: usize = 32 * 1024 * 1024;

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct AnimContextEntry {
    pub index: u32,
    pub key: String,
    pub value: Vec<u8>,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct AnimContextSnapshot {
    pub tick: i32,
    /// Strictly increasing snapshot ordinal, preserving first-pass event order.
    pub source_order: u64,
    pub epoch: u32,
    pub table_id: u32,
    /// 0 invalidation/reset, 1 AnimTaskTypes, 2 AnimAssetData.
    pub kind: u8,
    /// bit 0 complete, bit 1 available, bit 2 ambiguous.
    pub flags: u8,
    pub table_flags: u32,
    pub entries: Vec<AnimContextEntry>,
}

/// Borrowed current-entry facts for external diagnostic exporters. This does
/// not change the captured snapshot or the S2R representation. Call immediately
/// after the event that emitted a snapshot; unknown table descriptors return
/// None rather than inventing a bit length for a named checkpoint.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct AnimContextEntryValueMetadata {
    pub key_present: bool,
    pub value_present: bool,
    pub user_data_fixed: bool,
    pub logical_bit_length: Option<u64>,
}

#[derive(Clone, Debug, Default, PartialEq, Eq)]
struct Entry {
    key: Option<String>,
    value: Option<Vec<u8>>,
}

#[derive(Clone, Debug)]
struct Table {
    name: String,
    flags: i32,
    user_data_fixed: bool,
    user_data_size_bits: i32,
    var_bit_counts: bool,
    available: bool,
    entries: Vec<Entry>,
}

#[derive(Clone, Default, Debug)]
pub struct AnimContextCapture {
    disabled: bool,
    epoch: u32,
    tables: Vec<Table>,
    pending_named: [Option<(i32, Vec<Entry>)>; 2],
    snapshots: Vec<AnimContextSnapshot>,
    source_order: u64,
    encoded_bytes: usize,
    resident_bytes: usize,
    stopped: bool,
}

impl AnimContextCapture {
    pub fn new(enabled: bool) -> Self {
        Self {
            disabled: !enabled,
            ..Self::default()
        }
    }
    pub fn is_enabled(&self) -> bool {
        !self.disabled
    }
    pub fn finish(self) -> Vec<AnimContextSnapshot> {
        self.snapshots
    }

    /// Read-only inspection; the existing finite capture remains retained and
    /// its counters/decoder are unchanged. Snapshot source_order is an output
    /// ordinal, not an input message/frame ordinal.
    pub fn snapshots(&self) -> &[AnimContextSnapshot] {
        &self.snapshots
    }

    pub fn is_stopped(&self) -> bool {
        self.stopped
    }

    /// Current state only. An exporter must associate newly emitted snapshots
    /// with each single input event before applying a later event. Variable
    /// lengths describe the decoded logical bytes, including Snappy output.
    pub fn entry_value_metadata(
        &self,
        table_id: u32,
        index: u32,
    ) -> Option<AnimContextEntryValueMetadata> {
        let table = self.tables.get(usize::try_from(table_id).ok()?)?;
        if !table.available {
            return None;
        }
        let entry = table.entries.get(usize::try_from(index).ok()?)?;
        // Metadata is unknown if a checkpoint's bytes contradict a known fixed
        // descriptor. Do not trim, pad, normalize, or mutate the retained value.
        let logical_bit_length = match entry.value.as_ref() {
            Some(value) if table.user_data_fixed => {
                let bits = u64::try_from(table.user_data_size_bits).ok()?;
                if u64::try_from(value.len()).ok()? != bits.div_ceil(8) {
                    return None;
                }
                Some(bits)
            }
            Some(value) => u64::try_from(value.len()).ok()?.checked_mul(8),
            None => None,
        };
        Some(AnimContextEntryValueMetadata {
            key_present: entry.key.is_some(),
            value_present: entry.value.is_some(),
            user_data_fixed: table.user_data_fixed,
            logical_bit_length,
        })
    }

    pub fn mark_unavailable(&mut self, tick: i32) {
        if self.disabled {
            return;
        }
        self.invalidate(tick, false);
        self.stopped = true;
    }

    fn next_order(&mut self) -> u64 {
        self.source_order = self.source_order.saturating_add(1);
        self.source_order
    }

    fn kind(name: &str) -> Option<u8> {
        match name {
            "AnimTaskTypes" => Some(ANIM_TASK_TYPES),
            "AnimAssetData" => Some(ANIM_ASSET_DATA),
            _ => None,
        }
    }

    fn emit_table(&mut self, table_id: usize, tick: i32, _source_order: u64, ambiguous: bool) {
        if self.stopped {
            return;
        }
        let encoded_bytes = self.encoded_bytes;
        let Some((kind, table_flags, entries, complete, estimated_size)) = self.tables.get(table_id).and_then(|table| {
            let kind = Self::kind(&table.name)?;
            let estimated_size = table
                .entries
                .iter()
                .map(|entry| {
                    12usize
                        .saturating_add(entry.key.as_ref().map_or(0, String::len))
                        .saturating_add(entry.value.as_ref().map_or(0, Vec::len))
                })
                .sum::<usize>()
                .saturating_add(30);
            if self.snapshots.len() >= MAX_SNAPSHOTS - 1
                || estimated_size
                    .saturating_add(encoded_bytes)
                    .saturating_add(self.resident_bytes)
                    .saturating_add(4)
                    > MAX_CAPTURE_BYTES
            {
                return Some((kind, table.flags as u32, Vec::new(), false, estimated_size));
            }
            let entries: Vec<AnimContextEntry> = table
                .entries
                .iter()
                .enumerate()
                .filter_map(|(index, entry)| {
                    Some(AnimContextEntry {
                        index: u32::try_from(index).ok()?,
                        key: entry.key.clone()?,
                        value: entry.value.clone().unwrap_or_default(),
                    })
                })
                .collect();
            let complete = entries.len() == table.entries.len();
            Some((kind, table.flags as u32, entries, complete, estimated_size))
        }) else {
            return;
        };
        if estimated_size
            .saturating_add(self.encoded_bytes)
            .saturating_add(self.resident_bytes)
            .saturating_add(4)
            > MAX_CAPTURE_BYTES
        {
            self.invalidate(tick, false);
            self.stopped = true;
            return;
        }
        if !complete {
            self.invalidate(tick, true);
            return;
        }
        let source_order = self.next_order();
        let snapshot = AnimContextSnapshot {
            tick,
            source_order,
            epoch: self.epoch,
            table_id: table_id as u32,
            kind,
            flags: 0b0000_0011 | if ambiguous { 0b0000_0100 } else { 0 },
            table_flags,
            entries,
        };
        if self.snapshot_too_large(&snapshot) {
            self.invalidate(tick, false);
            self.stopped = true;
            return;
        }
        self.encoded_bytes += snapshot_size(&snapshot);
        self.snapshots.push(snapshot);
    }

    fn invalidate(&mut self, tick: i32, _ambiguous: bool) {
        if self.stopped {
            return;
        }
        if self.snapshots.len() >= MAX_SNAPSHOTS || self.encoded_bytes.saturating_add(34) > MAX_CAPTURE_BYTES {
            self.stopped = true;
            return;
        }
        self.encoded_bytes = self.encoded_bytes.saturating_add(30);
        let source_order = self.next_order();
        self.snapshots.push(AnimContextSnapshot {
            tick,
            source_order,
            epoch: self.epoch,
            table_id: NO_TABLE_ID,
            kind: 0,
            flags: 0,
            table_flags: 0,
            entries: Vec::new(),
        });
        for table in &mut self.tables {
            if Self::kind(&table.name).is_some() {
                table.available = false;
                table.entries.clear();
            }
        }
        self.pending_named = [None, None];
        self.resident_bytes = 0;
    }

    fn snapshot_too_large(&self, snapshot: &AnimContextSnapshot) -> bool {
        self.snapshots.len() >= MAX_SNAPSHOTS - 1
            || snapshot
                .entries
                .iter()
                .any(|entry| entry.key.len() > MAX_KEY_BYTES || entry.value.len() > MAX_ENTRY_BYTES)
            || snapshot_size(snapshot) > MAX_CAPTURE_BYTES
            || self
                .encoded_bytes
                .saturating_add(snapshot_size(snapshot))
                .saturating_add(self.resident_bytes)
                .saturating_add(34)
                > MAX_CAPTURE_BYTES
    }

    pub fn clear_all(&mut self, tick: i32, _source_order: u64) {
        if self.disabled {
            return;
        }
        if self.stopped {
            return;
        }
        if self.snapshots.len() >= MAX_SNAPSHOTS - 1 || self.encoded_bytes.saturating_add(34) > MAX_CAPTURE_BYTES {
            self.invalidate(tick, false);
            self.stopped = true;
            return;
        }
        self.epoch = self.epoch.saturating_add(1);
        self.tables.clear();
        self.pending_named = [None, None];
        self.resident_bytes = 0;
        self.encoded_bytes = self.encoded_bytes.saturating_add(30);
        let source_order = self.next_order();
        self.snapshots.push(AnimContextSnapshot {
            tick,
            source_order,
            epoch: self.epoch,
            table_id: NO_TABLE_ID,
            kind: 0,
            flags: 0,
            table_flags: 0,
            entries: Vec::new(),
        });
    }

    pub fn create(&mut self, bytes: &[u8], tick: i32, _source_order: u64) {
        if self.disabled {
            return;
        }
        if self.stopped {
            return;
        }
        let Ok(format) = CsvcMsgCreateStringTable::decode(bytes) else {
            self.invalidate(tick, true);
            self.stopped = true;
            return;
        };
        if self.tables.len() >= MAX_TABLES {
            self.invalidate(tick, true);
            self.stopped = true;
            return;
        }
        let name = format.name().to_string();
        if Self::kind(&name).is_some() && self.tables.iter().any(|table| table.name == name) {
            self.invalidate(tick, true);
            self.stopped = true;
            return;
        }
        let table_id = self.tables.len();
        self.tables.push(Table {
            name: name.clone(),
            flags: format.flags(),
            user_data_fixed: format.user_data_fixed_size(),
            user_data_size_bits: format.user_data_size_bits(),
            var_bit_counts: format.using_varint_bitcounts(),
            available: true,
            entries: Vec::new(),
        });
        let Some(kind) = Self::kind(&name) else {
            return;
        };
        if let Some((_, pending)) = self.pending_named[(kind - 1) as usize].take() {
            self.resident_bytes = self.resident_bytes.saturating_sub(entry_slice_bytes(&pending));
        }
        let data = if format.data_compressed() {
            let Ok(uncompressed_len) = decompress_len(format.string_data()) else {
                self.mark_unavailable(tick);
                return;
            };
            if uncompressed_len
                .saturating_add(self.resident_bytes)
                .saturating_add(self.encoded_bytes)
                .saturating_add(4)
                > MAX_CAPTURE_BYTES
            {
                self.mark_unavailable(tick);
                return;
            }
            Decoder::new()
                .decompress_vec(format.string_data())
                .map_err(|_| DemoParserError::MalformedMessage)
        } else {
            if format
                .string_data()
                .len()
                .saturating_add(self.resident_bytes)
                .saturating_add(self.encoded_bytes)
                .saturating_add(4)
                > MAX_CAPTURE_BYTES
            {
                self.mark_unavailable(tick);
                return;
            }
            Ok(format.string_data().to_vec())
        };
        if data.as_ref().is_ok_and(|raw| raw.len() > MAX_CAPTURE_BYTES) {
            self.mark_unavailable(tick);
            return;
        }
        let result = data.and_then(|data| self.apply_entries(table_id, &data, format.num_entries(), true));
        match result {
            Ok(changed) => {
                if changed {
                    self.emit_table(table_id, tick, 0, false);
                }
            }
            Err(_) => {
                if let Some(table) = self.tables.get_mut(table_id) {
                    table.available = false;
                }
                self.invalidate(tick, true);
                self.stopped = true;
            }
        }
    }

    pub fn update(&mut self, bytes: &[u8], tick: i32, _source_order: u64) {
        if self.disabled {
            return;
        }
        if self.stopped {
            return;
        }
        let Ok(update) = CsvcMsgUpdateStringTable::decode(bytes) else {
            self.invalidate(tick, true);
            self.stopped = true;
            return;
        };
        let Ok(table_id) = usize::try_from(update.table_id()) else {
            self.invalidate(tick, true);
            return;
        };
        let Some(table) = self.tables.get(table_id) else {
            self.invalidate(tick, true);
            return;
        };
        if Self::kind(&table.name).is_none() {
            return;
        }
        let table_available = table.available;
        if !table_available {
            return;
        }
        let result = self.apply_entries(table_id, update.string_data(), update.num_changed_entries(), false);
        match result {
            Ok(changed) if table_available && changed => self.emit_table(table_id, tick, 0, false),
            Ok(_) => {}
            Err(_) => {
                if let Some(table) = self.tables.get_mut(table_id) {
                    table.available = false;
                }
                self.invalidate(tick, true);
                self.stopped = true;
            }
        }
    }

    /// Overlay the named tables from a full checkpoint. Names are matched against
    /// the creation-order descriptors; no table id is inferred from snapshot order.
    pub fn overlay_checkpoint(&mut self, tables: &CDemoStringTables, tick: i32, _source_order: u64) {
        if self.disabled {
            return;
        }
        if self.stopped {
            return;
        }
        for snapshot in &tables.tables {
            let Some(kind) = Self::kind(snapshot.table_name()) else {
                continue;
            };
            let matching: Vec<usize> = self
                .tables
                .iter()
                .enumerate()
                .filter_map(|(index, table)| (table.name == snapshot.table_name()).then_some(index))
                .collect();
            if matching.len() > 1 {
                self.invalidate(tick, true);
                self.stopped = true;
                break;
            }
            let table_id = matching.first().copied();
            let mut valid = snapshot.items.len() <= MAX_ENTRIES;
            let mut snapshot_bytes = 30usize;
            for item in &snapshot.items {
                let key_len = item.str.as_ref().map_or(usize::MAX, String::len);
                let value_len = item.data.as_ref().map_or(0, |value| value.len());
                if key_len > MAX_KEY_BYTES || value_len > MAX_ENTRY_BYTES || item.str.as_ref().is_some_and(|key| key.contains('\0')) {
                    valid = false;
                }
                snapshot_bytes = snapshot_bytes.saturating_add(12).saturating_add(key_len).saturating_add(value_len);
            }
            if !valid {
                self.invalidate(tick, true);
                self.stopped = true;
                continue;
            }
            let pending_index = (kind - 1) as usize;
            let old_bytes = if let Some(table_id) = table_id {
                entry_slice_bytes(&self.tables[table_id].entries)
            } else {
                self.pending_named[pending_index].as_ref().map_or(0, |(_, rows)| entry_slice_bytes(rows))
            };
            let new_bytes = snapshot
                .items
                .iter()
                .map(|item| {
                    item.str
                        .as_ref()
                        .map_or(0, String::len)
                        .saturating_add(item.data.as_ref().map_or(0, |v| v.len()))
                })
                .sum::<usize>();
            let projected_resident = self.resident_bytes.saturating_sub(old_bytes).saturating_add(new_bytes);
            if let Some(table_id) = table_id {
                let unchanged = self.tables[table_id].flags == snapshot.table_flags()
                    && self.tables[table_id].available
                    && self.tables[table_id].entries.len() == snapshot.items.len()
                    && self.tables[table_id].entries.iter().zip(&snapshot.items).all(|(left, right)| {
                        left.key.as_ref() == right.str.as_ref() && left.value.as_deref() == right.data.as_ref().map(|bytes| bytes.as_ref())
                    });
                if unchanged {
                    continue;
                }
            } else if self.pending_named[pending_index].as_ref().is_some_and(|(flags, prior)| {
                *flags == snapshot.table_flags()
                    && prior.len() == snapshot.items.len()
                    && prior.iter().zip(&snapshot.items).all(|(left, right)| {
                        left.key.as_ref() == right.str.as_ref() && left.value.as_deref() == right.data.as_ref().map(|bytes| bytes.as_ref())
                    })
            }) {
                continue;
            }
            if self.snapshots.len() >= MAX_SNAPSHOTS - 1
                || snapshot_bytes
                    .saturating_add(self.encoded_bytes)
                    .saturating_add(projected_resident)
                    .saturating_add(4)
                    > MAX_CAPTURE_BYTES
            {
                self.invalidate(tick, false);
                self.stopped = true;
                break;
            }
            let entries: Vec<Entry> = snapshot
                .items
                .iter()
                .map(|item| Entry {
                    key: item.str.clone(),
                    value: item.data.as_ref().map(|value| value.to_vec()),
                })
                .collect();
            self.resident_bytes = self.resident_bytes.saturating_sub(old_bytes).saturating_add(new_bytes);
            if let Some(table_id) = table_id {
                let next_entries = entries;
                if let Some(table) = self.tables.get_mut(table_id) {
                    table.flags = snapshot.table_flags();
                    table.entries = next_entries;
                    table.available = true;
                }
                self.emit_table(table_id, tick, 0, false);
            } else {
                // DEM_StringTables has names and complete rows but no table IDs.
                // Preserve that fact rather than inventing a slot from snapshot order.
                self.pending_named[pending_index] = Some((snapshot.table_flags(), entries.clone()));
                let mut wire_entries = Vec::with_capacity(entries.len());
                for (index, entry) in entries.into_iter().enumerate() {
                    wire_entries.push(AnimContextEntry {
                        index: index as u32,
                        key: entry.key.unwrap_or_default(),
                        value: entry.value.unwrap_or_default(),
                    });
                }
                let record = AnimContextSnapshot {
                    tick,
                    source_order: self.next_order(),
                    epoch: self.epoch,
                    table_id: NO_TABLE_ID,
                    kind,
                    flags: 0b11,
                    table_flags: snapshot.table_flags() as u32,
                    entries: wire_entries,
                };
                if self.snapshot_too_large(&record) {
                    self.invalidate(tick, false);
                    self.stopped = true;
                    break;
                }
                self.encoded_bytes += snapshot_size(&record);
                self.snapshots.push(record);
            }
        }
    }

    fn apply_entries(&mut self, table_id: usize, bytes: &[u8], count: i32, is_create: bool) -> Result<bool, DemoParserError> {
        if count < 0 || count as usize > MAX_ENTRIES {
            return Err(DemoParserError::MalformedMessage);
        }
        let table = self.tables.get(table_id).ok_or(DemoParserError::StringTableNotFound)?;
        let (user_data_fixed, user_data_size_bits, flags, var_bit_counts) =
            (table.user_data_fixed, table.user_data_size_bits, table.flags, table.var_bit_counts);
        let mut reader = Bitreader::new(bytes);
        let mut index = -1_i32;
        let mut history: Vec<String> = Vec::new();
        let mut changed = false;
        for _ in 0..count {
            index = read_next_entry_index(&mut reader, index)?;
            if index < 0 || index as usize >= MAX_ENTRIES {
                return Err(DemoParserError::MalformedMessage);
            }
            let index = index as usize;
            let old = self.tables[table_id].entries.get(index).cloned().unwrap_or_default();
            let old_size = entry_size(&old);
            let has_key = reader.read_boolean()?;
            let mut key = None;
            if has_key {
                let value = if reader.read_boolean()? {
                    let position = reader.read_nbits(5)? as usize;
                    let length = reader.read_nbits(5)? as usize;
                    let prefix = history.get(position).ok_or(DemoParserError::MalformedMessage)?;
                    if length > prefix.len() || !prefix.is_char_boundary(length) {
                        return Err(DemoParserError::MalformedMessage);
                    }
                    format!("{}{}", &prefix[..length], reader.read_string()?)
                } else {
                    reader.read_string()?
                };
                if value.len() > MAX_KEY_BYTES {
                    return Err(DemoParserError::MalformedMessage);
                }
                if history.len() == 32 {
                    history.remove(0);
                }
                history.push(value.clone());
                key = Some(value);
            }
            let has_value = reader.read_boolean()?;
            let mut value = None;
            if has_value {
                let mut compressed = false;
                let bits = if user_data_fixed {
                    user_data_size_bits as u32
                } else {
                    if flags & 1 != 0 {
                        compressed = reader.read_boolean()?;
                    }
                    (if var_bit_counts { reader.read_u_bit_var()? } else { reader.read_nbits(17)? })
                        .checked_mul(8)
                        .ok_or(DemoParserError::MalformedMessage)?
                };
                let byte_count = (bits as usize).div_ceil(8);
                if byte_count > MAX_ENTRY_BYTES {
                    return Err(DemoParserError::MalformedMessage);
                }
                let key_len = key.as_ref().map_or_else(|| old.key.as_ref().map_or(0, String::len), String::len);
                let mut raw = Vec::with_capacity(byte_count);
                for _ in 0..bits / 8 {
                    raw.push(reader.read_nbits(8)? as u8);
                }
                if bits % 8 != 0 {
                    raw.push(reader.read_nbits(bits % 8)? as u8);
                }
                value = Some(if compressed {
                    let uncompressed_len = decompress_len(&raw).map_err(|_| DemoParserError::MalformedMessage)?;
                    if uncompressed_len > MAX_ENTRY_BYTES {
                        return Err(DemoParserError::MalformedMessage);
                    }
                    if self
                        .resident_bytes
                        .saturating_sub(old_size)
                        .saturating_add(key_len)
                        .saturating_add(uncompressed_len)
                        .saturating_add(self.encoded_bytes)
                        .saturating_add(4)
                        > MAX_CAPTURE_BYTES
                    {
                        return Err(DemoParserError::MalformedMessage);
                    }
                    Decoder::new().decompress_vec(&raw).map_err(|_| DemoParserError::MalformedMessage)?
                } else {
                    if self
                        .resident_bytes
                        .saturating_sub(old_size)
                        .saturating_add(key_len)
                        .saturating_add(byte_count)
                        .saturating_add(self.encoded_bytes)
                        .saturating_add(4)
                        > MAX_CAPTURE_BYTES
                    {
                        return Err(DemoParserError::MalformedMessage);
                    }
                    raw
                });
            }
            let new_size = key
                .as_ref()
                .map_or_else(|| old.key.as_ref().map_or(0, String::len), String::len)
                .saturating_add(value.as_ref().map_or_else(|| old.value.as_ref().map_or(0, Vec::len), Vec::len));
            let projected = self.resident_bytes.saturating_sub(old_size).saturating_add(new_size);
            if projected.saturating_add(self.encoded_bytes).saturating_add(4) > MAX_CAPTURE_BYTES {
                return Err(DemoParserError::MalformedMessage);
            }
            self.resident_bytes = projected;
            let entries = &mut self.tables[table_id].entries;
            if entries.len() <= index {
                entries.resize_with(index + 1, Entry::default);
            }
            let entry = &mut entries[index];
            if let Some(key) = key {
                entry.key = Some(key);
            }
            if let Some(value) = value {
                entry.value = Some(value);
            }
            changed |= *entry != old;
        }
        if is_create && count == 0 {
            return Ok(true);
        }
        Ok(changed)
    }
}

fn read_next_entry_index(reader: &mut Bitreader<'_>, previous: i32) -> Result<i32, DemoParserError> {
    if reader.read_boolean()? {
        previous.checked_add(1).ok_or(DemoParserError::MalformedMessage)
    } else {
        let absolute_index = reader.read_varint()?.checked_add(1).ok_or(DemoParserError::MalformedMessage)?;
        i32::try_from(absolute_index).map_err(|_| DemoParserError::MalformedMessage)
    }
}

fn snapshot_size(snapshot: &AnimContextSnapshot) -> usize {
    30usize.saturating_add(
        snapshot
            .entries
            .iter()
            .map(|entry| 12usize.saturating_add(entry.key.len()).saturating_add(entry.value.len()))
            .sum::<usize>(),
    )
}

fn entry_size(entry: &Entry) -> usize {
    entry
        .key
        .as_ref()
        .map_or(0, String::len)
        .saturating_add(entry.value.as_ref().map_or(0, Vec::len))
}

fn entry_slice_bytes(entries: &[Entry]) -> usize {
    entries.iter().map(entry_size).sum()
}

#[cfg(test)]
mod tests {
    use super::*;
    use csgoproto::c_demo_string_tables::{ItemsT, TableT};
    use prost::bytes::Bytes;

    #[derive(Default)]
    struct Bits(Vec<bool>);
    impl Bits {
        fn bit(&mut self, value: bool) {
            self.0.push(value);
        }
        fn bits(&mut self, value: u32, count: usize) {
            for bit in 0..count {
                self.bit((value >> bit) & 1 != 0);
            }
        }
        fn string(&mut self, value: &str) {
            for byte in value.bytes().chain(std::iter::once(0)) {
                self.bits(byte as u32, 8);
            }
        }
        fn varint(&mut self, mut value: u32) {
            loop {
                let mut byte = (value & 0x7f) as u8;
                value >>= 7;
                if value != 0 {
                    byte |= 0x80;
                }
                self.bits(byte as u32, 8);
                if value == 0 {
                    break;
                }
            }
        }
        fn finish(self) -> Vec<u8> {
            let mut bytes = vec![0; self.0.len().div_ceil(8)];
            for (i, value) in self.0.into_iter().enumerate() {
                if value {
                    bytes[i / 8] |= 1 << (i % 8);
                }
            }
            bytes
        }
    }

    fn table_create_payload() -> Vec<u8> {
        table_create_with_key("clip_name")
    }

    fn table_create_with_key(key: &str) -> Vec<u8> {
        let mut bits = Bits::default();
        bits.bit(true); // index = previous + 1 (zero)
        bits.bit(true); // key present
        bits.bit(false); // no key history
        bits.string(key);
        bits.bit(true); // value present
        bits.bits(0x31, 8);
        CsvcMsgCreateStringTable {
            name: Some("AnimTaskTypes".into()),
            num_entries: Some(1),
            user_data_fixed_size: Some(true),
            user_data_size: Some(1),
            user_data_size_bits: Some(8),
            flags: Some(0),
            string_data: Some(Bytes::from(bits.finish())),
            uncompressed_size: None,
            data_compressed: Some(false),
            using_varint_bitcounts: Some(false),
        }
        .encode_to_vec()
    }

    fn keyless_update_payload() -> Vec<u8> {
        let mut bits = Bits::default();
        bits.bit(true); // index zero
        bits.bit(false); // key omitted: preserve previous key
        bits.bit(true); // value present
        bits.bits(0x72, 8);
        CsvcMsgUpdateStringTable {
            table_id: Some(0),
            num_changed_entries: Some(1),
            string_data: Some(Bytes::from(bits.finish())),
        }
        .encode_to_vec()
    }

    #[test]
    fn clearing_advances_epoch_and_emits_reset_record() {
        let mut capture = AnimContextCapture::default();
        capture.clear_all(12, 1);
        let rows = capture.finish();
        assert_eq!(rows.len(), 1);
        assert_eq!(rows[0].kind, 0);
        assert_eq!(rows[0].epoch, 1);
        assert_eq!(rows[0].table_id, NO_TABLE_ID);
        assert_eq!(rows[0].flags, 0);
    }

    #[test]
    fn invalid_table_update_emits_unavailable_context() {
        let mut capture = AnimContextCapture::default();
        capture.update(&[], 5, 1);
        let rows = capture.finish();
        assert_eq!(rows.len(), 1);
        assert_eq!(rows[0].kind, 0);
        assert_eq!(rows[0].flags & 0b10, 0);
        assert_eq!(rows[0].flags, 0);
    }

    #[test]
    fn unscannable_packet_stops_capture_with_explicit_invalidation() {
        let mut capture = AnimContextCapture::default();
        capture.mark_unavailable(7);
        capture.create(&table_create_payload(), 8, 1);
        let rows = capture.finish();
        assert_eq!(rows.len(), 1);
        assert_eq!(rows[0].kind, 0);
        assert_eq!(rows[0].flags, 0);
        assert_eq!(rows[0].tick, 7);
    }

    #[test]
    fn target_table_create_and_keyless_update_keep_key_and_replace_value() {
        let mut capture = AnimContextCapture::default();
        capture.create(&table_create_payload(), 4, 1);
        capture.update(&keyless_update_payload(), 5, 2);
        let rows = capture.finish();
        assert_eq!(rows.len(), 2);
        assert_eq!(rows[0].kind, ANIM_TASK_TYPES);
        assert_eq!(rows[0].entries[0].key, "clip_name");
        assert_eq!(rows[0].entries[0].value, [0x31]);
        assert_eq!(rows[1].entries[0].key, "clip_name");
        assert_eq!(rows[1].entries[0].value, [0x72]);
        assert_eq!(rows[1].source_order, 2);
    }

    #[test]
    fn unknown_id_invalidates_after_preserving_prior_complete_snapshot() {
        let mut capture = AnimContextCapture::default();
        capture.create(&table_create_payload(), 4, 1);
        let unknown = CsvcMsgUpdateStringTable {
            table_id: Some(7),
            num_changed_entries: Some(1),
            string_data: Some(Bytes::new()),
        }
        .encode_to_vec();
        capture.update(&unknown, 5, 2);
        let rows = capture.finish();
        assert_eq!(rows.len(), 2);
        assert_eq!(rows[0].flags & 0b11, 0b11);
        assert_eq!(rows[1].kind, 0);
        assert_eq!(rows[1].flags & 0b10, 0);
        assert_eq!(rows[1].flags, 0);
    }

    #[test]
    fn startup_named_tables_keep_unknown_ids_and_checkpoint_dedupes() {
        let table = |name: &str, key: &str, value: u8| TableT {
            table_name: Some(name.into()),
            items: vec![ItemsT {
                str: Some(key.into()),
                data: Some(Bytes::from(vec![value])),
            }],
            items_clientside: Vec::new(),
            table_flags: Some(0),
        };
        let snapshot = CDemoStringTables {
            tables: vec![table("AnimTaskTypes", "task", 1), table("AnimAssetData", "asset", 2)],
        };
        let mut capture = AnimContextCapture::default();
        capture.overlay_checkpoint(&snapshot, -1, 1);
        capture.overlay_checkpoint(&snapshot, -1, 2);
        let rows = capture.finish();
        assert_eq!(rows.len(), 2);
        assert_eq!(rows[0].table_id, NO_TABLE_ID);
        assert_eq!(rows[1].table_id, NO_TABLE_ID);
        assert!(rows[0].source_order < rows[1].source_order);
        assert_eq!(rows[0].kind, ANIM_TASK_TYPES);
        assert_eq!(rows[1].kind, ANIM_ASSET_DATA);
    }

    #[test]
    fn overlong_key_invalidates_instead_of_emitting_partial_context() {
        let mut capture = AnimContextCapture::default();
        capture.create(&table_create_with_key(&"k".repeat(MAX_KEY_BYTES + 1)), 9, 1);
        let rows = capture.finish();
        assert_eq!(rows.len(), 1);
        assert_eq!(rows[0].kind, 0);
        assert_eq!(rows[0].flags, 0);
    }

    #[test]
    fn resident_and_history_budget_overflow_reserves_invalidation() {
        let mut capture = AnimContextCapture::default();
        capture.resident_bytes = MAX_CAPTURE_BYTES;
        capture.create(&table_create_payload(), 10, 1);
        let rows = capture.finish();
        assert_eq!(rows.len(), 1);
        assert_eq!(rows[0].kind, 0);
        assert_eq!(rows[0].flags, 0);
    }

    #[test]
    fn stringtable_gap_indexes_are_absolute_not_cumulative() {
        let mut bits = Bits::default();
        bits.bit(false);
        bits.varint(1); // previous -1 => absolute index 2
        bits.bit(false);
        bits.varint(4); // previous 2 => absolute index 5
        let encoded = bits.finish();
        let mut reader = Bitreader::new(&encoded);
        let first = read_next_entry_index(&mut reader, -1).unwrap();
        let second = read_next_entry_index(&mut reader, first).unwrap();
        assert_eq!((first, second), (2, 5));
    }

    #[test]
    fn duplicate_named_create_invalidates_before_exposing_a_second_table() {
        let mut capture = AnimContextCapture::default();
        let payload = table_create_payload();
        capture.create(&payload, 1, 1);
        capture.create(&payload, 2, 2);
        let rows = capture.finish();
        assert_eq!(rows.len(), 2);
        assert_eq!(rows[1].kind, 0);
        assert_eq!(rows[1].flags, 0);
    }

    #[test]
    fn disabled_capture_preserves_the_event_only_fast_path() {
        let mut capture = AnimContextCapture::new(false);
        capture.create(&table_create_payload(), 1, 1);
        capture.clear_all(2, 2);
        capture.mark_unavailable(3);
        assert!(capture.finish().is_empty());
    }

    #[test]
    fn checkpoint_nul_key_invalidates_context() {
        let tables = CDemoStringTables {
            tables: vec![TableT {
                table_name: Some("AnimAssetData".into()),
                items: vec![ItemsT {
                    str: Some("bad\0key".into()),
                    data: Some(Bytes::new()),
                }],
                ..Default::default()
            }],
        };
        let mut capture = AnimContextCapture::default();
        capture.overlay_checkpoint(&tables, 1, 1);
        let rows = capture.finish();
        assert_eq!(rows.len(), 1);
        assert_eq!(rows[0].kind, 0);
    }

    #[test]
    fn fixed_metadata_rejects_checkpoint_extent_without_mutating_bytes() {
        let mut capture = AnimContextCapture::new(true);
        capture.create(&table_create_payload(), 1, 1);
        assert_eq!(capture.entry_value_metadata(0, 0).unwrap().logical_bit_length, Some(8));
        let malformed = CDemoStringTables { tables: vec![TableT {
            table_name: Some("AnimTaskTypes".into()),
            items: vec![ItemsT { str: Some("clip_name".into()), data: Some(Bytes::from(vec![0x31, 0x72])) }],
            ..Default::default()
        }] };
        capture.overlay_checkpoint(&malformed, 2, 2);
        let before = capture.snapshots().last().unwrap().entries[0].value.clone();
        assert_eq!(before, vec![0x31, 0x72]);
        assert!(capture.entry_value_metadata(0, 0).is_none());
        assert_eq!(capture.snapshots().last().unwrap().entries[0].value, before);
        assert_eq!(capture.tables[0].entries[0].value.as_ref().unwrap(), &before);
    }

    #[test]
    fn fixed_nonbyte_width_uses_exact_ceiling_not_padded_bit_length() {
        let mut capture = AnimContextCapture::new(true);
        capture.create(&table_create_payload(), 1, 1);
        // Explicit descriptor/entry fixtures exercise the actual read-only getter.
        capture.tables[0].user_data_size_bits = 9;
        capture.tables[0].entries[0].value = Some(vec![0x31, 1]);
        let known = capture.entry_value_metadata(0, 0).unwrap();
        assert_eq!(known.logical_bit_length, Some(9));
        assert!(known.value_present && known.user_data_fixed);
        for raw in [vec![0x31], vec![0x31, 1, 0]] {
            capture.tables[0].entries[0].value = Some(raw.clone());
            assert!(capture.entry_value_metadata(0, 0).is_none());
            assert_eq!(capture.tables[0].entries[0].value.as_ref().unwrap(), &raw);
        }
    }

    #[test]
    fn resolved_metadata_distinguishes_absent_and_empty_values() {
        let mut capture = AnimContextCapture::new(true);
        capture.create(&table_create_payload(), 1, 1);
        capture.tables[0].user_data_fixed = false;
        capture.tables[0].entries[0].value = None;
        let absent = capture.entry_value_metadata(0, 0).unwrap();
        assert!(absent.key_present && !absent.value_present);
        assert_eq!(absent.logical_bit_length, None);
        capture.tables[0].entries[0].value = Some(Vec::new());
        let empty = capture.entry_value_metadata(0, 0).unwrap();
        assert!(empty.key_present && empty.value_present);
        assert_eq!(empty.logical_bit_length, Some(0));
    }
}
