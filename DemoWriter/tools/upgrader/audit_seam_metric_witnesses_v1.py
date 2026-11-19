"""Attribute each sealed seam metric to its own physical-bone witness.

Translation and rotation maxima can belong to different bones. This diagnostic
recomputes the existing four metrics; it changes no limits or classifications.
"""
import argparse
import json
import math
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .diagnose_source_sampled_seams_v1 import records, recompute
from .numeric_report_io_v3 import document
from .readonly_pose_metrics_v1 import JOINTS, angle, relative_records


def witnesses(names, before, after):
    io.require(len(names) == len(before) == len(after) and len(set(names)) == len(names),
               'One exact unique physical bone order required')
    a, b = (relative_records(dict(records=r)) for r in (before, after))
    distances = [math.dist(x[0], y[0]) for x, y in zip(a, b)]
    angles = [angle(x[1], y[1]) for x, y in zip(a, b)]
    joints = [i for i, name in enumerate(names) if name in JOINTS]
    io.require(bool(joints), 'Named joint subset required')
    result = {}
    for metric, values, scope in (
        ('root_relative_max_bone_step', distances, range(len(names))),
        ('root_relative_max_angle_degrees', angles, range(len(names))),
        ('root_relative_max_joint_step', distances, joints),
        ('root_relative_max_joint_angle_degrees', angles, joints),
    ):
        at = max(scope, key=values.__getitem__)
        result[metric] = dict(bone=names[at], index=at, raw_value=values[at])
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('diagnosis', 'out'):
        parser.add_argument('--' + name, required=True, type=Path)
    args = parser.parse_args(argv)
    diagnosis_ref, diagnosis = document(args.diagnosis)
    comparison_ref, comparison = document(diagnosis['comparison']['path'])
    io.require(comparison_ref == diagnosis['comparison'], 'Exact diagnosed comparison required')
    audit_ref, audit = document(comparison['audit']['path'])
    io.require(audit_ref == comparison['audit'], 'Exact motion audit required')
    native_ref, native = document(audit['observation']['path'])
    io.require(native_ref == audit['observation'], 'Exact native observation required')
    first = {}
    for window in native['running_windows']:
        for row in window['rows']:
            first.setdefault(row['demo_label'], row)
    compared = {(r['previous_demo_label'], r['demo_label']): r for r in comparison['rows']}
    details = []
    for detail in diagnosis['focus_pairs']:
        lo, hi = detail['pair']
        before, after = first[lo], first[hi]
        io.require(recompute(before, after) == detail['physical'],
                   'Every original physical diagnosis must reproduce exactly')
        ah, bh = (r['graph_fields']['_observed_body_pose_history'] for r in (before, after))
        metrics = witnesses(ah['physical_rig_metadata']['names'],
                            records(ah['physical_transforms_hex']), records(bh['physical_transforms_hex']))
        for metric, witness in metrics.items():
            io.require(witness['raw_value'] == after['label_boundary'][metric],
                       'Metric-specific witness must reproduce the original metric')
        row = compared[(lo, hi)]
        elapsed = row['observer_time']['elapsed_nominal_ticks']
        violations = []
        for violation in detail['violations']:
            metric = violation['metric'].removesuffix('_per_observer_tick')
            witness = metrics[metric]
            actual = witness['raw_value'] / elapsed
            io.require(actual == violation['actual'], 'Exact normalized violation required')
            violations.append(dict(violation, physical_bone=witness['bone'], physical_index=witness['index']))
        details.append(dict(pair=[lo, hi], classification=detail['classification'],
                            metrics=metrics, violations=violations))
    io.require(len(details) == diagnosis['focus_gate']['expected_pairs'], 'Full focus scope required')
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase output required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    result = dict(schema='sealed-seam-metric-specific-witnesses.v1', producer=io.pin(__file__),
                  physical_metric_producer=io.pin(Path(__file__).with_name('readonly_pose_metrics_v1.py')),
                  diagnosis=diagnosis_ref, comparison=comparison_ref, observation=native_ref,
                  focus_gate=diagnosis['focus_gate'], focus_pairs=details,
                  failures=[r for r in details if r['violations']],
                  all_four_metrics_recomputed=True, thresholds_changed=False,
                  classifications_changed=False, conversion_qualified=False)
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), failures=result['failures'])))


if __name__ == '__main__':
    main()
