"""Freeze source-conditioned continuity limits before a new candidate run.

Running lead-in, scored labels, coverage and all-bone metrics are explicit in
the plan. No skipped label is interpolated and no candidate value fits a limit.
This is an outlier screen, not original-pose or rendered-visibility proof.
"""
import argparse
import collections
import json
import math
from pathlib import Path
import time

from .current_capture_2000938 import destination_dockcase_v1 as io
from .native_label_seam_screen_v1 import boundary_rows,load_audit,same_capture
from .numeric_report_io_v1 import document

METRICS={
    'root_relative_max_joint_step':'position_epsilon',
    'root_relative_max_joint_angle_degrees':'angle_epsilon_degrees',
    'root_relative_max_bone_step':'position_epsilon',
    'root_relative_max_angle_degrees':'angle_epsilon_degrees',
}


def observed_label_rate(observation):
    rows=observation['running_windows'][0]['rows']
    io.require(len(rows)>=2,'Running rate needs multiple observations')
    elapsed=rows[-1]['elapsed_wall_seconds']-rows[0]['elapsed_wall_seconds']
    delta=rows[-1]['demo_label']-rows[0]['demo_label']
    io.require(elapsed>0 and delta>0,'Positive observed running span required')
    return delta/elapsed


def select_window(audit,rules,window,start):
    lo,hi=window['labels']
    io.require(type(lo)is int and type(hi)is int and start+rules['seek_warmup_labels']<lo<=hi,
               'Scored window must follow the planned running lead-in')
    all_rows=boundary_rows(audit,rules,[start]);selected={}
    for row in all_rows:
        if lo<=row['demo_label']<=hi:
            io.require(row['demo_label']not in selected,'Unique boundary per scored label required')
            if row['exclusion']is None:
                motion=row.get('source_kinematics')or{}
                step=motion.get('world_step_per_server_tick')
                io.require(type(step)in(int,float)and math.isfinite(step)and step>=0,
                           'Finite source world motion required')
                if step>window['source_world_step_maximum']:
                    row=dict(row,group=None,exclusion='source_world_motion')
            if row['exclusion']is None:
                io.require(all(type(row['metrics'].get(k))in(int,float)and
                               math.isfinite(row['metrics'][k])and row['metrics'][k]>=0 for k in METRICS),
                           'Complete finite joint and all-bone seam metrics required')
            selected[row['demo_label']]=row
    eligible=[r for r in selected.values()if r['exclusion']is None]
    size=hi-lo+1
    return dict(rows=list(selected.values()),missing_labels=sorted(set(range(lo,hi+1))-selected.keys()),
                excluded=dict(collections.Counter(r['exclusion']for r in selected.values()if r['exclusion'])),
                expected_pairs=size,eligible_pairs=len(eligible),eligible_fraction=len(eligible)/size,
                coverage_passed=len(eligible)>=window['minimum_pairs']and len(eligible)/size>=window['minimum_fraction'])


def calibrate(window,rule):
    io.require(window['coverage_passed'],'Reference window has insufficient source-conditioned coverage')
    io.require(type(rule['multiplier'])in(int,float)and math.isfinite(rule['multiplier'])and rule['multiplier']>=1 and
               all(type(rule[k])in(int,float)and math.isfinite(rule[k])and rule[k]>=0
                   for k in ('position_epsilon','angle_epsilon_degrees')),'Finite predeclared envelope margins required')
    groups=collections.defaultdict(list)
    for row in window['rows']:
        if row['exclusion']is None:groups[row['group']].append(row['metrics'])
    result={}
    for key,values in groups.items():
        maxima={k:max(r[k]for r in values)for k in METRICS}
        if rule.get('maximum_genuine_metrics'):
            io.require(all(maxima[k]<=rule['maximum_genuine_metrics'][k]for k in METRICS),
                       'Genuine reference exceeds predeclared sanity ceilings')
        result[key]=dict(pairs=len(values),covered=len(values)>=rule['minimum_pairs_per_group'],
                         genuine_maxima=maxima,
                         limits={k:rule['multiplier']*v+rule[METRICS[k]]for k,v in maxima.items()})
    io.require(result and all(g['covered']for g in result.values()),'Every observed genuine group needs enough reference pairs')
    return result


