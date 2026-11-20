"""Calibrate northeast run/walk phase increments on independent stock recordings."""

import argparse
from collections import Counter
import csv
from itertools import combinations
import json
import math
from pathlib import Path
import re
from statistics import median
import subprocess

from .animtask_context_codec_2000943_v1 import decode
from .audit_locomotion_bank_transitions_v1 import payload_bytes
from .build_full_living_body_aim_pilot_v1 import wire
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


WALK_RUN = re.compile(r'(walk|run)_[a-z]+_(knife|pistol|rifle)')
NE_PAIRS = ({'walk_ne_knife', 'run_ne_knife'}, {'walk_ne_rifle', 'run_ne_rifle'})
SPEED_DOMAIN = (150, 185)


def decoded_phase(row, context, mapping):
    if not row['topology_hex']:
        return None
    recipe = decode(bytes.fromhex(row['topology_hex']), payload_bytes(row), context)
    fields = {f['name']: f['raw'] for f in recipe['payload']['fields']}
    clips, phases = {}, set()
    for task in recipe['tasks']:
        i = task['index']
        if task['type_id'] != 1:
            continue
        name = Path(mapping.resource_name(fields[f'task{i}.sample.resource_index'], 65539)).stem
        if WALK_RUN.fullmatch(name):
            clips[i] = name
            phases.add(fields[f'task{i}.sample.normalized_time_raw16'])
    if len(phases) != 1:
        return None
    pair = set(clips.values())
    blend = None
    if pair in NE_PAIRS:
        for task in recipe['tasks']:
            deps = [clips.get(k, '') for k in task['dependencies']]
            if (task['type_id'] == 7 and [n[:4] for n in deps] == ['run_', 'walk'] and
                    fields[f"task{task['index']}.blend.has_mask"] == 0):
                value = fields[f"task{task['index']}.blend.weight_raw8"]
                io.require(blend is None, 'Ambiguous northeast run/walk blend')
                blend = value
    return dict(phase=next(iter(phases)), pair=sorted(pair), walk_weight=blend)


def stock_measurements(path, export, tools, mapping):
    receipt, record = io.document(path)
    demo = pin_demo(record['recorded_demo']['path'])
    io.require(record['schema'] == 'native-weapon-idle-control.2000948.v1' and
               record['state'] == 'observations_collected' and record['owned_process_closed'] and
               record['runtime_unchanged'] and record['frames_saved'] == record['process_exit_code'] == 0 and
               record['recording_kind'] == 'sourcetv' and demo == record['recorded_demo'],
               'Exact successful current SourceTV control required')
    last = max(f[2] for f in wire.frames(Path(demo['path']).read_bytes()) if f[2] != 0xffffffff)
    io.require(0 < last <= 8192, 'Bounded stock recording required')
    pawn = record['local_player']['pawn_index']
    subprocess.run([str(tools.tool('demo-writer')), 'pose', demo['path'], '--entity', str(pawn),
                    '--from', '1', '--to', str(last), '--output', str(export)],
                   check=True, capture_output=True, timeout=90)
    context = dict(mapping.context(65539), recipe_version=65539)
    raw, refused = {}, Counter()
    prior = None
    with export.open(newline='', encoding='utf8') as file:
        for row in csv.DictReader(file):
            t = int(row['tick'])
            if row['life_state'] != '0' or not all(row[k] for k in ('body_x', 'body_y', 'flags')):
                prior = None
                continue
            point = (float(row['body_x']), float(row['body_y']))
            speed = 64 * math.dist(point, prior[1]) if prior and prior[0] + 1 == t else None
            prior = (t, point)
            try:
                phase = decoded_phase(row, context, mapping)
            except ValueError:
                refused['unreadable_recipe'] += 1
                phase = None
            raw[t] = dict(speed=speed, grounded=bool(int(row['flags']) & 1), phase=phase)
    jumps = [t for t, r in raw.items() if t - 1 in raw and raw[t - 1]['grounded'] and not r['grounded'] and
             r['phase'] and r['speed'] is not None and 100 < r['speed'] <= 250]
    measurements = {}
    for jump in jumps:
        for t in range(jump - 16, jump + 1):
            a, b = raw.get(t - 1), raw.get(t)
            if not a or not b or not a['grounded'] or a['speed'] is None or b['speed'] is None or not (a['phase'] and b['phase']):
                continue
            phase = b['phase']
            if phase['walk_weight'] is None or not SPEED_DOMAIN[0] <= a['speed'] <= SPEED_DOMAIN[1] or b['speed'] > 250:
                continue
            delta = (phase['phase'] - a['phase']['phase']) % 65536
            if not 800 <= delta <= 1400:
                refused['phase_does_not_follow_bounded_cadence'] += 1
                continue
            measurements[t] = dict(tick=t, takeoff=jump, phase=phase['phase'], delta=delta, pair=phase['pair'],
                                   walk_weight=phase['walk_weight'], speed=b['speed'], preceding_speed=a['speed'])
    io.require(measurements and io.pin(path) == receipt and pin_demo(demo['path']) == demo, 'No stable covered stock samples')
    return dict(recording=receipt, demo=demo, jump_labels=jumps, refused=dict(refused), rows=list(measurements.values())), raw


