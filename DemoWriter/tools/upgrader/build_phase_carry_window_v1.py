"""Test a locomotion phase carry through a complete run-to-jump window."""

import argparse
from collections import Counter, defaultdict
import csv
import json
import mmap
from pathlib import Path
import subprocess

from .animtask_context_codec_2000943_v1 import decode, encode_fields
from .apply_bounded_timing_timeline_v1 import check_envelope
from .audit_body_aim_wire_bits_v1 import digest_lines
from .audit_locomotion_bank_transitions_v1 import ROLES, SAMPLES
from .build_r22_braking_probes_v1 import MAP_SHA256, WRITER_SHA256
from .build_r22_running_phase_carry_probe_v1 import read_recipe
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows, wire
from .numeric_report_io_v1 import document
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


def ordered_repair_checkpoints(demo, first, last):
    """Find checkpoint ticks with a unique ordinary packet immediately before the snapshot."""
    occurrences = defaultdict(list)
    with Path(demo).open('rb') as file, mmap.mmap(file.fileno(),0,access=mmap.ACCESS_READ) as data:
        for ordinal, (_, command, tick, *_) in enumerate(wire.frames(data)):
            kind = command & ~64
            if first <= tick <= last and kind in (6, 7, 13):
                occurrences[tick].append((ordinal, kind))
    checkpoints = []
    for tick, frames in occurrences.items():
        if all(kind != 13 for _, kind in frames):
            continue
        io.require([kind for _, kind in frames] == [7, 13] and frames[0][0] + 1 == frames[1][0],
                   f'Expected one ordinary packet followed by one checkpoint at {tick}')
        checkpoints.append(tick)
    return sorted(checkpoints)


def verify_resident(tools, demo, targets, class_id, query, *, checkpoint_ticks=()):
    queries = [dict(tick=r['tick'], entity_id=r['pawn'], class_id=class_id, serial=r['serial'],
                    field_paths=[[9,35],[9,34],[9,33],[9,32,r['slot'],0]] +
                                [[9,33,index] for index in range(len(r['payload']))]) for r in targets]
    request = dict(queries=queries)
    if query.exists():
        io.require(io.document(query)[1] == request, 'Existing resident query differs')
    else:
        with query.open('x', encoding='utf8') as stream:
            json.dump(request, stream)
    raw = subprocess.check_output([str(tools.tool('audit-entity-fields')), str(demo), str(query)], timeout=180)
    io.require(len(raw) < 32*1024**2, 'Bounded typed recipe audit required')
    actual, occurrences = {}, Counter()
    for row in json.loads(raw):
        key = (row['tick'], row['entity_id'], row['class_id'], row['serial'], tuple(row['field_path']))
        value = row['value']
        io.require(key not in actual or actual[key] == value, 'Conflicting resident field values')
        actual[key] = value
        occurrences[key] += 1
    expected = {}
    for row in targets:
        key = row['tick'], row['pawn'], class_id, row['serial']
        expected[key+((9,35),)] = 'I32(2)'
        expected[key+((9,34),)] = f"U32({row['slot']})"
        expected[key+((9,33),)] = f"U32({len(row['payload'])})"
        expected[key+((9,32,row['slot'],0),)] = f"Binary({list(row['topology'])})"
        expected.update({key+((9,33,i),):f'U32({value})' for i,value in enumerate(row['payload'])})
    mismatch = next((key for key,value in expected.items() if actual.get(key) != value), None)
    io.require(mismatch is None and actual.keys() == expected.keys(),
               f'Resident topology, version, slot or body differs at {mismatch}')
    if checkpoint_ticks:
        io.require(all(count == (2 if key[0] in checkpoint_ticks else 1)
                       for key, count in occurrences.items()),
                   'Every checkpoint field must match in both ordered snapshots')
        return dict(fields=len(actual), query=io.pin(query), observations=sum(occurrences.values()),
                    checkpoint_fields=sum(key[0] in checkpoint_ticks for key in actual))
    return dict(fields=len(actual), query=io.pin(query))


def changed_frames(parent, candidate):
    with (Path(parent).open('rb') as a, Path(candidate).open('rb') as b,
          mmap.mmap(a.fileno(),0,access=mmap.ACCESS_READ) as left,
          mmap.mmap(b.fileno(),0,access=mmap.ACCESS_READ) as right):
        return [(x[1]&~64,x[2]) for x,y in zip(wire.frames(left),wire.frames(right),strict=True)
                if x[4] != y[4]]


def complementary_fields(reader, demo, pawn, first, last, *, include_pool=False):
    raw = subprocess.check_output([str(reader),'fields','--entity=-1','--from',str(first),'--to',
                                   str(last),'--raw',str(demo)], timeout=240, encoding='utf8')
    io.require(len(raw) < 32*1024**2, 'Bounded changed-window field export required')
    return digest_lines(raw.splitlines(),targets=[(pawn,first,last)],include_pool=include_pool)


