"""Append current weapon gameplay-state descriptors to an older demo schema.

This edits only DEM_SendTables. It appends missing descriptors to matching
weapon serializers in deterministic field order and leaves all existing field
paths and descriptor records intact. It does not synthesize packet values.
"""
import argparse
import json
import struct
from collections import defaultdict
from pathlib import Path

import cramjam

from augment_ag2_schema import fields, name_of, one, packed, sendtable, unpack
from restore_probe import edit_field, encvar, frames


TARGETS = (
    "m_iWeaponGameplayAnimState",
    "m_flWeaponGameplayAnimStateTimestamp",
)
SYMBOL_TAGS = {1, 2, 7, 9, 10, 12}


def descriptor_type(descriptor, symbols):
    type_index = one(descriptor, 1)
    if type_index >= len(symbols):
        raise ValueError(f"Descriptor type symbol index out of range: {type_index}")
    return symbols[type_index]


def serializer_entries(flat):
    """Return serializer variants without collapsing duplicate names/versions."""
    symbols, _, descriptors, named = unpack(flat)
    out = defaultdict(list)
    for (name, version), (index, raw) in named.items():
        out[name].append({"version": version, "index": index, "raw": raw})
    return symbols, descriptors, out


def descriptor_map(serializer, descriptors, symbols, targets=TARGETS):
    """Map leaf field names to (path, descriptor index, raw descriptor)."""
    result = {}
    path = 0
    for tag, _, index, _ in fields(serializer):
        if tag != 3:
            continue
        if index >= len(descriptors):
            raise ValueError(f"Serializer references missing descriptor {index}")
        raw = descriptors[index]
        leaf = name_of(raw, symbols)
        if leaf in result and leaf in targets:
            raise ValueError(f"Serializer contains duplicate leaf field {leaf}")
        result.setdefault(leaf, (path, index, raw))
        path += 1
    return result


def _copy_descriptor(raw, current_symbols, symbol_index, symbols_added, old_symbol_count):
    copied = bytearray()
    for tag, wire, value, original in fields(raw):
        if tag in SYMBOL_TAGS:
            if wire != 0:
                raise ValueError(f"Unexpected symbol wire type at descriptor tag {tag}")
            symbol_name = current_symbols[value]
            if symbol_name not in symbol_index:
                symbol_index[symbol_name] = old_symbol_count + len(symbols_added)
                symbols_added.append(symbol_name)
            original = encvar(tag * 8) + encvar(symbol_index[symbol_name])
        copied += original
    return bytes(copied)


