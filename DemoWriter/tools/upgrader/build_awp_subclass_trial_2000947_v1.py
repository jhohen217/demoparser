"""Change one recorded AWP lifetime to the installed subclass and prove the bit diff."""

import argparse
import json
from pathlib import Path
import re
import struct
import subprocess

import cramjam
from tools import restore_probe as wire

from .checkpoint_field_observations_v1 import reconcile
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo, read_demo
from .derive_agent_control_v2 import envelope, payload, values
from .dockcase_output_path_v1 import fresh_directory
from .installed_item_models_v1 import item_models


SUBCLASS = 'CWeaponAWP.m_nSubclassID'


def field_writes(text, name):
    label = None
    for line in map(str.strip, text.splitlines()):
        if line.startswith('tick '):
            label = int(line.split()[1])
        elif line.startswith(name+' '):
            match = re.fullmatch(r'\S+\s+U32\((\d+)\)\s+path (\[[\d, ]+\]) bits (\d+):([0-9a-f]+)', line)
            io.require(label is not None and match, 'Exact typed scalar and wire bits required')
            value, path, width, raw = match.groups()
            yield dict(tick=label, value=int(value), path=json.loads(path), width=int(width), raw=raw)


def replacement_offset(before, after, old, new):
    left, right = wire.encvar(old), wire.encvar(new)
    io.require(len(before) == len(after) and len(left) == len(right) and left != right,
               'Same-width scalar replacement required')
    old_bits = int.from_bytes(left, 'little')
    new_bits = int.from_bytes(right, 'little')
    actual = int.from_bytes(before, 'little') ^ int.from_bytes(after, 'little')
    expected = old_bits ^ new_bits
    io.require(actual != 0, 'Missing scalar change')
    offset = (actual & -actual).bit_length() - (expected & -expected).bit_length()
    width = len(left)*8
    io.require(0 <= offset <= len(before)*8-width and actual == expected << offset
               and int.from_bytes(before, 'little') >> offset & ((1 << width)-1) == old_bits,
               'Entity payload contains changes outside the exact scalar')
    return offset


def packet_entities(frame):
    content = payload(frame)
    if frame[1] & ~64 == 13:
        content, = [value for tag, kind, value in values(content) if (tag, kind) == (2, 2)]
    stream, = [value for tag, kind, value in values(content) if (tag, kind) == (3, 2)]
    return [values(body) for tag, body, *_ in wire.messages(stream) if tag == 55]


def replace_birth(frame, old, new):
    old_bits, new_bits = wire.bitarray(endian='little'), wire.bitarray(endian='little')
    old_bits.frombytes(wire.encvar(old))
    new_bits.frombytes(wire.encvar(new))
    io.require(len(old_bits) == len(new_bits), 'Same-width creation field required')
    matches = 0

    def entity_data(data):
        nonlocal matches
        bits = wire.bitarray(endian='little')
        bits.frombytes(data)
        offsets = list(bits.search(old_bits))
        if not offsets:
            return data
        offset, = offsets
        matches += 1
        bits[offset:offset+len(old_bits)] = new_bits
        return bits.tobytes()

    def packet(stream):
        target = wire.bitarray(endian='little')
        for tag, body, raw, head in wire.messages(stream):
            if tag == 55:
                updated = wire.edit_field(body, 7, 2, entity_data)
                io.require(len(updated) == len(body), 'Creation packet entity message width changed')
                target.extend(head)
                target.frombytes(updated)
            else:
                target.extend(raw)
        original = wire.bitarray(endian='little')
        original.frombytes(stream)
        target.extend(original[len(target):])
        return target.tobytes()

    encoded = wire.edit_field(payload(frame), 3, 2, packet)
    io.require(matches == 1, 'Ordinary create must contain exactly one old token bit sequence')
    _, command, label, _, _ = frame
    if command & 64:
        encoded = bytes(cramjam.snappy.compress_raw(encoded))
    return wire.encvar(command)+wire.encvar(label)+wire.encvar(len(encoded))+encoded


