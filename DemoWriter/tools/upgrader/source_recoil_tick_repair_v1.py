"""Restore the dropped recoil base tick in an external14055 Nuke conversion.

This transcribes one typed scalar timeline; it does not claim old/new recoil
math equivalence. The original opening is replaced from checkpoint1 by the
existing checked adapter, so that snapshot also seeds target creates at tick0.
"""
import argparse
import bisect
import collections
import hashlib
import json
from pathlib import Path
import re
import subprocess
import threading

import cramjam

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import wire, normalize_opening, event_rows
from .audit_external_player_state_v1 import class_id
from .checkpoint_field_observations_v1 import reconcile
from .current_capture_2000927.source_body_projection_v1 import schema_from_demo


OLD_NAME = 'CCSPlayerPawn.m_aimPunchTickBase'
NEW_NAME = 'CCSPlayerPawn.CCSPlayer_AimPunchServices.m_predictableBaseTick'


def field_chain(serializers, names):
    roots = [key for key in serializers if key[0] == names[0]]
    io.require(len(roots) == 1, 'Unique schema root required')
    fields, path, ancestry = serializers[roots[0]], [], []
    for ordinal, name in enumerate(names[1:]):
        found = [(i, row) for i, row in enumerate(fields) if row['var_name'] == name]
        io.require(len(found) == 1, 'Unique exact schema leaf required: '+name)
        index, leaf = found[0]
        path.append(index)
        ancestry.append(leaf)
        if ordinal != len(names)-2:
            key = (leaf['serializer_name'], leaf['serializer_version'] or 0)
            io.require(key in serializers and leaf['var_type'].endswith('*'), 'Static pointer serializer required')
            fields = serializers[key]
    return dict(path=path, ancestry=ancestry, leaf=leaf)


def field_rows(lines):
    tick = None
    for line in lines:
        if len(line) > 8*1024**2:
            raise ValueError('Unbounded field export line')
        line = line.strip()
        if line.startswith('tick '):
            tick = int(line.split()[1])
        elif line.startswith('entity ') and ' bits ' in line:
            io.require(tick is not None, 'Field without packet label')
            _, entity, tail = line.split(None, 2)
            head, tail = tail.rsplit(' path ', 1)
            path, bits = tail.split(' bits ', 1)
            name, value = head.split(None, 1)
            yield dict(tick=tick, entity=int(entity), name=name, value=value.strip(),
                       path=json.loads(path), bits=bits.strip())


def source_values(rows, path):
    values, duplicate = {}, 0
    for row in rows:
        io.require(row['name'] == OLD_NAME and row['path'] == path, 'Exact original recoil leaf required')
        match = re.fullmatch(r'I32\((-?\d+)\)', row['value'])
        io.require(match is not None, 'Typed signed source recoil tick required')
        value = int(match[1])
        io.require(-(1 << 31) <= value < 1 << 31, 'Source recoil tick outside signed32')
        bit_count, raw = row['bits'].split(':')
        data = bytes.fromhex(raw)
        unsigned, end = wire.varint(data, 0)
        io.require(int(bit_count) == len(data)*8 and 1 <= len(data) <= 5 and end == len(data)
                   and (unsigned >> 1 ^ -(unsigned & 1)) == value, 'Exact source signed-varint bits required')
        key = row['tick'], row['entity']
        io.require(key not in values or values[key] == value, 'Conflicting checkpoint/ordinary source ticks refused')
        duplicate += key in values
        values[key] = value
    io.require(values, 'Actual original recoil writes required')
    return values, duplicate


def lifetime(events, pawn, tick, expected_class):
    matching = [row for row in events if not row['checkpoint'] and row['entity'] == pawn
                and row['tick'] <= tick and row['kind'] in ('create', 'delete')]
    io.require(matching and matching[-1]['kind'] == 'create', 'Scheduled target is absent at this packet')
    row = matching[-1]
    io.require(row['class_id'] == expected_class and row['class_name'] == 'CCSPlayerPawn', 'Exact pawn class required')
    return row['serial']


