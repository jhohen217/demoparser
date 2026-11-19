"""Retain a failed stopping acquisition and declare a non-repeating successor.

V1's positive route contacted the y=-2327.937 wall, and negative coast did not
decelerate after the requested release. This is not a qualified reference.
V2 changes both route and initial action command; it does not isolate a cause.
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
    parser.add_argument('--previous-outcome',type=Path,required=True);parser.add_argument('--out-prefix',type=Path,required=True)
    args=parser.parse_args(argv);rr,previous=document(args.previous_outcome)
    pr,policy=io.document(previous['policy']['path']);ar,plan=io.document(previous['plan']['path']);cr,control=document(previous['control']['path'])
    io.require(pr==previous['policy']and ar==previous['plan']==policy['plan']and cr==previous['control']
        and len(previous['windows'])==18 and previous['every_window_jumped_and_landed']and not previous['calibration_admission']
        and control['owned_process_closed']and control['process_exit_code']==0 and control['planned_weapon_control']['settings_restored'],
        'Complete closed original18-window acquisition required')
    coasts=[w for w in previous['windows']if w['case']=='negative_coast']
    io.require(len(coasts)==3 and all(w['maximum_planar_deceleration']<.001 for w in coasts),
        'Preserve the actually observed absence of negative-route stopping')
    revised=copy.deepcopy(plan)
    for case in revised['cases']:
        io.require(case['actions'][0]==dict(at_seconds=0,commands=['+back'])and case['warmup'][0]['commands']==['slot3','+back'],
            'Exact duplicated movement request must be retained as the old input')
        case['actions'][0]['commands']=['yaw 0 1 1'];case['view']['yaw']=180
    revised['previous_outcome']=rr
    revised['purpose']='Single ordinary movement press, then coast/counter/lateral releases along the same eastbound corridor used by r22; mirror only relative yaw and lateral pulse. Source recording decides actual stopping. No pose admission.'
    revised['limits']='All18 windows and20 action-read guard unchanged. Two explicit input changes (route heading and duplicate press removal), so this does not isolate an engine input cause. Requested phase times are not execution ticks.'
    validate(revised);prefix=args.out_prefix;io.require(prefix.is_absolute()and prefix.is_relative_to(io.SCRATCH),'Dockcase successor required');io.ordinary_path(prefix.parent,(io.SCRATCH,))
    pp=Path(str(prefix)+'.plan.json');qp=Path(str(prefix)+'.policy.json');io.require(not prefix.exists()and not pp.exists()and not qp.exists(),'Fresh successor paths required')
    with pp.open('x',encoding='utf8',newline='')as f:json.dump(revised,f,indent=2);f.write('\n')
    successor=dict(policy,producer=io.pin(__file__),sealed_at_unix_ns=time.time_ns(),plan=io.pin(pp),out=str(prefix),previous_outcome=rr,
        previous_policy=pr,previous_plan=ar,previous_control=cr,
        retained_failure='V1 did not provide clean braking: positive route collided before release; all negative coasts show no source-speed drop in the landing-age12..40 bracket.',
        changed_inputs=['Initial view yaw180 for every case; mirror yaw impulses and lateral pulse only.','Action phase begins with yaw0; warmup movement remains held without a duplicate+back.'],
        root_cause_of_previous_input_failure_proved=False,calibration_admission=False,candidate_changed=False,conversion_qualified=False)
    with qp.open('x',encoding='utf8',newline='')as f:json.dump(successor,f,indent=2);f.write('\n')
    print(json.dumps(dict(plan=io.pin(pp),policy=io.pin(qp),windows=18)))


if __name__=='__main__':main()
