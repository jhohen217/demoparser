"""Select one complete amplitude family using original source response only.

All six repetitions (both signs) of the strongest source-bin family remain.
Windows are fixed at landing+4, before native output. No pose-based selection
or automatic calibration append is permitted.
"""
import argparse
import json
from pathlib import Path
import sys
import time

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .source_player_name_v1 import resolve


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in('outcome','response','design','out'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);orr,outcome=document(args.outcome);rr,response=document(args.response);dr,design=io.document(args.design)
    cr,control=document(outcome['control']['path']);mr,motion=document(outcome['motion']['path'])
    io.require(response['outcome']==orr and response['design']==dr and cr==outcome['control']and mr==outcome['motion']
        and response['all18windows_retained']and not response['actual_native_sampler_phase_used']and outcome['every_window_jumped_and_landed']
        and control['owned_process_closed']and control['process_exit_code']==0 and control['planned_weapon_control']['settings_restored'],
        'Complete genuine source-only response and closure required')
    ranked=sorted(response['synchronous_source_bins_by_amplitude'],key=lambda a:(-response['synchronous_source_bins_by_amplitude'][a].get('1',0),int(a)))
    amplitude=ranked[0];io.require(response['synchronous_source_bins_by_amplitude'][amplitude].get('1',0)>0,'Measured potential support required')
    chosen=[w for w in response['windows']if str(w['input_amplitude'])==amplitude]
    io.require(len(chosen)==6 and {w['repeat']for w in chosen}=={0,1,2}and
        all(sum(w['case'].startswith(sign+'_')for w in chosen)==3 for sign in('positive','negative')),
        'Every repetition of both signs required')
    selected=[]
    for chosen_window in chosen:
        summary,=[w for w in outcome['windows']if(w['case'],w['repeat'])==(chosen_window['case'],chosen_window['repeat'])]
        source,=[w for w in motion['windows']if(w['case'],w['repeat'])==(chosen_window['case'],chosen_window['repeat'])]
        landing,=[e for e in summary['transitions']if e['kind']=='landing'];start=landing['tick']+4
        io.require(set(range(start,start+32))<={r['tick']for r in source['rows']},'Complete fixed source window required')
        selected.append(dict(case=summary['case'],repeat=summary['repeat'],start=start,end=start+31,source_landing=landing))
    io.require(args.out.is_absolute()and args.out.is_relative_to(io.SCRATCH)and not args.out.exists(),'Fresh Dockcase native selection required');io.ordinary_path(args.out.parent,(io.SCRATCH,));args.out.mkdir()
    local=control['local_player'];identity=resolve(outcome['source'],local['pawn_index'],local['pawn_wire_handle'],selected[0]['start'],args.out/'temporary-name-query.json')
    schedule_ref,schedule=io.document(design['training_schedule']['path']);io.require(schedule_ref==design['training_schedule'],'Original130 schedule changed')
    template_ref,template=io.document(io.SCRATCH/'landing-draw-diagnostic-2000947-v1.plan.json');batches=[]
    for offset in range(0,6,2):
        windows=selected[offset:offset+2];prefix=args.out/f'batch{offset//2:02d}';pp=prefix.with_suffix('.plan.json')
        plan=dict(template,source=outcome['source'],original_source=outcome['source'],previous=template_ref,
            windows=[dict(start=w['start'],end=w['end'])for w in windows],source_selection=rr,source_previously_inspected=True,
            purpose='Every repetition of the source-selected amplitude family, at fixed landing+4. Applicability diagnostic only; all130 references and calibration unchanged.',candidate_run=False,calibration=False,conversion_qualified=False)
        with pp.open('x',encoding='utf8',newline='')as f:json.dump(plan,f,indent=2);f.write('\n')
        command=[sys.executable,'-B','-m','upgrader.current_capture_2000939.capture_readonly_pose_2000947_v5','--control-recording',cr['path'],
            '--follow-player',identity['name'],'--ticks',*[str(w['start'])for w in windows],'--skip-owner-inventory','--fast','--exact-seek',
            '--observer-preroll-ticks','2','--seek-timescale','.125','--fps-limit','30','--run-seconds','4','--run-timescale','.125',
            '--run-sample-limit','1500','--label-boundaries','--demo-predict','0','--out',str(prefix)]
        batches.append(dict(index=offset//2,selected=windows,plan=io.pin(pp),out=str(prefix),command=command))
    result=dict(schema='braking-source-supported-native-schedule.v1',producer=io.pin(__file__),sealed_at_unix_ns=time.time_ns(),outcome=orr,response=rr,
        control=cr,source=outcome['source'],motion=mr,original_design=dr,original_training_schedule=schedule_ref,angle_design=schedule['angle_design'],
        ground_context_profile=design['ground_context_profile'],identity=identity,input_amplitude=int(amplitude),selected=selected,batches=batches,
        source_selection_rule='Largest synchronous packet-bin1 count, ties lowest amplitude. All three repeats of both signs; fixed native window at recorded landing+4..+35.',
        all18source_windows_preserved=True,all6selected_native_windows_required=True,actual_sampler_support_guaranteed=False,
        source_pose_outcomes_used=False,minimum_samples_per_window=64,every32label_required=True,original130references_preserved=True,
        thresholds_changed=False,calibration_admission=False,conversion_qualified=False,promoted=False)
    for ref in(orr,rr,dr,cr,mr,schedule_ref,template_ref):io.require(io.pin(ref['path'])==ref,'Pre-native selection parent changed')
    path=args.out/'schedule.json'
    with path.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(dict(schedule=io.pin(path),amplitude=int(amplitude),windows=6,starts=[r['start']for r in selected])))


if __name__=='__main__':main()
