"""Compare source-confirmed fade proposals and verify retained poses in one build."""

import argparse
import math
from pathlib import Path

from .apply_grounded_fade_cohort_v1 import dump, key
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .score_composed_fades_v1 import differences
from .score_r22_network_contact_v1 import paired_run
from .score_source_clock_carry_v1 import native_case, summary


def observed(path, demo, cohort):
    native, run = paired_run(path,demo,1)
    probe_ref, probe = document(run['weapon_probe_plan']['path'])
    io.require(probe_ref == run['weapon_probe_plan'] and probe['composition'] == cohort and
               probe['candidate'] == demo and run['source_plan_unchanged'],
               'Exact cohort observer plan required')
    windows = {r['paused_start_label']:r for r in run['running_windows']}
    pauses = {r['actual_paused_console_label']:r for r in run['samples']}
    io.require(windows.keys() == pauses.keys() and len(windows) == len(probe['source_cases']) ==
               len(run['samples']) == len(run['running_windows']), 'Cohort observation count differs')
    observations = {}
    for expected in probe['source_cases']:
        ref, plan = document(expected['path'])
        point = plan['point']
        start = point['start']
        io.require(ref == expected and key(plan) not in observations and point in probe['points'],
                   'Exact distinct source case required')
        observations[key(plan)] = dict(plan=ref,start=start,
                                       rows=native_case(run,point,pauses[start],windows[start],probe_ref))
    return native, observations


def retained_observation(path, part, plan_ref, plan):
    ref, run = paired_run(path,part['candidate'],1)
    probe_ref, probe = document(run['weapon_probe_plan']['path'])
    pause, = run['samples']
    window, = run['running_windows']
    io.require(probe_ref == run['weapon_probe_plan'] and plan['point'] in probe['points'] and
               (probe.get('paired_plan') == plan_ref or plan_ref in probe.get('source_cases', [])),
               'Retained native reference must match the exact cohort case')
    return ref, native_case(run,plan['point'],pause,window,probe_ref)


def change_metrics(before, after, first, stop, *, allow_short_release=False):
    io.require(before.keys() == after.keys(), 'Paired native labels differ')
    io.require(all(all(row[k] == after[t][k] for k in ('pawn_model','weapon_model','bone_order_sha256'))
                   for t,row in before.items()), 'Fade changed the paired rig or weapon model')
    ranges = (
        ('prefix',min(before),first-1), ('entry',first,first+1), ('carry',first+2,stop-2),
        ('release',stop-1,stop+2), ('post',stop+3,max(before)),
    )
    phases = {}
    for name, start, end in ranges:
        if allow_short_release:
            end = min(end,max(before))
            if end < start:
                continue
        ticks = range(start,end+1)
        phases[name] = dict(first=start,last=end)
        for field in ('root_relative_max_joint_step','root_relative_max_bone_step'):
            phases[name][field] = dict(
                parent=summary([before[t]['label_boundary'][field] for t in ticks]),
                candidate=summary([after[t]['label_boundary'][field] for t in ticks]))
    attachment = {field:dict(parent_peak=max(r[field] for r in before.values()),
                             candidate_peak=max(r[field] for r in after.values()),
                             max_delta=max(abs(r[field]-after[t][field]) for t,r in before.items()))
                  for field in ('weapon_root_to_pawn_wpn_distance','weapon_root_to_pawn_wpn_angle_degrees')}
    roots = [dict(tick=t,distance=math.dist(row['pawn_root'],after[t]['pawn_root']))
             for t,row in sorted(before.items()) if row['pawn_root'] != after[t]['pawn_root']]
    return dict(labels=len(before),phases=phases,attachment=attachment,pawn_bone_root_differences=roots)


def main():
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('cohort','parent','combined','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--reference',type=Path,action='append',required=True)
    parser.add_argument('--repeat-parent',type=Path,action='append',default=[])
    args = parser.parse_args()
    cohort_ref, cohort = document(args.cohort)
    parts = {key(row):row for row in cohort['components']}
    original_ref, original = observed(args.parent,cohort['parent'],cohort_ref)
    combined_ref, combined = observed(args.combined,cohort['candidate'],cohort_ref)
    io.require(combined.keys() == parts.keys() and original.keys() == {k for k,part in parts.items() if 'build' not in part},
               'Capture must cover all edited windows and their fresh parent controls')
    repeats = []
    for repeated_path in args.repeat_parent:
        repeated_ref, repeated = observed(repeated_path,cohort['parent'],cohort_ref)
        for k, row in repeated.items():
            original_row = original[k]
            io.require(original_row['plan'] == row['plan'],'Repeat measured a different source case')
            comparison = differences(original_row['rows'],row['rows'])
            repeats.append(dict(pawn=k[0],first=k[1],reference=repeated_ref,comparison=comparison))
    also = {}
    starts = {(pawn,row['start']):(pawn,first) for (pawn,first),row in combined.items()}
    for path in args.reference:
        _, run = document(path)
        sample, = run['samples']
        actor, = sample['actors']
        k = starts[actor['source_wire_handle'] & 0x3fff,sample['actual_paused_console_label']]
        io.require(k not in also,'Duplicate retained native reference')
        also[k] = path
    io.require(also.keys() == parts.keys() - original.keys(),'Every retained component needs one native reference')
    rows = []
    for k,part in parts.items():
        observation = combined[k]
        expected_plan = observation['plan']
        plan_ref, plan = document(expected_plan['path'])
        io.require(plan_ref == expected_plan and key(plan) == k,'Cohort source case changed')
        if k in original:
            io.require(original[k]['plan'] == plan_ref,'Parent measured a different source case')
            result = change_metrics(original[k]['rows'],observation['rows'],part['first'],part['stop'])
        else:
            ref, reference = retained_observation(also[k],part,plan_ref,plan)
            comparison = differences(reference,observation['rows'])
            result = dict(reference=ref,labels=comparison['labels'],comparison=comparison)
        rows.append(dict(pawn=part['pawn'],first=part['first'],stop=part['stop'],**result))
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    print(dump(args.out,dict(schema='grounded-fade-cohort-native-comparison.v1',producer=io.pin(__file__),
                            cohort=cohort_ref,parent=original_ref,combined=combined_ref,parent_repeats=repeats,
                            components=rows,labels=sum(row['labels'] for row in rows))),flush=True)


if __name__ == '__main__':
    main()