def audit_window(tools, parent, candidate, before, after, class_id, pawn, first, stop, out,
                 *, verify_restoration=False, checkpoint_ticks=()):
    resident = {
        'base': verify_resident(tools, parent, before, class_id, out/'phase-base-readback.json',
                                checkpoint_ticks=checkpoint_ticks),
        'edited': verify_resident(tools, candidate, after, class_id, out/'phase-edited-readback.json',
                                  checkpoint_ticks=checkpoint_ticks),
    }
    changed, frame_count = check_envelope(parent,candidate,first)
    expected_frames = [(kind,t) for t in range(first,stop)
                       for kind in ((7,13) if t in checkpoint_ticks else (7,))]
    actual_frames = changed_frames(parent, candidate)
    restore_frames = {(7,stop), (13,stop)} if stop in checkpoint_ticks else {(7,stop)}
    ordinary_changes = [frame for frame in actual_frames if not verify_restoration or frame not in restore_frames]
    io.require(changed == len(actual_frames) and ordinary_changes == expected_frames and
               len(set(actual_frames)) == len(actual_frames),
               'Only the exact intended packet frames may change')
    last = stop if verify_restoration else stop-1
    reader = tools.tool('demo-writer')
    complement = {role: complementary_fields(reader, demo, pawn, first, last)
                  for role, demo in (('base',parent),('edited',candidate))}
    io.require(complement['base']==complement['edited'], 'Non-target fields or wire bits changed inside the window')
    original_events = event_rows(parent)
    io.require(event_rows(candidate)==original_events, 'All game events must match')
    for command, options in (('verify',[]),('roundtrip',['--limit','100000000','--include-full-packets'])):
        result = subprocess.run([str(reader),command,*options,str(candidate)],capture_output=True,timeout=360)
        (out/(command+'.log')).write_bytes(result.stdout+result.stderr)
        result.check_returncode()
    return dict(all_target_bytes_slots_topologies_resident_verified=True, resident=resident,
                events_preserved=len(original_events), changed_packet_kinds=dict(Counter(k for k, _ in actual_frames)),
                frame_count=frame_count,
                untouched_frames_byte_exact=True, non_entity_messages_equal=True,
                unchanged_fields_and_wire_bits_in_changed_frames=complement['base'])


def locomotion_fields(recipe, clips, bank):
    matches = [ROLES.fullmatch(clips.get(index, '')) for index in SAMPLES]
    io.require(all(matches) and all(m[2] == bank for m in matches),
               'Three supported same-bank locomotion samplers required')
    fields = [recipe[3][f'task{i}.sample.normalized_time_raw16'] for i in SAMPLES]
    io.require(len({f['raw'] for f in fields}) == 1 and all(f['width'] == 16 for f in fields),
               'One observed 16-bit locomotion phase required')
    return fields, [m[1] for m in matches]


