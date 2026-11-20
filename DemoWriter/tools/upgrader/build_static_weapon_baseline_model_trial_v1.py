"""Repair one weapon class's static model baseline while preserving its presentation fields."""

import argparse
import json
from pathlib import Path
import struct
import subprocess

from tools import replace_instancebaseline as wire
from tools.inventory_animated_assets import class_names
from tools.source2_resource_id import resource_id

from .audit_network_baseline_updates_v1 import replay
from .build_awp_subclass_trial_2000947_v1 import replacement_offset, store
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo, read_demo
from .dockcase_output_path_v1 import fresh_directory
from .installed_item_models_v1 import item_models
from .weapon_model_resources_v1 import vpk_entries


def changed_baseline(raw, old_bits, new_bits):
    before, after = wire.bitarray(endian='little'), wire.bitarray(endian='little')
    before.frombytes(old_bits)
    after.frombytes(new_bits)
    bits = wire.bitarray(endian='little')
    bits.frombytes(raw)
    offsets = list(bits.search(before))
    io.require(len(offsets) == 1 and len(before) == len(after) and before != after,
               'One unique same-width model value required')
    offset, = offsets
    bits[offset:offset+len(after)] = after
    return bits.tobytes()


def inspect_baseline(tool, demo, path, class_id):
    proc = subprocess.run([str(tool), 'inspect', str(demo), str(path), str(class_id)],
                          capture_output=True, check=True, text=True, encoding='utf8', timeout=120)
    return json.loads(proc.stdout)


def baseline_frame(raw, command, key, old, new):
    """Replace static copies only. The caller separately replays every table update."""
    cmd = command & ~64
    snapshot_count = create_count = 0

    def snapshot(blob):
        nonlocal snapshot_count
        refs = wire._snapshot_target_values(blob, key)
        io.require(all(ref == old for ref in refs), 'Exact old snapshot baseline required')
        target, snapshot_count = wire._rewrite_snapshot_tables(blob, key, new)
        io.require(snapshot_count == len(refs), 'Snapshot baseline copy count changed')
        return target

    def packet(blob):
        def stream_edit(stream):
            nonlocal create_count
            messages = list(wire.messages(stream))
            rebuilt = wire.bitarray(endian='little')
            for tag, body, bits, _ in messages:
                if tag == 44 and wire._text_field(body, 1) == wire.TABLE_NAME:
                    fmt, count, data, *_ = wire._format(body)
                    matching = [entry for entry in wire.decode_entries(fmt, data, count) if entry.key == key]
                    io.require(all(entry.value == old for entry in matching),
                               'Exact old network-create baseline required')
                    updated, copies = wire._replace_network_create(body, key, new)
                    io.require(copies == len(matching), 'Network baseline copy count changed')
                    create_count += copies
                    if copies:
                        bits = wire._encode_network_message(tag, updated)
                rebuilt.extend(bits)
            if not create_count:
                return stream
            original = wire.bitarray(endian='little')
            original.frombytes(stream)
            rebuilt.extend(original[sum(len(m[2]) for m in messages):])
            target = rebuilt.tobytes()
            after = list(wire.messages(target))
            io.require(len(after) == len(messages) and all(
                a[0] == b[0] and (a[2] == b[2] or
                (a[0] == 44 and wire._text_field(a[1], 1) == wire.TABLE_NAME))
                for a, b in zip(messages, after)), 'Unrelated network message changed')
            return target
        return wire._replace_fields(blob, 3, 2, stream_edit, required=False)[0]

    if cmd == 6:
        raw = snapshot(raw)
    elif cmd == 13:
        raw = wire._replace_fields(raw, 1, 2, snapshot, required=False)[0]
        raw = wire._replace_fields(raw, 2, 2, packet, required=False)[0]
    elif cmd in (7, 8):
        raw = packet(raw)
    return raw, snapshot_count, create_count


