"""Inspect source eye/body conditioning without changing a frozen seam gate.

Fixed unshifted and preceding-label chords are explanatory diagnostics only.
They neither relocate samples nor establish an exact bone-evaluation epoch.
"""
import argparse
import json
import math
from pathlib import Path
import statistics

from .current_capture_2000938 import destination_dockcase_v1 as io
from .component_seam_dataset_v2 import load_audit, measured_rows
from .diagnose_prediction_pose_timing_v2 import chord
from .numeric_report_io_v1 import document
from .source_aim_values_v1 import source_angles


def first_rows(audit):
    result = {}
    for row in audit['rows']:
        result.setdefault(row['demo_label'], row)
    return result


def angles(row):
    return source_angles(row['source_motion']['m_angEyeAngles'],
                         row['source_motion']['m_angRotation'])


def aim_step(previous, current):
    return math.degrees(2*math.asin(min(1, chord(angles(previous), angles(current), 1)/2)))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('design', 'comparison', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args(argv)
    dr, design = document(args.design)
    cr, comparison = document(args.comparison)
    io.require(comparison['design'] == dr and comparison['mode'] == 'candidate',
               'Exact original candidate comparison required')
    calr, calibration = document(comparison['calibration']['path'])
    io.require(calr == comparison['calibration'] and calibration['design'] == dr,
               'Exact frozen original calibration required')
    ar, audit, native = load_audit(Path(comparison['audit']['path']))
    io.require(ar == comparison['audit'] and audit['candidate'] == design['candidate'],
               'Exact unchanged candidate sample provenance required')
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH)
               and not args.out.exists(), 'Fresh Dockcase diagnostic required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    radii = []
    for sample in native['samples']:
        for actor in sample['actors']:
            bone = actor['pawn']
            points = [bone['records'][bone['names'].index(name)][:3]
                      for name in ('head_0', 'eye_target')]
            radii.append(math.dist(*points))
    io.require(radii, 'Direct paused head/eye geometry required')
    radius = statistics.median(radii)
    original = first_rows(audit)
    lo, hi = design['candidate_capture']['focus_labels']
    focus = []
    for row in comparison['rows']:
        if not lo <= row['demo_label'] <= hi:
            continue
        label = row['demo_label']
        fixed = {}
        for lag in (0, 1):
            before, after = original.get(label-1-lag), original.get(label-lag)
            if before is None or after is None:
                fixed[str(lag)] = dict(available=False)
                continue
            expected = chord(angles(before), angles(after), radius)
            actual = row['metrics']['root_relative_max_bone_step']
            fixed[str(lag)] = dict(available=True, source_relative_aim_step_degrees=aim_step(before, after),
                                   expected_eye_chord_units=expected, actual_maximum_bone_step_units=actual,
                                   maximum_bone=row['metrics']['root_relative_max_bone'],
                                   absolute_difference_units=abs(actual-expected))
        limits = calibration['groups'].get(row['group'], {}).get('metric_limits', {})
        exceeded = {k: dict(measured=v, limit=limits[k]['limit'])
                    for k, v in (row.get('observer_time', {}).get('observer_time_metrics') or {}).items()
                    if k in limits and v > limits[k]['limit']}
        focus.append(dict(pair=[row['previous_demo_label'], label], classification=row['classification'],
                          eye_step=row['source_kinematics']['eye_angle_max_step_per_server_tick'],
                          body_yaw_change=row['source_kinematics']['body_yaw_change_degrees'],
                          maximum_joint=row['metrics']['root_relative_max_joint'],
                          exceeded=exceeded, fixed_lag_chord_diagnostics=fixed))
    training = []
    for entry in design['training']:
        rr, reference, observation = load_audit(Path(entry['audit']['path']))
        io.require(rr == entry['audit'], 'Frozen training audit changed')
        by_label = first_rows(reference)
        rows = measured_rows(reference, design['eligibility'], entry['starts'], design['clock_policy'])
        groups = {}
        for row in rows:
            if row['group'] is None:
                continue
            group = groups.setdefault(row['group'], dict(pairs=0, maximum_absolute_body_yaw_change=0.,
                                                          maximum_relative_aim_step_degrees=0.))
            group['pairs'] += 1
            group['maximum_absolute_body_yaw_change'] = max(group['maximum_absolute_body_yaw_change'],
                                                            abs(row['source_kinematics']['body_yaw_change_degrees']))
            group['maximum_relative_aim_step_degrees'] = max(group['maximum_relative_aim_step_degrees'],
                aim_step(by_label[row['previous_demo_label']], by_label[row['demo_label']]))
        training.append(dict(audit=rr, groups=groups))
    io.require(io.pin(args.design) == dr and io.pin(args.comparison) == cr,
               'Original diagnostic inputs changed')
    report = dict(schema='component-source-aim-conditioning-diagnostic.v1', producer=io.pin(__file__),
                  design=dr, comparison=cr, calibration=calr, source_audit=ar,
                  source_angle_producer=io.pin(Path(__file__).with_name('source_aim_values_v1.py')),
                  chord_producer=io.pin(Path(__file__).with_name('diagnose_prediction_pose_timing_v2.py')),
                  radius_measurements=radii, radius_median=radius, all_focus_pairs=focus,
                  training_source_ranges=training,
                  source_input_kind='Recorded source eye/body angles through the existing float32 source-angle mapping;not a new full-task decode.',
                  interpretation='An eye-step group can contain different relative eye/body Aim changes. Chords at fixed lags0and1 are diagnostics;all original observations,limits and failures stay unchanged.',
                  sample_selection='Every predeclared focus pair,including passes;all frozen training groups.',
                  offset_applied=0, thresholds_changed=False, converter_changed=False,
                  bone_completion_timestamp_qualified=False, source_pose_accuracy_qualified=False,
                  seam_qualified=False, conversion_qualified=False, promoted=False)
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), focus_pairs=len(focus),
                          failed_pairs=[r['pair'] for r in focus if r['exceeded']])))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
