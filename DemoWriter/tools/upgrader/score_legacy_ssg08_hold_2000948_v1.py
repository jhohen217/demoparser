"""Check a reconstructed SSG 08 hold against exact native playback observations."""

import argparse
from math import dist
from pathlib import Path

from .apply_grounded_fade_cohort_v1 import dump
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document


DRAW_MIN_PIXELS = 1000


def receipt(path, role):
    ref, run = document(path)
    plan_ref, plan = document(run['weapon_probe_plan']['path'])
    trace_ref, trace = document(plan['legacy_ssg08_hold_trace']['path'])
    build_ref, build = document(plan['legacy_ssg08_hold_build']['path'])
    io.require(run['state'] == 'observations_collected' and not run['failures'] and
               run['owned_process_closed'] and run['process_exit_code'] == run['frames_saved'] == 0 and
               run['exact_seek'] and run['demo_prediction_control']['actual'] == 1 and
               run['demo_prediction_control_restored'] and run['fps_limit_controls_restored'] and
               run['alias_removed'] and run['source_plan_unchanged'] and run['original_source_unchanged'] and
               run['runtime_unchanged'] and plan_ref == run['weapon_probe_plan'] and
               trace_ref == plan['legacy_ssg08_hold_trace'] == build['trace'] and
               build_ref == plan['legacy_ssg08_hold_build'] and build['source'] == plan['source'] and
               plan['candidate'] == run['demo'] == build[role],
               'Complete paired native run with the exact source-bounded timing build required')
    io.require([r['actual_paused_console_label'] for r in run['samples']] ==
               [r['tick'] for r in trace['expected_native']], 'Exact source-derived native labels required')
    return ref, run, trace_ref, trace, build_ref


def compare(base, output, expected, hold, operand):
    roles = ('hud_arms', 'hud_weapon')
    a, = base['actors']
    b, = output['actors']
    for row, actor in ((base, a), (output, b)):
        live = actor['native_weapon_identity']['values']
        io.require(actor['index'] == hold['pawn'] and actor['source_wire_handle'] == hold['pawn_wire'] and
                   actor['active_weapon_wire_handle'] == hold['handle'] and
                   live['m_iItemDefinitionIndex'] == operand['m_iItemDefinitionIndex'] and
                   live['m_nSubclassID'] == operand['m_nSubclassID'] and
                   row['console_label_stable'] and row['observer_target_bracketed'] and
                   row['hud_pose_links']['two_pass_equal'] and row['render_probe']['viewmodel_control_restored'],
                   'Stable first-person observation of the exact source item required')
    io.require(a['native_weapon_identity']['values'] == b['native_weapon_identity']['values'] and
               a['weapon']['model_name'] == b['weapon']['model_name'] and
               a['pawn']['model_name'] == b['pawn']['model_name'], 'Timing changes must preserve model and item identity')
    matches = {}
    covered = {}
    layer_seen = {}
    for name, row in (('base', base), ('output', output)):
        render = row['render_probe']
        count, noise = render['toggle_changed_gt8'], render['repeat_changed_gt8']
        models = row['hud_pose_links']['models']
        layer_seen[name] = count > max(DRAW_MIN_PIXELS, noise) and set(roles) <= models.keys()
        covered[name] = dict(toggle_pixels=count, repeat_pixels=noise,
                             hud_models={k: models[k]['pose']['model_name'] for k in roles if k in models})
        actor, = row['actors']
        actual = actor['native_weapon_state']['values']
        covered[name]['state'] = actual['m_iWeaponGameplayAnimState']
        covered[name]['timestamp'] = actual['m_flWeaponGameplayAnimStateTimestamp']
        matches[name] = (covered[name]['state'], covered[name]['timestamp']) == (expected['state'], expected['timestamp'])
    pose_changes = {}
    for role in roles:
        left, right = (row['hud_pose_links']['models'].get(role) for row in (base, output))
        if left is None or right is None:
            continue
        before, after = left['pose'], right['pose']
        io.require(before['names'] == after['names'] and before['model_name'] == after['model_name'],
                   'Paired native HUD skeleton differs')
        pose_changes[role] = max(dist(x[:3], y[:3]) for x, y in zip(before['records'], after['records'], strict=True))
    return dict(expected=expected, state_and_timestamp_match=matches, observations=covered,
                hud_max_position_delta=pose_changes, visible_first_person_layer=layer_seen)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('base', 'output', 'report'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args()
    base_ref, base, base_trace, _, base_build = receipt(args.base, 'base')
    result_ref, result, trace_ref, trace, build = receipt(args.output, 'output')
    io.require(base_trace == trace_ref and base_build == build and base['runtime'] == result['runtime'] and
               all(base['modules'][name]['sha256'] == result['modules'][name]['sha256']
                   for name in ('engine2.dll', 'client.dll')), 'Exact installed-build controls required')
    rows = [compare(b, r, expected, trace['hold'], trace['operand']) for b, r, expected in
            zip(base['samples'], result['samples'], trace['expected_native'], strict=True)]
    draw, = [row for row in rows if row['expected']['role'] == 'draw']
    draw_restored = draw['visible_first_person_layer'] == {'base': False, 'output': True}
    matches = sum(row['state_and_timestamp_match']['output'] for row in rows)
    io.ordinary_path(args.report.parent, (io.SCRATCH,))
    print(dump(args.report, dict(schema='ssg08-legacy-heldout-native.2000948.v1', producer=io.pin(__file__),
        trace=trace_ref, build=build, base_native=base_ref, output_native=result_ref, rows=rows,
        draw_min_stable_pixels=DRAW_MIN_PIXELS, draw_visibility_restored=draw_restored,
        exact_output_clocks=matches, scored=len(rows), production_qualified=False, promoted=False)))
    return 0 if draw_restored and matches == len(rows) else 1


if __name__ == '__main__':
    raise SystemExit(main())
