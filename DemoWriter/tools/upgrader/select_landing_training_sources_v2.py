"""Select the predeclared landing pool using original source fields only.

Every prescribed repetition is reported, including refusals. Native pose data
are never inputs. An incomplete pool cannot produce a training schedule.
"""
import argparse
import collections
import json
from pathlib import Path
import time

from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .numeric_report_io_v3 import document


def assess(window, actual, ground, policy):
    io.require((window['case'], window['repeat']) == (actual['case'], actual['repeat']),
               'Original source pool ordering required')
    points = {row[0]: row for row in ground['points']}
    start = window['start']
    lo, hi = [start + offset for offset in policy['focus_offsets']]
    landing = max((e for e in ground['events'] if e['kind'] == 'observed_landing'
                   and e['label'] <= lo), key=lambda e: e['label'], default=None)
    reasons = list(window['focus_source_exclusions'])
    age_lo, age_hi = policy['source_first_focus_landing_age_range']
    if landing is None or not age_lo <= lo-landing['label'] <= age_hi:
        reasons.append(dict(reason='outside_declared_first_focus_landing_age'))
    rows = {row['tick']: row for row in actual['rows']}
    for label in range(lo, hi+1):
        if label-1 not in points or label not in points:
            reasons.append(dict(label=label, reason='missing_ground_packet'))
            continue
        before, after = points[label-1], points[label]
        if not (before[2] & 1 and after[2] & 1):
            reasons.append(dict(label=label, reason='airborne_pair'))
        if before[4] != after[4] or after[4] <= 0 or before[5] != 0 or after[5] != 0:
            reasons.append(dict(label=label, reason='health_or_life_change'))
        for endpoint in (label-1, label):
            io.require(endpoint in rows, 'Complete source focus endpoints required')
            original = rows[endpoint]
            state, weapon = original['source_motion'], original['recorded_weapon']
            io.require(state['m_fFlags'] == points[endpoint][2]
                       and state['m_iHealth'] == points[endpoint][4],
                       'Independent original source readers must agree')
            if state['m_flDuckAmount'] > .01:
                reasons.append(dict(label=label, reason='other_stance'))
            if weapon['class_name'] != 'CAK47' or weapon['gameplay_state'] != 11:
                reasons.append(dict(label=label, reason='other_weapon_action'))
    return dict(case=window['case'], repeat=window['repeat'], start=start, end=start+31,
                focus_span=[lo, hi], landing=landing,
                first_focus_landing_age=None if landing is None else lo-landing['label'],
                source_ineligibility=reasons)


def first_per_case(rows, required_cases, count=5):
    selected = []
    for matrix, case in required_cases:
        selected.extend([row for row in rows if (row['matrix'], row['case']) == (matrix, case)
                         and not row['source_ineligibility']][:count])
    complete = all(sum((row['matrix'], row['case']) == key for row in selected) == count
                   for key in required_cases)
    return selected, complete


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--policy', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    pr, policy = io.document(args.policy)
    io.require(policy['schema'] in ('ground-conditioned-training-input-policy.2000947.v1',
                                  'ground-conditioned-training-input-policy.2000947.v2')
               and policy['source_window_start_draw_age'] == 23
               and policy['required_additional_training_windows'] == 50
               and policy['source_pool_windows'] in (80, 120) and policy['focus_offsets'] == [5, 27]
               and policy['source_first_focus_landing_age_range'] == [4, 32],
               'Unchanged predeclared complete source pool and selection policy required')
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH)
               and not args.out.exists(), 'Fresh Dockcase source selection required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    rows, sources, cases, matrix_cases, pools = [], [], [], {}, collections.defaultdict(list)
    for entry in policy['plans']:
        base = Path(entry['out'])
        cr, control = io.document(base/'result.json')
        tr, timeline = io.document(base.with_suffix('.timeline.json'))
        mr, motion = document(base.with_suffix('.motion.json'))
        gr, ground = io.document(base.with_name(base.name+'-ground')/'result.json')
        fr, forecast = io.document(base.with_suffix('.forecast-v3.json'))
        plan_ref, plan = io.document(entry['plan']['path'])
        source = control['recorded_demo']
        io.require(entry['plan'] == plan_ref == control['planned_weapon_control']['plan']
                   and timeline['control'] == cr and timeline['plan'] == plan_ref
                   and motion['timeline'] == tr and forecast['timeline'] == tr
                   and forecast['motion'] == mr and forecast['start_policy'] ==
                   dict(actual_recorded_equip_plus=23, labels=32)
                   and all(doc['source'] == source for doc in (timeline, motion, ground, forecast))
                   and pin_demo(source['path']) == source,
                   'Exact complete source/control/timeline/motion/ground/forecast chain required')
        io.require(control['owned_process_closed'] and control['process_exit_code'] == 0
                   and control['planned_weapon_control']['settings_restored']
                   and ground['pawn'] == motion['pawn'] == control['local_player']['pawn_index']
                   and ground['pawn_wire_handle'] == motion['pawn_wire_handle'] ==
                   control['local_player']['pawn_wire_handle'],
                   'Closed source recording and exact pawn generation required')
        io.require(len(forecast['windows']) == len(motion['windows']) == 20
                   and plan['repeats'] == 4 and len(plan['cases']) == 5,
                   'All declared twenty repetitions per recording required')
        keys = [(entry['matrix'], case['name']) for case in plan['cases']]
        io.require(entry['pool'] == len(pools[entry['matrix']]), 'Original increasing source pool order required')
        pools[entry['matrix']].append(entry['pool'])
        if entry['pool'] == 0:
            cases.extend(keys)
            matrix_cases[entry['matrix']] = plan['cases']
        else:
            io.require(plan['cases'] == matrix_cases[entry['matrix']],
                       'Identical ordered inputs across supplementary source pools required')
        for window, actual in zip(forecast['windows'], motion['windows']):
            row = assess(window, actual, ground, policy)
            rows.append(dict(matrix=entry['matrix'], pool=entry['pool'], source=source,
                             control=cr, ground_history=gr, **row))
        sources.append(dict(entry=entry, control=cr, timeline=tr, motion=mr,
                            ground_history=gr, forecast=fr, source=source))
    io.require(len(rows) == policy['source_pool_windows'] and len(cases) == len(set(cases)) == 10,
               'Every declared source case and repetition required')
    selected, complete = first_per_case(rows, cases)
    io.require(io.pin(args.policy) == pr, 'Predeclared source policy changed')
    result = dict(schema='landing-training-source-only-selection.2000947.v1',
                  producer=io.pin(__file__), policy=pr, sources=sources, pool_windows=rows,
                  selected=selected, source_only=True, native_pose_outputs_used=False,
                  selected_before_native_pose_capture=True, sealed_at_unix_ns=time.time_ns(),
                  required_windows=50, selected_windows=len(selected), complete=complete,
                  rejection_counts=dict(collections.Counter(r['reason'] for row in rows
                                                            for r in row['source_ineligibility'])),
                  conversion_qualified=False)
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), selected_windows=len(selected),
                          complete=complete, rejection_counts=result['rejection_counts'])))
    return 0 if complete else 1


if __name__ == '__main__':
    raise SystemExit(main())
