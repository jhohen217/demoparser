"""Select genuine AWP braking windows using recorded motion and view."""

import argparse
import csv
import json
import math
from pathlib import Path
import subprocess

from .animtask_context_codec_2000943_v1 import decode, encode_fields
from .audit_locomotion_bank_transitions_v1 import payload_bytes
from .audit_running_pose_v1 import packet_server_clock
from .build_full_living_body_aim_pilot_v1 import wire
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939.readonly_pose_2000948_v1 import CLIENT_SHA
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .numeric_report_io_v1 import document
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


LIMITS = dict(location_x=1, location_y=12, location_z=1, incoming_velocity=35, outgoing_velocity=25,
              body_yaw=4, eye_yaw=1, eye_pitch=1)
VERSION = 65539


def angle_error(a, b):
    return abs((a - b + 180) % 360 - 180)


def position(row, anchor):
    local = [float(row[f'body_{axis}']) for axis in 'xyz']
    return [p + 512 * round((a - p) / 512) for p, a in zip(local, anchor, strict=True)]


def recipe(row, context, mapping):
    topology, payload = bytes.fromhex(row['topology_hex']), payload_bytes(row)
    decoded = decode(topology, payload, context)
    io.require(encode_fields(decoded['topology']) == topology and encode_fields(decoded['payload']) == payload,
               'Round-tripping published stock recipe required')
    fields = {field['name']: field['raw'] for field in decoded['payload']['fields']}
    samplers = []
    for task in decoded['tasks']:
        index = task['index']
        if task['type_id'] == 1:
            prefix = f'task{index}.sample.'
            samplers.append(dict(task=index, resource=mapping.resource_name(fields[prefix + 'resource_index'], VERSION),
                                 phase=fields[prefix + 'normalized_time_raw16']))
    blends = {key: value for key, value in fields.items() if '.blend.weight_raw8' in key}
    return dict(topology=row['topology_hex'], samplers=samplers, blends=blends)


