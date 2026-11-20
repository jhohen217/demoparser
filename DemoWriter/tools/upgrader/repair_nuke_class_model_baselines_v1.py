"""Restore source model handles in static class baselines, including seek snapshots."""

import argparse
from collections import Counter
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import struct
import subprocess

from tools import replace_instancebaseline as wire
from tools.inventory_animated_assets import class_names
from tools.source2_resource_id import resource_id

from .audit_network_baseline_updates_v1 import replay
from .build_awp_subclass_trial_2000947_v1 import store
from .build_static_weapon_baseline_model_trial_v1 import inspect_baseline
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo, read_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows
from .weapon_model_resources_v1 import verify_payloads


def snapshot_model_tables(blob):
    return [v for n, w, v, _ in wire.fields(blob)
            if (n, w) == (1, 2) and wire._text_field(v, 1) == wire.TABLE_NAME]


def startup(data):
    prefix = bytearray(b'PBDEMS2\0'+bytes(8))
    snapshot = None
    for _, command, _, payload, raw in wire.frames(data):
        prefix.extend(raw)
        kind = command & ~64
        if kind in (6, 13) and snapshot is None:
            doc = bytes(wire.cramjam.snappy.decompress_raw(payload)) if command & 64 else payload
            tables = doc if kind == 6 else wire._one(doc, 1, 2, required=False)
            model_tables = snapshot_model_tables(tables) if tables is not None else []
            if model_tables:
                snapshot, = model_tables
        if kind == 13 and snapshot is not None:
            break
    io.require(snapshot is not None and kind == 13, 'Startup class table and checkpoint required')
    rows = [(wire._text_field(item, 1), wire._one(item, 2, 2))
            for n, w, item, _ in wire.fields(snapshot) if (n, w) == (2, 2)]
    io.require(len(rows) == len(dict(rows)), 'Unique baseline snapshot keys required')
    return bytes(prefix), dict(rows)


def rewrite_snapshot(blob, transform):
    def table_edit(table):
        if wire._text_field(table, 1) != wire.TABLE_NAME:
            return table
        result = bytearray()
        for n, w, entry, original in wire.fields(table):
            if (n, w) == (2, 2):
                key = wire._text_field(entry, 1)
                updated, _ = wire._replace_fields(entry, 2, 2, lambda value: transform(key, value))
                if updated != entry:
                    original = wire._pack_bytes(2, updated)
            result.extend(original)
        return bytes(result)
    return b''.join(wire._pack_bytes(1, edited) if (n, w) == (1, 2) and (edited := table_edit(v)) != v
                    else raw for n, w, v, raw in wire.fields(blob))


def rewrite_create(body, transform):
    fmt, count, data, compressed, _ = wire._format(body)
    entries = wire.decode_entries(fmt, data, count)
    updated = []
    for row in entries:
        value = transform(row.key, row.value)
        if value == row.value:
            updated.append(row)
            continue
        io.require(not fmt.fixed or len(value)*8 == fmt.size_bits, 'Fixed-size baseline changed width')
        updated.append(replace(row, value=value, bit_count=len(value)*8))
    if entries == updated:
        return body
    encoded = wire.encode_entries(fmt, updated)
    decoded = wire.decode_entries(fmt, encoded, count)
    semantic = lambda rows: [(r.index, r.key, r.value, r.compressed) for r in rows]
    io.require(semantic(decoded) == semantic(updated), 'Network baseline values failed roundtrip')
    outer = bytes(wire.cramjam.snappy.compress_raw(encoded)) if compressed else encoded
    result, _ = wire._replace_fields(body, 7, 2, lambda _: outer)
    if compressed:
        result, _ = wire._replace_fields(result, 8, 0, lambda _: len(encoded))
    return result


def rewrite_update(body, fmt, replacements):
    count = wire._one(body, 2, 0)
    original = wire._one(body, 3, 2)
    entries = wire.decode_entries(fmt, original, count)
    updated = entries.copy()
    for position, (expected, value) in replacements.items():
        io.require(0 <= position < len(entries) and entries[position] == expected
                   and expected.value is not None and expected.value != value,
                   'Recorded update entry differs from the typed repair plan')
        io.require(not fmt.fixed or len(value)*8 == fmt.size_bits, 'Fixed-size baseline changed width')
        updated[position] = replace(expected, value=value, bit_count=len(value)*8)
    encoded = wire.encode_entries(fmt, updated)
    decoded = wire.decode_entries(fmt, encoded, count)
    semantic = lambda rows: [(r.index, r.key, r.value, r.compressed) for r in rows]
    io.require(semantic(decoded) == semantic(updated) and encoded != original,
               'Network update entries failed roundtrip')
    return wire._replace_fields(body, 3, 2, lambda _: encoded)[0]