def write_birth(source, target, label, old, new):
    data = read_demo(source)
    offsets = struct.unpack_from('<II', data, 8)
    relocated = {}
    replaced = False
    with target.open('xb') as stream:
        stream.write(data[:16])
        for frame in wire.frames(data):
            if frame[0] in offsets:
                relocated[frame[0]] = stream.tell()
            if frame[1] & ~64 == 7 and frame[2] == label:
                io.require(not replaced, 'Duplicate ordinary create frame')
                stream.write(replace_birth(frame, old, new))
                replaced = True
            else:
                stream.write(frame[4])
        io.require(replaced and all(offset in relocated for offset in offsets),
                   'Ordinary create and header file offsets required')
        stream.seek(8)
        stream.write(struct.pack('<II', *(relocated[offset] for offset in offsets)))


def verify_wire(before, after, labels, old, new):
    result = envelope(before, after, labels)
    original = {row['frame'] for row in result['changed']}
    changed = [frame for index, frame in enumerate(wire.frames(before)) if index in original]
    target = [frame for index, frame in enumerate(wire.frames(after)) if index in original]
    bits = []
    for lhs, rhs in zip(changed, target, strict=True):
        pairs = [(a, b) for a, b in zip(packet_entities(lhs), packet_entities(rhs), strict=True) if a != b]
        (a, b), = pairs
        a_data, = [v for n, k, v in a if (n, k) == (7, 2)]
        b_data, = [v for n, k, v in b if (n, k) == (7, 2)]
        io.require([r for r in a if r[:2] != (7, 2)] == [r for r in b if r[:2] != (7, 2)],
                   'Only the same-width entity-data scalar may change')
        bits.append(dict(tick=lhs[2], command=lhs[1] & ~64,
                         bit_offset=replacement_offset(a_data, b_data, old, new), width=len(wire.encvar(old))*8))
    io.require({row['tick'] for row in bits} == set(labels), 'Exact changed frames required')
    return result, bits


def store(path, value):
    with path.open('x', encoding='utf8', newline='\n') as stream:
        json.dump(value, stream, indent=2)
        stream.write('\n')
    return io.pin(path)