def shifted(recipe, fields, offset, context):
    topology, payload, stream, _ = recipe
    io.require(encode_fields(stream) == payload, 'Exact source payload round trip required')
    edits, mask = [], 0
    for field in fields:
        new = (field['raw'] + offset) % 65536
        edits.append(dict(field, after=new))
        mask |= 65535 << field['offset']
        field['raw'] = new
    output = encode_fields(stream)
    delta = int.from_bytes(payload, 'little') ^ int.from_bytes(output, 'little')
    io.require(len(output) == len(payload) and delta and not (delta & ~mask)
               and decode(topology, output, context)['payload'] == stream,
               'Only the selected phase bits may change')
    return output, edits


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('demo', 'writer', 'source-witness', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    for name in ('pawn', 'first', 'takeoff', 'stop'):
        parser.add_argument('--'+name, type=int, required=True)
    parser.add_argument('--audit-existing', action='store_true', help='Verify an existing exact-schedule output')
    args = parser.parse_args(argv)
    first, takeoff, stop = args.first, args.takeoff, args.stop
    io.require(3 <= first < takeoff < stop < first+128 and 0 < args.pawn < 16384,
               'One bounded locomotion-to-jump window required')
    if args.audit_existing:
        io.ordinary_path(args.out, (io.SCRATCH,))
        io.require(not (args.out/'result.json').exists(), 'Existing candidate must be awaiting its first receipt')
    else:
        fresh_directory(args.out)
    parent, writer = pin_demo(args.demo), io.pin(args.writer)
    map_ref, map_doc = io.document(DEFAULT_PROFILE)
    witness_ref, witness = document(args.source_witness)
    io.require(witness['schema'] == 'locomotion-source-edge-witness.2000948.v1'
               and witness['demo'] == parent and pin_demo(witness['source']['path']) == witness['source']
               and (writer['sha256'], map_ref['sha256']) == (WRITER_SHA256, MAP_SHA256),
               'Exact paired source and reviewed tools required')
    edge, = [row for row in witness['rows'] if (row['pawn'], row['tick']) == (args.pawn, first)]
    io.require(edge['version'] == [2, 2] and edge['all_grounded'] and edge['held_stable']
               and max(abs(v-200) for v in edge['speed_64hz']) <= .1,
               'Exact source-side steady 200-unit run required at the cutover')
    previous_bank, new_bank = edge['banks']
    weapon = edge['source_active_weapon']
    mapping, tools = ResourceIndexMap(map_doc), Toolset()
    context = dict(mapping.context(2), recipe_version=2)
    classes, _ = class_and_packet_index(args.demo)
    source_pose = args.out/'temporary-pose.csv'
    if args.audit_existing:
        io.ordinary_path(source_pose, (args.out,))
    else:
        args.out.mkdir()
        subprocess.run(
            [str(tools.tool('demo-writer')), 'pose', parent['path'], '--entity', str(args.pawn),
             '--from', str(first-2), '--to', str(stop), '--output', str(source_pose)],
            check=True, capture_output=True, timeout=240,
        )
    with source_pose.open(newline='', encoding='utf8') as stream:
        rows = list(csv.DictReader(stream))
    io.require([int(r['tick']) for r in rows] == list(range(first-2, stop+1))
               and all(r['life_state'] == '0' and int(r['active_weapon_handle']) == weapon
                       and bool(int(r['flags']) & 1) == (int(r['tick']) < takeoff) for r in rows),
               'Dense held state and expected takeoff boundary required')
    recipes = [read_recipe(row, mapping) for row in rows]
    _, final_clips = recipes[-1]
    io.require(not any(ROLES.fullmatch(v) for v in final_clips.values())
               and any(v.startswith('jump_') for v in final_clips.values()),
               'A jump recipe with no remaining locomotion samplers must terminate the carry')
    decoded = [locomotion_fields(recipe, clips, previous_bank if index < 2 else new_bank)
               for index, (recipe, clips) in enumerate(recipes[:-1])]
    phases = [fields[0]['raw'] for fields, _ in decoded]
    io.require(decoded[1][1] == decoded[2][1] == edge['directions'], 'Same direction roles at the edge required')
    stride = (phases[1] - phases[0]) % 65536
    io.require(0 < stride < 2048 and abs(phases[2]-stride) <= 2
               and all(0 < (b-a) % 65536 < 2048 for a, b in zip(phases[2:], phases[3:])),
               'One restart and steady forward sampler-clock updates required')
    offset = (phases[1] + stride - phases[2]) % 65536
    originals, targets, writes, changes = [], [], [], []
    class_id = classes['CCSPlayerPawn']
    serial = edge['serial']
    for tick, row, (recipe, _), (fields, _) in zip(
            range(first, stop), rows[2:-1], recipes[2:-1], decoded[2:], strict=True):
        topology, original, _, _ = recipe
        output, edits = shifted(recipe, fields, offset, context)
        cell = dict(tick=tick, pawn=args.pawn, serial=serial, slot=int(row['slot']), topology=topology)
        originals.append(dict(cell,payload=original))
        targets.append(dict(cell,payload=output))
        changes.append(dict(tick=tick, edits=edits))
        writes.extend(dict(tick=tick, entity_index=args.pawn, class_id=class_id, serial=serial,
                           field_path=[9,33,i], value=dict(type='u32', value=value))
                      for i,value in enumerate(output) if value != original[i])
    schedule = args.out/'schedule.json'
    candidate = args.out/'candidate.dem'
    if args.audit_existing:
        io.require(io.document(schedule)[1] == dict(writes=writes), 'Existing schedule differs from exact phase edit')
    else:
        schedule.write_text(json.dumps(dict(writes=writes), indent=2)+'\n', encoding='utf8')
        applied = subprocess.run([writer['path'], '--replace-existing-delta-writes', '--allow-create-writes',
                                  parent['path'], str(schedule), str(candidate)],
                                 capture_output=True, timeout=360)
        (args.out/'writer.log').write_bytes(applied.stdout+applied.stderr)
        applied.check_returncode()
    candidate_ref = pin_demo(candidate)
    checks = audit_window(tools,args.demo,candidate,originals,targets,class_id,args.pawn,first,stop,args.out)
    tools.check_unchanged()
    io.require(pin_demo(args.demo) == parent and pin_demo(candidate) == candidate_ref
               and pin_demo(witness['source']['path']) == witness['source']
               and io.pin(args.source_witness) == witness_ref and io.pin(args.writer) == writer
               and io.pin(DEFAULT_PROFILE) == map_ref, 'Phase diagnostic inputs changed')
    result = dict(schema='locomotion-phase-carry-window.v1', producer=io.pin(__file__),
                  original=witness['source'], parent=parent, candidate=candidate_ref, source_witness=witness_ref,
                  pawn=args.pawn, serial=serial, weapon=weapon, first=first, takeoff=takeoff, stop=stop,
                  phase_offset=offset, phase_stride=stride, changed_publications=changes,
                  writer=writer, resource_map=map_ref, schedule=io.pin(schedule), checks=checks,
                  diagnostic_only=True)
    with (args.out/'result.json').open('x', encoding='utf8', newline='\n') as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(io.pin(args.out/'result.json'), flush=True)


if __name__ == '__main__':
    main()