def rewrite_frame(data, kind, transform, updates=()):
    pending = dict(updates)

    def stream_edit(stream):
        rows = list(wire.messages(stream))
        result = wire.bitarray(endian='little')
        changed = set()
        for index, (tag, body, bits, _) in enumerate(rows):
            target = body
            if tag == 44 and wire._text_field(body, 1) == wire.TABLE_NAME:
                target = rewrite_create(body, lambda key, value: transform('create', key, value))
            if index in pending:
                prior, updated, _ = pending.pop(index)
                io.require(tag == 45 and prior == body and prior != updated, 'Pinned baseline update differs')
                target = updated
            if target != body:
                bits = wire._encode_network_message(tag, target)
                changed.add(index)
            result.extend(bits)
        if not changed:
            return stream
        original = wire.bitarray(endian='little')
        original.frombytes(stream)
        result.extend(original[sum(len(r[2]) for r in rows):])
        after = result.tobytes()
        verified = list(wire.messages(after))
        io.require(len(rows) == len(verified) and all(
            a[0] == b[0] and (a[2] == b[2] or index in changed)
            for index, (a, b) in enumerate(zip(rows, verified))), 'Unrelated packet message changed')
        return after

    def snapshot(blob):
        return rewrite_snapshot(blob, lambda key, value: transform('snapshot', key, value))

    def packet(blob):
        return wire._replace_fields(blob, 3, 2, stream_edit, required=False)[0]

    if kind == 6:
        rewritten = snapshot(data)
    elif kind == 13:
        after, _ = wire._replace_fields(data, 1, 2, snapshot, required=False)
        rewritten = wire._replace_fields(after, 2, 2, packet, required=False)[0]
    else:
        rewritten = packet(data)
    io.require(not pending, 'Planned network update missing')
    return rewritten


def rewrite(source, target, transform, updates=()):
    offsets = struct.unpack_from('<II', source, 8)
    relocated = {0: 0}
    changes = []
    counts = Counter()
    update_frames = dict(updates)
    with target.open('xb') as stream:
        stream.write(source[:16])
        for i, (offset, command, tick, payload, raw) in enumerate(wire.frames(source)):
            if offset in offsets:
                relocated[offset] = stream.tell()
            if command & ~64 in (6, 7, 8, 13):
                decoded = bytes(wire.cramjam.snappy.decompress_raw(payload)) if command & 64 else payload
                records = []
                current_updates = update_frames.pop(i, {})

                def change(location, key, value):
                    updated = transform(key, value)
                    if value != updated:
                        name = key.decode('ascii')
                        counts[(location, name)] += 1
                        records.append(dict(location=location, key=name))
                    return updated

                after = rewrite_frame(decoded, command & ~64, change, current_updates)
                for _, _, keys in current_updates.values():
                    for key in keys:
                        name = key.decode('ascii')
                        counts[('update', name)] += 1
                        records.append(dict(location='update', key=name))
                io.require(bool(records) == (after != decoded), 'Baseline changes differ from frame changes')
                if records:
                    payload = bytes(wire.cramjam.snappy.compress_raw(after)) if command & 64 else after
                    raw = wire.encvar(command)+wire.encvar(tick)+wire.encvar(len(payload))+payload
                    changes.append(dict(frame=i, tick=tick, kind=command & ~64, replacements=records))
            stream.write(raw)
        io.require(changes and not update_frames and all(offset in relocated for offset in offsets),
                   'Changed baselines, planned updates and frame offsets required')
        stream.seek(8)
        stream.write(struct.pack('<II', *(relocated[offset] for offset in offsets)))
    return changes, counts


def model_at(fields, path, class_name):
    found, = [r for r in fields if r['path'] == path]
    io.require(found['name'].startswith(class_name+'.') and found['name'].endswith('.m_hModel')
               and found['value'].startswith('U64(') and found['value'].endswith(')'),
               'Exact typed class model field required')
    return found


