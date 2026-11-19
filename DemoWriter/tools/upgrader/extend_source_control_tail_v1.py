"""Extend an idle observation tail after a closed source-acquisition refusal.

Every existing command and timestamp is unchanged. The existing20 accepted-read
requirement and all coherent-read checks remain. The failed capture is retained.
"""
import argparse
import copy
import json
from pathlib import Path
import time

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939.planned_weapon_control_2000947_v14 import validate


def extend(plan):
    validate(plan);result=copy.deepcopy(plan)
    for case in result['cases']:
        io.require(case['duration_seconds']==.75 and case['actions']==[
            dict(at_seconds=0,commands=['+back']),dict(at_seconds=.03125,commands=['-back'])],
            'Only this fully released idle-tail source pilot is admitted')
        case['duration_seconds']=1.5
    validate(result)
    return result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('policy','failed-attempt','out-prefix'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);pr,policy=io.document(args.policy);ar,attempt=io.document(args.failed_attempt)
    cr,control=io.document(attempt['observation']['path']);rr,plan=io.document(policy['plan']['path'])
    io.require(policy['schema']=='view-stop-source-only-pilot.2000947.v1' and attempt['policy']==pr
        and ar==io.pin(args.failed_attempt) and attempt['capture_python_exit_code']==1 and cr==attempt['observation']
        and rr==policy['plan']==control['planned_weapon_control']['plan'] and control['state']=='failed'
        and control['error']=='Sufficient unchanged-agent numeric observations required'
        and control['owned_process_closed'] and control['process_exit_code']==0 and control['runtime_unchanged']
        and control['sources_unchanged'] and control['planned_weapon_control']['settings_restored'],
        'Exact closed/restored retained live-read coverage refusal required')
    result=extend(plan);result['idle_tail_extension']=dict(parent_plan=rr,failed_attempt=ar,failed_observation=cr,
        command_inputs_unchanged=True,live_read_minimum_unchanged=20,extra_idle_seconds=.75)
    prefix=args.out_prefix;io.require(prefix.is_absolute()and prefix.is_relative_to(io.SCRATCH),'Dockcase retry required')
    io.ordinary_path(prefix.parent,(io.SCRATCH,));pp=Path(str(prefix)+'.plan.json');qp=Path(str(prefix)+'.policy.json')
    io.require(not prefix.exists()and not pp.exists()and not qp.exists(),'Fresh declared retry required')
    with pp.open('x',encoding='utf8',newline='')as stream:json.dump(result,stream,indent=2);stream.write('\n')
    revised=dict(policy,producer=io.pin(__file__),sealed_at_unix_ns=time.time_ns(),plan=io.pin(pp),out=str(prefix),
        parent_policy=pr,parent_plan=rr,failed_attempt=ar,failed_observation=cr,command_inputs_unchanged=True,
        source_acquisition_live_read_minimum_changed=False,additional_idle_tail_seconds=.75)
    with qp.open('x',encoding='utf8',newline='')as stream:json.dump(revised,stream,indent=2);stream.write('\n')
    print(json.dumps(dict(plan=io.pin(pp),policy=io.pin(qp),all_commands_and_read_guards_unchanged=True)))


if __name__=='__main__':main()
