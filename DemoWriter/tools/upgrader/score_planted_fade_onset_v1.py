"""Compare fixed-cadence planted onset against the measured phase alternatives."""

import argparse
from pathlib import Path

from .apply_grounded_fade_cohort_v1 import dump, key
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .score_composed_fades_v1 import differences
from .score_early_phase_rejoin_v1 import local_steps
from .score_grounded_fade_cohort_v1 import change_metrics, observed


def main():
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('cohort','parent-native','fixed-native','early-native','planted-native','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    args = parser.parse_args()
    ref,current = document(args.cohort)
    early_ref,early = document(current['base_cohort']['path'])
    fixed_ref,fixed = document(early['source_stop_comparison']['fixed_cohort']['path'])
    part, = [r for r in current['components'] if 'planted_onset' in r]
    io.require(early_ref==current['base_cohort'] and fixed_ref==early['source_stop_comparison']['fixed_cohort'] and
               current['parent']==early['parent']==fixed['parent'] and current['base']==early['candidate'] and
               current['checks']['all_pool_slots_and_payloads_verified'],'Exact authored-blend comparison lineage required')
    sources = [('parent',args.parent_native,fixed['parent'],fixed_ref),
               ('fixed',args.fixed_native,fixed['candidate'],fixed_ref),
               ('early',args.early_native,early['candidate'],early_ref),
               ('planted',args.planted_native,current['candidate'],ref)]
    observations,native,plans = {},{},{}
    for name,path,demo,cohort in sources:
        native[name], rows = observed(path,demo,cohort)
        target = rows[key(part)]
        observations[name],plans[name] = target['rows'],target['plan']
    onset,end = part['planted_onset'],part['stop']
    base = observations['parent']
    fixed_rows = observations['fixed']
    variant = observations['planted']
    io.require(all(p==plans['planted'] for p in plans.values()) and
               all(r.keys()==base.keys() for r in observations.values()),'Matched source, held state and labels required')
    before = [t for t in base if t<=onset]
    after = [t for t in base if t>=end+4]
    comparisons = {name:change_metrics(r,variant,part['first'],end) for name,r in observations.items()
                   if name!='planted'}
    report = dict(schema='planted-fade-onset-native-comparison.v1',producer=io.pin(__file__),cohort=ref,
                  native=native,pawn=part['pawn'],first=part['first'],onset=onset,last=end,
                  cadence_matches_fixed_through_onset=differences({t:fixed_rows[t] for t in before},
                                                                   {t:variant[t] for t in before}),
                  after_release=differences({t:base[t] for t in after},{t:variant[t] for t in after}),
                  fade_steps=local_steps(observations,onset+1,end+2),comparisons=comparisons)
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    print(dump(args.out,report),flush=True)


if __name__ == '__main__':
    main()