def rewrite(source, target, key, old, new):
    offsets = struct.unpack_from('<II', source, 8)
    relocated = {0: 0}
    changed = []
    frames = 0
    with target.open('xb') as stream:
        stream.write(source[:16])
        for offset, command, tick, payload, raw in wire.frames(source):
            index = frames
            frames += 1
            if offset in offsets:
                relocated[offset] = stream.tell()
            if command & ~64 in (6, 7, 8, 13):
                decoded = bytes(wire.cramjam.snappy.decompress_raw(payload)) if command & 64 else payload
                after, snapshots, creates = baseline_frame(decoded, command, key, old, new)
                if snapshots or creates:
                    io.require(after != decoded, 'Baseline replacement was empty')
                    payload = bytes(wire.cramjam.snappy.compress_raw(after)) if command & 64 else after
                    raw = wire.encvar(command)+wire.encvar(tick)+wire.encvar(len(payload))+payload
                    changed.append(dict(frame=index, tick=tick, command=command & ~64,
                                        snapshot_copies=snapshots, network_create_copies=creates))
            stream.write(raw)
        io.require(any(r['snapshot_copies'] for r in changed) and any(r['network_create_copies'] for r in changed)
                   and all(offset in relocated for offset in offsets),
                   'Both baseline forms and complete header relocation required')
        stream.seek(8)
        stream.write(struct.pack('<II', *(relocated[offset] for offset in offsets)))
    return frames, changed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('plan', 'baseline-evidence', 'hud-evidence', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    parser.add_argument('--tick', type=int, required=True)
    args = parser.parse_args(argv)
    out = fresh_directory(args.out)
    plan_ref, plan = io.document(args.plan)
    snapshot_ref, snapshot = io.document(args.baseline_evidence)
    hud_ref, hud = io.document(args.hud_evidence)
    probe, = [p for p in plan['points'] if p['tick'] == args.tick]
    observation, = [r for r in hud['candidate']['rows'] if
                    (r['tick'], r['pawn'], r['mode']) == (args.tick, probe['pawn'], 2)]
    demo = pin_demo(plan['candidate']['path'])
    io.require(demo == plan['candidate'] == hud['candidate']['demo'], 'Exact observed parent demo required')
    old, = [r for r in snapshot['rows'] if r['demo'] == demo]
    raw = read_demo(demo['path'])
    cid, = [i for i, name in class_names(raw).items() if name == probe['weapon_class']]
    io.require(old['class_id'] == cid, 'Baseline class does not match held item')
    key = str(cid).encode('ascii')
    events, _ = replay(raw)
    io.require(all(e['key'].split(':')[0].encode('ascii') != key for e in events),
               'Selected class has network baseline updates')
    baseline_path = Path(old['baseline']['path'])
    tool = Path(snapshot['inspector']['path'])
    io.require(io.pin(baseline_path) == old['baseline'] and io.pin(tool) == snapshot['inspector'],
               'Baseline bytes or decoder changed')
    baseline = baseline_path.read_bytes()
    fields = inspect_baseline(tool, demo['path'], baseline_path, cid)
    model, = [r for r in fields if r['name'].endswith('.m_hModel')]
    io.require(model['value'].startswith('U64(') and model['value'].endswith(')'), 'Typed model handle required')
    old_id = int(model['value'][4:-1])
    item = item_models([observation['item']])
    available, = item['items']
    io.require(available['model'] == observation['held_model'], 'Installed item model differs')
    new_id = resource_id(available['model'])
    checked_archives = []
    for path in sorted(io.GAME.glob('*/pak01_dir.vpk')):
        archive = io.pin(path)
        entries, _ = vpk_entries(path.read_bytes())
        io.require(not any(name.endswith('.vmdl_c') and resource_id(name[:-2]) == old_id
                           for name in entries), 'Old baseline model exists in the installed archives')
        checked_archives.append(archive)
    io.require(checked_archives, 'Installed model archives required')
    patched = changed_baseline(baseline, bytes.fromhex(model['bits']), wire.encvar(new_id))
    bit = replacement_offset(baseline, patched, old_id, new_id)
    out.mkdir()
    blob = out/'replacement-baseline.bin'
    with blob.open('xb') as stream:
        stream.write(patched)
    verified = inspect_baseline(tool, demo['path'], blob, cid)
    expected = [dict(row, value=f'U64({new_id})', bits=wire.encvar(new_id).hex()) if row == model else row
                for row in fields]
    io.require(verified == expected, 'Decoded non-model baseline fields changed')
    dest = out/'candidate.dem'
    frames, changed = rewrite(raw, dest, key, baseline, patched)
    candidate = pin_demo(dest)
    rebuilt = read_demo(dest)
    new_events, _ = replay(rebuilt)
    io.require(events == new_events, 'Network baseline update records changed')
    tools = Toolset()
    def lifecycle(path):
        return subprocess.check_output([str(tools.tool('inspect-entity-events')), str(path)], timeout=180)
    io.require(lifecycle(dest) == lifecycle(demo['path']), 'Entity lifecycle records changed')
    tools.check_unchanged()
    io.require(pin_demo(demo['path']) == demo and all(io.pin(r['path']) == r for r in
               (plan_ref, snapshot_ref, hud_ref, old['baseline'], snapshot['inspector'], *checked_archives)),
               'Trial input changed')
    receipt = store(out/'receipt.json', dict(schema='static-weapon-baseline-model-trial.v1',
        producer=io.pin(__file__), input_plan=plan_ref, source_demo=demo, candidate=candidate,
        native_baseline=hud_ref, snapshot_census=snapshot_ref, class_id=cid, probe=probe,
        installed_item=item, checked_archives=checked_archives, original_model=old_id, installed_model=new_id,
        scalar_bit_offset=bit, scalar_bit_width=model['bit_length'], baseline=io.pin(blob),
        retained_network_updates=len(events), exact_nonmodel_baseline=True,
        frames=frames, changed_frames=changed, unchanged_raw_frames=frames-len(changed),
        conversion_qualified=False, promoted=False))
    store(out/'probe-plan.json', dict(plan, candidate=candidate, baseline_model_trial=receipt))
    print(json.dumps(dict(receipt=receipt, candidate=candidate, changed_frames=len(changed))))


if __name__ == '__main__':
    main()