def assess(case, rows, clock, target, context, mapping):
    if case.get('refusal'):
        return dict(case=case['case'], refusal=case['refusal'], cuts=[])
    settled, stop = case['settled'], case['finish_clock']
    begin = settled['tick']
    root = target['root']
    first = rows[clock[begin]]
    io.require(math.dist(position(first, settled['root'])[:2], settled['root'][:2]) < .01,
               'Current packet XY must rebase to the observed route start')
    points = {}
    for server in range(begin, stop + 1):
        row = rows.get(clock.get(server))
        if (row and row['life_state'] == '0' and int(row['flags'] or 0) & 1 and
                row['duck_amount'] == '0.000' and row['walking'] in ('0', '') and
                row['active_weapon_handle'] == str(settled['handle'])):
            points[server] = position(row, root)
    cuts = []
    for t in range(begin + 2, stop - 1):
        ticks = range(t - 2, t + 3)
        if any(tick not in points for tick in ticks):
            continue
        first, before, after, next_row, end = (points[tick] for tick in ticks)
        incoming = [(b - a) * 64 for a, b in zip(first[:2], before[:2])]
        outgoing = [(b - a) * 64 for a, b in zip(before[:2], after[:2])]
        if incoming[0] < 120 or outgoing[0] > .45 * incoming[0] or abs(after[0] - root[0]) > 3:
            continue
        if max(abs(p[0] - after[0]) for p in (next_row, end)) > .05:
            continue
        left, right = (rows[clock[server]] for server in (t - 1, t))
        errors = {f'location_{axis}': abs(after[i] - root[i]) for i, axis in enumerate('xyz')}
        errors.update(incoming_velocity=math.dist(incoming, target['pre_velocity']),
                      outgoing_velocity=math.dist(outgoing, target['post_velocity']),
                      body_yaw=max(angle_error(float(row['body_yaw']), target['body_yaw']) for row in (left, right)),
                      eye_yaw=max(angle_error(float(row['eye_yaw']), target['eye'][1]) for row in (left, right)),
                      eye_pitch=max(angle_error(float(row['eye_pitch']), target['eye'][0]) for row in (left, right)))
        failures = [name for name, limit in LIMITS.items() if errors[name] > limit]
        response = []
        for server in range(t - 3, t + 7):
            if server in points and server - 1 in points:
                velocity = [(b - a) * 64 for a, b in zip(points[server - 1][:2], points[server][:2])]
                response.append(dict(offset=server - t, label=clock[server], position=points[server],
                                     velocity_xy=velocity, recipe=recipe(rows[clock[server]], context, mapping)))
        cuts.append(dict(label=clock[t], server_tick=t, previous_label=clock[t-1], position=after,
                         incoming=incoming, outgoing=outgoing, errors=errors, outside_limits=failures,
                         walking_fields=[row['walking'] or None for row in (left, right)],
                         matched=not failures, before=recipe(left, context, mapping),
                         after=recipe(right, context, mapping), response=response))
    return dict(case=case['case'], cuts=cuts)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--control', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    fresh_directory(args.out)
    control_ref, control = document(args.control)
    demo = pin_demo(control['recorded_demo']['path'])
    target = control['awp_braking_target']
    io.require(control['schema'] == 'native-weapon-idle-control.2000948.v1' and
               control['state'] == 'observations_collected' and control['owned_process_closed'] and
               control['runtime_unchanged'] and control['sources_unchanged'] and
               control['process_exit_code'] == control['frames_saved'] == 0 and
               not control['dll_injection'] and control['process_memory_writes'] == 0 and
               control['recording_kind'] == 'sourcetv' and control['modules']['client.dll']['sha256'] == CLIENT_SHA and
               control['requested_weapons'] == ['awp'] and demo == control['recorded_demo'] and
               io.pin(target['trace']['path']) == target['trace'], 'Closed exact-build stock AWP recording required')
    data = Path(demo['path']).read_bytes()
    labels = {f[2] for f in wire.frames(data) if f[1] & ~64 in (7, 13) and f[2] > 0}
    io.require(labels and max(labels) <= 8192 and 1 <= len(control['awp_braking_cases']) <= 16,
               'Bounded AWP control recording required')
    clock = packet_server_clock(data, labels)
    resources, resource_map = io.document(DEFAULT_PROFILE)
    mapping, tools = ResourceIndexMap(resource_map), Toolset()
    samples = control['samples']
    io.require(samples and all(sample['graph_fields']['m_nSerializePoseRecipeVersionAG2'] == VERSION
                               for sample in samples), 'Native version-65539 control witness required')
    rig_matched = ('bone_order_sha256' in target and
                   all(sample['pawn']['model_name'] == target['pawn_model'] and
                       sample['pawn']['bone_order_sha256'] == target['bone_order_sha256'] for sample in samples))
    args.out.mkdir()
    export = args.out / 'temporary-pose.csv'
    command = [str(tools.tool('demo-writer')), 'pose', demo['path'], '--entity',
               str(control['local_player']['pawn_index']), '--from', '1', '--to', str(max(labels)),
               '--output', str(export)]
    subprocess.run(command, check=True, capture_output=True, timeout=90)
    with export.open(newline='', encoding='utf8') as f:
        rows = {int(row['tick']): row for row in csv.DictReader(f)}
    context = dict(mapping.context(VERSION), recipe_version=VERSION)
    cases = [assess(case, rows, clock, target, context, mapping) for case in control['awp_braking_cases']]
    matches = [cut['label'] for case in cases for cut in case['cuts'] if cut['matched']]
    io.require(pin_demo(demo['path']) == demo and io.pin(args.control) == control_ref and
               io.pin(DEFAULT_PROFILE) == resources, 'Stock recording inputs changed')
    tools.check_unchanged()
    report = dict(schema='stock-awp-braking-selection.2000948.v1', producer=io.pin(__file__),
                  control=control_ref, demo=demo, target=target, resources=resources, tools=tools.receipt(),
                  temporary_pose=io.pin(export), pose_command=command, limits=LIMITS, cases=cases, matched_labels=matches,
                  same_pawn_rig=rig_matched, original_collision_cause_qualified=False, native_pose_qualified=False)
    out = args.out / 'result.json'
    with out.open('x', encoding='utf8') as f:
        json.dump(report, f, indent=2, allow_nan=False)
        f.write('\n')
    print(json.dumps(dict(report=io.pin(out), cases=len(cases), matches=matches,
                          detected_cuts=sum(len(case['cuts']) for case in cases))))


if __name__ == '__main__':
    main()
