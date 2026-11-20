"""Measure the published rifle gait clock during genuine current-build walking."""

import argparse
from collections import Counter, defaultdict
import csv
import json
import math
from pathlib import Path
from statistics import median
import subprocess

from .animtask_context_codec_2000943_v1 import decode, encode_fields
from .audit_locomotion_bank_transitions_v1 import payload_bytes
from .build_full_living_body_aim_pilot_v1 import wire
from .calibrate_stock_locomotion_rate_v1 import decoded_phase
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939.readonly_pose_2000948_v1 import CLIENT_SHA
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


SPEED_DOMAIN = (110, 114)
VERSION = 65539
AK_MODEL = 'weapons/models/ak47/weapon_rif_ak47.vmdl'


def steps(rows, handle, context, mapping):
    previous = phase = None
    accepted, excluded = [], Counter()
    for row in rows:
        tick = int(row['tick'])
        coordinates = [row[f'body_{axis}'] for axis in 'xyz']
        point = tuple(map(float, coordinates)) if row['speed'] and all(coordinates) else None
        held = row['active_weapon_handle'] == str(handle)
        walking = (row['life_state'] == '0' and held and row['walking'] == '1' and
                   row['duck_amount'] == '0.000' and bool(int(row['flags'] or 0) & 1))
        prior, previous = previous, (tick, point, walking)
        old, phase = phase, None
        if not (walking and point and prior and prior[2] and prior[1] and prior[0] + 1 == tick):
            excluded['outside_consecutive_grounded_ak_walk'] += 1
            continue
        speed = 64 * math.dist(point[:2], prior[1][:2])
        if not SPEED_DOMAIN[0] <= speed <= SPEED_DOMAIN[1] or point[2] != prior[1][2]:
            excluded['outside_level_speed_domain'] += 1
            continue
        try:
            value = decoded_phase(row, context, mapping)
        except ValueError:
            excluded['unsupported_recipe_encoding'] += 1
            continue
        if not value or not all(clip.startswith('walk_') and clip.endswith('_rifle') for clip in value['pair']):
            excluded['outside_walk_only_rifle_clips'] += 1
            continue
        topology, payload = bytes.fromhex(row['topology_hex']), payload_bytes(row)
        recipe = decode(topology, payload, context)
        io.require(encode_fields(recipe['topology']) == topology and encode_fields(recipe['payload']) == payload,
                   'Published stock recipes must round-trip')
        phase = value
        if old is None or old['pair'] != phase['pair']:
            excluded['no_same_clip_preceding_phase'] += 1
            continue
        delta = (phase['phase'] - old['phase']) % 65536
        accepted.append(dict(tick=tick, speed=speed, previous_phase=old['phase'], phase=phase['phase'],
                             advance=delta, clips=phase['pair'], payload_byte_writes=int(row['writes'])))
    return accepted, excluded


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--control', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    fresh_directory(args.out)
    record_ref, record = io.document(args.control)
    demo = pin_demo(record['recorded_demo']['path'])
    io.require(record['schema'] == 'native-weapon-idle-control.2000948.v1' and
               record['state'] == 'observations_collected' and record['recording_kind'] == 'sourcetv' and
               demo == record['recorded_demo'] and record['modules']['client.dll']['sha256'] == CLIENT_SHA and
               record['process_exit_code'] == record['frames_saved'] == record['process_memory_writes'] == 0 and
               not record['dll_injection'] and record['owned_process_closed'] and record['runtime_unchanged'] and
               record['sources_unchanged'], 'Exact closed CS2 2000948 SourceTV control required')
    owner = record['local_player']
    windows = [w for w in record['motion_windows'] if w.get('redraw_kind') == 'walking']
    native = [row for w in windows for row in w['rows']]
    io.require(windows and all(w['weapon'] == 'ak47' and w['rows'] for w in windows) and
               all(row['pawn_wire_handle'] == owner['pawn_wire_handle'] and row['weapon_model'] == AK_MODEL and
                   row['graph_fields']['m_nSerializePoseRecipeVersionAG2'] == VERSION for row in native),
               'Matched live AK model, pawn and recipe context required')
    handle, = {row['active_weapon_wire_handle'] for row in native}
    last = max(frame[2] for frame in wire.frames(Path(demo['path']).read_bytes()) if frame[2] != 0xffffffff)
    io.require(0 < last <= 8192, 'Bounded walking control required')
    resource_ref, resources = io.document(DEFAULT_PROFILE)
    mapping, tools = ResourceIndexMap(resources), Toolset()
    context = dict(mapping.context(VERSION), recipe_version=VERSION)
    args.out.mkdir()
    export = args.out / 'temporary-pose.csv'
    command = [str(tools.tool('demo-writer')), 'pose', demo['path'], '--entity', str(owner['pawn_index']),
               '--from', '1', '--to', str(last), '--output', str(export)]
    subprocess.run(command, check=True, capture_output=True, timeout=90)
    with export.open(newline='', encoding='utf8') as stream:
        rows, exclusions = steps(csv.DictReader(stream), handle, context, mapping)
    rates = defaultdict(list)
    for row in rows:
        rates[' + '.join(row['clips'])].append(row['advance'])
    summaries = {key: dict(count=len(values), median=median(values), min=min(values), max=max(values))
                 for key, values in sorted(rates.items())}
    tools.check_unchanged()
    io.require(pin_demo(demo['path']) == demo and io.pin(args.control) == record_ref and
               io.pin(DEFAULT_PROFILE) == resource_ref, 'Walking control inputs changed')
    result = dict(schema='stock-rifle-walk-clock.2000948.v1', producer=io.pin(__file__),
                  control=record_ref, demo=demo, resources=resource_ref, tools=tools.receipt(),
                  pose=io.pin(export), pose_command=command, speed_domain=SPEED_DOMAIN,
                  pawn_wire_handle=owner['pawn_wire_handle'], weapon_wire_handle=handle,
                  native_windows=len(windows), recipe_version=VERSION, groups=summaries, rows=rows,
                  exclusions=dict(exclusions), absolute_source_phase_qualified=False)
    with (args.out / 'result.json').open('x', encoding='utf8') as file:
        json.dump(result, file, indent=2, allow_nan=False)
        file.write('\n')
    print(json.dumps(dict(samples=len(rows), groups=summaries, exclusions=exclusions)))


if __name__ == '__main__':
    main()
