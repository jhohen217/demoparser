"""Predeclare a mirrored source-only yaw-amplitude sweep during braking.

All amplitudes/repeats remain. Source eye/body separation is the independent
input measurement; no candidate pose metric changes a value or a threshold.
"""
import argparse
import copy
import json
from pathlib import Path
import re
import time

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .current_capture_2000939.planned_weapon_control_2000947_v14 import validate


def sweep(plan,amplitudes):
    validate(plan)
    io.require(len(amplitudes)==3 and len(set(amplitudes))==3 and all(type(v)is int and 0<v<=320 for v in amplitudes),
        'Three explicit distinct bounded source-input amplitudes required')
    templates={sign:next(c for c in plan['cases']if c['name']==sign+'_counter_lateral')for sign in('positive','negative')}
    result=copy.deepcopy(plan);result['cases']=[]
    for sign in('positive','negative'):
        for amplitude in amplitudes:
            case=copy.deepcopy(templates[sign]);case['name']=sign+f'_counter_lateral_yaw_{amplitude}'
            for phase in('warmup','actions'):
                for item in case[phase]:
                    revised=[]
                    for command in item['commands']:
                        match=re.fullmatch(r'yaw (-?320) 1 1',command)
                        revised.append(f'yaw {(-1 if match[1].startswith("-")else 1)*amplitude} 1 1'if match else command)
                    item['commands']=revised
            result['cases'].append(case)
    validate(result);return result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in('previous-outcome','native-applicability','out-prefix'):parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--amplitudes',type=int,nargs=3,required=True)
    args=parser.parse_args(argv);orr,outcome=document(args.previous_outcome);ar,plan=io.document(outcome['plan']['path']);pr,policy=io.document(outcome['policy']['path'])
    nr,native=document(args.native_applicability)
    io.require(ar==outcome['plan']==policy['plan']and pr==outcome['policy']and outcome['every_window_jumped_and_landed']
        and len(outcome['windows'])==18 and native['source']==outcome['source']and native['all32labels_and64samples_per_window']
        and len(native['rows'])==62 and native['groups']and all('sampled_relative_aim_step:1|'not in key for key in native['groups']),
        'Complete previous source and independently checked native rate mismatch required')
    result=sweep(plan,args.amplitudes)
    result.update(previous_outcome=orr,previous_native_applicability=nr,
        purpose='Source-only mirrored counter/lateral yaw-amplitude sweep. Measure source body/eye separation and braking before any new pose selection. Retain every amplitude and repeat.',
        limits='All18 cases/repeats and20 accepted action reads retained. Fixed amplitude sweep, no adaptive input changes during the run. Native samplers, source motion and unchanged validation rules decide later admission.')
    prefix=args.out_prefix;io.require(prefix.is_absolute()and prefix.is_relative_to(io.SCRATCH),'Dockcase input sweep required');io.ordinary_path(prefix.parent,(io.SCRATCH,))
    pp=Path(str(prefix)+'.plan.json');qp=Path(str(prefix)+'.policy.json');io.require(not prefix.exists()and not pp.exists()and not qp.exists(),'Fresh sweep paths required')
    with pp.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2);f.write('\n')
    declaration=dict(policy,producer=io.pin(__file__),sealed_at_unix_ns=time.time_ns(),plan=io.pin(pp),out=str(prefix),previous_outcome=orr,
        previous_policy=pr,previous_plan=ar,previous_native_applicability=nr,ordered_cases=[c['name']for c in result['cases']],
        input_amplitudes=args.amplitudes,all_amplitudes_and_repeats_required=True,
        changed_inputs=['Three prespecified amplitudes replacing320; retain counter/lateral mechanics, keyboard priming and both signs.'],
        source_sampler_separation_guaranteed=False,calibration_admission=False,candidate_changed=False,conversion_qualified=False,promoted=False)
    with qp.open('x',encoding='utf8',newline='')as f:json.dump(declaration,f,indent=2);f.write('\n')
    for ref in(orr,ar,pr,nr):io.require(io.pin(ref['path'])==ref,'Sweep parent changed')
    print(json.dumps(dict(plan=io.pin(pp),policy=io.pin(qp),windows=18,amplitudes=args.amplitudes)))


if __name__=='__main__':main()
