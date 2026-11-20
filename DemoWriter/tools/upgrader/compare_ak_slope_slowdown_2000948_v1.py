"""Compare a ramp slowdown under both stock playback modes and paired conversions."""

import argparse
from pathlib import Path
from statistics import median

from .apply_grounded_fade_cohort_v1 import dump
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .score_grounded_fade_cohort_v1 import observed


OFFSETS = range(-3, 5)


def stock_envelopes(path, prediction, blend):
    ref, pose = document(path)
    native_ref, native = document(pose['native']['path'])
    expected_cuts = {r['cut'] for r in blend['roles_by_offset'][0]['stock']}
    io.require(pose['schema'] == 'stock-ak-slowdown-pose.2000948.v1' and
               pose['study'] == blend['study'] and pose['networked_prediction'] == prediction and
               native_ref == pose['native'] and native['demo_prediction_control']['actual'] == prediction and
               native['demo_prediction_control']['restored'] and native['owned_process_closed'] and
               native['source_unchanged'] and native['runtime_unchanged'] and
               native['process_exit_code'] == native['frames_saved'] == 0 and
               {case['cut'] for case in pose['cases']} == expected_cuts and
               len(pose['cases']) == len(expected_cuts) and all(
                   [r['label']-case['cut'] for r in case['labels']] == list(OFFSETS)
                   for case in pose['cases']), 'Matching, closed stock slowdown observations required')
    envelopes = {}
    for i, off in enumerate(OFFSETS):
        steps = [case['labels'][i]['named_step'] for case in pose['cases']]
        envelopes[off] = dict(min=min(steps),median=median(steps),max=max(steps))
    peaks = [dict(cut=case['cut'],**max(case['labels'],key=lambda r:r['named_step'])) for case in pose['cases']]
    return dict(pose=ref,envelopes=envelopes,peaks=peaks)


def paired_steps(path, source, key, labels):
    ref, score = document(path)
    cohort_ref, cohort = document(score['cohort']['path'])
    io.require(cohort_ref == score['cohort'] and score['schema'] == 'relaxed-phase-batch-native-screen.v1' and
               cohort['original'] == source and any((r['pawn'],r['first']) == key
               for r in score['windows']), 'Exact paired conversion screen required')
    steps = {}
    for role, evidence in (('parent','parent_native'),('candidate','native')):
        native_ref, cases = observed(score[evidence]['path'],cohort[role],cohort_ref)
        io.require(native_ref == score[evidence], 'Paired conversion observations changed')
        steps[role] = []
        for label in labels:
            boundary = cases[key]['rows'][label]['label_boundary']
            steps[role].append(dict(label=label,named_step=boundary['root_relative_max_joint_step'],
                                    joint=boundary['root_relative_max_joint']))
    decision, = (r for r in score['windows'] if (r['pawn'],r['first']) == key)
    return dict(screen=ref,steps=steps,checks=decision['checks'],passes=decision['passes_paired_screen'])


def main():
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for field in ('blend','clock','stock-networked','stock-predicted','out'):
        parser.add_argument('--'+field,type=Path,required=True)
    parser.add_argument('--bank-edge',type=int,required=True)
    parser.add_argument('--screen',type=Path,action='append',required=True)
    args = parser.parse_args()
    blend_ref, blend = document(args.blend)
    source_ref, source = document(blend['source']['path'])
    clock_ref, clock = document(args.clock)
    cut, pawn, serial = (source[k] for k in ('cut','pawn','serial'))
    labels = [cut+off for off in OFFSETS]
    io.require(blend['schema'] == 'stock-ak-slowdown-blend-response.v1' and source_ref == blend['source'] and
               source['cohort'] == blend['cohort'] and clock['source'] == source['source'] and
               [row['source_tick'] for row in blend['roles_by_offset']] == labels[:-1],
               'Exact source clock and stock blend report required')
    window, = (w for w in clock['windows'] if (w['pawn'],w['serial']) == (pawn,serial))
    original = {r['tick']:r for r in window['rows']}
    io.require(all(original[t]['grounded'] and original[t]['phase_write'] is not None for t in labels),
               'Grounded source cycle writes required for each label')
    networked = stock_envelopes(args.stock_networked,0,blend)
    predicted = stock_envelopes(args.stock_predicted,1,blend)
    comparisons = [paired_steps(path,source['source'],(pawn,args.bank_edge),labels) for path in args.screen]
    io.require(all(r['steps']['parent'] == comparisons[0]['steps']['parent'] for r in comparisons),
               'Untouched conversion repeat differs')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    print(dump(args.out,dict(schema='ak-slope-slowdown-playback-comparison.v1',producer=io.pin(__file__),
        blend=blend_ref,source_clock=clock_ref,bank_edge=args.bank_edge,source_cycle=[original[t] for t in labels],
        stock_networked=networked,stock_predicted=predicted,conversion=comparisons,
        phase_origin_qualified=False,promoted=False)),flush=True)


if __name__ == '__main__':
    main()