def fit(rows, field):
    # Distinct speeds avoid inflating slopes from quantized repeated positions.
    slope = median((b['delta'] - a['delta']) / (b[field] - a[field]) for a, b in combinations(rows, 2)
                   if abs(b[field] - a[field]) >= 1)
    offset = median(row['delta'] - slope * row[field] for row in rows)
    return dict(speed_field=field, slope=slope, intercept=offset)


def score(rows, model):
    measured = [dict(row, predicted=round(model['slope'] * row[model['speed_field']] + model['intercept'])) for row in rows]
    errors = sorted(abs(row['predicted'] - row['delta']) for row in measured)
    return dict(count=len(errors), median_error=median(errors), p95_error=errors[math.ceil(.95 * len(errors)) - 1],
                max_error=errors[-1], above_two_counts=[r for r in measured if abs(r['predicted'] - r['delta']) > 2])


def ambiguous_anchor(stock, raw):
    candidates = []
    for a, b in combinations(stock['jump_labels'], 2):
        before = [[raw.get(t) for t in range(end - 19, end + 1)] for end in (a, b)]
        if any(not r or r['speed'] is None for trace in before for r in trace):
            continue
        x, y = raw[a]['phase'], raw[b]['phase']
        if x['pair'] != y['pair'] or set(x['pair']) not in NE_PAIRS:
            continue
        difference = max(abs(l['speed'] - r['speed']) for l, r in zip(*before, strict=True))
        if difference <= .15:
            gap = abs((x['phase'] - y['phase'] + 32768) % 65536 - 32768)
            candidates.append(dict(labels=[a, b], phases=[x['phase'], y['phase']], phase_gap=gap,
                                   tail_ticks=20, max_speed_difference=difference, pair=x['pair']))
    return max(candidates, key=lambda row: row['phase_gap'], default=None)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--train', type=Path, action='append', required=True)
    parser.add_argument('--holdout', type=Path, action='append', required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    fresh_directory(args.out)
    io.require(1 <= len(args.train) <= 4 and 1 <= len(args.holdout) <= 4, 'Bounded disjoint recordings required')
    map_ref, map_data = io.document(DEFAULT_PROFILE)
    mapping, tools = ResourceIndexMap(map_data), Toolset()
    args.out.mkdir()
    evidence = []
    datasets = (('train', args.train), ('holdout', args.holdout))
    for split, paths in datasets:
        for index, path in enumerate(paths):
            data, raw = stock_measurements(path, args.out / f'raw-{split}-{index + 1}.csv', tools, mapping)
            evidence.append(dict(data, split=split, ambiguous_anchor=ambiguous_anchor(data, raw)))
    io.require(len({entry['demo']['sha256'] for entry in evidence}) == len(evidence), 'Same demo in multiple splits')
    training = [row for entry in evidence if entry['split'] == 'train' for row in entry['rows']]
    models = {field: fit(training, field) for field in ('preceding_speed', 'speed')}
    for entry in evidence:
        entry['scores'] = {field: score(entry['rows'], model) for field, model in models.items()}
    tools.check_unchanged()
    io.require(io.pin(DEFAULT_PROFILE) == map_ref, 'Resource map changed')
    report = dict(schema='stock-locomotion-rate-calibration.v1', producer=io.pin(__file__), resources=map_ref,
                  models=models, speed_domain=SPEED_DOMAIN, recordings=evidence, absolute_phase_qualified=False)
    with (args.out / 'result.json').open('x', encoding='utf8') as file:
        json.dump(report, file, indent=2, allow_nan=False)
        file.write('\n')


if __name__ == '__main__':
    main()
