#!/usr/bin/env python3
"""Guardedly replace one exact instancebaseline key in a Source 2 demo."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

import cramjam
from bitarray import bitarray
from bitarray.util import ba2int, int2ba

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))
from restore_probe import encvar, fields, frames, messages, varint  # noqa: E402

TABLE_NAME = b"instancebaseline"
SNAPPY_BIT = 64


class BaselineReplacementError(ValueError):
    """Input data is unsupported, ambiguous, or fails a replacement guard."""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().upper()


def _pack_bytes(tag: int, value: bytes) -> bytes:
    return encvar((tag << 3) | 2) + encvar(len(value)) + value


def _pack_varint(tag: int, value: int) -> bytes:
    return encvar(tag << 3) + encvar(value)


def _values(raw: bytes, tag: int, wire: int | None = None) -> list[bytes | int]:
    found: list[bytes | int] = []
    for number, field_wire, value, _ in fields(raw):
        if number == tag:
            if wire is not None and field_wire != wire:
                raise BaselineReplacementError(
                    f"protobuf field {tag} has wire type {field_wire}, expected {wire}"
                )
            found.append(value)
    return found


def _one(raw: bytes, tag: int, wire: int, *, required: bool = True, default=None):
    found = _values(raw, tag, wire)
    if len(found) > 1 or (required and len(found) != 1):
        raise BaselineReplacementError(
            f"expected {'one' if required else 'at most one'} protobuf field {tag}, found {len(found)}"
        )
    return found[0] if found else default


def _replace_fields(
    raw: bytes,
    tag: int,
    wire: int,
    transform: Callable[[bytes | int], bytes | int],
    *,
    required: bool = True,
) -> tuple[bytes, int]:
    output = bytearray()
    count = 0
    for number, field_wire, value, original in fields(raw):
        if number == tag:
            if field_wire != wire:
                raise BaselineReplacementError(f"protobuf field {tag} has unexpected wire type {field_wire}")
            count += 1
            changed = transform(value)
            if changed != value:
                if wire == 2:
                    original = _pack_bytes(tag, bytes(changed))
                elif wire == 0:
                    original = _pack_varint(tag, int(changed))
                else:
                    raise BaselineReplacementError(f"cannot rewrite wire type {wire}")
        output.extend(original)
    if count > 1 or (required and count != 1):
        raise BaselineReplacementError(f"expected {'one' if required else 'at most one'} field {tag}, found {count}")
    return bytes(output), count


def _text_field(raw: bytes, tag: int) -> bytes | None:
    return _one(raw, tag, 2, required=False)


def _snapshot_target_values(raw: bytes, class_key: bytes) -> list[bytes]:
    found: list[bytes] = []
    for table_tag, table_wire, table, _ in fields(raw):
        if table_tag != 1 or table_wire != 2:
            continue
        if _text_field(table, 1) != TABLE_NAME:
            continue
        for item_tag, item_wire, item, _ in fields(table):
            if item_tag != 2 or item_wire != 2 or _text_field(item, 1) != class_key:
                continue
            data = _one(item, 2, 2)
            found.append(bytes(data))
    return found


def _rewrite_snapshot_tables(raw: bytes, class_key: bytes, replacement: bytes) -> tuple[bytes, int]:
    total = 0

    def rewrite_table(table: bytes) -> bytes:
        nonlocal total
        if _text_field(table, 1) != TABLE_NAME:
            return table
        result = bytearray()
        for number, wire, item, original in fields(table):
            if number == 2 and wire == 2 and _text_field(item, 1) == class_key:
                updated, count = _replace_fields(item, 2, 2, lambda _old: replacement)
                if count != 1:
                    raise BaselineReplacementError("target snapshot entry must have exactly one user-data field")
                original = _pack_bytes(2, updated)
                total += 1
            result.extend(original)
        return bytes(result)

    output = bytearray()
    for number, wire, table, original in fields(raw):
        if number == 1 and wire == 2:
            changed = rewrite_table(bytes(table))
            if changed != table:
                original = _pack_bytes(1, changed)
        output.extend(original)
    return bytes(output), total


@dataclass(frozen=True)
class Entry:
    index: int
    key: bytes | None
    value: bytes | None
    bit_count: int | None
    compressed: bool


class _BitReader:
    def __init__(self, data: bytes):
        self.bits = bitarray(endian="little")
        self.bits.frombytes(data)
        self.pos = 0

    def read(self, count: int) -> int:
        if count < 0 or self.pos + count > len(self.bits):
            raise BaselineReplacementError("truncated network string-table bitstream")
        value = ba2int(self.bits[self.pos:self.pos + count])
        self.pos += count
        return value

    def ubv(self) -> int:
        first = self.read(6)
        selector = first & 0b110000
        if selector == 0b010000:
            return (first & 15) | (self.read(4) << 4)
        if selector == 0b100000:
            return (first & 15) | (self.read(8) << 4)
        if selector == 0b110000:
            return (first & 15) | (self.read(28) << 4)
        return first

    def varint(self) -> int:
        value = 0
        for shift in range(0, 35, 7):
            byte = self.read(8)
            value |= (byte & 127) << shift
            if byte < 128:
                return value
        raise BaselineReplacementError("oversized network string-table index")

    def string(self) -> bytes:
        value = bytearray()
        while True:
            byte = self.read(8)
            if byte == 0:
                return bytes(value)
            value.append(byte)
            if len(value) > 1_048_576:
                raise BaselineReplacementError("oversized network string-table key")


class _BitWriter:
    def __init__(self):
        self.bits = bitarray(endian="little")

    def write(self, value: int, count: int) -> None:
        if value < 0 or value >= (1 << count if count else 1):
            raise BaselineReplacementError(f"value {value} does not fit in {count} bits")
        self.bits.extend(int2ba(value, length=count, endian="little"))

    def ubv(self, value: int) -> None:
        if value < 0 or value > 0xFFFFFFFF:
            raise BaselineReplacementError(f"UBV value out of range: {value}")
        if value <= 0xF:
            self.write(value, 6)
        elif value <= 0xFF:
            self.write((value & 15) | 0b010000, 6)
            self.write(value >> 4, 4)
        elif value <= 0xFFF:
            self.write((value & 15) | 0b100000, 6)
            self.write(value >> 4, 8)
        else:
            self.write((value & 15) | 0b110000, 6)
            self.write(value >> 4, 28)

    def varint(self, value: int) -> None:
        if value < 0 or value > 0xFFFFFFFF:
            raise BaselineReplacementError(f"string-table index delta out of range: {value}")
        while value > 127:
            self.write((value & 127) | 128, 8)
            value >>= 7
        self.write(value, 8)

    def string(self, value: bytes) -> None:
        if b"\0" in value:
            raise BaselineReplacementError("network string-table keys cannot contain NUL")
        for byte in value:
            self.write(byte, 8)
        self.write(0, 8)

    def append_bytes(self, value: bytes, bit_count: int | None = None) -> None:
        source = bitarray(endian="little")
        source.frombytes(value)
        count = len(source) if bit_count is None else bit_count
        if count > len(source):
            raise BaselineReplacementError("value bit count exceeds its byte data")
        self.bits.extend(source[:count])

    def finish(self) -> bytes:
        return self.bits.tobytes()


@dataclass(frozen=True)
class TableFormat:
    fixed: bool
    size_bits: int
    flags: int
    varbit: bool


def _format(create: bytes) -> tuple[TableFormat, int, bytes, bool, int | None]:
    fixed = bool(_one(create, 3, 0, required=False, default=0))
    size_bits = int(_one(create, 5, 0, required=False, default=0))
    flags = int(_one(create, 6, 0, required=False, default=0))
    varbit = bool(_one(create, 10, 0, required=False, default=0))
    count = int(_one(create, 2, 0))
    if count < 0 or count > 1_000_000:
        raise BaselineReplacementError(f"invalid string-table entry count: {count}")
    data = bytes(_one(create, 7, 2))
    compressed = bool(_one(create, 9, 0, required=False, default=0))
    uncompressed_size = _one(create, 8, 0, required=False)
    if compressed:
        if uncompressed_size is None:
            raise BaselineReplacementError("compressed CreateStringTable has no uncompressed_size field")
        try:
            decoded = bytes(cramjam.snappy.decompress_raw(data))
        except Exception as exc:
            raise BaselineReplacementError(f"could not decompress CreateStringTable: {exc}") from exc
        if len(decoded) != int(uncompressed_size):
            raise BaselineReplacementError("CreateStringTable uncompressed_size does not match decoded data")
        data = decoded
    return TableFormat(fixed, size_bits, flags, varbit), count, data, compressed, (
        int(uncompressed_size) if uncompressed_size is not None else None
    )


def decode_entries(fmt: TableFormat, data: bytes, count: int) -> list[Entry]:
    reader = _BitReader(data)
    output: list[Entry] = []
    index = -1
    history: list[bytes] = []
    for _ in range(count):
        index = index + 1 if reader.read(1) else index + 1 + reader.varint()
        key = None
        if reader.read(1):
            if reader.read(1):
                position, prefix_len = reader.read(5), reader.read(5)
                if position >= len(history) or prefix_len > len(history[position]):
                    raise BaselineReplacementError("invalid string-table prefix history")
                key = history[position][:prefix_len] + reader.string()
            else:
                key = reader.string()
            if len(history) == 32:
                history.pop(0)
            history.append(key)

        value = None
        bit_count = None
        compressed = False
        if reader.read(1):
            if fmt.fixed:
                bit_count = fmt.size_bits
            else:
                if fmt.flags & 1:
                    compressed = bool(reader.read(1))
                size_bytes = reader.ubv() if fmt.varbit else reader.read(17)
                bit_count = size_bytes * 8
            data_bytes = bytearray(reader.read(8) for _ in range(bit_count // 8))
            if bit_count % 8:
                data_bytes.append(reader.read(bit_count % 8))
            value = bytes(data_bytes)
            if compressed:
                try:
                    value = bytes(cramjam.snappy.decompress_raw(value))
                except Exception as exc:
                    raise BaselineReplacementError(f"could not decompress string-table entry: {exc}") from exc
        output.append(Entry(index, key, value, bit_count, compressed))
    return output


def encode_entries(fmt: TableFormat, entries: Iterable[Entry]) -> bytes:
    writer = _BitWriter()
    index = -1
    for entry in entries:
        if entry.index == index + 1:
            writer.write(1, 1)
        elif entry.index > index + 1:
            writer.write(0, 1)
            writer.varint(entry.index - index - 1)
        else:
            raise BaselineReplacementError("string-table entries are not in strictly increasing index order")
        index = entry.index

        writer.write(entry.key is not None, 1)
        if entry.key is not None:
            writer.write(0, 1)  # deterministic explicit key: no prefix-history reference
            writer.string(entry.key)

        writer.write(entry.value is not None, 1)
        if entry.value is None:
            continue
        value = entry.value
        bit_count = entry.bit_count if entry.bit_count is not None else len(value) * 8
        compressed = entry.compressed
        wire_value = value
        wire_bit_count = bit_count
        if compressed:
            if bit_count % 8:
                raise BaselineReplacementError("compressed entry has a non-byte-aligned bit count")
            wire_value = bytes(cramjam.snappy.compress_raw(value))
            wire_bit_count = len(wire_value) * 8
        if fmt.fixed:
            if wire_bit_count != fmt.size_bits:
                raise BaselineReplacementError(
                    f"replacement changes fixed-size entry from {fmt.size_bits} bits to {wire_bit_count} bits"
                )
            if compressed:
                raise BaselineReplacementError("fixed-size compressed string-table entries are unsupported")
        else:
            if fmt.flags & 1:
                writer.write(compressed, 1)
            elif compressed:
                raise BaselineReplacementError("compressed entry is inconsistent with string-table flags")
            if wire_bit_count % 8:
                raise BaselineReplacementError("variable-size string-table data must be byte-aligned")
            size_bytes = wire_bit_count // 8
            if fmt.varbit:
                writer.ubv(size_bytes)
            else:
                writer.write(size_bytes, 17)
        writer.append_bytes(wire_value, wire_bit_count)
    return writer.finish()


def _replace_network_create(create: bytes, class_key: bytes, replacement: bytes) -> tuple[bytes, int]:
    name = _text_field(create, 1)
    if name != TABLE_NAME:
        return create, 0
    fmt, count, data, compressed_outer, _ = _format(create)
    entries = decode_entries(fmt, data, count)
    rewritten: list[Entry] = []
    matches = 0
    for entry in entries:
        if entry.key == class_key:
            if entry.value is None:
                raise BaselineReplacementError("target network baseline entry has no user data")
            replacement_bits = len(replacement) * 8
            if fmt.fixed and replacement_bits != fmt.size_bits:
                raise BaselineReplacementError(
                    f"replacement changes fixed-size entry from {fmt.size_bits} bits to {replacement_bits} bits"
                )
            entry = Entry(entry.index, entry.key, replacement, replacement_bits, False)
            matches += 1
        rewritten.append(entry)
    if not matches:
        return create, 0
    encoded = encode_entries(fmt, rewritten)
    # Semantic roundtrip gate: indices, keys, optional data and data bits must match.
    check = decode_entries(fmt, encoded, count)
    if [(row.index, row.key, row.value) for row in check] != [
        (row.index, row.key, row.value) for row in rewritten
    ]:
        raise BaselineReplacementError("re-encoded CreateStringTable entries failed semantic roundtrip")
    if compressed_outer:
        outer = bytes(cramjam.snappy.compress_raw(encoded))
    else:
        outer = encoded
    changed, _ = _replace_fields(create, 7, 2, lambda _old: outer)
    if compressed_outer:
        changed, _ = _replace_fields(changed, 8, 0, lambda _old: len(encoded))
    return changed, matches


def _encode_network_message(message_type: int, body: bytes) -> bitarray:
    bits = bitarray(endian="little")

    def write(value: int, count: int) -> None:
        bits.extend(int2ba(value, length=count, endian="little"))

    if message_type < 16:
        write(message_type, 6)
    elif message_type < 256:
        write((message_type & 15) | 0b010000, 6)
        write(message_type >> 4, 4)
    elif message_type < 4096:
        write((message_type & 15) | 0b100000, 6)
        write(message_type >> 4, 8)
    elif message_type < (1 << 32):
        write((message_type & 15) | 0b110000, 6)
        write(message_type >> 4, 28)
    else:
        raise BaselineReplacementError(f"network message type out of range: {message_type}")
    for byte in encvar(len(body)):
        write(byte, 8)
    payload = bitarray(endian="little")
    payload.frombytes(body)
    bits.extend(payload)
    return bits


def _rewrite_network_stream(stream: bytes, class_key: bytes, replacement: bytes) -> tuple[bytes, int]:
    parsed = list(messages(stream))
    table_names: list[bytes] = []
    changed_messages: list[bitarray] = []
    changed_indices: set[int] = set()
    total = 0
    changed = False
    for message_index, (message_type, body, raw_bits, _header_bits) in enumerate(parsed):
        if message_type == 51:  # svc_ClearAllStringTables
            table_names.clear()
        if message_type == 44:  # svc_CreateStringTable
            name = _text_field(body, 1)
            if name is None:
                raise BaselineReplacementError("svc_CreateStringTable has no table name")
            table_names.append(name)
            rewritten, matches = _replace_network_create(body, class_key, replacement)
            if matches:
                changed_messages.append(_encode_network_message(message_type, rewritten))
                total += matches
                changed = True
                changed_indices.add(message_index)
                continue
        elif message_type == 45:  # svc_UpdateStringTable
            table_id = int(_one(body, 1, 0))
            if 0 <= table_id < len(table_names) and table_names[table_id] == TABLE_NAME:
                raise BaselineReplacementError(
                    "svc_UpdateStringTable targets instancebaseline; network updates are unsupported"
                )
        changed_messages.append(raw_bits)
    if not changed:
        return stream, 0
    result = bitarray(endian="little")
    for raw in changed_messages:
        result.extend(raw)
    encoded = result.tobytes()
    after = list(messages(encoded))
    if len(after) != len(parsed):
        raise BaselineReplacementError("network message count changed during CreateStringTable rewrite")
    for index, (before, after_row) in enumerate(zip(parsed, after)):
        if before[0] != after_row[0]:
            raise BaselineReplacementError("network message order/type changed during rewrite")
        if index not in changed_indices and before[2] != after_row[2]:
            raise BaselineReplacementError(f"unmodified network message {index} changed")
    return encoded, total


def _packet_payload(packet: bytes) -> bytes | None:
    return _one(packet, 3, 2, required=False)


def _rewrite_packet_frame(payload: bytes, command_kind: int, class_key: bytes, replacement: bytes) -> tuple[bytes, int]:
    total = 0
    if command_kind in (7, 8):
        stream = bytes(_one(payload, 3, 2))
        updated, count = _rewrite_network_stream(stream, class_key, replacement)
        if not count:
            return payload, 0
        payload, _ = _replace_fields(payload, 3, 2, lambda _old: updated)
        return payload, count

    # DEM_FullPacket (13): optional snapshot in field 1 and CDemoPacket in field 2.
    if command_kind != 13:
        return payload, 0
    snapshots = _one(payload, 1, 2, required=False)
    if snapshots is not None:
        changed_snapshots, found = _rewrite_snapshot_tables(bytes(snapshots), class_key, replacement)
        if found:
            payload, _ = _replace_fields(payload, 1, 2, lambda _old: changed_snapshots)
            total += found
    packet = _one(payload, 2, 2, required=False)
    if packet is not None:
        stream = _packet_payload(bytes(packet))
        if stream is not None:
            updated_stream, found = _rewrite_network_stream(bytes(stream), class_key, replacement)
            if found:
                updated_packet, _ = _replace_fields(bytes(packet), 3, 2, lambda _old: updated_stream)
                payload, _ = _replace_fields(payload, 2, 2, lambda _old: updated_packet)
                total += found
    return payload, total


def _scan_network_copy_values(data: bytes, class_key: bytes) -> list[bytes]:
    found: list[bytes] = []
    table_names: list[bytes] = []
    for _offset, command, _tick, payload, _raw in frames(data):
        kind = command & ~SNAPPY_BIT
        decoded = bytes(cramjam.snappy.decompress_raw(payload)) if command & SNAPPY_BIT else payload
        if kind in (7, 8):
            packet_bytes = _one(decoded, 3, 2, required=False)
        elif kind == 13:
            packet = _one(decoded, 2, 2, required=False)
            packet_bytes = _one(bytes(packet), 3, 2, required=False) if packet is not None else None
        else:
            continue
        if packet_bytes is None:
            continue
        for message_type, body, *_ in messages(bytes(packet_bytes)):
            if message_type == 51:
                table_names.clear()
            elif message_type == 44:
                name = _text_field(body, 1)
                if name is None:
                    raise BaselineReplacementError("svc_CreateStringTable has no table name")
                table_names.append(name)
                if name == TABLE_NAME:
                    fmt, count, raw_data, _compressed, _size = _format(body)
                    for entry in decode_entries(fmt, raw_data, count):
                        if entry.key == class_key:
                            if entry.value is None:
                                raise BaselineReplacementError("target network baseline entry has no user data")
                            found.append(entry.value)
            elif message_type == 45:
                table_id = int(_one(body, 1, 0))
                if 0 <= table_id < len(table_names) and table_names[table_id] == TABLE_NAME:
                    raise BaselineReplacementError(
                        "svc_UpdateStringTable targets instancebaseline; network updates are unsupported"
                    )
    return found


def build(data: bytes, class_key: str, baseline: bytes, expected_old_sha256: str) -> tuple[bytes, dict]:
    if not re.fullmatch(r"[0-9A-Fa-f]{64}", expected_old_sha256):
        raise BaselineReplacementError("expected-old SHA-256 must be exactly 64 hexadecimal characters")
    key_bytes = class_key.encode("utf-8")
    if not key_bytes or b"\0" in key_bytes:
        raise BaselineReplacementError("class-key must be nonempty UTF-8 without NUL")
    if data[:8] != b"PBDEMS2\0" or len(data) < 16:
        raise BaselineReplacementError("not a Source 2 demo")

    snapshot_copies: list[bytes] = []
    for _offset, command, _tick, payload, _raw in frames(data):
        kind = command & ~SNAPPY_BIT
        if kind == 6:
            decoded = bytes(cramjam.snappy.decompress_raw(payload)) if command & SNAPPY_BIT else payload
            snapshot_copies.extend(_snapshot_target_values(decoded, key_bytes))
        elif kind == 13:
            decoded = bytes(cramjam.snappy.decompress_raw(payload)) if command & SNAPPY_BIT else payload
            snapshot = _one(decoded, 1, 2, required=False)
            if snapshot is not None:
                snapshot_copies.extend(_snapshot_target_values(bytes(snapshot), key_bytes))

    network_copies = _scan_network_copy_values(data, key_bytes)
    copies = snapshot_copies + network_copies
    if not copies:
        raise BaselineReplacementError(f"no instancebaseline entry found for exact key {class_key!r}")
    first = copies[0]
    if any(value != first for value in copies[1:]):
        hashes = sorted({sha256(value) for value in copies})
        raise BaselineReplacementError(f"inconsistent copies for class-key {class_key!r}: {hashes}")
    old_hash = sha256(first)
    if old_hash != expected_old_sha256.upper():
        raise BaselineReplacementError(
            f"old baseline SHA-256 mismatch for {class_key!r}: expected {expected_old_sha256.upper()}, got {old_hash}"
        )

    output = bytearray(data[:16])
    offsets: dict[int, int] = {}
    changed_frames: list[dict] = []
    snapshot_replacements = 0
    network_replacements = 0
    frame_rows = list(frames(data))
    for ordinal, (start, command, tick, payload, raw) in enumerate(frame_rows):
        offsets[start] = len(output)
        kind = command & ~SNAPPY_BIT
        decoded = bytes(cramjam.snappy.decompress_raw(payload)) if command & SNAPPY_BIT else payload
        changed_payload = decoded
        changed_count = 0
        if kind == 6:
            changed_payload, changed_count = _rewrite_snapshot_tables(decoded, key_bytes, baseline)
            snapshot_replacements += changed_count
        elif kind in (7, 8, 13):
            changed_payload, changed_count = _rewrite_packet_frame(decoded, kind, key_bytes, baseline)
            # FullPacket snapshot entries are also counted by this path.
            if kind == 13:
                changed_snapshot = len(_snapshot_target_values(_one(decoded, 1, 2, required=False) or b"", key_bytes))
                snapshot_replacements += changed_snapshot
                network_replacements += changed_count - changed_snapshot
            else:
                network_replacements += changed_count
        if changed_count:
            encoded = bytes(cramjam.snappy.compress_raw(changed_payload)) if command & SNAPPY_BIT else changed_payload
            raw = encvar(command) + encvar(tick) + encvar(len(encoded)) + encoded
            changed_frames.append({"ordinal": ordinal, "old_offset": start, "old_command": kind, "tick": tick})
        output.extend(raw)

    header_offsets: dict[str, dict[str, int]] = {}
    for location in (8, 12):
        previous = struct.unpack_from("<I", data, location)[0]
        if previous:
            if previous not in offsets:
                raise BaselineReplacementError(f"header offset at byte {location} points to no frame: {previous}")
            relocated = offsets[previous]
            if relocated > 0xFFFFFFFF:
                raise BaselineReplacementError("relocated frame offset exceeds 32-bit demo header field")
            struct.pack_into("<I", output, location, relocated)
            header_offsets[str(location)] = {"old": previous, "new": relocated}
        else:
            header_offsets[str(location)] = {"old": 0, "new": 0}

    rebuilt = bytes(output)
    rebuilt_frames = list(frames(rebuilt))
    if len(rebuilt_frames) != len(frame_rows):
        raise BaselineReplacementError("demo frame count changed")
    valid_starts = {row[0] for row in rebuilt_frames}
    for location in (8, 12):
        relocated = struct.unpack_from("<I", rebuilt, location)[0]
        if relocated and relocated not in valid_starts:
            raise BaselineReplacementError(f"relocated header offset at byte {location} is invalid")
    if snapshot_replacements + network_replacements != len(copies):
        raise BaselineReplacementError(
            "replacement copy count changed during rebuild: "
            f"found {len(copies)}, rewrote {snapshot_replacements + network_replacements}"
        )
    report = {
        "schema": "instancebaseline-replacement.v1",
        "class_key": class_key,
        "old_baseline_sha256": old_hash,
        "new_baseline_sha256": sha256(baseline),
        "old_baseline_bytes": len(first),
        "new_baseline_bytes": len(baseline),
        "snapshot_copies_replaced": snapshot_replacements,
        "network_create_copies_replaced": network_replacements,
        "total_copies_replaced": snapshot_replacements + network_replacements,
        "changed_frames": changed_frames,
        "header_offsets": header_offsets,
        "input_bytes": len(data),
        "output_bytes": len(rebuilt),
        "input_sha256": sha256(data),
        "output_sha256": sha256(rebuilt),
    }
    return rebuilt, report


def write_create_new(path: Path, data: bytes) -> None:
    if path.exists() or path.is_symlink():
        raise BaselineReplacementError(f"refusing to overwrite existing path: {path}")
    with path.open("xb") as output:
        output.write(data)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("demo", type=Path, help="input Source 2 demo")
    parser.add_argument("output", type=Path, help="new output DEM path; existing paths are refused")
    parser.add_argument("--class-key", required=True, help="exact instancebaseline key, such as 77 or 77:123")
    parser.add_argument("--baseline", required=True, type=Path, help="replacement raw baseline bytes")
    parser.add_argument("--expected-old-sha256", required=True, help="required SHA-256 of every current copy")
    parser.add_argument("--report", required=True, type=Path, help="new JSON report path; existing paths are refused")
    args = parser.parse_args(argv)
    try:
        if args.output.absolute() == args.report.absolute():
            raise BaselineReplacementError("output DEM and report paths must differ")
        if args.output.exists() or args.output.is_symlink():
            raise BaselineReplacementError(f"refusing to overwrite existing output: {args.output}")
        if args.report.exists() or args.report.is_symlink():
            raise BaselineReplacementError(f"refusing to overwrite existing report: {args.report}")
        source_bytes = args.demo.read_bytes()
        replacement = args.baseline.read_bytes()
        result, report = build(source_bytes, args.class_key, replacement, args.expected_old_sha256)
        report.update({"input_path": str(args.demo), "baseline_path": str(args.baseline),
                       "output_path": str(args.output), "report_path": str(args.report)})
        write_create_new(args.output, result)
        write_create_new(args.report, (json.dumps(report, indent=2) + "\n").encode("utf-8"))
        print(json.dumps({key: report[key] for key in (
            "class_key", "total_copies_replaced", "snapshot_copies_replaced",
            "network_create_copies_replaced", "output_bytes", "output_sha256",
        )}, indent=2))
        return 0
    except Exception as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
