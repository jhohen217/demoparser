"""Compare each new relaxed phase window with the untouched conversion."""

import argparse
from pathlib import Path

from .apply_grounded_fade_cohort_v1 import dump, key
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .score_composed_fades_v1 import differences
from .score_grounded_fade_cohort_v1 import change_metrics, observed


# The thresholds diagnose one paired native input aid. Whole-match and
# independently calibrated animation qualification remain separate.
SWITCH_FRACTION = .5
JOINT_ALLOWANCE = .1
ATTACHMENT_ALLOWANCE = .05
ANGLE_ROUNDOFF = .00002


def score_window(part, before, after):
    first, stop = part['first'], part['stop']
    io.require(max(before) >= stop+1, 'Observed pose through the restored recipe required')
    comparison = change_metrics(before,after,first,stop,allow_short_release=True)
    steps = {name:section['root_relative_max_joint_step'] for name,section in comparison['phases'].items()}
    post = sorted(t for t in before if t >= stop+4)
    restore = differences({t:before[t] for t in post},{t:after[t] for t in post}) if post else None
    attachment = comparison['attachment'].values()
    checks = dict(
        switch=steps['entry']['candidate']['peak'] <= SWITCH_FRACTION*steps['entry']['parent']['peak'],
        carry_p95=steps['carry']['candidate']['p95'] <= steps['carry']['parent']['p95']+JOINT_ALLOWANCE,
        carry_peak=steps['carry']['candidate']['peak'] <= steps['carry']['parent']['peak']+JOINT_ALLOWANCE,
        rejoin_peak=max(before)>=stop+2 and
            steps['release']['candidate']['peak'] <= steps['release']['parent']['peak']+JOINT_ALLOWANCE,
        same_world_root=not comparison['pawn_bone_root_differences'],
        attachment=all(r['candidate_peak'] <= r['parent_peak']+ATTACHMENT_ALLOWANCE for r in attachment),
        after_rejoin=restore is not None and not (set(restore['mismatch_counts'])-restore['angular_maxima'].keys()) and
            all(r['max_delta_degrees'] <= ANGLE_ROUNDOFF for r in restore['angular_maxima'].values()),
    )
    return dict(comparison,checks=checks,after_rejoin=restore,observed_through=max(before),
                full_held_release_observed=bool(post),passes_paired_screen=all(checks.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('cohort','parent-native','candidate-native','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    args = parser.parse_args()
    ref,cohort = document(args.cohort)
    parent_ref,parent = observed(args.parent_native,cohort['parent'],ref)
    native_ref,edited = observed(args.candidate_native,cohort['candidate'],ref)
    added = {tuple(k) for k in cohort['added_windows']}
    parts = {key(r):r for r in cohort['components'] if key(r) in added}
    io.require(bool(added) and parts.keys() == parent.keys() == edited.keys() == added,
               'Every additional window requires matching parent and candidate observations')
    rows = []
    for k,part in parts.items():
        a,b = parent[k],edited[k]
        io.require(a['plan'] == b['plan'],'Exact paired source plan required')
        rows.append(dict(pawn=k[0],first=k[1],stop=part['stop'],plan=b['plan'],
                         **score_window(part,a['rows'],b['rows'])))
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    print(dump(args.out,dict(schema='relaxed-phase-batch-native-screen.v1',producer=io.pin(__file__),
        cohort=ref,parent_native=parent_ref,native=native_ref,
        acceptance=dict(switch_fraction=SWITCH_FRACTION,joint_allowance=JOINT_ALLOWANCE,
                        attachment_allowance=ATTACHMENT_ALLOWANCE,angular_roundoff=ANGLE_ROUNDOFF),
        labels=sum(row['labels'] for row in rows),windows=rows,all_windows_pass=all(r['passes_paired_screen'] for r in rows),
        promoted=False)),flush=True)


if __name__ == '__main__':
    main()
