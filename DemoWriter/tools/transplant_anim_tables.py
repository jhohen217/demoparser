"""Experimental: add current AnimTaskTypes/AnimAssetData startup tables to a 14055 demo.

The two tables are appended in both signon svc_CreateStringTable messages and
the initial DEM_StringTables frame, preserving every original table index.
This is a diagnostic for the missing current-build animation asset-data service,
not a general converter.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct

import cramjam
from bitarray import bitarray
from restore_probe import encvar, edit_field, fields, frames, messages

NAMES = (b'AnimTaskTypes', b'AnimAssetData')


def table_name(table):
    return next((value for tag, wire, value, _ in fields(table)
                 if tag == 1 and wire == 2), None)


def string_table_frames(demo):
    for ordinal, (offset, command, tick, payload, raw) in enumerate(frames(demo)):
        if command & 63 != 6:
            continue
        decoded = bytes(cramjam.snappy.decompress_raw(payload)) if command & 64 else payload
        yield ordinal, offset, command, tick, decoded


def initial_tables(demo):
    candidates = [(ordinal, offset, command, tick, decoded)
                  for ordinal, offset, command, tick, decoded in string_table_frames(demo)
                  if tick == 0xFFFFFFFF]
    if len(candidates) != 1:
        raise ValueError(f'Expected one initial string-table frame, got {len(candidates)}')
    return candidates[0]


def selected_tables(demo):
    *_, decoded = initial_tables(demo)
    found = {}
    for tag, wire, table, raw in fields(decoded):
        if tag == 1 and wire == 2 and table_name(table) in NAMES:
            name = table_name(table)
            if name in found:
                raise ValueError(f'Duplicate modern table: {name!r}')
            found[name] = table
    if set(found) != set(NAMES):
        raise ValueError(f'Missing modern animation tables: {set(NAMES) - set(found)}')
    return found


def selected_create_messages(demo):
    found = {}
    for ordinal, (offset, command, tick, payload, raw) in enumerate(frames(demo)):
        if command & 63 != 8:
            continue
        decoded = bytes(cramjam.snappy.decompress_raw(payload)) if command & 64 else payload
        stream = next((value for tag, _, value, _ in fields(decoded) if tag == 3), b'')
        for kind, message, raw_message, header in messages(stream):
            if kind != 44:
                continue
            name = next((value for tag, _, value, _ in fields(message) if tag == 1), None)
            if name in NAMES:
                if name in found:
                    raise ValueError(f'Duplicate modern create message: {name!r}')
                found[name] = raw_message
    if set(found) != set(NAMES):
        raise ValueError(f'Missing modern create messages: {set(NAMES) - set(found)}')
    return found


def add_create_messages(stream, modern_messages):
    before = list(messages(stream))
    positions = [(i, next((value for tag, _, value, _ in fields(msg) if tag == 1), None))
                 for i, (kind, msg, raw, header) in enumerate(before) if kind == 44]
    if len(positions) != 12 or positions[-1][1] != b'ServerAvatarOverrides':
        raise ValueError(f'Unexpected old table-create sequence: {positions!r}')
    output = bitarray(endian='little')
    for i, (kind, msg, raw, header) in enumerate(before):
        output.extend(raw)
        if i == positions[-1][0]:
            for name in NAMES:
                output.extend(modern_messages[name])
    rebuilt = output.tobytes()
    after = list(messages(rebuilt))
    if len(after) != len(before) + len(NAMES):
        raise ValueError('Create-message count did not increase by two')
    return rebuilt


def build(source, modern):
    modern_tables = selected_tables(modern)
    modern_messages = selected_create_messages(modern)
    initial_ordinal, *_ = initial_tables(source)
    output = bytearray(source[:16])
    offsets = {}
    changed = []
    for ordinal, (offset, command, tick, payload, raw) in enumerate(frames(source)):
        offsets[offset] = len(output)
        if ordinal == initial_ordinal:
            decoded = bytes(cramjam.snappy.decompress_raw(payload)) if command & 64 else payload
            existing = {table_name(table) for tag, wire, table, _ in fields(decoded)
                        if tag == 1 and wire == 2}
            if existing.intersection(NAMES):
                raise ValueError('Source already contains an animation table')
            new_tables = b''.join(encvar(10) + encvar(len(modern_tables[name])) + modern_tables[name]
                                  for name in NAMES)
            updated = decoded + new_tables
            encoded = bytes(cramjam.snappy.compress_raw(updated)) if command & 64 else updated
            raw = encvar(command) + encvar(tick) + encvar(len(encoded)) + encoded
            changed.append(ordinal)
        elif ordinal == 3 and command & 63 == 8:
            decoded = bytes(cramjam.snappy.decompress_raw(payload)) if command & 64 else payload
            updated = edit_field(decoded, 3, 2,
                                 lambda stream: add_create_messages(stream, modern_messages))
            encoded = bytes(cramjam.snappy.compress_raw(updated)) if command & 64 else updated
            raw = encvar(command) + encvar(tick) + encvar(len(encoded)) + encoded
            changed.append(ordinal)
        output += raw
    for at in (8, 12):
        original = struct.unpack_from('<I', source, at)[0]
        if original:
            struct.pack_into('<I', output, at, offsets[original])
    if len(list(frames(output))) != len(list(frames(source))):
        raise ValueError('Frame count changed')
    if changed != [3, initial_ordinal]:
        raise ValueError(f'Unexpected frames changed: {changed}')
    return bytes(output), {'changed_frames': changed,
                           'tables': {name.decode(): len(data) for name, data in modern_tables.items()},
                           'sha256': hashlib.sha256(output).hexdigest()}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('source', type=Path)
    ap.add_argument('modern', type=Path)
    ap.add_argument('output', type=Path)
    args = ap.parse_args()
    output, report = build(args.source.read_bytes(), args.modern.read_bytes())
    with args.output.open('xb') as handle:
        handle.write(output)
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
