"""Re-score the r22 crouch, ledge contact and second jump against networked controls."""

import argparse
from collections import defaultdict
import json
import math
from pathlib import Path
from statistics import median

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939.readonly_pose_2000948_v1 import CLIENT_SHA
from .numeric_report_io_v1 import document


def paired_run(path, demo, prediction, *, fixed_cadence=True):
    ref, run = document(path)
    io.require(run['demo'] == demo and run['state'] == 'observations_collected' and not run['failures'] and
               run['modules']['client.dll']['sha256'] == CLIENT_SHA and run['demo_prediction_control']['actual'] == prediction and
               run['process_exit_code'] == run['frames_saved'] == run['process_memory_writes'] == 0 and
               not run['dll_injection'] and run['engine_function_calls'] == 0 and
               run['fps_limit'] == 30 and run['requested_observer_modes'] == [3] and
               (run['frame_time_controls_restored'] if fixed_cadence else run['fixed_frame_time'] is None) and
               all(run[k] for k in ('owned_process_closed', 'alias_removed',
                                    'demo_prediction_control_restored', 'runtime_unchanged', 'source_unchanged')),
               'Matched native cadence and restored runtime required')
    return ref, run


def label_rows(window, labels, pawn, weapon, *, weapon_model='weapons/models/awp/weapon_snip_awp.vmdl'):
    control = window['frame_time_control']
    io.require(control['requested'] == control['actual'] == .0078125 and control['restored'] and
               window['timescale'] == .125 and window['paused_end_clock_matches_console'] and
               not window['sample_limit_reached'], 'Fixed two-frame cadence and exact seek required')
    groups = defaultdict(list)
    for row in window['rows']:
        if row['demo_label'] in labels:
            groups[row['demo_label']].append(row)
    io.require(set(groups) == labels, 'Selected comparison labels must all be observed')
    first = {}
    for label, frames in groups.items():
        row = frames[0]
        prior = row['label_boundary']
        io.require(len(frames) == 2 and frames[1]['client_frame'] == row['client_frame'] + 1 and
                   all(f['observer_target_bracketed'] and f['pawn_wire_handle'] == pawn and
                       f['active_weapon_wire_handle'] == weapon and
                       f['weapon_model'] == weapon_model for f in frames) and
                   prior['previous_demo_label'] == label - 1 and prior['previous_lifetime_and_models_match'],
                   f'Incomplete matched two-frame pose at label {label}')
        first[label] = row
    return first


def compare(case, target, stock):
    edges = (
        ('crouch', 6164, case['takeoff'], range(-1, 5)),
        ('contact', 6193, case['contact'], range(-1, 4)),
        ('second_takeoff', 6196, case['second'], range(0, 4)),
    )
    result = {}
    for name, r22_label, stock_label, offsets in edges:
        rows = []
        for offset in offsets:
            r, s = target[r22_label + offset], stock[stock_label + offset]
            io.require(r['pawn_model'] == s['pawn_model'] == 'agents/models/tm_phoenix/tm_phoenix.vmdl' and
                       r['bone_order_sha256'] == s['bone_order_sha256'], 'Matched physics rig required')
            a, b = r['gait_joint_positions'], s['gait_joint_positions']
            io.require(set(a) == set(b), 'Matched observed joints required')
            rows.append(dict(offset=offset, distances={j: math.dist(a[j]['root_relative'], b[j]['root_relative'])
                                                     for j in a},
                             r22_step=r['label_boundary']['root_relative_max_joint_step'],
                             stock_step=s['label_boundary']['root_relative_max_joint_step']))
        result[name] = dict(rows=rows, rmse=rms(v for row in rows for v in row['distances'].values()))
    result['outgoing_ankle_rmse'] = rms(row['distances'][joint] for row in result['crouch']['rows'] if row['offset'] < 2
                                       for joint in ('ankle_L', 'ankle_R'))
    result['incoming_ankle_rmse'] = rms(row['distances'][joint] for row in result['crouch']['rows'] if row['offset'] >= 2
                                       for joint in ('ankle_L', 'ankle_R'))
    return result


def rms(values):
    values = list(values)
    return math.sqrt(math.fsum(v * v for v in values) / len(values))


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('cohort', 'stock', 'r22', 'r22-branch-proof', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args()
    plan_ref, plan = document(args.cohort)
    proof_ref, proof = document(args.r22_branch_proof)
    _, admission = document(proof['r22']['native']['path'])
    r22_ref, r22 = paired_run(args.r22, admission['demo'], 1)
    stock_ref, stock = paired_run(args.stock, plan['demo'], 0)
    io.require(proof['r22']['pawn_predictable'] == 0 and stock['source_roster'] == plan['stock'] and
               plan_ref in stock['adapter_sources'], 'Proved candidate branch and exact reference cohort required')
    r22_window, = r22['running_windows']
    target = label_rows(r22_window, set(range(6163, 6169)) | set(range(6192, 6200)), 13877391, 14107372)
    _, record = document(plan['stock']['path'])
    pawn, weapon = record['local_player']['pawn_wire_handle'], plan['weapon']
    cases = []
    for window in stock['running_windows']:
        anchor = window['paused_start_label'] + 8
        case, = (c for c in plan['cases'] if c['takeoff'] == anchor)
        start, = (s for s in stock['samples'] if s['requested_tick'] == window['paused_start_label'])
        actor, = start['actors']
        io.require(actor['task_serialization_context']['active_tasks']['pawn_predictable'] == 0 and
                   case['flight'] == 29 and case['dwell'] in (4, 5), 'Networked stock control required')
        labels = (set(range(anchor - 1, anchor + 5)) | set(range(case['contact'] - 1, case['contact'] + 4)) |
                  set(range(case['second'], case['second'] + 4)))
        reference = label_rows(window, labels, pawn, weapon)
        cases.append(dict(takeoff=anchor, dwell=case['dwell'], **compare(case, target, reference)))
    io.require([c['takeoff'] for c in cases] == [1213, 1428, 1643], 'Same three stock events required')
    report = dict(producer=io.pin(__file__), cohort=plan_ref, stock=stock_ref, r22=r22_ref, branch=proof_ref,
                  cases=cases, acceptance_limits_changed=False, candidate_qualified=False)
    report['median_case_rmse'] = {name: median(c[name]['rmse'] for c in cases)
                                 for name in ('crouch', 'contact', 'second_takeoff')}
    for name in ('outgoing_ankle_rmse', 'incoming_ankle_rmse'):
        report[name] = median(c[name] for c in cases)
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    with args.out.open('x', encoding='utf8') as file:
        json.dump(report, file, indent=2, allow_nan=False)
        file.write('\n')


if __name__ == '__main__':
    main()
