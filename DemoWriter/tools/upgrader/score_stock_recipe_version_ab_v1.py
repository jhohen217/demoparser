"""Compare native gait and continuity in the audited stock recipe A/B study."""

import argparse
import collections
import json
import math
from pathlib import Path

from .build_stock_recipe_version_ab_v1 import FIRST, POSITIVE_PHASE_SHIFT, RESTORE, TAKEOFF
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939.readonly_pose_2000948_v1 import CLIENT_SHA
from .numeric_report_io_v1 import document
from .readonly_pose_metrics_v1 import GAIT_JOINTS


VERSION = 'm_nSerializePoseRecipeVersionAG2'
LABELS = range(FIRST - 2, RESTORE + 7)


def measure(path, demo, study, version, *, prediction=1):
    ref, run = document(path)
    io.require(run['demo'] == demo and run['state'] == 'observations_collected' and not run['failures'] and
               run['modules']['client.dll']['sha256'] == CLIENT_SHA and
               run['process_exit_code'] == run['frames_saved'] == run['process_memory_writes'] == 0 and
               run['engine_function_calls'] == 0 and not run['dll_injection'] and
               run['demo_prediction_control']['actual'] == prediction and run['fps_limit'] == 30 and
               run['requested_observer_modes'] == [3] and run['selected_pawns'] == [study['pawn']] and
               all(run[key] for key in ('owned_process_closed', 'alias_removed',
                   'demo_prediction_control_restored', 'fps_limit_controls_restored', 'source_unchanged',
                   'runtime_unchanged', 'adapter_sources_unchanged', 'frame_time_controls_restored')),
               'Exact current read-only native playback required')
    window, = (w for w in run['running_windows'] if w['paused_start_label'] == TAKEOFF - 8)
    control = window['frame_time_control']
    io.require(window['timescale'] == .125 and window['paused_end_clock_matches_console'] and
               not window['sample_limit_reached'] and control['requested'] == control['actual'] == .0078125 and
               control['restored'], 'Exact paused clock and fixed playback cadence required')
    grouped = collections.defaultdict(list)
    for row in window['rows']:
        if row['demo_label'] in LABELS:
            io.require(row['observer_target_bracketed'] and row['pawn_wire_handle'] == study['pawn_wire_handle'],
                       'Wrong native target generation')
            grouped[row['demo_label']].append(row)
    io.require(list(grouped) == list(LABELS), 'Missing exact native label')
    for tick, frames in grouped.items():
        edge = frames[0]['label_boundary']
        io.require(len(frames) == 2 and frames[1]['client_frame'] == frames[0]['client_frame'] + 1 and
                   edge['previous_demo_label'] == tick - 1 and edge['previous_lifetime_and_models_match'] and
                   set(frames[0]['gait_joint_positions']) == set(GAIT_JOINTS), 'Incomparable native cadence or pose')
    versions = {tick: [r['graph_fields'][VERSION] for r in frames] for tick, frames in grouped.items()}
    io.require(all(values == [version if FIRST <= tick < RESTORE else 65539] * 2
                   for tick, values in versions.items()), 'Native version intervention or restoration differs')
    return ref, grouped, versions


def compare(stock, probe):
    rows = []
    for tick in LABELS:
        reference, candidate = stock[tick], probe[tick]
        for a, b in zip(reference, candidate, strict=True):
            io.require(all(a[k] == b[k] for k in ('pawn_wire_handle', 'active_weapon_wire_handle',
                       'pawn_model', 'weapon_model', 'bone_order_sha256')), 'Native model or weapon differs')
        a, b = reference[0], candidate[0]
        root_errors = [math.dist(a['pawn_root'], b['pawn_root']) for a, b in zip(reference, candidate, strict=True)]
        joints = {joint: math.dist(a['gait_joint_positions'][joint]['root_relative'],
                                   b['gait_joint_positions'][joint]['root_relative']) for joint in GAIT_JOINTS}
        named_a, named_b = a.get('named_joint_positions', {}), b.get('named_joint_positions', {})
        io.require(named_a.keys() == named_b.keys(), 'Comparable named joint observations required')
        named = {joint: math.dist(named_a[joint]['root_relative'], named_b[joint]['root_relative'])
                 for joint in named_a}
        rows.append(dict(tick=tick, root_errors=root_errors, joint_errors=joints,
                         named_joint_errors=named,
                         stock_joint_step=a['label_boundary']['root_relative_max_joint_step'],
                         probe_joint_step=b['label_boundary']['root_relative_max_joint_step'],
                         stock_bone_step=a['label_boundary']['root_relative_max_bone_step'],
                         probe_bone_step=b['label_boundary']['root_relative_max_bone_step'],
                         stock_weapon_anchor=[r['weapon_root_to_pawn_wpn_distance'] for r in reference],
                         probe_weapon_anchor=[r['weapon_root_to_pawn_wpn_distance'] for r in candidate]))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('study', 'stock', 'high', 'low', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--phase-study', type=Path)
    parser.add_argument('--phase-playback', type=Path)
    args = parser.parse_args()
    io.require(bool(args.phase_study) == bool(args.phase_playback), 'Both phase control receipts required')
    study_ref, study = document(args.study)
    stock_ref, stock, versions = measure(args.stock, study['source'], study, 65539)
    report = dict(study=study_ref, stock=stock_ref, stock_versions=versions, source_labels=list(LABELS),
                  first=FIRST, takeoff=TAKEOFF, restore=RESTORE, variants={}, frames_saved=0)
    measurements = {version: measure(path, study['probes'][str(version)]['candidate'], study, version)
                    for path, version in ((args.high, 65538), (args.low, 2))}
    for version, (ref, probe, versions) in measurements.items():
        rows = compare(stock, probe)
        report['variants'][str(version)] = dict(native=ref, versions=versions, rows=rows,
            peak_root_error=max(max(row['root_errors']) for row in rows),
            peak_gait_joint_error=max(max(row['joint_errors'].values()) for row in rows),
            crouch_steps=[rows[tick - LABELS.start] for tick in (TAKEOFF + 1, TAKEOFF + 2)])
    if args.phase_study:
        phase_study_ref, phase_study = document(args.phase_study)
        phase = phase_study['probes']['2-phase']
        io.require(all(phase_study[k] == study[k] for k in ('source', 'recording', 'stock_context',
                       'pawn', 'pawn_wire_handle', 'first', 'takeoff', 'restore')) and
                   phase['sampler_phase_offset'] == POSITIVE_PHASE_SHIFT, 'Incomparable phase control')
        phase_ref, phase_frames, phase_versions = measure(args.phase_playback, phase['candidate'], study, 2)
        io.require(phase_versions == report['variants']['2']['versions'], 'Different native version timing')
        rows = compare(measurements[2][1], phase_frames)
        report['phase_control'] = dict(study=phase_study_ref, native=phase_ref, offset=POSITIVE_PHASE_SHIFT,
            rows=rows, peak_root_error=max(max(row['root_errors']) for row in rows),
            peak_gait_joint_error=max(max(row['joint_errors'].values()) for row in rows))
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    with args.out.open('x', encoding='utf8') as file:
        json.dump(report, file, indent=2, allow_nan=False)
        file.write('\n')


if __name__ == '__main__':
    main()
