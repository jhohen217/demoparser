"""Add the current movement-service render gate to an old CS2 sendtable.

The field is appended to the old CCSPlayer_MovementServices serializer so
existing paths remain stable. No instance value is synthesized here.
"""
import argparse
import json
import mmap
from pathlib import Path
import struct

import cramjam

from augment_ag2_schema import name_of, one, packed, sendtable, unpack
from restore_probe import encvar, edit_field, fields, frames


SERIALIZER = ('CCSPlayer_MovementServices', 0)
FIELD = 'm_bHasEverProcessedCommand'
SYMBOL_TAGS = {1, 2, 7, 9, 10, 12}


def graft(old_flat, modern_flat):
    old_symbols, old_serializers, old_fields, old_named = unpack(old_flat)
    new_symbols, new_serializers, new_fields, new_named = unpack(modern_flat)
    old_id, old_serializer = old_named[SERIALIZER]
    _, new_serializer = new_named[SERIALIZER]
    old_names = [name_of(old_fields[i], old_symbols)
                 for tag, _, i, _ in fields(old_serializer) if tag == 3]
    if FIELD in old_names:
        raise ValueError(f'{FIELD} is already in the old serializer')
    found = [new_fields[i] for tag, _, i, _ in fields(new_serializer)
             if tag == 3 and name_of(new_fields[i], new_symbols) == FIELD]
    if len(found) != 1:
        raise ValueError(f'Expected one modern {FIELD}, got {len(found)}')

    symbols = {value: i for i, value in enumerate(old_symbols)}
    additions = []

    def symbol(new_index):
        value = new_symbols[new_index]
        if value not in symbols:
            symbols[value] = len(old_symbols) + len(additions)
            additions.append(value)
        return symbols[value]

    descriptor = bytearray()
    for key, wire, value, raw in fields(found[0]):
        if key in SYMBOL_TAGS:
            if wire != 0:
                raise ValueError(f'Unexpected wire type in symbol tag {key}')
            descriptor += encvar(key * 8) + encvar(symbol(value))
        else:
            descriptor += raw

    field_index = len(old_fields)
    old_serializer += encvar(3 * 8) + encvar(field_index)
    out = bytearray()
    ordinal = 0
    for key, wire, value, raw in fields(old_flat):
        if key == 1:
            if ordinal == old_id:
                raw = packed(1, old_serializer)
            ordinal += 1
        out += raw
    for value in additions:
        out += packed(2, value.encode())
    out += packed(3, bytes(descriptor))
    result = bytes(out)
    symbols2, serializers2, fields2, named2 = unpack(result)
    _, service = named2[SERIALIZER]
    names2 = [name_of(fields2[i], symbols2)
              for tag, _, i, _ in fields(service) if tag == 3]
    if names2 != old_names + [FIELD]:
        raise AssertionError('Movement serializer did not append exactly one field')
    return result, {'serializer': SERIALIZER[0], 'field': FIELD,
                    'old_field_count': len(old_names),
                    'new_field_path_index': len(old_names),
                    'descriptor_index': field_index,
                    'symbols_added': additions}


def build(source: Path, modern: Path):
    old = source.read_bytes()
    new = modern.read_bytes()
    flat, _ = sendtable(old)
    modern_flat, _ = sendtable(new)
    grafted, report = graft(flat, modern_flat)
    output = bytearray(old[:16])
    offsets = {}
    changed_frames = []
    for index, (start, cmd, tick, payload, raw) in enumerate(frames(old)):
        offsets[start] = len(output)
        if cmd & ~64 == 4:
            outer = bytes(cramjam.snappy.decompress_raw(payload)) if cmd & 64 else payload
            changed = edit_field(outer, 1, 2,
                                 lambda _: encvar(len(grafted)) + grafted)
            encoded = bytes(cramjam.snappy.compress_raw(changed)) if cmd & 64 else changed
            raw = encvar(cmd) + encvar(tick) + encvar(len(encoded)) + encoded
            changed_frames.append(index)
        output += raw
    for offset in (8, 12):
        previous = struct.unpack_from('<I', old, offset)[0]
        if previous:
            struct.pack_into('<I', output, offset, offsets[previous])
    if len(list(frames(output))) != len(list(frames(old))):
        raise AssertionError('Frame count changed')
    return bytes(output), report | {'changed_frames': changed_frames}


def write_graft(source: Path, modern: Path, output: Path):
    """Stream the schema append while preserving unchanged frames and header offsets."""
    with (source.open('rb') as old, modern.open('rb') as donor,
          mmap.mmap(old.fileno(), 0, access=mmap.ACCESS_READ) as original,
          mmap.mmap(donor.fileno(), 0, access=mmap.ACCESS_READ) as current):
        flat, report = graft(sendtable(original)[0], sendtable(current)[0])
        return report | write_sendtable(original, flat, output)


def write_sendtable(original, flat, output):
    """Stream one replacement flattened sendtable and relocate the footer pointers."""
    header = bytearray(original[:16])
    offsets = {index: struct.unpack_from('<I', header, index)[0] for index in (8, 12)}
    pending = {index: offset for index, offset in offsets.items() if offset}
    changed = []
    count = 0
    with output.open('xb') as result:
        result.write(header)
        for offset, command, tick, payload, raw in frames(original):
            for index, target in offsets.items():
                if offset == target and index in pending:
                    struct.pack_into('<I', header, index, result.tell())
                    del pending[index]
            if command & ~64 == 4:
                inner = bytes(cramjam.snappy.decompress_raw(payload)) if command & 64 else payload
                inner = edit_field(inner, 1, 2, lambda _: encvar(len(flat)) + flat)
                encoded = bytes(cramjam.snappy.compress_raw(inner)) if command & 64 else inner
                raw = encvar(command) + encvar(tick) + encvar(len(encoded)) + encoded
                changed.append(count)
            count += 1
            result.write(raw)
        if pending or len(changed) != 1:
            raise ValueError('One source sendtable and resolvable footer offsets required')
        result.seek(0)
        result.write(header)
    return {'changed_frames': changed, 'frame_count': count}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('modern', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    print(json.dumps(write_graft(args.source, args.modern, args.output), indent=2))
