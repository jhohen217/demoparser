"""Declare another fixed input bracket from complete source-response evidence.

Keep the movement/view timing of the preceding sweep. Only input amplitude
changes; no pose, native sampler, candidate or learned envelope is fitted.
"""
import argparse
import copy
import json
from pathlib import Path
import re
import time

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .prepare_braking_input_sweep_v1 import sweep


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in('outcome','response','out-prefix'):parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--amplitudes',type=int,nargs=3,required=True)
    args=parser.parse_args(argv);orr,outcome=document(args.outcome);rr,response=document(args.response)
    ar,plan=io.document(outcome['plan']['path']);pr,policy=io.document(outcome['policy']['path'])
    io.require(rr['path']==str(args.response)and response['outcome']==orr and ar==outcome['plan']==policy['plan']and pr==outcome['policy']
        and response['all18windows_retained']and not response['actual_native_sampler_phase_used']and not response['native_pose_values_used']
        and len(outcome['windows'])==18 and outcome['every_window_jumped_and_landed'],'Complete original source-only response required')
    normalized=copy.deepcopy(plan);normalized['cases']=[]
    for sign in('positive','negative'):
        case=copy.deepcopy(next(c for c in plan['cases']if c['name'].startswith(sign+'_counter_lateral_yaw_')))
        case['name']=sign+'_counter_lateral'
        for phase in('warmup','actions'):
            for step in case[phase]:
                step['commands']=[f'yaw {(-320 if int(match[1])<0 else 320)} 1 1'if (match:=re.fullmatch(r'yaw (-?\d+) 1 1',command))and int(match[1])!=0 else command for command in step['commands']]
        normalized['cases'].append(case)
    revised=sweep(normalized,args.amplitudes)
    revised.update(previous_outcome=orr,previous_source_response=rr,
        purpose='Source-only fixed amplitude bracket following the measured previous sweep. Movement, keyboard priming, draw/jump/brake timing and all18 repetitions remain. No native pose or coverage guarantee.',
        limits='Only nonzero yaw magnitudes and case labels change. Preserve every amplitude/repeat and the unchanged20action-read guard. Actual source response and later native sampler checks are separate gates.')
    prefix=args.out_prefix;io.require(prefix.is_absolute()and prefix.is_relative_to(io.SCRATCH),'Dockcase response sweep required');io.ordinary_path(prefix.parent,(io.SCRATCH,))
    pp=Path(str(prefix)+'.plan.json');qp=Path(str(prefix)+'.policy.json');io.require(not prefix.exists()and not pp.exists()and not qp.exists(),'Fresh response-sweep outputs required')
    with pp.open('x',encoding='utf8',newline='')as f:json.dump(revised,f,indent=2);f.write('\n')
    declaration=dict(policy,producer=io.pin(__file__),sealed_at_unix_ns=time.time_ns(),plan=io.pin(pp),out=str(prefix),previous_outcome=orr,
        previous_policy=pr,previous_plan=ar,previous_source_response=rr,input_amplitudes=args.amplitudes,
        ordered_cases=[c['name']for c in revised['cases']],changed_inputs=['Nonzero yaw magnitudes only; case labels identify the fixed new amplitudes.'],
        all_amplitudes_and_repeats_required=True,calibration_admission=False,candidate_changed=False,conversion_qualified=False,promoted=False)
    with qp.open('x',encoding='utf8',newline='')as f:json.dump(declaration,f,indent=2);f.write('\n')
    for ref in(orr,rr,ar,pr):io.require(io.pin(ref['path'])==ref,'Response-sweep parent changed')
    print(json.dumps(dict(plan=io.pin(pp),policy=io.pin(qp),amplitudes=args.amplitudes,windows=18)))


if __name__=='__main__':main()
