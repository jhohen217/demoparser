"""Isolate the extra ground-to-idle fade during a source-verified AWP takeoff."""

import argparse
import csv
import json
from pathlib import Path
import subprocess

from .animtask_context_codec_2000943_v1 import decode
from .build_phase_carry_window_v1 import audit_window, locomotion_fields
from .build_r22_braking_probes_v1 import MAP_SHA256, WRITER_SHA256
from .build_r22_jump_handoff_probes_v1 import edit
from .build_r22_running_phase_carry_probe_v1 import read_recipe
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .numeric_report_io_v1 import document
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


JUMP_WEIGHTS = (40, 80, 120, 159, 199, 239)


def jump_idle_field(tasks, clips, fields, step):
    """Find the inner ground-side fade while preserving the outer jump mix."""
    io.require(0 <= step < len(JUMP_WEIGHTS), 'Takeoff blend step is out of range')
    io.require(clips.get(5) == 'idle_rifle' and tasks[6]['type_id'] == 7
               and tasks[6]['dependencies'] == [4, 5], 'Expected locomotion-to-idle blend')

    def jump_clips(index):
        task = tasks[index]
        if task['type_id'] == 1:
            return [clips.get(index, '')]
        if task['type_id'] != 7:
            return []
        a, b = (jump_clips(dependency) for dependency in task['dependencies'])
        return a + b if a and b else []

    outer = [task for task in tasks if task['type_id'] == 7 and task['dependencies'][0] == 6]
    io.require(len(outer) == 1, 'One outer ground-to-air blend required')
    outer = outer[0]
    jumps = jump_clips(outer['dependencies'][1])
    io.require(len(jumps) in (2, 3) and all(name.startswith('jump_') and name.endswith('_rifle')
               and not name.startswith('jump_additive_') for name in jumps),
               'Directional rifle jump subtree required')
    io.require(fields[f"task{outer['index']}.blend.weight_raw8"]['raw'] == JUMP_WEIGHTS[step],
               'Outer jump blend differs from reviewed fade')
    field = fields['task6.blend.weight_raw8']
    io.require(field['width'] == 8 and field['raw'] == 20 * (step+1),
               'Inner idle blend differs from reviewed fade')
    return field


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('carry', 'held', 'writer', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    carry_ref, carry = io.document(args.carry)
    held_ref, held = document(args.held)
    writer = io.pin(args.writer)
    map_ref, map_doc = io.document(DEFAULT_PROFILE)
    parent = pin_demo(carry['candidate']['path'])
    source = pin_demo(held['source']['path'])
    takeoff, stop = carry['takeoff'], carry['stop']
    pawn, serial, weapon = (carry[k] for k in ('pawn', 'serial', 'weapon'))
    wire = pawn | (serial << 14)
    head = held['head']
    io.require(carry['schema'] == 'locomotion-phase-carry-window.v1'
               and carry['checks']['events_preserved'] == 19885 and parent == carry['candidate']
               and held['schema'] == 'independent-awp-phase-held-state.2000948.v1'
               and held['exact_paired_entity_values'] and source == held['source'] == carry['original']
               and held['candidate'] == carry['parent']
               and [held['takeoff'], held['phase_stop']] == [takeoff, stop]
               and stop-takeoff == len(JUMP_WEIGHTS)
               and (head['pawn'], head['pawn_wire_handle'], head['handle'], head['expected_item'])
               == (pawn, wire, weapon, 9)
               and (writer['sha256'], map_ref['sha256']) == (WRITER_SHA256, MAP_SHA256),
               'Exact audited independent AWP phase-carry lineage required')
    fields = {row['tick']: row for row in held['fields']}
    io.require(all(fields[t]['pawn']['m_lifeState'] == 0 and fields[t]['pawn']['m_iHealth'] > 0
                   and fields[t]['pawn']['m_hActiveWeapon'] == weapon
                   and bool(fields[t]['pawn']['m_fFlags'] & 1) == (t < takeoff)
                   and fields[t]['weapon'] == dict(m_iItemDefinitionIndex=9,
                       m_nSubclassID=head['subclass'], m_hOwnerEntity=wire)
                   for t in range(takeoff-1, stop+1)), 'Source takeoff and held AWP required')
    tools, mapping = Toolset(), ResourceIndexMap(map_doc)
    context = dict(mapping.context(2), recipe_version=2)
    classes, _ = class_and_packet_index(parent['path'])
    class_id = classes['CCSPlayerPawn']
    args.out.mkdir()
    temporary = args.out/'temporary-pose.csv'
    subprocess.run(
        [str(tools.tool('demo-writer')), 'pose', parent['path'], '--entity', str(pawn),
         '--from', str(takeoff-1), '--to', str(stop), '--output', str(temporary)],
        check=True, capture_output=True, timeout=240,
    )
    with temporary.open(newline='', encoding='utf8') as stream:
        rows = list(csv.DictReader(stream))
    io.require([int(r['tick']) for r in rows] == list(range(takeoff-1, stop+1))
               and all(r['life_state'] == '0' and int(r['active_weapon_handle']) == weapon
                       and int(r['flags']) == fields[int(r['tick'])]['pawn']['m_fFlags'] for r in rows),
               'Candidate flags and active weapon must match original source')
    ground_recipe, ground_clips = read_recipe(rows[0], mapping)
    locomotion_fields(ground_recipe, ground_clips, 'rifle')
    io.require(ground_clips.get(5) == 'idle_awp' and
               decode(*ground_recipe[:2], context)['tasks'][6]['type_id'] == 8,
               'Ground recipe must enter takeoff with the weapon mask and locomotion')
    before, after, writes, changes = [], [], [], []
    for step, row in enumerate(rows[1:-1]):
        tick = takeoff+step
        recipe, clips = read_recipe(row, mapping)
        locomotion_fields(recipe, clips, 'rifle')
        topology, original, _, fields_by_name = recipe
        tasks = decode(topology, original, context)['tasks']
        field = jump_idle_field(tasks, clips, fields_by_name, step)
        payload, change = edit(recipe, field, 0, context)
        cell = dict(tick=tick, pawn=pawn, serial=serial, slot=int(row['slot']), topology=topology)
        before.append(dict(cell, payload=original))
        after.append(dict(cell, payload=payload))
        changes.append(dict(tick=tick, field=change))
        writes.extend(dict(tick=tick, entity_index=pawn, serial=serial, class_id=class_id,
                           field_path=[9,33,i], value=dict(type='u32', value=value))
                      for i, value in enumerate(payload) if value != original[i])
    _, air_clips = read_recipe(rows[-1], mapping)
    io.require(not any(name.startswith(('run_', 'walk_')) for name in air_clips.values())
               and any(name.startswith('jump_') for name in air_clips.values()),
               'Stable full-air exit required')
    schedule, candidate = args.out/'schedule.json', args.out/'candidate.dem'
    schedule.write_text(json.dumps(dict(writes=writes), indent=2)+'\n', encoding='utf8')
    result = subprocess.run([writer['path'], '--replace-existing-delta-writes', '--allow-create-writes',
                             parent['path'], str(schedule), str(candidate)],
                            capture_output=True, timeout=360)
    (args.out/'writer.log').write_bytes(result.stdout+result.stderr)
    result.check_returncode()
    candidate_ref = pin_demo(candidate)
    checks = audit_window(tools, Path(parent['path']), candidate, before, after, class_id,
                          pawn, takeoff, stop, args.out)
    tools.check_unchanged()
    io.require(checks['events_preserved'] == carry['checks']['events_preserved']
               and pin_demo(candidate) == candidate_ref and pin_demo(parent['path']) == parent
               and pin_demo(source['path']) == source and io.pin(args.held) == held_ref
               and io.pin(args.carry) == carry_ref and io.pin(args.writer) == writer
               and io.pin(DEFAULT_PROFILE) == map_ref, 'Takeoff diagnostic inputs changed')
    report = dict(schema='jump-idle-blend-probe.v1', producer=io.pin(__file__), phase_carry=carry_ref,
                  original=source, parent=parent, candidate=candidate_ref, source_held=held_ref,
                  pawn=pawn, serial=serial, weapon=weapon, takeoff=takeoff, stop=stop, changes=changes,
                  checks=checks, writer=writer, resource_map=map_ref, schedule=io.pin(schedule),
                  temporary_pose=io.pin(temporary), diagnostic_only=True)
    path = args.out/'result.json'
    with path.open('x', encoding='utf8', newline='\n') as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(io.pin(path), flush=True)


if __name__ == '__main__':
    main()
