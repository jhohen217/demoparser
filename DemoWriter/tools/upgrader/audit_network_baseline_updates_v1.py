"""Replay instancebaseline updates by table index; report their affected keys."""
import argparse
import collections
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path
from tools import replace_instancebaseline as b
from tools.inventory_animated_assets import class_names
from .current_capture_2000938 import destination_dockcase_v1 as io


def replay(raw, *, observe_value=None, observe_update=None):
    formats, table_items = [], []
    snapshot_items = None
    events, values = [], {}
    for ordinal, (_, command, tick, payload, _) in enumerate(b.frames(raw)):
        kind = command & ~64
        if kind not in (6, 7, 8, 13):
            continue
        doc = bytes(b.cramjam.snappy.decompress_raw(payload)) if command & 64 else payload
        snapshot = doc if kind == 6 else b._one(doc, 1, 2, required=False) if kind == 13 else None
        if snapshot is not None:
            for tag, wire, table, _ in b.fields(snapshot):
                if tag != 1 or wire != 2 or b._text_field(table, 1) != b.TABLE_NAME:
                    continue
                items = []
                for itag, iwire, item, _ in b.fields(table):
                    if itag == 2 and iwire == 2:
                        value = b._one(item, 2, 2, required=False)
                        items.append((b._text_field(item, 1), value))
                        if observe_value is not None and value is not None:
                            observe_value(ordinal, 'snapshot', items[-1][0], value)
                snapshot_items = items
                for i, (name, fmt) in enumerate(formats):
                    if name == b.TABLE_NAME:
                        table_items[i] = snapshot_items
        packet = doc if kind in (7, 8) else b._one(doc, 2, 2, required=False) if kind == 13 else None
        stream = b._one(packet, 3, 2, required=False) if packet is not None else None
        if stream is None:
            continue
        for message_index, (message, body, *_) in enumerate(b.messages(stream)):
            if message == 51:
                formats.clear(); table_items.clear()
                snapshot_items = None
            elif message == 44:
                name = b._text_field(body, 1)
                fmt, count, data, *_ = b._format(body)
                formats.append((name, fmt))
                table_items.append(snapshot_items if name == b.TABLE_NAME and snapshot_items is not None else [])
                if name == b.TABLE_NAME:
                    io.require(sum(n == b.TABLE_NAME for n, _ in formats) == 1, 'Duplicate baseline table unsupported')
                    snapshot_items = table_items[-1]
                    for entry in b.decode_entries(fmt, data, count):
                        while len(table_items[-1]) <= entry.index:
                            table_items[-1].append((None, None))
                        old_key, old_value = table_items[-1][entry.index]
                        table_items[-1][entry.index] = (entry.key if entry.key is not None else old_key,
                                                        entry.value if entry.value is not None else old_value)
                        if observe_value is not None and entry.value is not None:
                            observe_value(ordinal, 'create', table_items[-1][entry.index][0], entry.value)
            elif message == 45:
                table_id = int(b._one(body, 1, 0))
                io.require(0 <= table_id < len(formats), 'Update refers to missing table')
                name, fmt = formats[table_id]
                if name != b.TABLE_NAME:
                    continue
                count = int(b._one(body, 2, 0))
                data = bytes(b._one(body, 3, 2))
                items = table_items[table_id]
                for position, entry in enumerate(b.decode_entries(fmt, data, count)):
                    while len(items) <= entry.index:
                        items.append((None, None))
                    key, value = items[entry.index]
                    key = entry.key if entry.key is not None else key
                    value = entry.value if entry.value is not None else value
                    io.require(key is not None, 'Updated baseline has no known key')
                    items[entry.index] = (key, value)
                    events.append(dict(frame=ordinal, tick=tick, index=entry.index,
                                       key=key.decode('ascii'), key_updated=entry.key is not None,
                                       value_updated=entry.value is not None,
                                       value_sha256=hashlib.sha256(value).hexdigest().upper() if value is not None else None))
                    if value is not None:
                        values[len(events) - 1] = value
                        if observe_value is not None and entry.value is not None:
                            observe_value(ordinal, 'update', key, value)
                        if observe_update is not None and entry.value is not None:
                            observe_update(ordinal, message_index, body, fmt, position, key, entry)
    return events, values


def main():
    from .demo_file_io_v1 import pin_demo, read_demo

    fields_to_report = ('m_iWeaponGameplayAnimState', 'm_flWeaponGameplayAnimStateTimestamp', 'm_nDeployTick')

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--receipt', required=True, type=Path)
    p.add_argument('--out', required=True, type=Path)
    a = p.parse_args()
    ref, receipt = io.document(a.receipt)
    source = receipt['source']
    io.require(pin_demo(source['path']) == source, 'Pinned recording required')
    raw = read_demo(source['path'])
    events, values = replay(raw)
    io.require(events, 'At least one baseline update required')
    names = class_names(raw)
    inspector = io.pin(io.ROOT / 'DemoWriter/target/release/restore-baseline.exe')
    writer = io.pin(io.ROOT / 'DemoWriter/target/release/demo-writer.exe')
    with tempfile.TemporaryDirectory(prefix='weapon-update-decode-', dir=io.SCRATCH) as tmp:
        blob = Path(tmp) / 'baseline.bin'
        for index, event in enumerate(events):
            cid = int(event['key'].split(':')[0])
            name = names.get(cid)
            event['class_name'] = name
            if name not in receipt['weapon_classes'] or index not in values:
                continue
            path_run = subprocess.run([writer['path'], 'class-paths', source['path'], '--class', name],
                                      capture_output=True, text=True, check=True, timeout=120)
            found = dict(line.split('\t', 1) for line in path_run.stdout.splitlines() if '\t' in line)
            io.require(all(name + '.' + f in found for f in fields_to_report), 'Weapon schema fields required')
            blob.write_bytes(values[index])
            decode = subprocess.run([inspector['path'], 'inspect', source['path'], str(blob), str(cid)],
                                    capture_output=True, text=True, check=True, timeout=120)
            rows = json.loads(decode.stdout)
            fields = {tuple(row['path']): row['value'] for row in rows}
            io.require(len(fields) == len(rows), 'Duplicate baseline field')
            event['weapon_fields'] = {field: dict(path=json.loads(found[name + '.' + field]),
                                                   value=fields.get(tuple(json.loads(found[name + '.' + field]))))
                                      for field in fields_to_report}
    io.require(pin_demo(source['path']) == source, 'Recording changed')
    io.require(a.out.is_absolute() and a.out.is_relative_to(io.SCRATCH) and not a.out.exists(), 'Fresh report required')
    io.require(io.pin(inspector['path']) == inspector and io.pin(writer['path']) == writer, 'Tool changed')
    report = dict(schema='network-baseline-update-census.v2', receipt=ref, source=source,
                  inspector=inspector, writer=writer, events=events,
                  update_events=len(events), keys=dict(collections.Counter(x['key'] for x in events)),
                  native_qualified=False, limitation='Exploratory update replay; no independent replay validation or client default inferred.')
    with a.out.open('x', encoding='utf8') as f:
        json.dump(report, f, indent=2); f.write('\n')
    print(json.dumps({'report': io.pin(a.out), 'update_events': len(events), 'keys': report['keys']}))


if __name__ == '__main__':
    main()