def compare(window,groups):
    rows=[]
    for row in window['rows']:
        row=dict(row)
        if row['exclusion']is not None:row['classification']='excluded'
        elif row['group']not in groups or not groups[row['group']]['covered']:
            row['classification']='uncovered_reference_group'
        else:
            row['exceeded_metrics']=[k for k in METRICS if row['metrics'][k]>groups[row['group']]['limits'][k]]
            row['classification']='outside_genuine_envelope'if row['exceeded_metrics']else'within_genuine_envelope'
        rows.append(row)
    return dict(rows=rows,counts=dict(collections.Counter(r['classification']for r in rows)),
                passed=window['coverage_passed']and bool(rows)and
                       all(r['classification']=='within_genuine_envelope'for r in rows))


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('mode',choices=['calibrate','compare'])
    for name in ('plan','audit','out'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--calibration',type=Path)
    a=p.parse_args(argv)
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase seam report required')
    io.ordinary_path(a.out.parent,(io.SCRATCH,))
    pr,plan=io.document(a.plan);ar,audit,observation=load_audit(a.audit)
    # This also verifies restoration and natural-exit metadata, independently
    # of a capture report's state label.
    from .native_pose_repeatability_v1 import samples
    samples(observation)
    capture=plan['capture']
    mode='reference'if a.mode=='calibrate'else'candidate'
    section=plan[mode]
    label_rate=observed_label_rate(observation)
    if capture.get('maximum_demo_labels_per_second')is not None:
        io.require(label_rate<=capture['maximum_demo_labels_per_second'],
                   'Playback did not meet the planned slower observation rate')
    io.require(observation['requested_observer_modes']==[capture['camera']]and
               observation['fixed_frame_time']==capture['frame_time']and observation['fps_limit']==capture['fps_limit']and
               observation['observer_preroll_ticks']==capture['observer_preroll_ticks']and
               len(observation['running_windows'])==1 and
               observation['running_windows'][0]['timescale']==capture['run_timescale']and
               observation['running_windows'][0]['wall_seconds']==section.get('run_seconds',capture['run_seconds']),
               'Capture settings differ from the predeclared plan')
    io.require(observation['running_windows'][0]['sample_limit']==capture.get('sample_limit',1000),
               'Running observation budget differs from the plan')
    io.require(audit['candidate']==section['demo']and
               observation['running_windows'][0]['requested_tick']==section['start'],
               'Observed demo/start differs from the plan')
    window=select_window(audit,plan['eligibility'],section['window'],section['start'])
    result=dict(schema='fixed-window-source-conditioned-native-seam-screen.v1',mode=a.mode,
                producer=io.pin(__file__),plan=pr,audit=ar,window=window,metrics=list(METRICS),
                observed_demo_labels_per_second=label_rate,
                conversion_qualified=False,renderer_qualified=False,promoted=False,limitations=plan['limitations'])
    if a.mode=='calibrate':
        io.require(a.calibration is None and observation['schema']=='owned-readonly-genuine-control-playback.2000943.v1'and
                   audit['source']==audit['candidate'],'Genuine playback alone can calibrate limits')
        io.require(not Path(plan['candidate']['observation']).exists(),'Calibration must precede the candidate observation')
        result['groups']=calibrate(window,plan['envelope']);result['sealed_at_unix_ns']=time.time_ns()
    else:
        io.require(a.calibration is not None,'Frozen genuine calibration required')
        cr,calibration=document(a.calibration)
        io.require(calibration['mode']=='calibrate'and calibration['plan']==pr and calibration['producer']==io.pin(__file__),
                   'Frozen calibration uses different plan or scorer')
        _,_,reference=load_audit(Path(calibration['audit']['path']));samples(reference);same_capture(reference,observation)
        io.require(audit['observation']['path']==plan['candidate']['observation']and
                   (observation['process_birth_filetime']-116444736000000000)*100>calibration['sealed_at_unix_ns'],
                   'Candidate process must start after the frozen calibration')
        result.update(calibration=cr,comparison=compare(window,calibration['groups']))
    io.require(io.pin(a.plan)==pr and io.pin(a.audit)==ar,'Seam inputs changed')
    a.out.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    print(json.dumps(dict(report=io.pin(a.out),coverage=window['coverage_passed'],eligible_pairs=window['eligible_pairs'],
                         groups=result.get('groups'),comparison=result.get('comparison',{}).get('counts'))))
    return 0 if a.mode=='calibrate'or result['comparison']['passed']else 1


if __name__=='__main__':raise SystemExit(main())
