"""Rename the 14055 light-probe texture field to its current name.

14055 CEnvLightProbeVolume networks m_Entity_hLightProbeTexture; the current client names the
same ambient-cube texture m_Entity_hLightProbeTexture_AmbientCube and binds fields by name, so
the old value is dropped and every dynamic object inside a probe volume (players, props, the
first-person arms and gun) is lit from a null texture and renders black. Only the descriptor's
var_name symbol changes; field order, types and all packet bits are untouched.
"""
import argparse
import json
import struct
from pathlib import Path

import cramjam
from augment_ag2_schema import fields, packed, sendtable, unpack
from restore_probe import encvar, edit_field, frames

RENAMES = {"m_Entity_hLightProbeTexture": "m_Entity_hLightProbeTexture_AmbientCube"}


def rename(flat):
    symbols, _, descriptors, _ = unpack(flat)
    added, changed = [], {}
    index_of = {v: i for i, v in enumerate(symbols)}
    for old, new in RENAMES.items():
        if new not in index_of:
            index_of[new] = len(symbols) + len(added)
            added.append(new)
    for i, raw in enumerate(descriptors):
        out, hit = bytearray(), False
        for key, wire, value, original in fields(raw):
            if key == 2 and symbols[value] in RENAMES:
                out += encvar(2 * 8) + encvar(index_of[RENAMES[symbols[value]]])
                hit = True
            else:
                out += original
        if hit:
            changed[i] = bytes(out)
    assert changed, "no descriptor named " + ", ".join(RENAMES)
    out, ordinal = bytearray(), 0
    for key, wire, value, raw in fields(flat):
        if key == 3:
            if ordinal in changed:
                raw = packed(3, changed[ordinal])
            ordinal += 1
        out += raw
    for value in added:
        out += packed(2, value.encode())
    return bytes(out), {"descriptors_renamed": sorted(changed), "symbols_added": added}


def build(source):
    old = source.read_bytes()
    flattened, report = rename(sendtable(old)[0])
    output, offsets, count = bytearray(old[:16]), {}, 0
    for start, command, tick, payload, raw in frames(old):
        offsets[start] = len(output)
        count += 1
        if command & ~64 == 4:
            outer = bytes(cramjam.snappy.decompress_raw(payload)) if command & 64 else payload
            edited = edit_field(outer, 1, 2, lambda _: encvar(len(flattened)) + flattened)
            encoded = bytes(cramjam.snappy.compress_raw(edited)) if command & 64 else edited
            raw = encvar(command) + encvar(tick) + encvar(len(encoded)) + encoded
        output += raw
    for at in (8, 12):
        previous = struct.unpack_from("<I", old, at)[0]
        if previous:
            struct.pack_into("<I", output, at, offsets[previous])
    assert sum(1 for _ in frames(output)) == count
    return bytes(output), report


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("source", type=Path)
    ap.add_argument("output", type=Path)
    args = ap.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    data, report = build(args.source)
    args.output.write_bytes(data)
    print(json.dumps(report))
