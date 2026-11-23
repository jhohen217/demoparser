"""Diagnostic 14184 weapon timing schema graft; packet values are separate.

Append the current uint8 vector to the old weapon-service serializer.  The
old field at index 4 has a different meaning, so replacing it would corrupt
existing packet paths.  This is intentionally outside the restore pipeline.
"""

import argparse
import json
import struct
from pathlib import Path

import cramjam

from augment_ag2_schema import name_of, one, packed, sendtable, unpack
from restore_probe import encvar, edit_field, fields, frames


SERIALIZER = ("CCSPlayer_WeaponServices", 0)
FIELD = "m_networkAnimTiming"
TYPE = "CNetworkUtlVectorBase< uint8 >"
SYMBOL_TAGS = {1, 2, 7, 9, 10, 12}


def graft(old_flat: bytes, modern_flat: bytes):
    old_symbols, _, old_fields, old_named = unpack(old_flat)
    new_symbols, _, new_fields, new_named = unpack(modern_flat)
    old_id, old_service = old_named[SERIALIZER]
    _, new_service = new_named[SERIALIZER]
    old_names = [name_of(old_fields[i], old_symbols)
                 for tag, _, i, _ in fields(old_service) if tag == 3]
    if old_names != ["m_hMyWeapons", "m_hActiveWeapon", "m_iAmmo",
                     "m_bIsLookingAtWeapon", "m_bIsHoldingLookAtWeapon",
                     "m_hLastWeapon", "m_flNextAttack"]:
        raise ValueError(f"Unexpected old weapon-service fields: {old_names}")
    modern_indices = [i for tag, _, i, _ in fields(new_service) if tag == 3]
    modern_names = [name_of(new_fields[i], new_symbols) for i in modern_indices]
    if modern_names.count(FIELD) != 1 or modern_names.index(FIELD) != 4:
        raise ValueError(f"Unexpected current weapon-service fields: {modern_names}")
    descriptor = new_fields[modern_indices[4]]
    if new_symbols[one(descriptor, 1)] != TYPE:
        raise ValueError("Current descriptor is not a uint8 network vector")

    symbol_indices = {value: i for i, value in enumerate(old_symbols)}
    additions = []

    def remap_symbol(index):
        value = new_symbols[index]
        if value not in symbol_indices:
            symbol_indices[value] = len(old_symbols) + len(additions)
            additions.append(value)
        return symbol_indices[value]

    rewritten = bytearray()
    for tag, wire, value, raw in fields(descriptor):
        if tag in SYMBOL_TAGS:
            if wire != 0:
                raise ValueError(f"Unexpected wire type at descriptor tag {tag}")
            raw = encvar(tag * 8) + encvar(remap_symbol(value))
        rewritten += raw

    new_field_index = len(old_fields)
    old_service += encvar(3 * 8) + encvar(new_field_index)
    out = bytearray()
    ordinal = 0
    for tag, _, _, raw in fields(old_flat):
        if tag == 1:
            if ordinal == old_id:
                raw = packed(1, old_service)
            ordinal += 1
        out += raw
    for value in additions:
        out += packed(2, value.encode())
    out += packed(3, bytes(rewritten))
    result = bytes(out)
    symbols2, _, fields2, named2 = unpack(result)
    _, service2 = named2[SERIALIZER]
    names2 = [name_of(fields2[i], symbols2)
              for tag, _, i, _ in fields(service2) if tag == 3]
    if names2 != old_names + [FIELD]:
        raise AssertionError("Weapon service did not append exactly one field")
    return result, {"serializer": SERIALIZER[0], "field": FIELD,
                    "descriptor_type": TYPE, "old_field_count": len(old_names),
                    "new_service_field_path_index": len(old_names),
                    "descriptor_index": new_field_index,
                    "symbols_added": additions}


def build(source: Path, modern: Path):
    old = source.read_bytes()
    new = modern.read_bytes()
    grafted, report = graft(sendtable(old)[0], sendtable(new)[0])
    output = bytearray(old[:16])
    offsets = {}
    changed_frames = []
    for index, (start, command, tick, payload, raw) in enumerate(frames(old)):
        offsets[start] = len(output)
        if command & ~64 == 4:
            outer = bytes(cramjam.snappy.decompress_raw(payload)) if command & 64 else payload
            changed = edit_field(outer, 1, 2, lambda _: encvar(len(grafted)) + grafted)
            encoded = bytes(cramjam.snappy.compress_raw(changed)) if command & 64 else changed
            raw = encvar(command) + encvar(tick) + encvar(len(encoded)) + encoded
            changed_frames.append(index)
        output += raw
    for at in (8, 12):
        old_offset = struct.unpack_from("<I", old, at)[0]
        if old_offset:
            struct.pack_into("<I", output, at, offsets[old_offset])
    if len(list(frames(output))) != len(list(frames(old))):
        raise AssertionError("Frame count changed")
    return bytes(output), report | {"changed_frames": changed_frames}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("modern", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    payload, details = build(args.source, args.modern)
    with args.output.open("xb") as stream:
        stream.write(payload)
    print(json.dumps(details, indent=2))