def complement(reader, demo, last, path, pawns, errors):
    command = [str(reader), 'fields', str(demo), '--entity=-1', '--from=0', '--to='+str(last), '--raw']
    digest, count, excluded = hashlib.sha256(), 0, 0
    values = {}
    with errors.open('xb') as stderr:
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=stderr, text=True, encoding='utf8')
        timer = threading.Timer(180, lambda: process.kill() if process.poll() is None else None)
        timer.start()
        try:
            for row in field_rows(process.stdout):
                if row['name'] == NEW_NAME and row['path'] == path:
                    io.require(row['entity'] in pawns, 'Recoil field outside admitted source roster')
                    key = row['tick'], row['entity']
                    prior = values.get(key)
                    io.require(prior is None or (prior['value'],prior['bits']) == (row['value'],row['bits']),
                               'Conflicting checkpoint/ordinary target tick copies refused')
                    values[key] = dict(tick=row['tick'],pawn=row['entity'],value=row['value'],bits=row['bits'],
                                       occurrences=1 if prior is None else prior['occurrences']+1)
                    excluded += 1
                    continue
                digest.update(json.dumps(row, separators=(',', ':'), sort_keys=True).encode())
                digest.update(b'\n')
                count += 1
            io.require(process.wait() == 0 and count > 0, 'Complete streamed field audit required')
        finally:
            timer.cancel()
            if process.poll() is None:
                process.kill()
            process.wait()
            process.stdout.close()
    return dict(sha256=digest.hexdigest().upper(), field_writes=count, excluded_recoil_ticks=excluded,
                excluded_tick_values=[values[key] for key in sorted(values)])


