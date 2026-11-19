"""Predeclare all18 source-selected braking windows before native pose reads.

Every acquisition case/repeat remains. Batches contain two windows to bound
numeric evidence. No calibration append or passing seam is implied.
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
    for name in ('outcome','design','out'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);orr,outcome=document(args.outcome);dr,design=document(args.design)
    cr,control=document(outcome['control']['path']);mr,motion=document(outcome['motion']['path'])
    io.require(cr==outcome['control']and mr==outcome['motion']and control['recorded_demo']==outcome['source']==motion['source']
        and len(outcome['windows'])==len(motion['windows'])==18 and outcome['every_window_jumped_and_landed']
        and control['owned_process_closed']and control['process_exit_code']==0 and control['planned_weapon_control']['settings_restored'],
        'Complete closed original18-window acquisition required')
    schedule_ref,schedule=io.document(design['training_schedule']['path']);io.require(schedule_ref==design['training_schedule'],'Frozen130 reference schedule changed')
    template_ref,template=io.document(io.SCRATCH/'landing-draw-diagnostic-2000947-v1.plan.json')
    io.require(args.out.is_absolute()and args.out.is_relative_to(io.SCRATCH)and not args.out.exists(),'Fresh Dockcase native declaration required');io.ordinary_path(args.out.parent,(io.SCRATCH,));args.out.mkdir()
    selected=[]
    for result,window in zip(outcome['windows'],motion['windows'],strict=True):
        io.require((result['case'],result['repeat'])==(window['case'],window['repeat']),'Complete case/repeat order required')
        eligible=[r for r in result['near_brake_packet_trace']if r['grounded']and r['ak_deploy_both_packets']]
        io.require(eligible,'Every source repetition must contain a grounded AK-draw braking observation')
        brake=min(eligible,key=lambda r:(r['speed_change'],r['server_pair'][1]));start=brake['pair'][1]-8
        labels={r['tick']for r in window['rows']};io.require(set(range(start,start+32))<=labels,'All32 source-selected labels required')
        selected.append(dict(case=result['case'],repeat=result['repeat'],start=start,end=start+31,source_brake=brake))
    starts=[r['start']for r in selected];io.require(starts==sorted(set(starts)),'Unique increasing source windows required')
    local=control['local_player'];identity=resolve(outcome['source'],local['pawn_index'],local['pawn_wire_handle'],starts[0],args.out/'temporary-name-query.json')
    batches=[]
    for offset in range(0,18,2):
        windows=selected[offset:offset+2];prefix=args.out/f'batch{offset//2:02d}'
        plan=dict(template,source=outcome['source'],original_source=outcome['source'],previous=template_ref,
            windows=[dict(start=w['start'],end=w['end'])for w in windows],source_previously_inspected=True,
            source_selection=orr,purpose='Genuine source-selected braking diagnostic. All130 previous references and thresholds remain frozen. No seam or calibration qualification.',
            candidate_run=False,calibration=False,conversion_qualified=False)
        pp=prefix.with_suffix('.plan.json')
        with pp.open('x',encoding='utf8',newline='')as f:json.dump(plan,f,indent=2);f.write('\n')
        command=[sys.executable,'-B','-m','upgrader.current_capture_2000939.capture_readonly_pose_2000947_v5',
            '--control-recording',cr['path'],'--follow-player',identity['name'],'--ticks',*[str(w['start'])for w in windows],
            '--skip-owner-inventory','--fast','--exact-seek','--observer-preroll-ticks','2','--seek-timescale','.125',
            '--fps-limit','30','--run-seconds','4','--run-timescale','.125','--run-sample-limit','1500','--label-boundaries',
            '--demo-predict','0','--out',str(prefix)]
        batches.append(dict(index=offset//2,selected=windows,plan=io.pin(pp),out=str(prefix),command=command))
    result=dict(schema='braking-native-diagnostic-schedule.2000947.v1',producer=io.pin(__file__),sealed_at_unix_ns=time.time_ns(),
        outcome=orr,control=cr,source=outcome['source'],motion=mr,original_design=dr,original_training_schedule=schedule_ref,
        angle_design=schedule['angle_design'],ground_context_profile=design['ground_context_profile'],identity=identity,
        selected=selected,batches=batches,source_selection_rule='Greatest actual packet planar-speed drop during landing-age12..40, grounded AK-draw pairs; ties use earliest source tick. Window begins eight source labels before that observation.',
        source_pose_outcomes_used=False,all18windows_required=True,minimum_samples_per_window=64,every32label_required=True,
        original130references_preserved=True,thresholds_changed=False,calibration_admission=False,conversion_qualified=False,promoted=False)
    io.require(all(io.pin(r['path'])==r for r in(orr,cr,mr,dr,schedule_ref,template_ref)),'Native declaration parent changed')
    output=args.out/'schedule.json'
    with output.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(dict(schedule=io.pin(output),batches=9,windows=18,starts=starts)))


if __name__=='__main__':main()