def repair_routes(routes_path, fixture, output):
    out = fresh_directory(output)
    routes_ref, document = io.document(routes_path)
    io.require(document['schema'] == 'nuke-original-class-baseline-model-routes.2000947.v1',
               'Source-derived class baseline routes required')
    route, = [r for r in document['routes'] if r['fixture'] == fixture]
    parent, original = route['parent'], route['source']
    io.require(pin_demo(parent['path']) == parent and pin_demo(original['path']) == original,
               'Original/converted fixture inputs differ')
    routes = {r['converted_baseline_key'].encode('ascii'): r for r in route['mappings']}
    io.require(len(routes) == len(route['mappings']) and all(k.isdigit() for k in routes),
               'Unique exact class routes required')
    payloads = verify_payloads({r['installed_model'] for r in routes.values()})
    io.require(all(r['source'] == resource_id(r['installed_model'].removesuffix('_c')) for r in routes.values()),
               'Installed resource differs from original route')
    source_prefix, source_snapshot = startup(read_demo(original['path']))
    raw = read_demo(parent['path'])
    converted_prefix, converted_snapshot = startup(raw)
    source_classes, converted_classes = class_names(source_prefix), class_names(converted_prefix)
    updates, _ = replay(raw)
    io.require(all(e['key'].split(':')[0].encode('ascii') not in routes for e in updates),
               'Routed classes include dynamic network updates')
    out.mkdir()
    source_schema = out/'original-schema-prefix.dem'
    converted_schema = out/'converted-schema-prefix.dem'
    for path, data in ((source_schema, source_prefix), (converted_schema, converted_prefix)):
        with path.open('xb') as stream:
            stream.write(data)
    inspect = io.ROOT/'DemoWriter/target/release/restore-baseline.exe'
    writer = io.ROOT/'DemoWriter/target/release/restore-models.exe'
    tools = [io.pin(p) for p in (inspect, writer)]
    blob = out/'baseline-in.bin'

    def decode(schema, key, data):
        blob.write_bytes(data)
        return inspect_baseline(inspect, schema, blob, int(key.split(b':')[0]))

    for key, entry in routes.items():
        origin = entry['source_baseline_key'].encode('ascii')
        io.require(converted_classes[int(key)] == source_classes[int(origin)] == entry['class_name'],
                   'Class route mapping differs from input schemas')
        field = model_at(decode(source_schema, origin, source_snapshot[origin]), entry['source_path'], entry['class_name'])
        io.require(field['value'] == f"U64({entry['source']})", 'Original baseline model differs from route')

    variants = {}
    details = []

    def transform(key, value):
        if key is None or value is None:
            return value
        canonical = key.split(b':')[0]
        entry = routes.get(canonical)
        if entry is None:
            return value
        cache_key = key, value
        if cache_key in variants:
            return variants[cache_key]
        fields = decode(converted_schema, canonical, value)
        path = entry['before_path']
        if not any(r['path'] == path for r in fields) and key != canonical:
            variants[cache_key] = value
            return value
        model = model_at(fields, path, entry['class_name'])
        if model['value'] == f"U64({entry['source']})":
            variants[cache_key] = value
            return value
        io.require(model['value'] == f"U64({entry['old']})", 'Unexpected model in routed baseline copy')
        patched_path = out/f'replacement-{len(details):03d}.bin'
        proc = subprocess.run([str(writer), 'baseline', str(converted_schema), str(blob),
                               str(patched_path), str(int(canonical)), ','.join(map(str, path)),
                               str(entry['old']), str(entry['source'])], capture_output=True, text=True,
                              check=True, encoding='utf8', timeout=90)
        io.require('baseline model ' in proc.stdout, 'Typed baseline writer receipt missing')
        patched = patched_path.read_bytes()
        encoded = wire.encvar(entry['source'])
        expected = [dict(r, value=f"U64({entry['source']})", bits=encoded.hex(),
                         bit_length=len(encoded)*8) if r == model else r for r in fields]
        io.require(inspect_baseline(inspect, converted_schema, patched_path, int(canonical)) == expected,
                   'Decoded non-model baseline values or bits changed')
        variants[cache_key] = patched
        details.append(dict(key=key.decode('ascii'), original_sha256=hashlib.sha256(value).hexdigest().upper(),
                            replacement=io.pin(patched_path), before=model['value'], after=expected[fields.index(model)]['value']))
        return patched

    io.require(all(transform(k, converted_snapshot[k]) != converted_snapshot[k] for k in routes),
               'Every mapped startup baseline must carry the known obsolete model')
    candidate_path = out/'candidate.dem'
    changes, counts = rewrite(raw, candidate_path, transform)
    repaired = {key for (_, key) in counts}
    io.require({k.decode('ascii') for k in routes} <= repaired,
               'All routed classes must be repaired in the output')
    rebuilt = read_demo(candidate_path)
    _, after_snapshot = startup(rebuilt)
    io.require(after_snapshot == {k: transform(k, value) for k, value in converted_snapshot.items()},
               'Repaired startup table differs from exact planned replacements')
    io.require(replay(rebuilt)[0] == updates, 'Network baseline updates changed')
    pinned = Toolset()

    def lifecycle(path):
        return subprocess.check_output([str(pinned.tool('inspect-entity-events')), str(path)], timeout=180)

    before_events = event_rows(Path(parent['path']))
    io.require(lifecycle(candidate_path) == lifecycle(parent['path']) and
               event_rows(candidate_path) == before_events, 'Entity lifecycle or recorded game events changed')
    pinned.check_unchanged()
    io.require(all(io.pin(t['path']) == t for t in [routes_ref, *tools])
               and pin_demo(parent['path']) == parent and pin_demo(original['path']) == original,
               'Baseline repair input changed')
    candidate = pin_demo(candidate_path)
    report = dict(schema='nuke-class-model-baseline-repair.v1', producer=io.pin(__file__),
        routes=routes_ref, fixture=fixture, parent=parent, original=original, candidate=candidate,
        payloads=payloads, tools=tools, repaired_classes=len(routes), preserved_network_updates=len(updates),
        typed_replacements=details, frames=changes, copies=[dict(kind=k, key=key, count=n)
                                              for (k, key), n in sorted(counts.items())],
        preserved_game_events=len(before_events), static_baseline_only=True, conversion_qualified=False,
        promoted=False)
    return store(out/'receipt.json', report), report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--routes', type=Path, required=True)
    parser.add_argument('--fixture', choices=('r22', 'independent'), required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    receipt, report = repair_routes(args.routes, args.fixture, args.out)
    print(json.dumps(dict(receipt=receipt, candidate=report['candidate'], classes=report['repaired_classes'],
                          frames=len(report['frames']))))


if __name__ == '__main__':
    main()
