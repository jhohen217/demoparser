"""Compare the older SSG 08 pose under exact control and timing perturbations."""

import argparse
from math import dist
from pathlib import Path

from .apply_grounded_fade_cohort_v1 import dump
from .build_ssg08_clock_sensitivity_2000948_v1 import LABELS, MODES, POSE_LIMIT
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .readonly_pose_metrics_v1 import angle


def samples(run):
    io.require(run['state'] == 'observations_collected' and run['owned_process_closed'] and
               run['process_exit_code'] == run['frames_saved'] == 0 and run['runtime_unchanged'] and
               run['exact_seek'] and run['demo_prediction_control']['actual'] == 1 and
               run['demo_prediction_control_restored'] and run['fps_limit_controls_restored'] and
               run['alias_removed'] and not run['failures'] and run['original_source_unchanged'] and
               run['source_plan_unchanged'] and
               tuple(row['actual_paused_console_label'] for row in run['samples']) == LABELS,
               'Closed exact first-person observations required')
    for row in run['samples']:
        actor, = row['actors']
        io.require(actor['index'] == 814 and actor['active_weapon_wire_handle'] == 229852 and
                   row['console_label_stable'] and row['observer_target_bracketed'] and
                   row['hud_pose_links']['two_pass_equal'] and row['render_probe']['viewmodel_control_restored'],
                   'Exact settled SSG 08 observation required')
    return run['samples']


def measure(control, edited):
    c, = control['actors']
    e, = edited['actors']
    io.require(c['native_weapon_state']['values'] == e['native_weapon_state']['values'] and
               c['native_weapon_identity']['values'] == e['native_weapon_identity']['values'] and
               c['pawn']['model_name'] == e['pawn']['model_name'] and
               c['weapon']['model_name'] == e['weapon']['model_name'],
               'Clock-only probe changed active gameplay fields, weapon or body model')
    cached = {}
    for role in ('hud_arms','hud_weapon'):
        a,b = (row['hud_pose_links']['models'][role]['pose'] for row in (control,edited))
        io.require(a['model_name'] == b['model_name'] and a['names'] == b['names'],
                   'Clock-only probe changed the measured HUD skeleton')
        paired = list(zip(a['records'],b['records'],strict=True))
        cached[role] = dict(max_position=max(dist(x[:3],y[:3]) for x,y in paired),
                            max_angle_degrees=max(angle(x[4:8],y[4:8]) for x,y in paired))
    pixels = [{name: row['render_probe'][name] for name in ('toggle_changed_gt8','repeat_changed_gt8')}
              for row in (control,edited)]
    return dict(tick=edited['actual_paused_console_label'],cached_pose=cached,
                control_pixels=pixels[0],edited_pixels=pixels[1])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--control-comparison',type=Path,required=True)
    parser.add_argument('--capture',type=Path,required=True,action='append')
    parser.add_argument('--out',type=Path,required=True)
    args = parser.parse_args()
    control_ref, condition = document(args.control_comparison)
    io.require(condition['schema']=='ssg08-native-key-comparison.2000948.v1','Exact checked controls required')
    controls = {}
    for role in ('output','stock'):
        ref, run = document(condition['native'][role]['path'])
        io.require(ref == condition['native'][role],'Prior native control changed')
        controls[role] = run
    results = {}
    for path in args.capture:
        ref, run = document(path)
        plan_ref, plan = document(run['weapon_probe_plan']['path'])
        trace_ref, trace = document(plan['clock_sensitivity']['path'])
        build_ref, build = document(plan['ssg08_timing_probe']['path'])
        mode = trace['mode']
        io.require(mode in MODES and mode not in results and plan_ref == run['weapon_probe_plan'] and
                   trace_ref == plan['clock_sensitivity'] == build['trace'] and build_ref == plan['ssg08_timing_probe'] and
                   build['output'] == plan['candidate'] == run['demo'] and trace['legacy_probe'] == condition['legacy_build'] and
                   trace['critical_cache_position_difference'] == POSE_LIMIT and trace['counterfactual_only'],
                   'Exact distinct child-clock or root-clock trial required')
        control_role = 'stock' if mode == 'stock-child' else 'output'
        control = controls[control_role]
        io.require(control['runtime'] == run['runtime'] and
                   all(control['modules'][name]['sha256'] == run['modules'][name]['sha256']
                       for name in ('client.dll','engine2.dll')),
                   'Clock trial and control used different installed binaries')
        rows = [measure(a,b) for a,b in zip(samples(control),samples(run),strict=True)]
        responsive = [r['tick'] for r in rows if max(p['max_position'] for p in r['cached_pose'].values())>POSE_LIMIT]
        results[mode] = dict(native=ref,build=build_ref,control=condition['native'][control_role],
                             rows=rows,position_response_labels=responsive)
    io.require(set(results) == set(MODES),'Both child clocks and the root control must be observed')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    print(dump(args.out,dict(schema='ssg08-clock-sensitivity-native-comparison.2000948.v1',
        producer=io.pin(__file__),control=control_ref,cache_position_limit=POSE_LIMIT,
        results=results,production_selector_qualified=False,promoted=False)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
