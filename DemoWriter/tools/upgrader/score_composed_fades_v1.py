"""Compare the composed demo's native measurements against the separate repairs."""

import argparse
from collections import Counter
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .score_r22_network_contact_v1 import paired_run
from .score_source_clock_carry_v1 import native_case


MEASUREMENTS = (
    'pawn_root', 'pawn_model', 'weapon_model', 'bone_order_sha256',
    'gait_joint_positions', 'weapon_root_to_pawn_wpn_distance',
    'weapon_root_to_pawn_wpn_angle_degrees', 'graph_fields',
)


def differences(reference, combined):
    io.require(reference.keys() == combined.keys(), 'Measured labels differ')
    mismatches = Counter()
    angles = {}
    for tick, before in sorted(reference.items()):
        after = combined[tick]
        mismatches.update(key for key in MEASUREMENTS if before[key] != after[key])
        a, b = before['label_boundary'], after['label_boundary']
        io.require(a.keys() == b.keys(), 'Label-boundary measurement fields differ')
        for key in (key for key in a if a[key] != b[key]):
            mismatches[key] += 1
            if key.endswith('_angle_degrees'):
                delta = abs(a[key] - b[key])
                if key not in angles or angles[key]['max_delta_degrees'] < delta:
                    angles[key] = dict(tick=tick, max_delta_degrees=delta)
    return dict(labels=len(reference), first=min(reference), last=max(reference),
                mismatch_counts=dict(mismatches), angular_maxima=angles)


def score(composition_path, combined_path, reference_paths):
    composition_ref, composition = document(composition_path)
    parts = {part['pawn']: part for part in composition['components']}
    combined_ref, run = paired_run(combined_path, composition['candidate'], 1)
    probe_ref, probe = document(run['weapon_probe_plan']['path'])
    io.require(probe_ref == run['weapon_probe_plan'] and probe['composition'] == composition_ref and
               probe['candidate'] == composition['candidate'], 'Composition probe lineage changed')
    windows = {row['paused_start_label']: row for row in run['running_windows']}
    pauses = {row['actual_paused_console_label']: row for row in run['samples']}
    io.require(len(windows) == len(pauses) == len(parts) == len(probe['source_cases']) and
               len(windows) == len(run['running_windows']) == len(run['samples']) and windows.keys() == pauses.keys(),
               'Every component needs a distinct exact native observation window')
    refs = {}
    for path in reference_paths:
        ref, report = document(path)
        observed, = report['samples']
        actor, = observed['actors']
        pawn = actor['source_wire_handle'] & 0x3fff
        io.require(pawn in parts and pawn not in refs, 'Unexpected or repeated native component reference')
        checked_ref, checked = paired_run(path, parts[pawn]['candidate'], 1)
        io.require(checked_ref == ref, 'Native component reference changed')
        refs[pawn] = ref, checked
    io.require(refs.keys() == parts.keys(), 'One native reference required per component')
    comparisons = {}
    for expected_plan in probe['source_cases']:
        plan_ref, plan = document(expected_plan['path'])
        pawn, point = plan['pawn'], plan['point']
        io.require(plan_ref == expected_plan and pawn not in comparisons and
                   [plan['first'], plan['stop']] == parts[pawn]['window'] and point in probe['points'],
                   'Bound observation plan changed')
        ref, report = refs[pawn]
        prior_probe, prior_plan = document(report['weapon_probe_plan']['path'])
        io.require(prior_probe == report['weapon_probe_plan'] and point in prior_plan['points'],
                   'Native reference must use the same source observation point')
        pause, = report['samples']
        window, = report['running_windows']
        start = point['start']
        reference = native_case(report, point, pause, window, prior_probe)
        actual = native_case(run, point, pauses[start], windows[start], probe_ref)
        comparisons[pawn] = dict(reference=ref, plan=plan_ref, **differences(reference, actual))
    return dict(schema='composed-grounded-fades-native-comparison.v1', producer=io.pin(__file__),
                composition=composition_ref, combined=combined_ref, comparison_fields=MEASUREMENTS,
                observed_client_frames_per_label=2, positions_measured_on_first_frame=True,
                labels=sum(part['labels'] for part in comparisons.values()), components=comparisons)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--composition', type=Path, required=True)
    parser.add_argument('--combined', type=Path, required=True)
    parser.add_argument('--reference', type=Path, action='append', required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    result = score(args.composition, args.combined, args.reference)
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    with args.out.open('x', encoding='utf8') as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(io.pin(args.out), flush=True)


if __name__ == '__main__':
    main()
