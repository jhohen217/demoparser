"""Compare source-selected early phase rejoins against the parent and fixed carries."""

import argparse
from pathlib import Path

from .apply_grounded_fade_cohort_v1 import dump, key
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .score_composed_fades_v1 import differences
from .score_grounded_fade_cohort_v1 import change_metrics, observed


def local_steps(kinds, first, stop):
    return {name:{'named_peak':max(r[t]['label_boundary']['root_relative_max_joint_step'] for t in range(first,stop+1)),
                  'bone_peak':max(r[t]['label_boundary']['root_relative_max_bone_step'] for t in range(first,stop+1))}
            for name,r in kinds.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('cohort','parent-native','fixed-native','early-native','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--turn-reference',type=Path,help='Native observations of the prior early rejoin')
    args = parser.parse_args()
    early_ref, early = document(args.cohort)
    fixed_ref, fixed = document(early['source_stop_comparison']['fixed_cohort']['path'])
    io.require(fixed_ref==early['source_stop_comparison']['fixed_cohort'] and fixed['parent']==early['parent'],
               'Exact early-rejoin and fixed-phase predecessor required')
    refs = {}
    refs['parent'], parent = observed(args.parent_native,early['parent'],fixed_ref)
    refs['fixed'], previous = observed(args.fixed_native,fixed['candidate'],fixed_ref)
    refs['early'], edited = observed(args.early_native,early['candidate'],early_ref)
    parts = {key(r):r for r in early['components'] if 'source_stop_adaptation' in r}
    earlier = {}
    turn = early.get('source_turn_comparison')
    io.require(bool(turn)==bool(args.turn_reference),'Deferred turn requires its measured early predecessor')
    if turn:
        prior_ref,prior = document(turn['early_cohort']['path'])
        io.require(prior_ref==turn['early_cohort'],'Exact early-rejoin predecessor required')
        refs['prior_early'],earlier = observed(args.turn_reference,prior['candidate'],prior_ref)
        parts = {k:r for k,r in parts.items() if 'direction_handoff' in r['source_stop_adaptation']}
    io.require(edited.keys()==parts.keys() and parts.keys() <= previous.keys() & parent.keys(),
               'Every adapted window needs matched original and fixed references')
    cases = []
    for k,part in parts.items():
        rows = edited[k]
        adaptation = part['source_stop_adaptation']
        restore, cut = adaptation['phase_restored_at'],adaptation['source_stop']
        base, old, new = parent[k]['rows'],previous[k]['rows'],rows['rows']
        io.require(rows['plan']==parent[k]['plan']==previous[k]['plan'] and base.keys()==new.keys()==old.keys(),
                   'Paired native source and cadence must match')
        measures = dict(parent=base,fixed=old,early=new)
        extra = {}
        if turn:
            io.require(earlier[k]['plan']==rows['plan'],'Early predecessor observed a different source window')
            measures['prior_early'] = earlier[k]['rows']
            hold = adaptation['direction_handoff']
            protected = sorted(t for t in new if t<=hold['protected_through']+1)
            extra = dict(against_early=change_metrics(measures['prior_early'],new,part['first'],part['stop']),
                         through_handoff=differences({t:old[t] for t in protected},{t:new[t] for t in protected}),
                         direction_handoff_steps=local_steps(measures,hold['tick'],hold['protected_through']+1))
        after = sorted(t for t in new if t>=restore+4)
        cases.append(dict(pawn=k[0],first=k[1],last=part['stop'],adaptation=adaptation,
                          against_original=change_metrics(base,new,part['first'],part['stop']),
                          against_fixed=change_metrics(old,new,part['first'],part['stop']),
                          rejoin_steps=local_steps(measures,restore-1,restore+3),
                          source_stop_steps=local_steps(measures,cut,cut+2),
                          after_rejoin=differences({t:base[t] for t in after},{t:new[t] for t in after}),**extra))
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    print(dump(args.out,dict(schema='early-phase-rejoin-native-comparison.v1',producer=io.pin(__file__),
                            cohort=early_ref,fixed_cohort=fixed_ref,native=refs,cases=cases)),flush=True)


if __name__ == '__main__':
    main()
