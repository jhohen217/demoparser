"""Declare repeated ordinary yaw inputs after checking actual pulse delivery.

The prior single nonzero command caused one recorded eye step in each of all18
windows. A delayed zero command did not sustain that input. This declaration
retains that negative result and emits explicit low-amplitude alternating
pulses through landing. No calibration or native pose admission is implied.
"""
import argparse
import copy
import json
from pathlib import Path
import time

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .current_capture_2000939.planned_weapon_control_2000947_v14 import validate


def repeated(plan):
    validate(plan);result=copy.deepcopy(plan)
    for case in result['cases']:
        sign=1 if case['name'].startswith('positive_')else -1
        stop=case['warmup'][-1]['at_seconds'];count=round((stop-.75)*32)
        io.require(stop in(.875,.90625,.9375)and count in(4,5,6)and case['duration_seconds']==1.5,
                   'Exact declared stop brackets and extended idle tail required')
        movement=['+back','+left'if sign>0 else'+right']
        case['warmup']=copy.deepcopy(case['warmup'][:4]);case['warmup'][0]['commands']=['slot3',*movement]
        for i in range(count):
            amplitude=sign*288*((-1)**(count-1-i))
            case['warmup'].append(dict(at_seconds=.75+i/32,commands=[f'yaw {amplitude} 1 1']))
        case['warmup'].append(dict(at_seconds=stop,commands=['yaw 0 1 1']))
        case['actions']=[dict(at_seconds=0,commands=movement),dict(at_seconds=.03125,commands=['-back','-left'if sign>0 else'-right'])]
        case['name']=case['name'].replace('_view_stop_','_repeated_view_')
    validate(result);return result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('previous-outcome','out-prefix'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);rr,previous=io.document(args.previous_outcome)
    pr,policy=io.document(previous['policy']['path']);ar,plan=io.document(previous['plan']['path'])
    cr,control=document(previous['control']['path']);mr,motion=document(previous['motion']['path'])
    io.require(pr==previous['policy']and ar==previous['plan']==policy['plan']and cr==previous['control']==motion['control']
        and mr==previous['motion']and len(previous['windows'])==len(motion['windows'])==18
        and previous['every_window_jumped_and_landed']and control['owned_process_closed']and control['process_exit_code']==0
        and control['planned_weapon_control']['settings_restored']and not previous['calibration_admission'],
        'Complete original18-window recording, packet audit and closure required')
    delivery=[]
    for w,observed in zip(motion['windows'],control['planned_weapon_control']['windows'],strict=True):
        io.require((w['case'],w['repeat'])==(observed['case'],observed['repeat']),'Complete original window ordering required')
        events=[dict(label=r['tick'],server_tick=r['server_tick'],eye_yaw_step=r['source_kinematics']['eye_yaw_change_degrees'],
                     eye=r['source_motion']['m_angEyeAngles'],body=r['source_motion']['m_angRotation'])for r in w['rows']
                if r['source_kinematics']['eye_yaw_change_degrees']!=0]
        commands=[r for r in observed['commands']if any(c.startswith('yaw ')for c in r['commands'])]
        io.require(len(events)==1 and 2.8<abs(events[0]['eye_yaw_step'])<=5 and len(commands)==2
            and commands[0]['commands']in(['yaw 288 1 1'],['yaw -288 1 1'])and commands[1]['commands']==['yaw 0 1 1'],
            'Every original case must retain its measured single-step delivery')
        delivery.append(dict(case=w['case'],repeat=w['repeat'],source_events=events,requested_and_sent_commands=commands))
    result=repeated(plan);result['previous_outcome']=rr
    result['purpose']='Explicit alternating ordinary yaw impulses through the measured landing bracket; final impulse has prescribed sign, followed by a held view. Initial diagonal movement is mirrored. Source DEM and actual playback samplers determine coverage; no tick/pose guarantee.'
    result['limits']='Existing V14 bounds and20 accepted-read guard. Repeated288 requests, never sustained-axis assumption. All18windows retained; no calibration/threshold/candidate changes.'
    prefix=args.out_prefix;io.require(prefix.is_absolute()and prefix.is_relative_to(io.SCRATCH),'Dockcase pilot required')
    io.ordinary_path(prefix.parent,(io.SCRATCH,));pp=Path(str(prefix)+'.plan.json');qp=Path(str(prefix)+'.policy.json')
    io.require(not prefix.exists()and not pp.exists()and not qp.exists(),'Fresh repeated-input declaration required')
    with pp.open('x',encoding='utf8',newline='')as stream:json.dump(result,stream,indent=2);stream.write('\n')
    revised=dict(policy,producer=io.pin(__file__),sealed_at_unix_ns=time.time_ns(),plan=io.pin(pp),out=str(prefix),
        parent_policy=pr,parent_plan=ar,previous_outcome=rr,previous_control=cr,previous_motion=mr,
        previous_actual_input_delivery=delivery,command_inputs_unchanged=False,
        ordinary_inputs_repeated_explicitly=True,continuous_input_semantics_claimed=False,
        ordered_cases=[c['name']for c in result['cases']],calibration_admission=False,candidate_changed=False)
    with qp.open('x',encoding='utf8',newline='')as stream:json.dump(revised,stream,indent=2);stream.write('\n')
    print(json.dumps(dict(plan=io.pin(pp),policy=io.pin(qp),retained_prior_windows=18,total_windows=18,calibration_admission=False)))


if __name__=='__main__':main()