def graft(old_flat, current_flat, *, targets=TARGETS, class_names=None):
    """Append selected scalar fields while keeping the receiving field order."""
    old_symbols, _, old_descriptors, old_named = unpack(old_flat)
    current_symbols, _, current_descriptors, current_named = unpack(current_flat)

    old_by_name = defaultdict(list)
    current_by_name = defaultdict(list)
    for (name, version), (index, serializer) in old_named.items():
        old_by_name[name].append((version, index, serializer))
    for (name, version), (index, serializer) in current_named.items():
        current_by_name[name].append((version, index, serializer))

    # Current serializers that actually declare either target are the support
    # set. Matching is by serializer/class name because versions can change.
    targets_by_class = {}
    current_descriptors_by_class = {}
    for class_name, variants in current_by_name.items():
        if len(variants) != 1 or (class_names is not None and class_name not in class_names):
            continue
        _, _, serializer = variants[0]
        fields_by_name = descriptor_map(serializer, current_descriptors, current_symbols, targets)
        present = [field for field in targets if field in fields_by_name]
        if present:
            targets_by_class[class_name] = present
            current_descriptors_by_class[class_name] = fields_by_name

    old_serializer_replacements = {}
    added_descriptor_blobs = []
    symbols_added = []
    symbol_index = {value: index for index, value in enumerate(old_symbols)}
    class_manifest = []
    unsupported = []
    ambiguous = []

    for class_name in sorted(targets_by_class):
        current_variants = current_by_name[class_name]
        old_variants = old_by_name.get(class_name, [])
        if len(current_variants) != 1 or len(old_variants) != 1:
            ambiguous.append({
                "class": class_name,
                "current_variants": len(current_variants),
                "old_variants": len(old_variants),
            })
            unsupported.append(class_name)
            continue

        old_version, old_index, old_ser_raw = old_variants[0]
        old_fields = descriptor_map(old_ser_raw, old_descriptors, old_symbols, targets)
        current_fields = current_descriptors_by_class[class_name]
        old_order = [
            name_of(old_descriptors[index], old_symbols)
            for tag, _, index, _ in fields(old_ser_raw) if tag == 3
        ]
        new_ser = bytearray(old_ser_raw)
        field_records = []

        for field_name in targets:
            current_entry = current_fields.get(field_name)
            if current_entry is None:
                continue
            current_path, _, current_descriptor = current_entry
            current_type = descriptor_type(current_descriptor, current_symbols)
            if field_name in old_fields:
                old_path, _, old_descriptor = old_fields[field_name]
                old_type = descriptor_type(old_descriptor, old_symbols)
                if old_type != current_type:
                    raise ValueError(
                        f"Existing field type differs for {class_name}.{field_name}: "
                        f"old={old_type}, current={current_type}"
                    )
                field_records.append({
                    "name": field_name,
                    "type": old_type,
                    "path": [old_path],
                    "status": "already_present",
                    "current_path": [current_path],
                    "current_type": current_type,
                })
                continue

            copied = _copy_descriptor(
                current_descriptor, current_symbols, symbol_index, symbols_added,
                len(old_symbols),
            )
            descriptor_index = len(old_descriptors) + len(added_descriptor_blobs)
            path_index = len(old_order) + sum(
                item["status"] == "appended" for item in field_records
            )
            new_ser += encvar(3 * 8) + encvar(descriptor_index)
            added_descriptor_blobs.append(copied)
            old_fields[field_name] = (path_index, descriptor_index, copied)
            field_records.append({
                "name": field_name,
                "type": current_type,
                "path": [path_index],
                "status": "appended",
                "current_path": [current_path],
                "descriptor_index": descriptor_index,
            })

        if [
            name_of(old_descriptors[index], old_symbols)
            for tag, _, index, _ in fields(old_ser_raw) if tag == 3
        ] != old_order:
            raise AssertionError(f"Existing paths changed for {class_name}")
        old_serializer_replacements[old_index] = bytes(new_ser)
        class_manifest.append({
            "class": class_name,
            "old_version": old_version,
            "current_version": current_variants[0][0],
            "old_field_count": len(old_order),
            "new_field_count": len(old_order) + sum(
                record["status"] == "appended" for record in field_records
            ),
            "fields": field_records,
        })

    # Build the flattened serializer table. Only matching serializer blobs are
    # rewritten; original descriptor entries and old serializer paths remain.
    out = bytearray()
    serializer_ordinal = 0
    for tag, _, _, raw in fields(old_flat):
        if tag == 1:
            replacement = old_serializer_replacements.get(serializer_ordinal)
            if replacement is not None:
                raw = packed(1, replacement)
            serializer_ordinal += 1
        out += raw
    for value in symbols_added:
        out += packed(2, value.encode())
    for descriptor in added_descriptor_blobs:
        out += packed(3, descriptor)

    result = bytes(out)
    result_symbols, _, result_descriptors, result_named = unpack(result)
    # Structural readback: every paired class retains its original field
    # prefix and every appended path resolves to the intended name and type.
    for record in class_manifest:
        _, serializer = result_named[(record["class"], record["old_version"])]
        result_fields = descriptor_map(serializer, result_descriptors, result_symbols, targets)
        names = [
            name_of(result_descriptors[index], result_symbols)
            for tag, _, index, _ in fields(serializer) if tag == 3
        ]
        original = [
            name_of(old_descriptors[index], old_symbols)
            for tag, _, index, _ in fields(old_named[(record["class"], record["old_version"])][1])
            if tag == 3
        ]
        if names[:len(original)] != original:
            raise AssertionError(f"Original serializer path prefix changed: {record['class']}")
        for field in record["fields"]:
            if field["status"] != "appended":
                continue
            path, _, descriptor = result_fields[field["name"]]
            if [path] != field["path"]:
                raise AssertionError(f"Path readback mismatch: {record['class']}.{field['name']}")
            if descriptor_type(descriptor, result_symbols) != field["type"]:
                raise AssertionError(f"Type readback mismatch: {record['class']}.{field['name']}")

    return result, {
        "fields_order": list(targets),
        "supported_classes": [record["class"] for record in class_manifest],
        "unsupported_classes": sorted(set(unsupported)),
        "ambiguous_classes": ambiguous,
        "classes": class_manifest,
        "symbols_added": symbols_added,
        "descriptor_count_added": len(added_descriptor_blobs),
    }


def build(source: Path, current: Path):
    old = source.read_bytes()
    modern = current.read_bytes()
    old_flat, _ = sendtable(old)
    current_flat, _ = sendtable(modern)
    grafted, report = graft(old_flat, current_flat)

    output = bytearray(old[:16])
    offsets = {}
    changed_frames = []
    frame_count = 0
    for index, (start, command, tick, payload, raw) in enumerate(frames(old)):
        offsets[start] = len(output)
        frame_count += 1
        if command & ~64 == 4:
            outer = bytes(cramjam.snappy.decompress_raw(payload)) if command & 64 else payload
            changed = edit_field(outer, 1, 2, lambda _: encvar(len(grafted)) + grafted)
            encoded = bytes(cramjam.snappy.compress_raw(changed)) if command & 64 else changed
            raw = encvar(command) + encvar(tick) + encvar(len(encoded)) + encoded
            changed_frames.append(index)
        output += raw
    for at in (8, 12):
        previous = struct.unpack_from("<I", old, at)[0]
        if previous:
            struct.pack_into("<I", output, at, offsets[previous])
    if sum(1 for _ in frames(output)) != frame_count:
        raise AssertionError("Frame count changed")
    # Re-read the produced demo's sendtable and compare it to the intended graft.
    rebuilt_flat, _ = sendtable(bytes(output))
    if rebuilt_flat != grafted:
        raise AssertionError("Output DEM_SendTables readback differs from graft")
    return bytes(output), report | {
        "changed_frames": changed_frames,
        "frame_count": frame_count,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="older source demo")
    parser.add_argument("current", type=Path, help="genuine current-build reference demo")
    parser.add_argument("output", type=Path)
    parser.add_argument("--manifest", type=Path, help="optional JSON class/path/type report")
    args = parser.parse_args()
    payload, report = build(args.source, args.current)
    with args.output.open("xb") as output:
        output.write(payload)
    if args.manifest:
        args.manifest.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
