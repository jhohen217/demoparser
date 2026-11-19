"""Declare native landing observations for the middle air-turn input bracket.

All three repeats of both signs are required, chosen without pose output.
Each window begins eight recorded labels before landing. This is a six-window
diagnostic, not a claim that all18 input trials are natively qualified.
"""
import argparse
import json
from pathlib import Path
import sys
import time

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .source_player_name_v1 import resolve


def select(outcome, motion):
    expected=[(sign+'_airturn_end_'+str(end),repeat)
              for sign in ('positive','negative') for end in (72,74,76) for repeat in range(3)]
    io.require([(w['case'],w['repeat'])for w in outcome['windows']]==expected==
               [(w['case'],w['repeat'])for w in motion['windows']], 'Every prescribed source trial required')
    selected=[]
    for summary,window in zip(outcome['windows'],motion['windows'],strict=True):
        if not summary['case'].endswith('_74'):continue
        io.require(summary['one_takeoff_and_landing'],'A single source jump/landing required')
        landing,=[e for e in summary['transitions']if e['kind']=='landing']
        start=landing['tick']-8
        io.require(set(range(start,start+32))<={r['tick']for r in window['rows']},'All32 fixed source labels required')
        selected.append(dict(case=summary['case'],repeat=summary['repeat'],start=start,end=start+31,source_landing=landing))
    io.require(len(selected)==6 and [w['start']for w in selected]==sorted({w['start']for w in selected}),
               'Six unique ordered windows required')
    return selected


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('outcome','design','out'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);orr,outcome=document(args.outcome);dr,design=io.document(args.design)
    cr,control=document(outcome['control']['path']);mr,motion=document(outcome['motion']['path'])
    io.require(cr==outcome['control']and mr==outcome['motion']and control['recorded_demo']==outcome['source']==motion['source']
               and outcome['every_window_jumped_and_landed']and control['owned_process_closed']and control['process_exit_code']==0
               and control['planned_weapon_control']['settings_restored'],'Exact closed source acquisition required')
    selected=select(outcome,motion)
    io.require(args.out.is_absolute()and args.out.is_relative_to(io.SCRATCH)and not args.out.exists(),'Fresh Dockcase selection required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,));args.out.mkdir()
    local=control['local_player'];identity=resolve(outcome['source'],local['pawn_index'],local['pawn_wire_handle'],selected[0]['start'],args.out/'temporary-name-query.json')
    schedule_ref,schedule=io.document(design['training_schedule']['path']);io.require(schedule_ref==design['training_schedule'],'Frozen130 schedule changed')
    template_ref,template=io.document(io.SCRATCH/'landing-draw-diagnostic-2000947-v1.plan.json');batches=[]
    for offset in range(0,6,2):
        windows=selected[offset:offset+2];prefix=args.out/f'batch{offset//2:02d}';pp=prefix.with_suffix('.plan.json')
        plan=dict(template,source=outcome['source'],original_source=outcome['source'],previous=template_ref,
                  windows=[dict(start=w['start'],end=w['end'])for w in windows],source_selection=orr,source_previously_inspected=True,
                  purpose='All repeats of both signs in fixed middle turn bracket, landing-8..+23. Native phase/pose diagnostic; no calibration append.',
                  candidate_run=False,calibration=False,conversion_qualified=False)
        with pp.open('x',encoding='utf8',newline='')as f:json.dump(plan,f,indent=2);f.write('\n')
        command=[sys.executable,'-B','-m','upgrader.current_capture_2000939.capture_readonly_pose_2000947_v5','--control-recording',cr['path'],
                 '--follow-player',identity['name'],'--ticks',*[str(w['start'])for w in windows],'--skip-owner-inventory','--fast','--exact-seek',
                 '--observer-preroll-ticks','2','--seek-timescale','.125','--fps-limit','30','--run-seconds','4','--run-timescale','.125',
                 '--run-sample-limit','1500','--label-boundaries','--demo-predict','0','--out',str(prefix)]
        batches.append(dict(index=offset//2,selected=windows,plan=io.pin(pp),out=str(prefix),command=command))
    result=dict(schema='airturn-native-pilot-schedule.2000947.v1',producer=io.pin(__file__),sealed_at_unix_ns=time.time_ns(),outcome=orr,
                control=cr,source=outcome['source'],motion=mr,original_design=dr,original_training_schedule=schedule_ref,
                angle_design=schedule['angle_design'],ground_context_profile=design['ground_context_profile'],identity=identity,
                selected=selected,batches=batches,source_selection_rule='Middle declared turn-end bracket74; both signs and all three repeats, fixed landing-8..+23.',
                all18source_windows_preserved=True,all6selected_native_windows_required=True,full18native_cohort_qualified=False,
                source_pose_outcomes_used=False,minimum_samples_per_window=64,every32label_required=True,original130references_preserved=True,
                thresholds_changed=False,calibration_admission=False,conversion_qualified=False,promoted=False)
    for ref in(orr,dr,cr,mr,schedule_ref,template_ref):io.require(io.pin(ref['path'])==ref,'Pre-native input changed')
    path=args.out/'schedule.json'
    with path.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(dict(schedule=io.pin(path),windows=6,starts=[r['start']for r in selected])))


if __name__=='__main__':main()
