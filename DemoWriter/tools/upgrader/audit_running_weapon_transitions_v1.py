"""Compare source-anchored weapon identity, attachment and pose steps during playback."""

import argparse
from collections import defaultdict
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .numeric_report_io_v1 import document


def native_run(path, plan_ref, plan, prediction=1):
    ref, run = document(path)
    io.require(run['weapon_probe_plan'] == plan_ref and run['demo'] == plan['candidate'] and
               pin_demo(run['demo']['path']) == run['demo'] and run['state'] == 'observations_collected' and
               run['fps_limit'] == 120 and run['requested_observer_modes'] == [3] and
               run['demo_prediction_control']['actual'] == prediction and not run['failures'] and
               run['frames_saved'] == run['process_exit_code'] == 0 and
               all(run[name] for name in ('owned_process_closed', 'alias_removed', 'source_unchanged',
                                           'runtime_unchanged', 'demo_prediction_control_restored',
                                           'fps_limit_controls_restored')) and
               [w['requested_tick'] for w in run['running_windows']] == plan['running_starts'],
               'Completed native running observation for the exact plan required')
    return ref, run


def summarize(window, capture, models, *, timescale=.25):
    start, end = window['start'], window['end']
    io.require(capture['paused_start_label'] == start and capture['timescale'] == timescale and
               capture['paused_end_clock_matches_console'] and capture['paused_end_console_labels'][0] >= end,
               'Running observation must cross the complete source window')
    expected = {label: hold for hold in window['holds']
                for label in range(max(hold['start'], start), min(hold['end'], end)+1)}
    by_label = defaultdict(list)
    for row in capture['rows']:
        label = row['demo_label']
        if label in expected:
            io.require(row['pawn_wire_handle'] == window['pawn_wire'] and row['observer_target_bracketed'],
                       'Follower changed pawn during the recorded transition')
            by_label[label].append(row)
    missing = sorted(set(expected) - by_label.keys())
    mismatches, steps, attachments = [], {}, {}
    for label, frames in sorted(by_label.items()):
        hold = expected[label]
        model = models[hold['weapon_class'], hold['subclass']]
        incorrect = {(row['active_weapon_wire_handle'], row['weapon_model']) for row in frames
                     if (row['active_weapon_wire_handle'], row['weapon_model']) != (hold['handle'], model)}
        if incorrect:
            mismatches.append(dict(label=label, expected_handle=hold['handle'], expected_model=model,
                                   observed=sorted(incorrect)))
        boundary = frames[0].get('label_boundary')
        if boundary and boundary['previous_demo_label'] == label-1 and boundary['previous_pawn_lifetime_and_model_match']:
            steps[label] = {name: boundary[name] for name in ('world_root_step', 'root_relative_max_bone_step',
                'root_relative_max_bone', 'root_relative_max_joint_step', 'root_relative_max_joint',
                'root_relative_max_joint_angle_degrees')}
        attachments[label] = dict(position=max(r['weapon_root_to_pawn_wpn_distance'] for r in frames),
                                  angle_degrees=max(r['weapon_root_to_pawn_wpn_angle_degrees'] for r in frames))
    edges = [dict(edge, previous_observed=edge['label']-1 in by_label, edge_observed=edge['label'] in by_label,
                  next_observed=edge['label']+1 in by_label, consecutive_pose_step=steps.get(edge['label']))
             for edge in window['edges']]
    contiguous_frames = {
        label: len(frames) for label, frames in by_label.items()
        if all(after['client_frame'] == before['client_frame']+1 for before, after in zip(frames, frames[1:]))
    }
    return dict(accepted_frames=sum(map(len, by_label.values())), observed_labels=len(by_label),
                missing_labels=missing, identity_or_model_mismatches=mismatches, attachment=attachments,
                pose_steps=steps, edges=edges, capture_refusals=capture['refusals'],
                contiguous_frames=contiguous_frames)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('candidate-plan', 'candidate-run', 'comparison-plan', 'comparison-run', 'settled-audit', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    parser.add_argument('--candidate-prediction', type=int, choices=(0, 1), default=1)
    parser.add_argument('--comparison-prediction', type=int, choices=(0, 1), default=1)
    parser.add_argument('--fixed-running-frame-time', action='store_true')
    a = parser.parse_args(argv)
    io.ordinary_path(a.out.parent, (io.SCRATCH,))
    cr, candidate = document(a.candidate_plan)
    er, earlier = document(a.comparison_plan)
    nr, new = native_run(a.candidate_run, cr, candidate, a.candidate_prediction)
    pr, prior = native_run(a.comparison_run, er, earlier, a.comparison_prediction)
    hr, holds = document(a.settled_audit)
    model_witness_demo = candidate['candidate']
    if 'selection_diagnostic' in candidate:
        dr, diagnostic = document(candidate['selection_diagnostic']['path'])
        base_ref, base = document(candidate['input_transition_plan']['path'])
        io.require(dr == candidate['selection_diagnostic'] and base_ref == candidate['input_transition_plan'] and
                   diagnostic['schema'] == 'legacy-predicted-weapon-select-diagnostic.v1' and
                   diagnostic['plan'] == base_ref and diagnostic['candidate'] == candidate['candidate'] and
                   diagnostic['parent'] == base['candidate'] and base['source'] == candidate['source'] and
                   base['transition_windows'] == candidate['transition_windows'], 'Exact selection diagnostic required')
        model_witness_demo = diagnostic['parent']
    io.require(candidate['source'] == earlier['source'] == holds['source'] and
               model_witness_demo == holds['candidate'] and holds['sample_checks_passed'] and
               candidate['transition_windows'] == earlier['transition_windows'] and
               new['runtime'] == prior['runtime'] and new['modules']['client.dll']['sha256'] ==
               prior['modules']['client.dll']['sha256'], 'Matched source windows and client build required')
    models = {(row['weapon_class'], row['native_identity']['m_nSubclassID']): row['weapon_model']
              for row in holds['samples']}
    io.require(len(models) == len(holds['samples']), 'Unique settled weapon identities required')
    timescale = .25
    if a.fixed_running_frame_time:
        timescale = .125
        for run in (new, prior):
            io.require(run['fixed_frame_time'] == .00390625 and all(
                w['frame_time_control']['actual'] == .00390625 and w['frame_time_control']['restored']
                for w in run['running_windows']), 'Matched restored fixed frame-time runs required')
    rows = []
    for window, observed, reference in zip(candidate['transition_windows'], new['running_windows'],
                                           prior['running_windows'], strict=True):
        current = summarize(window, observed, models, timescale=timescale)
        comparison = summarize(window, reference, models, timescale=timescale)
        common = sorted(current['pose_steps'].keys() & comparison['pose_steps'].keys())
        rows.append(dict(window=window, candidate=current, earlier=comparison, matched_pose_boundaries=common))
    result = dict(schema='r22-native-weapon-transition-comparison.v1', producer=io.pin(__file__), candidate_plan=cr,
                  earlier_plan=er, candidate_run=nr, earlier_run=pr, settled_audit=hr, windows=rows,
                  candidate_prediction=a.candidate_prediction, comparison_prediction=a.comparison_prediction,
                  candidate_all_labels_observed=all(not row['candidate']['missing_labels'] for row in rows),
                  candidate_all_observed_identities_match=all(not row['candidate']['identity_or_model_mismatches']
                                                              for row in rows),
                  pose_phase_matched=False, full_seam_qualified=False, frames_saved=0)
    with a.out.open('x', encoding='utf8') as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(a.out), all_labels=result['candidate_all_labels_observed'],
                          held_models_match=result['candidate_all_observed_identities_match'])))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
