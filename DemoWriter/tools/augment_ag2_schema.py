"""Experimental 14055/14181 AG2 schema graft; does not create entity values."""
import argparse
import json
import pathlib
import struct

import cramjam
from restore_probe import encvar, fields, frames, varint, edit_field

NAMES = (
    'm_hModel',
    'm_flRootBoneOffset_x', 'm_flRootBoneOffset_y', 'm_flRootBoneOffset_z',
    'm_nRootBoneOffsetResetSerialNumber', 'm_nAnimStateNoInterpSerialNumber',
    'm_nBodyGroupChoices', 'm_nAnimationAlgorithm',
    'm_vecSecondarySkeletons', 'm_nSecondarySkeletonMasterCount',
    'm_hGraphDefinitionAG2', 'm_SerializePoseRecipeAG2Slots',
    'm_SerializePoseRecipeAG2Dynamic', 'm_nSerializePoseRecipeAG2ActiveSlot',
    'm_nSerializePoseRecipeVersionAG2', 'm_nServerGraphInstanceIteration',
    'm_nServerSerializationContextIteration', 'm_primaryGraphId',
    'm_vecExternalGraphIds', 'm_vecExternalClipIds',
    'm_vecSecondarySkeletonSlotIDs',
)
TARGET = 'CBodyComponentBaseAnimGraph'
SLOT = 'AnimGraph2SerializedPoseRecipeSlot_t'


def packed(number, value):
    return encvar(number * 8 + 2) + encvar(len(value)) + value


def one(raw, tag):
    hits = [v for k, _, v, _ in fields(raw) if k == tag]
    if len(hits) != 1:
        raise ValueError(f'Expected one tag {tag}, got {len(hits)}')
    return hits[0]


def sendtable(demo):
    for start, cmd, tick, payload, raw in frames(demo):
        if cmd & ~64 == 4:
            outer = bytes(cramjam.snappy.decompress_raw(payload)) if cmd & 64 else payload
            packed_flat = one(outer, 1)
            n, at = varint(packed_flat, 0)
            flat = packed_flat[at:]
            if len(flat) != n:
                raise ValueError('Invalid flattened serializer length')
            return flat, (start, cmd, tick, outer)
    raise ValueError('No DEM_SendTables')


def unpack(flat):
    symbols = [v.decode() for k, _, v, _ in fields(flat) if k == 2]
    serializers = [v for k, _, v, _ in fields(flat) if k == 1]
    descriptors = [v for k, _, v, _ in fields(flat) if k == 3]
    named = {}
    for i, raw in enumerate(serializers):
        name = symbols[one(raw, 1)]
        version = next((v for k, _, v, _ in fields(raw) if k == 2), 0)
        named[(name, version)] = (i, raw)
    return symbols, serializers, descriptors, named


def name_of(descriptor, symbols):
    return symbols[one(descriptor, 2)]


def graft(old, new):
    osyms, osers, ofields, onamed = unpack(old)
    nsyms, nsers, nfields, nnamed = unpack(new)
    # CCSPlayerPawn references v4 in the old demo and v3 in the control demo.
    _, nser = nnamed[(TARGET, 3)]
    old_id, old_ser = onamed[(TARGET, 4)]
    old_names = {name_of(ofields[index], osyms) for tag, _, index, _ in fields(old_ser) if tag == 3}
    symbol_indices = {v: i for i, v in enumerate(osyms)}
    added_symbols = []
    added_fields = []
    added_names = []

    def symbol(value):
        name = nsyms[value]
        if name not in symbol_indices:
            symbol_indices[name] = len(osyms) + len(added_symbols)
            added_symbols.append(name)
        return symbol_indices[name]

    def remap_field(raw):
        desc = bytearray()
        for key, wire, value, original in fields(raw):
            if key in (1, 2, 7, 9, 10, 12):
                if wire != 0:
                    raise ValueError('Unexpected symbol wire type')
                desc += encvar(key * 8) + encvar(symbol(value))
            else:
                desc += original
        return bytes(desc)

    if (SLOT, 0) in onamed:
        raise ValueError('Slot serializer is already present')
    _, nslot = nnamed[(SLOT, 0)]
    slot_fields = [v for k, _, v, _ in fields(nslot) if k == 3]
    if len(slot_fields) != 1:
        raise ValueError('Unexpected slot serializer shape')
    added_fields.append(remap_field(nfields[slot_fields[0]]))
    slot_serializer = bytearray()
    for key, wire, value, raw in fields(nslot):
        if key == 1:
            raw = encvar(8) + encvar(symbol(value))
        elif key == 3:
            raw = encvar(24) + encvar(len(ofields))
        slot_serializer += raw

    for tag, _, idx, _ in fields(nser):
        if tag != 3:
            continue
        raw = nfields[idx]
        name = name_of(raw, nsyms)
        if name not in NAMES or name in old_names:
            continue
        added_fields.append(remap_field(raw))
        added_names.append(name)
        old_ser += encvar(3 * 8) + encvar(len(ofields) + len(added_fields) - 1)

    if set(added_names) != set(NAMES) - old_names:
        raise ValueError(f'Could not find requested fields: {set(NAMES) - old_names - set(added_names)}')
    out = bytearray()
    ordinal = 0
    for key, wire, value, raw in fields(old):
        if key == 1:
            if ordinal == old_id:
                out += packed(1, slot_serializer)
                raw = packed(1, old_ser)
            ordinal += 1
        out += raw
    for value in added_symbols:
        out += packed(2, value.encode())
    for value in added_fields:
        out += packed(3, value)
    assert len(unpack(bytes(out))[2]) == len(ofields) + len(added_fields)
    return bytes(out), {'fields': added_names, 'symbols_added': added_symbols,
                        'old_field_count': len(ofields), 'new_field_count': len(ofields) + len(added_fields)}


def build(source, template):
    old = source.read_bytes()
    new = template.read_bytes()
    oldflat, _ = sendtable(old)
    newflat, _ = sendtable(new)
    grafted, report = graft(oldflat, newflat)
    output = bytearray(old[:16])
    offsets = {}
    changed_frames = []
    for index, (start, cmd, tick, payload, raw) in enumerate(frames(old)):
        offsets[start] = len(output)
        if cmd & ~64 == 4:
            outer = bytes(cramjam.snappy.decompress_raw(payload)) if cmd & 64 else payload
            changed = edit_field(outer, 1, 2, lambda _: encvar(len(grafted)) + grafted)
            encoded = bytes(cramjam.snappy.compress_raw(changed)) if cmd & 64 else changed
            raw = encvar(cmd) + encvar(tick) + encvar(len(encoded)) + encoded
            changed_frames.append(index)
        output += raw
    for at in (8, 12):
        previous = struct.unpack_from('<I', old, at)[0]
        if previous:
            struct.pack_into('<I', output, at, offsets[previous])
    assert len(list(frames(output))) == len(list(frames(old)))
    return output, report | {'changed_frames': changed_frames}


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('source', type=pathlib.Path)
    ap.add_argument('template', type=pathlib.Path)
    ap.add_argument('output', type=pathlib.Path)
    args = ap.parse_args()
    payload, report = build(args.source, args.template)
    with args.output.open('xb') as output:
        output.write(payload)
    print(json.dumps(report, indent=2))
