"""Combine measured signed-yaw acquisition with single-press braking.

V2's first four native windows have constant relative aim; more samples of
that input cannot be claimed as coverage for the missing yaw-change groups.
This successor is predeclared and remains source-only until actually tested.
"""
import argparse
import copy
import json
from pathlib import Path
import time

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .current_capture_2000939.planned_weapon_control_2000947_v14 import validate


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('previous-outcome','signed-yaw-plan','native-schedule','out-prefix'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);orr,outcome=document(args.previous_outcome);pr,policy=io.document(outcome['policy']['path'])
    ar,plan=io.document(outcome['plan']['path']);yr,yaw_plan=io.document(args.signed_yaw_plan);sr,schedule=io.document(args.native_schedule)
    io.require(pr==outcome['policy']and ar==outcome['plan']==policy['plan']and schedule['outcome']==orr and len(schedule['selected'])==18,
        'Exact complete source acquisition and its predeclared native schedule required')
    evidence=[]
    for index in (0,1):
        ref,result=document(args.native_schedule.parent/f'batch{index:02d}.applicability.json')
        io.require(result['schedule']==sr and result['batch']==index and len(result['rows'])==62 and
            all('sampled_relative_aim_step:0|'in key for key in result['groups']),
            'Retain all four native windows and the actual missing yaw-bin support')
        evidence.append(ref)
    io.require(yaw_plan['view_input']=='ordinary_relative_yaw_axis'and len(yaw_plan['cases'])==2 and
        all(c['view']['yaw']==40 and any('+turnleft'in s['commands']or'+turnright'in s['commands']for s in c['warmup'])
            and any('yaw 320 1 1'in s['commands']for s in c['actions'])for c in yaw_plan['cases']),
        'Actual retained signed-yaw acquisition pattern required')
    revised=copy.deepcopy(plan)
    for case in revised['cases']:
        sign=1 if case['name'].startswith('positive_')else-1;case['view'].update(pitch=4.38250732421875,yaw=40)
        turn='turnleft'if sign>0 else'turnright'
        warm={s['at_seconds']:[c for c in s['commands']if not c.startswith('yaw ')]for s in case['warmup']}
        warm[0].append('+'+turn);warm[.5].append('-'+turn)
        for i in range(17):warm.setdefault(.59375+i/32,[]).append(f'yaw {sign*320*((-1)**i)} 1 1')
        case['warmup']=[dict(at_seconds=t,commands=commands)for t,commands in sorted(warm.items())if commands]
        actions={s['at_seconds']:[c for c in s['commands']if not c.startswith('yaw ')]for s in case['actions']}
        for i in range(25):actions.setdefault(i/32,[]).append(f'yaw {-sign*320*((-1)**i)} 1 1')
        actions.setdefault(.78125,[]).append('yaw 0 1 1')
        case['actions']=[dict(at_seconds=t,commands=commands)for t,commands in sorted(actions.items())if commands]
    revised.update(previous_outcome=orr,signed_yaw_pattern=yr,
        purpose='Source-only mirrored coast/counter/lateral acquisition using the retained successful signed-yaw turn-and-alternating320 pattern. A single movement press is retained; draw stays at.5seconds and jump at.125. No pose or group coverage guarantee.',
        limits='All18 windows and20 action-read guard remain. Initial keyboard turn, signed-yaw pulses and initial view are explicit changes. Requested timing is not an execution tick; recorded source and actual playback samplers decide support.')
    validate(revised);prefix=args.out_prefix;io.require(prefix.is_absolute()and prefix.is_relative_to(io.SCRATCH),'Dockcase successor required');io.ordinary_path(prefix.parent,(io.SCRATCH,))
    pp=Path(str(prefix)+'.plan.json');qp=Path(str(prefix)+'.policy.json');io.require(not prefix.exists()and not pp.exists()and not qp.exists(),'Fresh yaw/braking paths required')
    with pp.open('x',encoding='utf8',newline='')as f:json.dump(revised,f,indent=2);f.write('\n')
    result=dict(policy,producer=io.pin(__file__),sealed_at_unix_ns=time.time_ns(),plan=io.pin(pp),out=str(prefix),previous_outcome=orr,
        previous_policy=pr,previous_plan=ar,retained_native_schedule=sr,retained_native_applicability=evidence,signed_yaw_acquisition_plan=yr,
        changed_inputs=['Initial view40degrees/pitch4.3825 and keyboard turn through.5seconds.','Explicit alternating320 ordinary yaw impulses through braking; draw/jump/release times and single movement press retained.'],
        source_sampler_separation_guaranteed=False,root_cause_of_previous_input_failure_proved=False,
        calibration_admission=False,candidate_changed=False,conversion_qualified=False,promoted=False)
    with qp.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2);f.write('\n')
    for ref in(orr,pr,ar,yr,sr,*evidence):io.require(io.pin(ref['path'])==ref,'Yaw/braking declaration parent changed')
    print(json.dumps(dict(plan=io.pin(pp),policy=io.pin(qp),windows=18,executed=False)))


if __name__=='__main__':main()
