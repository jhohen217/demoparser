"""Guarded, wire-preserving resource-path repair; native resolution remains required."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct

import cramjam
from bitarray import bitarray
from bitarray.util import int2ba

from resource_manifest_codec import decode_manifest, passthrough_if_unchanged
from restore_probe import edit_field, encvar, fields, frames, messages


def _encode_network_message(message_type, body):
    if type(message_type) is not int or not 0 <= message_type < 1 << 32:
        raise ValueError('network message type out of range')
    bits = bitarray(endian='little')
    width, selector = next((width, selector) for maximum, width, selector in
                           ((16, 0, 0), (256, 4, 16), (4096, 8, 32), (1 << 32, 28, 48))
                           if message_type < maximum)
    bits.extend(int2ba(message_type if not width else (message_type & 15) | selector,
                      length=6, endian='little'))
    if width:
        bits.extend(int2ba(message_type >> 4, length=width, endian='little'))
    tail = bitarray(endian='little'); tail.frombytes(encvar(len(body)) + body)
    bits.extend(tail)
    return bits


def digest(data):
    return hashlib.sha256(data).hexdigest().upper()


def manifest_inventory(data):
    """Include SpawnGroups reached through the demo header, even at file end."""
    result=[];cache={}
    for ordinal,(offset,command,tick,raw,_) in enumerate(frames(data)):
        kind=command&~64
        if kind not in (7,8,13,15):continue
        decoded=bytes(cramjam.snappy.decompress_raw(raw)) if command&64 else raw
        if kind==13:
            packets=[v for n,w,v,_ in fields(decoded) if n==2 and w==2]
            streams=[v for p in packets for n,w,v,_ in fields(p) if n==3 and w==2]
        else:
            streams=[v for n,w,v,_ in fields(decoded) if n==3 and w==2]
        for stream in streams:
            for index,(typ,body,_,_) in enumerate(messages(stream)):
                tag={8:8,9:2,40:20}.get(typ)
                if tag is None:continue
                blobs=[v for n,w,v,_ in fields(body) if n==tag and w==2]
                if len(blobs)>1:raise ValueError('ambiguous manifest protobuf field')
                if not blobs or not blobs[0]:continue
                sha=digest(blobs[0])
                if sha not in cache:cache[sha]=decode_manifest(blobs[0]).paths()
                result.append(dict(frame_index=ordinal,frame_offset=offset,command=kind,tick=tick,
                                   network_type=typ,message_index=index,manifest_sha256=sha,paths=cache[sha]))
    return result


def repair(data, replacements, expected_source_hash, expected_manifest_hash, *, remove=(),
           retain_originals=False):
    if digest(data) != expected_source_hash.upper():
        raise ValueError("source demo pin mismatch")
    remove = frozenset(remove)
    if (not (replacements or remove) or replacements.keys() & remove
            or any(old == new or new in remove for old, new in replacements.items())):
        raise ValueError("require nonempty, disjoint manifest edits")
    if retain_originals and (remove or len(set(replacements.values())) != len(replacements)):
        raise ValueError("retained registrations require distinct additions and no removals")
    targets = replacements.keys() | remove
    receipts = []

    def manifest(blob, context):
        if not blob:  # Native accepts an absent/empty manifest; preserve it.
            return blob
        parsed = decode_manifest(blob)
        before = parsed.paths()
        hits = set(before) & targets
        if not hits:
            return blob
        if hits != targets:
            raise ValueError("target manifest contains only part of the pinned path mapping")
        if digest(blob) != expected_manifest_hash.upper():
            raise ValueError("target manifest blob pin mismatch")
        if retain_originals:
            if not set(before).isdisjoint(replacements.values()) or any(before.count(path) != 1 for path in replacements):
                raise ValueError("require one original registration and a fresh counterpart per path")
            original = parsed.entries
            parsed.replace_paths(replacements)
            parsed.entries = original + [entry for path, entry in zip(before, parsed.entries, strict=True)
                                         if path in replacements]
            changed = parsed.encode_uncompressed()
            expected = before + [replacements[path] for path in before if path in replacements]
        elif remove:
            parsed.replace_paths(replacements)
            parsed.entries = [entry for path, entry in zip(before, parsed.entries, strict=True) if path not in remove]
            changed = parsed.encode_uncompressed()
            expected = [replacements.get(path, path) for path in before if path not in remove]
        else:
            changed = passthrough_if_unchanged(parsed, replacements)
            expected = [replacements.get(path, path) for path in before]
        decoded = decode_manifest(changed)
        if decoded.paths() != expected or len(decoded.entries) != len(parsed.entries):
            raise ValueError("manifest path/order/count roundtrip failed")
        receipts.append({**context, "before_sha256": digest(blob),
                         "after_sha256": digest(changed), "resources": len(before),
                         "replaced_records": 0 if retain_originals else sum(path in replacements for path in before),
                         "replacement_paths": replacements,
                         **({"appended_paths": expected[len(before):]} if retain_originals else {}),
                         **({"removed_paths": sorted(remove)} if remove else {})})
        return changed

    def stream(raw, context):
        original_bits = bitarray(endian="little")
        original_bits.frombytes(raw)
        parsed = list(messages(raw))
        result = bitarray(endian="little")
        consumed = 0
        changed_indexes = set()
        for index, (typ, body, bits, _) in enumerate(parsed):
            consumed += len(bits)
            tag = {8: 8, 9: 2, 40: 20}.get(typ)
            rewritten = body
            if tag is not None:
                occurrences = [(wire, value) for num, wire, value, _ in fields(body) if num == tag]
                if len(occurrences) > 1 or any(wire != 2 for wire, _ in occurrences):
                    raise ValueError("ambiguous manifest protobuf field")
                if occurrences:
                    updated = manifest(occurrences[0][1], {**context, "message_index": index,
                        "network_type": typ, "protobuf_tag": tag})
                    if updated != occurrences[0][1]:
                        rewritten = edit_field(body, tag, 2, lambda old: updated)
                        changed_indexes.add(index)
            result.extend(_encode_network_message(typ, rewritten) if rewritten != body else bits)
        if not changed_indexes:
            return raw
        result.extend(original_bits[consumed:])  # Preserve original trailing stream bits.
        encoded = result.tobytes()
        after = list(messages(encoded))
        if len(after) != len(parsed):
            raise ValueError("network message count changed")
        for index, (old, new) in enumerate(zip(parsed, after)):
            if old[0] != new[0] or (index not in changed_indexes and old[2] != new[2]):
                raise ValueError("unmodified network message changed")
        return encoded

    def packet(payload, context):
        occurrences = [(wire, value) for num, wire, value, _ in fields(payload) if num == 3]
        if not occurrences:
            return payload
        if len(occurrences) != 1 or occurrences[0][0] != 2:
            raise ValueError("ambiguous demo packet data")
        raw_stream = occurrences[0][1]
        updated = stream(raw_stream, context)
        return edit_field(payload, 3, 2, lambda old: updated) if updated != raw_stream else payload

    original_frames = list(frames(data))
    output = bytearray(data[:16])
    offsets = {}
    changed_frames = []
    for ordinal, (offset, command, tick, payload, raw) in enumerate(original_frames):
        offsets[offset] = len(output)
        kind = command & ~64
        if kind not in (7, 8, 13, 15):
            output.extend(raw)
            continue
        decoded = bytes(cramjam.snappy.decompress_raw(payload)) if command & 64 else payload
        context = {"frame_index": ordinal, "frame_offset": offset, "command": kind, "tick": tick}
        changed = decoded
        if kind in (7, 8):
            changed = packet(decoded, context)
        elif kind == 13:
            count = sum(num == 2 for num, _, _, _ in fields(decoded))
            if count:
                changed = edit_field(decoded, 2, 2, lambda inner: packet(inner, context))
        else:  # DEM_SpawnGroups repeated field3 contains packed net message streams.
            rebuilt = bytearray()
            for index, (num, wire, value, original) in enumerate(fields(decoded)):
                if num == 3:
                    if wire != 2:
                        raise ValueError("unexpected SpawnGroups message wire type")
                    updated = stream(value, {**context, "spawn_group_field_index": index})
                    if updated != value:
                        original = encvar((3 << 3) | 2) + encvar(len(updated)) + updated
                rebuilt.extend(original)
            changed = bytes(rebuilt)
        if changed == decoded:
            output.extend(raw)
        else:
            encoded = bytes(cramjam.snappy.compress_raw(changed)) if command & 64 else changed
            output.extend(encvar(command) + encvar(tick) + encvar(len(encoded)) + encoded)
            changed_frames.append(ordinal)
    if not receipts:
        raise ValueError("no pinned target manifest found")
    original_kinds = {row[0]: row[1] & ~64 for row in original_frames}
    for location, expected_kind in ((8, 2), (12, 15)):
        previous = struct.unpack_from("<I", data, location)[0]
        if previous:
            if (previous not in offsets or offsets[previous] > 0xFFFFFFFF
                    or original_kinds[previous] != expected_kind):
                raise ValueError("invalid or oversized demo header offset")
            struct.pack_into("<I", output, location, offsets[previous])
    result = bytes(output)
    after_frames = list(frames(result))
    if len(after_frames) != len(original_frames):
        raise ValueError("demo frame count changed")
    valid_offsets = {row[0]: row[1] & ~64 for row in after_frames}
    for location, expected_kind in ((8, 2), (12, 15)):
        pointer = struct.unpack_from("<I", result, location)[0]
        if pointer and (pointer not in valid_offsets or valid_offsets[pointer] != expected_kind):
            raise ValueError("invalid relocated demo header offset")
    for ordinal, (before, after) in enumerate(zip(original_frames, after_frames)):
        if before[1:3] != after[1:3] or (ordinal not in changed_frames and before[4] != after[4]):
            raise ValueError("unmodified frame or command/tick changed")
    return result, {"schema": "resource-manifest-path-repair.v1", "input_sha256": digest(data),
        "output_sha256": digest(result), "frame_count": len(after_frames),
        "changed_frames": changed_frames, "manifest_receipts": receipts,
        "native_resolution_accepted": False, "scope": "manifest registration paths only"}


def main():
    # These legacy CLI cleanup helpers are not dependencies of the pure repair API.
    from rebuild_verified_conversion import assert_no_reparse_ancestors, delete_recorded_file
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("demo", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--mapping", type=Path, required=True, help="JSON object old path -> new path")
    parser.add_argument("--expected-source-sha256", required=True)
    parser.add_argument("--expected-manifest-sha256", required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    for path in (args.output, args.report):
        assert_no_reparse_ancestors(path)
        if path.exists() or path.is_symlink():
            parser.error("refusing existing output or report")
    if args.output.absolute() == args.report.absolute():
        parser.error("demo output and report must differ")
    replacements = json.loads(args.mapping.read_text(encoding="utf-8"))
    result, report = repair(args.demo.read_bytes(), replacements,
                          args.expected_source_sha256, args.expected_manifest_sha256)
    created = False
    try:
        with args.output.open("xb") as handle:
            created = True
            written = handle.write(result)
            if written != len(result):
                raise OSError("short candidate write")
        stored = args.output.read_bytes()
        if len(stored) != len(result) or digest(stored) != report["output_sha256"]:
            raise OSError("candidate disk readback differs from constructed bytes")
        report["output_readback_verified"] = True
        report["output_bytes"] = len(stored)
        with args.report.open("x", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2)
    except Exception:
        if created:
            # Only this call's create-new output is eligible, never an existing file.
            partial_hash = digest(args.output.read_bytes())
            delete_recorded_file(args.output, partial_hash, args.output.parent)
        raise
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