def check_copies(observed, expected, checkpoints, frame_counts):
    values = {(row['tick'],row['pawn']):row for row in observed}
    io.require(len(values) == len(observed) == len(expected), 'One complete unique target value per schedule required')
    for row in expected:
        key = row['tick'], row['pawn']
        item = values.get(key)
        copies = frame_counts[row['tick']] if row['tick'] in checkpoints else 1
        io.require(item is not None and item['value'] == 'I32('+str(row['value'])+')'
                   and item['occurrences'] == copies, 'Every exact checkpoint/ordinary copy must match source')


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('original', 'candidate', 'out'):
        p.add_argument('--'+name, type=Path, required=True)
    args = p.parse_args(argv)
    fresh_directory(args.out)
    original, parent = pin_demo(args.original), pin_demo(args.candidate)
    old, new = args.original.read_bytes(), args.candidate.read_bytes()
    _, opening = normalize_opening(old)
    old_schema, om = schema_from_demo(old, cramjam.snappy.decompress_raw)
    new_schema, nm = schema_from_demo(new, cramjam.snappy.decompress_raw)
    old_leaf = field_chain(old_schema, ('CCSPlayerPawn', 'm_aimPunchTickBase'))
    new_leaf = field_chain(new_schema, ('CCSPlayerPawn', 'm_pAimPunchServices', 'm_predictableBaseTick'))
    io.require(old_leaf['leaf']['var_type'] == 'int32' and new_leaf['leaf']['var_type'] == 'GameTick_t',
               'Exact legacy-int32/current-GameTick schema transition required')
    old_class, new_class = class_id(old, 'CCSPlayerPawn'), class_id(new, 'CCSPlayerPawn')
    tools = Toolset()
    args.out.mkdir()
    commands, temporaries = [], []

    def run(command):
        commands.append(list(map(str, command)))
        return subprocess.check_output(command, timeout=180)

    def events(demo):
        raw = run([str(tools.tool('inspect-entity-events')), str(demo)])
        io.require(len(raw) < 16*1024**2, 'Bounded complete lifetime export required')
        return json.loads(raw)

    old_events, new_events = events(args.original), events(args.candidate)
    last = max(f[2] for f in wire.frames(old) if f[1] & ~64 in (7, 13))
    command = [str(tools.tool('demo-writer')), 'fields', str(args.original), '--entity=-1', '--from=0',
               '--to='+str(last), '--only', 'm_aimPunchTickBase', '--raw']
    raw = run(command)
    io.require(len(raw) < 2*1024**2, 'Bounded one-field source export required')
    values, duplicate = source_values(field_rows(raw.decode().splitlines()), old_leaf['path'])
    initial = {pawn: value for (tick, pawn), value in values.items() if tick == 1}
    io.require(len(initial) == 10, 'Complete ten-pawn opening checkpoint values required')
    selected = [(tick, pawn, value, tick) for (tick, pawn), value in sorted(values.items()) if tick >= 1]
    selected += [(0, pawn, value, 1) for pawn, value in sorted(initial.items())]
    schedule, expected = [], []
    for tick, pawn, value, source_tick in sorted(selected):
        source_serial = lifetime(old_events, pawn, source_tick, old_class)
        serial = lifetime(new_events, pawn, tick, new_class)
        io.require(serial == source_serial, 'Source/target pawn generation changed')
        schedule.append(dict(tick=tick, entity_index=pawn, class_id=new_class, serial=serial,
                             field_path=new_leaf['path'], value=dict(type='i32', value=value)))
        expected.append(dict(tick=tick, pawn=pawn, serial=serial, value=value, source_tick=source_tick))
    pawns = set(initial)
    before = complement(tools.tool('demo-writer'), args.candidate, last, new_leaf['path'], pawns,
                        args.out/'parent-fields.stderr.log')
    io.require(before['excluded_recoil_ticks'] == 0, 'Repair admits only a completely omitted target tick timeline')
    schedule_path = args.out/'schedule.json'
    with schedule_path.open('x', encoding='utf8', newline='') as stream:
        json.dump(dict(writes=schedule), stream, indent=2)
        stream.write('\n')
    candidate = args.out/'candidate.dem'
    output = run([str(tools.tool('schedule-entity-fields')), '--allow-create-writes', str(args.candidate),
                  str(schedule_path), str(candidate)]).decode()
    io.require(re.fullmatch(r'applied '+str(len(schedule))+r' scheduled entity-field writes; \d+ -> \d+ bytes\s*', output),
               'Every exact scheduled write must apply')
    checkpoints = {f[2] for f in wire.frames(candidate.read_bytes()) if f[1] & ~64 == 13}
    resident_count = 0
    for offset in range(0, len(expected), 256):
        batch = expected[offset:offset+256]
        query = args.out/('temporary-query-'+str(offset)+'.json')
        with query.open('x', encoding='utf8') as stream:
            json.dump(dict(queries=[dict(tick=row['tick'],entity_id=row['pawn'],class_id=new_class,
                serial=row['serial'],field_paths=[new_leaf['path']]) for row in batch]), stream)
        temporaries.append(io.pin(query))
        rows, _ = reconcile(json.loads(run([str(tools.tool('audit-entity-fields')), str(candidate), str(query)])), checkpoints)
        observed = {(r['tick'],r['entity_id'],r['serial']):r for r in rows}
        io.require(len(observed) == len(batch), 'Complete unique resident repair readback required')
        for row in batch:
            item = observed[row['tick'],row['pawn'],row['serial']]
            io.require(item['field_name'] == NEW_NAME and item['schema_type'] == 'GameTick_t'
                       and item['value'] == 'I32('+str(row['value'])+')', 'Typed recoil tick differs from source')
        resident_count += len(batch)
    after = complement(tools.tool('demo-writer'), candidate, last, new_leaf['path'], pawns,
                       args.out/'candidate-fields.stderr.log')
    parent_frames, fixed_frames = list(wire.frames(new)), list(wire.frames(candidate.read_bytes()))
    frame_counts = collections.Counter(f[2] for f in parent_frames if f[1]&~64 in (7,13))
    check_copies(after['excluded_tick_values'], expected, checkpoints, frame_counts)
    io.require(all(before[key] == after[key] for key in ('sha256','field_writes')), 'Complementary entity values/wire bits changed')
    io.require(len(parent_frames) == len(fixed_frames) and all((a[1],a[2]) == (b[1],b[2])
               for a,b in zip(parent_frames,fixed_frames,strict=True)), 'Frame commands/order/labels changed')
    allowed_ticks = {row['tick'] for row in expected}
    changes = [a[2] for a,b in zip(parent_frames,fixed_frames,strict=True) if a[4] != b[4]]
    io.require(changes and all(a[1]&~64 in (7,13) and a[2] in allowed_ticks
               for a,b in zip(parent_frames,fixed_frames,strict=True) if a[4] != b[4]), 'Frames outside exact repair scope changed')
    old_events_payload = event_rows(args.candidate)
    io.require(event_rows(candidate) == old_events_payload, 'Original events changed')
    for command, extra in [('verify',[]), ('roundtrip',['--limit','100000000','--include-full-packets'])]:
        run([str(tools.tool('demo-writer')), command, str(candidate), *extra])
    tools.check_unchanged()
    io.require(pin_demo(args.original) == original and pin_demo(args.candidate) == parent, 'Canonical inputs changed')
    report = dict(schema='source-recoil-base-tick-repair.v1',producer=io.pin(__file__),original=original,parent=parent,
        candidate=pin_demo(candidate),toolset=tools.receipt(),opening_adapter=opening,
        original_schema=om,target_schema=nm,original_leaf=old_leaf,target_leaf=new_leaf,
        original_class_id=old_class,target_class_id=new_class,schedule=io.pin(schedule_path),
        source_unique_writes=len(values),identical_source_duplicates=duplicate,opening_create_seeds=len(initial),
        scheduled_writes=len(schedule),resident_readbacks=resident_count,complementary_fields_before=before,
        complementary_fields_after=after,events_preserved=len(old_events_payload),changed_packet_labels=sorted(set(changes)),
        commands=commands,temporary_queries_pending_retirement=temporaries,
        source_schema_reader=io.pin(Path(schema_from_demo.__code__.co_filename)),
        repair_transcribes_numeric_tick_only=True,old_new_recoil_math_equivalence_qualified=False,
        native_playback_qualified=False,conversion_qualified=False,promoted=False)
    path = args.out/'result.json'
    with path.open('x',encoding='utf8',newline='') as stream:
        json.dump(report,stream,indent=2,allow_nan=False)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(path),candidate=report['candidate'],writes=len(schedule),events=len(old_events_payload))))


if __name__ == '__main__':
    main()
