"""Carry the r22 AWP locomotion phase until the following jump fully takes over."""

import argparse
import csv
import json
from pathlib import Path
import subprocess

from .animtask_context_codec_2000943_v1 import decode
from .audit_body_aim_candidate_v1 import audit
from .audit_external_player_state_v1 import class_id
from .audit_locomotion_bank_transitions_v1 import ROLES, SAMPLES, payload_bytes
from .build_r22_braking_probes_v1 import MAP_SHA256, SOURCE_SHA256, WRITER_SHA256
from .build_r22_tec9_phase_bank_probes_v1 import edit_recipe
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


PAWN, SERIAL, AWP = 143, 847, 14107372
FIRST, TAKEOFF, STOP = 3956, 3962, 3968
DIRECTIONS = ['run_ne', 'walk_ne', 'walk_n']
SOURCE_WITNESS = '2B9535BBA43B56100202DAC2E3B594AAA3D7CD06ADB88A644AFED47A3DFD6EA6'


def read_recipe(row, mapping):
    topology, payload = bytes.fromhex(row['topology_hex']), payload_bytes(row)
    recipe = decode(topology, payload, dict(mapping.context(2), recipe_version=2))
    stream = recipe['payload']
    fields = {field['name']: field for field in stream['fields']}
    clips = {}
    for task in recipe['tasks']:
        if task['type_id'] != 1:
            continue
        index = task['index']
        key = f'task{index}.sample.resource_index'
        clips[index] = Path(mapping.resource_name(fields[key]['raw'], 2)).stem
    return (topology, payload, stream, fields), clips


def common_phase(parsed, clips, bank):
    roles = [ROLES.fullmatch(clips.get(index, '')) for index in SAMPLES]
    io.require(all(roles) and [match.groups() for match in roles] == [(name,bank) for name in DIRECTIONS],
               'Three exact directional locomotion samplers required')
    fields = parsed[3]
    phases = {fields[f'task{i}.sample.normalized_time_raw16']['raw'] for i in SAMPLES}
    io.require(len(phases) == 1, 'Single shared locomotion phase required')
    return next(iter(phases))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('demo', 'writer', 'source-witness', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    source, writer = pin_demo(args.demo), io.pin(args.writer)
    map_ref, map_doc = io.document(DEFAULT_PROFILE)
    witness_ref, witness = io.document(args.source_witness)
    io.require((source['sha256'], writer['sha256'], map_ref['sha256'], witness_ref['sha256']) ==
               (SOURCE_SHA256, WRITER_SHA256, MAP_SHA256, SOURCE_WITNESS)
               and witness['demo'] == source, 'Exact r22 steady-run diagnostic inputs required')
    edge, = (row for row in witness['rows'] if row['pawn'] == PAWN and row['tick'] == FIRST)
    io.require(edge['all_grounded'] and edge['held_stable'] and edge['source_active_weapon'] == AWP
               and edge['banks'] == ['pistol','rifle'] and max(abs(speed-200) for speed in edge['speed_64hz']) < .05,
               'Original grounded steady motion required at the bank change')
    mapping, tools = ResourceIndexMap(map_doc), Toolset()
    args.out.mkdir()
    reader = tools.tool('demo-writer')
    export = args.out/'temporary-pose.csv'
    subprocess.run([str(reader), 'pose', source['path'], '--entity', str(PAWN), '--from', str(FIRST-2),
                    '--to', str(STOP), '--output', str(export)], check=True, capture_output=True, timeout=180)
    with export.open(newline='', encoding='utf8') as stream:
        rows = list(csv.DictReader(stream))
    io.require([int(row['tick']) for row in rows] == list(range(FIRST-2,STOP+1))
               and all(row['life_state'] == '0' and int(row['active_weapon_handle']) == AWP
                       and bool(int(row['flags']) & 1) == (int(row['tick']) < TAKEOFF) for row in rows),
               'Same AWP across the exact grounded-to-airborne timeline required')
    recipes = [read_recipe(row, mapping) for row in rows]
    _, stop_clips = recipes[-1]
    io.require(not any(ROLES.fullmatch(clip) for clip in stop_clips.values())
               and any(clip.startswith('jump_') for clip in stop_clips.values()),
               'The terminating jump publication must have no remaining locomotion sample')
    phases = [common_phase(*recipe, 'pistol' if int(row['tick']) < FIRST else 'rifle')
              for recipe,row in zip(recipes[:-1],rows[:-1],strict=True)]
    strides = [b-a for a,b in zip(phases,phases[1:])]
    io.require(strides[0] == 1268 and phases[2] == 1268
               and all(abs(value-1268) <= 1 for value in strides[2:]),
               'One reset and unchanged measured locomotion rate required')
    offset = phases[1] + strides[0] - phases[2]
    targets, writes, changes = [], [], []
    pawn_class = class_id(args.demo.read_bytes(), 'CCSPlayerPawn')
    for row,(recipe,_) in zip(rows[2:-1],recipes[2:-1],strict=True):
        tick = int(row['tick'])
        topology, original, _, fields = recipe
        edited, changed = edit_recipe(recipe, fields, offset, 'phase', mapping)
        targets.append(dict(tick=tick,pawn=PAWN,serial=SERIAL,slot=int(row['slot']),topology=topology,payload=edited))
        changes.append(dict(tick=tick, fields=changed))
        writes.extend(dict(tick=tick, entity_index=PAWN, class_id=pawn_class, serial=SERIAL,
                           field_path=[9,33,i], value=dict(type='u32',value=value))
                      for i,value in enumerate(edited) if value != original[i])
    schedule = args.out/'schedule.json'
    schedule.write_text(json.dumps(dict(writes=writes),indent=2)+'\n',encoding='utf8')
    candidate = args.out/'candidate.dem'
    run = subprocess.run([writer['path'], '--replace-existing-delta-writes', '--allow-create-writes',
                          source['path'], str(schedule), str(candidate)], capture_output=True, text=True, timeout=180)
    (args.out/'scheduler.log').write_text(run.stdout+run.stderr,encoding='utf8')
    run.check_returncode()
    checks = audit(tools,args.demo,candidate,targets,class_id=pawn_class,target_version=2,
                   scopes=[(PAWN,FIRST,STOP-1)],last_tick=6570,out=args.out)
    io.require(checks['changed_packet_kinds'] == {7:STOP-FIRST}, 'Exact delta extent required')
    tools.check_unchanged()
    io.require(pin_demo(args.demo) == source and io.pin(args.writer) == writer
               and io.pin(args.source_witness) == witness_ref and io.pin(DEFAULT_PROFILE) == map_ref,
               'Pinned phase diagnostic input changed')
    result = dict(schema='r22-steady-run-phase-carry-probe.v1', producer=io.pin(__file__), source=source,
                  candidate=pin_demo(candidate), source_witness=witness_ref, first=FIRST, takeoff=TAKEOFF,
                  stop=STOP, phase_offset=offset, pawn=PAWN, warmup=FIRST-11, phase_stride=strides[0],
                  changes=changes, schedule=io.pin(schedule), resources=map_ref, writer=writer,
                  temporary_pose=io.pin(export), checks=checks, diagnostic_only=True)
    dest = args.out/'result.json'
    dest.write_text(json.dumps(result,indent=2,allow_nan=False)+'\n',encoding='utf8')
    print(io.pin(dest))


if __name__ == '__main__':
    main()
