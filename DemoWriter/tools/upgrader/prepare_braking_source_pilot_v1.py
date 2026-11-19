"""Predeclare ordinary-input braking controls from corrected source support.

Requested timing is a bracket only. The original recorded packet timeline and
actual playback samplers decide coverage; acquisition is not pose admission.
"""
import argparse
import json
from pathlib import Path
import time

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .current_capture_2000939.planned_weapon_control_2000947_v14 import validate


def cases():
    result=[]
    for sign in (1,-1):
        side='left'if sign>0 else'right'
        for mode in ('coast','counter','counter_lateral'):
            actions=[dict(at_seconds=0,commands=['+back']),
                dict(at_seconds=.125,commands=['-back']+(['+forward']if mode!='coast'else[]))]
            if mode!='coast':actions.append(dict(at_seconds=.15625,commands=['-forward']+(['+'+side]if mode=='counter_lateral'else[])))
            if mode=='counter_lateral':actions.append(dict(at_seconds=.171875,commands=['-'+side]))
            # Explicit small impulses; never assume one yaw command sustains
            # an axis. Their actual packet delivery remains an audit input.
            actions.extend([dict(at_seconds=.1875,commands=[f'yaw {sign*32} 1 1']),
                dict(at_seconds=.21875,commands=[f'yaw {sign*32} 1 1']),dict(at_seconds=.25,commands=['yaw 0 1 1'])])
            result.append(dict(name=('positive'if sign>0 else'negative')+'_'+mode,position=[1900,-2200,-400],
                view=dict(pitch=-.9503173828125,yaw=sign*98,yaw_amplitude=0,pitch_amplitude=0,frequency_hz=2),
                settle_seconds=2.,warmup_seconds=1.1,
                warmup=[dict(at_seconds=0,commands=['slot3','+back']),dict(at_seconds=.125,commands=['+jump']),
                    dict(at_seconds=.15625,commands=['-jump']),dict(at_seconds=.5,commands=['slot1']),
                    dict(at_seconds=.75,commands=[f'yaw {sign*32} 1 1']),dict(at_seconds=.78125,commands=['yaw 0 1 1'])],
                duration_seconds=1.5,actions=actions))
    return result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--support',type=Path,required=True);parser.add_argument('--out-prefix',type=Path,required=True)
    args=parser.parse_args(argv);sr,support=document(args.support);summary_ref,summary=document(support['summary']['path'])
    io.require(support['schema']=='sampled-motion-source-input-support.v1'and summary_ref==support['summary']
        and summary['all130_references_checked']and sum(r['windows']for r in support['reference_parents'])==130
        and support['actual_scene_source_samples_used']and not support['native_positions_used_as_input'],
        'Complete corrected-clock source support required')
    target,=[t for t in support['targets']if t['target']['pair']==[456,457]]
    io.require(target['classification']=='outside_observer_time_envelope'and target['target']['ground_domain']=='landing_recovery>landing_recovery'
        and target['target']['speed']<2 and target['same_source_sampler_driver_pairs']==1,
        'Actual sparsely supported braking target required')
    plan=dict(schema='planned-genuine-weapon-control.2000947.v1',team=2,
        agent_model='agents/models/tm_phoenix/tm_phoenix.vmdl',weapon='ak47',expected_primary_item=7,
        view_input='ordinary_relative_yaw_axis',repeats=3,cases=cases(),source_support=sr,
        purpose='Genuine coast, counter-strafe and one-tick lateral-stop controls, mirrored. Initial placement only. Normal console actions and SourceTV recording; no pose fitting.',
        limits='Retain all18 cases/repeats and unchanged20 accepted action-read minimum. Source recording is authoritative; requested wall time is neither a tick nor a pose phase guarantee.',
        conversion_qualified=False)
    validate(plan);prefix=args.out_prefix
    io.require(prefix.is_absolute()and prefix.is_relative_to(io.SCRATCH),'Dockcase acquisition required');io.ordinary_path(prefix.parent,(io.SCRATCH,))
    pp=Path(str(prefix)+'.plan.json');qp=Path(str(prefix)+'.policy.json')
    io.require(not prefix.exists()and not pp.exists()and not qp.exists(),'Fresh source acquisition paths required')
    with pp.open('x',encoding='utf8',newline='')as f:json.dump(plan,f,indent=2);f.write('\n')
    root=Path(__file__).parent/'current_capture_2000939'
    policy=dict(schema='braking-source-only-pilot.2000947.v1',producer=io.pin(__file__),sealed_at_unix_ns=time.time_ns(),
        source_support=sr,summary=summary_ref,plan=io.pin(pp),out=str(prefix),target=target['target'],
        recorder=io.pin(root/'planned_weapon_control_2000947_v14.py'),wrapper=io.pin(root/'capture_planned_weapon_control_2000947_v14.py'),
        ordered_cases=[c['name']for c in plan['cases']],repeats_per_case=3,total_windows=18,
        source_authority='Untouched SourceTV DEM; actual packet clocks, origins, eye/body angles, ground flags and weapons decide source support.',
        prior_flight_bracket_ticks=47,brake_requested_seconds_after_initial_warmup=1.225,
        source_motion_request_is_not_tick_replay=True,existing130references_preserved=True,all_cases_and_repeats_required=True,
        existing_five_degree_eye_rule_changed=False,existing_calibration_or_thresholds_changed=False,candidate_changed=False,
        source_potential_support_is_not_native_pose_admission=True,calibration_admission=False,conversion_qualified=False,promoted=False)
    with qp.open('x',encoding='utf8',newline='')as f:json.dump(policy,f,indent=2);f.write('\n')
    io.require(io.pin(args.support)==sr,'Source support changed')
    print(json.dumps(dict(plan=io.pin(pp),policy=io.pin(qp),windows=18)))


if __name__=='__main__':main()