def main(argv=None):
    from .current_capture_2000935.current_factory_identity_catalog_v1 import token

    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--plan', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--tick', type=int, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    out = fresh_directory(args.out)
    plan_ref, plan = io.document(args.plan)
    evidence_ref, evidence = io.document(args.evidence)
    probe, = [p for p in plan['points'] if p['tick'] == args.tick]
    observation, = [r for r in evidence['candidate']['rows'] if
                    (r['tick'], r['pawn'], r['mode']) == (args.tick, probe['pawn'], 2)]
    parent = pin_demo(plan['candidate']['path'])
    io.require(probe['weapon_class'] == 'CWeaponAWP' and observation['item'] == 9
               and observation['economy']['m_nSubclassID'] == probe['subclass']
               and evidence['candidate']['demo'] == parent == plan['candidate'],
               'Exact observed converted AWP required')
    definition = item_models([9])
    item, = definition['items']
    old, new = probe['subclass'], token(item['name'])
    same_assets = [r for control in evidence['controls'] for r in control['rows']
                   if r['item'] == 9 and r['mode'] == 2 and r['held_model'] == observation['held_model']
                   and r['models']['hud_arms']['model_name'] == observation['models']['hud_arms']['model_name']]
    io.require(old != new and item['model'] == observation['held_model'] and same_assets
               and all(r['economy']['m_nSubclassID'] == new for r in same_assets),
               'Installed item token and same-assets genuine controls must agree')
    tools = Toolset()
    entity, serial = probe['handle'] & 0x3fff, probe['handle'] >> 14

    def execute(tool, *arguments):
        return subprocess.run([str(tools.tool(tool)), *map(str, arguments)], check=True, capture_output=True,
                              text=True, encoding='utf8', timeout=240).stdout

    def scan(path):
        return list(field_writes(execute('demo-writer', 'fields', f'--entity={entity}', '--from', 0,
                                        '--to', plan['source_last_packet_label'], '--raw', path), SUBCLASS))

    lifecycle = json.loads(execute('inspect-entity-events', parent['path']))
    selected = [r for r in lifecycle if r['entity'] == entity and r.get('serial') == serial]
    birth, = [r for r in selected if not r['checkpoint'] and r['kind'] == 'create']
    death, = [r for r in selected if not r['checkpoint'] and r['kind'] == 'delete']
    creates = [r for r in selected if r['kind'] == 'create']
    labels = {r['tick'] for r in creates}
    io.require(len(creates) == len(labels) and birth['tick'] < args.tick < death['tick']
               and all(r['class_name'] == 'CWeaponAWP' and r['class_id'] == birth['class_id']
                       and birth['tick'] <= r['tick'] < death['tick'] for r in creates),
               'Unique bounded AWP lifetime and checkpoint creates required')
    before = scan(parent['path'])
    io.require(len(before) == len(labels) and {r['tick'] for r in before} == labels
               and all(r['value'] == old and r['path'] == before[0]['path']
                       and r['width'] == len(wire.encvar(old))*8 and r['raw'] == wire.encvar(old).hex()
                       for r in before), 'Every subclass write must occur at a witnessed create')
    out.mkdir()
    checkpoint_labels = {r['tick'] for r in creates if r['checkpoint']}
    schedule = store(out/'checkpoint-schedule.json', dict(writes=[
        dict(tick=t, entity_index=entity, class_id=birth['class_id'], serial=serial, field_path=before[0]['path'],
             value=dict(type='u32', value=new)) for t in sorted(checkpoint_labels)]))
    staged = out/'checkpoint-staging.dem'
    target = out/'candidate.dem'
    output = execute('schedule-entity-fields', '--create-only', parent['path'], schedule['path'], staged)
    io.require(f'applied {len(checkpoint_labels)} scheduled entity-field writes;' in output,
               'Complete checkpoint writes required')
    write_birth(staged, target, birth['tick'], old, new)
    after = scan(target)
    io.require(after == [dict(row, value=new, raw=wire.encvar(new).hex()) for row in before],
               'Decoded subclass writes differ from the schedule')
    query = store(out/'query.json', dict(queries=[
        dict(tick=t, entity_id=entity, class_id=birth['class_id'], serial=serial, field_paths=[before[0]['path']])
        for t in sorted(labels | {args.tick})]))
    rows, duplicates = reconcile(json.loads(execute('audit-entity-fields', target, query['path'])), checkpoint_labels)
    io.require(len(rows) == len(labels)+1 and {r['tick'] for r in rows} == labels | {args.tick}
               and all(r['entity_id'] == entity and r['serial'] == serial and r['class_id'] == birth['class_id']
                       and r['field_name'] == SUBCLASS and r['value'] == f'U32({new})' for r in rows),
               'Decoded effective create and observation values differ')
    unchanged_lifecycle = json.loads(execute('inspect-entity-events', target)) == lifecycle
    io.require(unchanged_lifecycle, 'Entity lifecycle changed')
    packet_proof, bits = verify_wire(read_demo(parent['path']), read_demo(target), labels, old, new)
    tools.check_unchanged()
    io.require(pin_demo(parent['path']) == parent and io.pin(args.plan) == plan_ref
               and io.pin(args.evidence) == evidence_ref, 'Trial inputs changed')
    candidate = pin_demo(target)
    receipt = store(out/'receipt.json', dict(
        schema='single-awp-subclass-trial.2000947.v1', producer=io.pin(__file__), input_plan=plan_ref,
        native_baseline=evidence_ref, parent=parent, candidate=candidate, tools=tools.receipt(),
        item_schema=definition, probe=probe, handle=probe['handle'], source_subclass=old, candidate_subclass=new,
        class_id=birth['class_id'], entity_index=entity, serial=serial, birth=birth['tick'], death=death['tick'],
        checkpoint_schedule=schedule, checkpoint_stage=pin_demo(staged), query=query, readback=rows,
        checkpoint_duplicates=duplicates, envelope=packet_proof,
        exact_scalar_replacements=bits, ordinary_creates=1, checkpoint_creates=len(checkpoint_labels),
        lifecycle_events_preserved=len(lifecycle), conversion_qualified=False, promoted=False))
    points = [dict(p, candidate_subclass=new) if p['handle'] == probe['handle'] else p for p in plan['points']]
    store(out/'probe-plan.json', dict(plan, candidate=candidate, points=points, subclass_trial=receipt))
    print(json.dumps(dict(receipt=receipt, candidate=candidate, writes=len(bits))))


if __name__ == '__main__':
    main()
