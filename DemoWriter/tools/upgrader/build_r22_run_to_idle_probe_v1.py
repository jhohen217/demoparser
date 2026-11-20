"""Hold one r22 run blend across the next recipe publication for a causal test."""

import argparse
import csv
import json
from pathlib import Path
import subprocess

from .animtask_context_codec_2000943_v1 import decode, encode_fields
from .audit_body_aim_candidate_v1 import audit
from .audit_external_player_state_v1 import class_id
from .build_r22_braking_probes_v1 import MAP_SHA256, PAWN, SERIAL, SOURCE_SHA256, WRITER_SHA256
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


PREVIOUS = 455
LABEL = 456
SAMPLE_TASKS = (0, 1, 3)
BLEND_TASKS = (2, 4)


def read_recipe(row, mapping, expected_clips, expected_phase, expected_weights, clock):
    topology = bytes.fromhex(row['topology_hex'])
    payload = bytes(int(row[f'b{i}']) for i in range(int(row['payload_len'])))
    context = dict(mapping.context(2), recipe_version=2)
    recipe = decode(topology, payload, context)
    fields = {field['name']: field for field in recipe['payload']['fields']}
    io.require(encode_fields(recipe['topology']) == topology and encode_fields(recipe['payload']) == payload
               and fields['header']['raw'] == clock, 'Exact clock and full original recipe round trip required')
    tasks = recipe['tasks']
    for index, clip in zip(SAMPLE_TASKS, expected_clips, strict=True):
        prefix = f'task{index}.sample.'
        resource = mapping.resource_name(fields[prefix + 'resource_index']['raw'], 2)
        io.require(tasks[index]['type_id'] == 1 and Path(resource).name == clip + '.vnmclip_c'
                   and fields[prefix + 'normalized_time_raw16']['raw'] == expected_phase,
                   'Expected locomotion resource and phase required')
    for index, parents, weight in zip(BLEND_TASKS, ([0, 1], [2, 3]), expected_weights, strict=True):
        prefix = f'task{index}.blend.'
        io.require(tasks[index]['type_id'] == 7 and tasks[index]['dependencies'] == parents
                   and fields[prefix + 'has_mask']['raw'] == 0 and fields[prefix + 'weight_raw8']['raw'] == weight,
                   'Expected unmasked locomotion blend required')
    return topology, payload, recipe['payload'], fields


def hold_locomotion(previous, current, mapping):
    prior_topology, _, _, prior_fields = read_recipe(
        previous, mapping, ('run_se_knife', 'run_s_knife', 'walk_s_knife'), 29238, (140, 25), 137122)
    topology, payload, stream, fields = read_recipe(
        current, mapping, ('idle_knife', 'walk_se_knife', 'walk_s_knife'), 30262, (137, 164), 137123)
    io.require(prior_topology == topology and previous['slot'] == current['slot'] == '4',
               'The same topology and active slot must cover the transition')
    movable = [f'task{index}.sample.resource_index' for index in SAMPLE_TASKS]
    movable += [f'task{index}.blend.weight_raw8' for index in BLEND_TASKS]
    changes = []
    mask = 0
    for name in movable:
        field = fields[name]
        earlier = prior_fields[name]['raw']
        if earlier != field['raw']:
            changes.append(dict(field, after=earlier))
            mask |= ((1 << field['width']) - 1) << field['offset']
            field['raw'] = earlier
    edited = encode_fields(stream)
    delta = int.from_bytes(edited, 'little') ^ int.from_bytes(payload, 'little')
    context = dict(mapping.context(2), recipe_version=2)
    io.require(len(changes) == 4 and len(edited) == len(payload) and delta and not (delta & ~mask)
               and decode(topology, edited, context)['payload'] == stream,
               'Exactly the two switched clips and two locomotion weights may change')
    return topology, payload, edited, changes


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('demo', 'writer', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    source = pin_demo(args.demo)
    writer = io.pin(args.writer)
    map_ref, map_doc = io.document(DEFAULT_PROFILE)
    io.require((source['sha256'], writer['sha256'], map_ref['sha256']) ==
               (SOURCE_SHA256, WRITER_SHA256, MAP_SHA256), 'Exact r22 probe inputs required')
    mapping = ResourceIndexMap(map_doc)
    tools = Toolset()
    pawn_class = class_id(args.demo.read_bytes(), 'CCSPlayerPawn')
    args.out.mkdir()
    export = args.out / 'temporary-pose.csv'
    subprocess.run([str(tools.tool('demo-writer')), 'pose', source['path'], '--entity', str(PAWN),
                    '--from', str(PREVIOUS), '--to', str(LABEL), '--output', str(export)],
                   check=True, capture_output=True, timeout=180)
    with export.open(newline='', encoding='utf8') as stream:
        rows = list(csv.DictReader(stream))
    io.require([int(row['tick']) for row in rows] == [PREVIOUS, LABEL]
               and all(row['life_state'] == '0' and row['active_weapon_handle'] == '3736465' for row in rows),
               'Both living AK publications required')
    topology, original, edited, changes = hold_locomotion(*rows, mapping)
    writes = [dict(tick=LABEL, entity_index=PAWN, class_id=pawn_class, serial=SERIAL,
                   field_path=[9, 33, index], value=dict(type='u32', value=value))
              for index, value in enumerate(edited) if value != original[index]]
    schedule = args.out / 'schedule.json'
    schedule.write_text(json.dumps(dict(writes=writes), indent=2) + '\n', encoding='utf8')
    candidate = args.out / 'candidate.dem'
    run = subprocess.run([writer['path'], '--replace-existing-delta-writes', '--allow-create-writes',
                          source['path'], str(schedule), str(candidate)],
                         capture_output=True, text=True, timeout=180)
    (args.out / 'scheduler.log').write_text(run.stdout + run.stderr, encoding='utf8')
    run.check_returncode()
    expected = [dict(tick=LABEL, pawn=PAWN, serial=SERIAL, slot=4, topology=topology, payload=edited)]
    checks = audit(tools, args.demo, candidate, expected, class_id=pawn_class, target_version=2,
                   scopes=[(PAWN, LABEL, LABEL)], last_tick=6570, out=args.out)
    tools.check_unchanged()
    io.require(pin_demo(args.demo) == source and io.pin(args.writer) == writer
               and io.pin(DEFAULT_PROFILE) == map_ref, 'Probe input changed')
    result = dict(schema='r22-run-to-idle-probe.v1', producer=io.pin(__file__), source=source,
                  candidate=pin_demo(candidate), writer=writer, resource_map=map_ref, toolset=tools.receipt(),
                  pawn=PAWN, serial=SERIAL, previous_label=PREVIOUS, changed_label=LABEL,
                  phase_before=30262, phase_after=30262, header=137123, change_fields=changes,
                  schedule=io.pin(schedule), checks=checks, temporary_pose=io.pin(export),
                  diagnostic_only=True)
    report = args.out / 'result.json'
    report.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n', encoding='utf8')
    print(json.dumps(dict(report=io.pin(report), candidate=result['candidate'])))


if __name__ == '__main__':
    main()
