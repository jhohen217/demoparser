"""Append source-selected axis references while preserving their pinned ancestry."""
import argparse
import json
from pathlib import Path
import time

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .demo_file_io_v1 import pin_demo
from .select_landing_training_sources_v1 import assess, first_per_case


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--policy', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    pr, policy = io.document(args.policy)
    parent_ref, parent = io.document(policy['preserved_schedule']['path'])
    preserved = parent['required_original_windows']+parent['required_additional_windows']
    io.require(parent_ref == policy['preserved_schedule'], 'Preserved reference schedule changed')
    io.require(policy['schema'] == 'normal-axis-reference-acquisition-policy.2000947.v1'
               and policy['preserved_native_windows'] == preserved and preserved >= 100
               and policy['required_additional_training_windows'] == 10
               and policy['unchanged_source_eye_step_degrees'] == 5
               and policy['unchanged_first_focus_landing_age'] == [4, 32],
               'Exact predeclared source-only extension and unchanged limits required')
    entries = [entry for entry in policy['plans'] if entry['role'] == 'training_extension']
    io.require([entry['pool'] for entry in entries] == [0, 1], 'Both ordered fixed source pools required')
    rows, sources, cases = [], [], None
    for entry in entries:
        base = Path(entry['out'])
        cr, control = io.document(base/'result.json')
        tr, timeline = io.document(base.with_suffix('.timeline.json'))
        mr, motion = document(base.with_suffix('.motion.json'))
        gr, ground = io.document(base.with_name(base.name+'-ground')/'result.json')
        fr, forecast = io.document(base.with_suffix('.forecast-v3.json'))
        plan_ref, plan = io.document(entry['plan']['path'])
        source = control['recorded_demo']
        io.require(plan_ref == entry['plan'] == control['planned_weapon_control']['plan']
                   and timeline['control'] == cr and timeline['plan'] == plan_ref
                   and motion['timeline'] == tr and forecast['timeline'] == tr and forecast['motion'] == mr
                   and forecast['start_policy'] == dict(actual_recorded_equip_plus=23, labels=32)
                   and all(doc['source'] == source for doc in (timeline, motion, ground, forecast))
                   and pin_demo(source['path']) == source and control['owned_process_closed']
                   and control['process_exit_code'] == 0 and control['planned_weapon_control']['settings_restored'],
                   'Closed complete original source/control/forecast/ground proofs required')
        io.require(plan['repeats'] == 8 and len(plan['cases']) == 2
                   and len(forecast['windows']) == len(motion['windows']) == 16,
                   'Every prescribed source repetition required')
        if cases is None:
            cases = plan['cases']
        io.require(cases == plan['cases'], 'Identical ordered cases across both fixed pools required')
        for window, actual in zip(forecast['windows'], motion['windows']):
            row = assess(window, actual, ground, dict(focus_offsets=[5, 27],
                         source_first_focus_landing_age_range=[4, 32]))
            rows.append(dict(matrix='oscillation', pool=entry['pool'], source=source,
                             control=cr, ground_history=gr, **row))
        sources.append(dict(entry=entry, control=cr, timeline=tr, motion=mr,
                            ground_history=gr, forecast=fr, source=source))
    selected, complete = first_per_case(rows, [('oscillation', c['name']) for c in cases], 5)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH)
               and not args.out.exists(), 'Fresh Dockcase supplementary source selection required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    result = dict(schema='normal-axis-source-only-selection.2000947.v1',
                  producer=io.pin(__file__), policy=pr, sources=sources, pool_windows=rows,
                  selected=selected, selected_windows=len(selected), required_windows=10,
                  complete=complete, preserved_training_windows=preserved,
                  preserved_schedule=parent_ref,
                  source_only=True, native_pose_outputs_used=False, sealed_at_unix_ns=time.time_ns(),
                  conversion_qualified=False)
    io.require(io.pin(args.policy) == pr, 'Predeclared extension policy changed')
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), selected_windows=len(selected), complete=complete)))
    return 0 if complete else 1


if __name__ == '__main__':
    raise SystemExit(main())
