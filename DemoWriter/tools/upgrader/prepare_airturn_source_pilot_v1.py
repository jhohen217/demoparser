"""Derive a jump/view-reversal control archetype from the original source.

The original source has full-speed forward takeoff, a large airborne view
reversal, a held view around landing and later abrupt stopping. Initial
placement and a fixed ordinary-input schedule approximate those intents;
they do not claim tick replay, collision identity or native pose coverage.
"""
import argparse
import json
import math
from pathlib import Path
import statistics
import time

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .current_capture_2000939.planned_weapon_control_2000947_v14 import validate
from .audit_remaining_source_support_v1 import signed_delta


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in('trajectory','input-outcome','out-prefix'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);tr,trajectory=document(args.trajectory);orr,outcome=document(args.input_outcome)
    io.require(trajectory['all_requested_packet_values_present']and not trajectory['native_pose_values_used']and
        outcome['every_window_jumped_and_landed']and len(outcome['windows'])==18,'Complete original trajectory and actual input response required')
    by_label={r['label']:r for r in trajectory['rows']};takeoff,landing=trajectory['ground_transitions']
    io.require((takeoff['kind'],landing['kind'])==('observed_takeoff','observed_landing')and
        takeoff['label']==386 and landing['label']==433 and landing['server_tick']-takeoff['server_tick']==47,
        'Actual original47tick jump archetype required')
    before=by_label[385];after=by_label[433];delta=signed_delta(before['fields']['m_angEyeAngles'][1],after['fields']['m_angEyeAngles'][1])
    scales=[]
    for window in outcome['windows']:
        if not window['case'].endswith('_yaw_128'):continue
        for point in window['near_brake_packet_trace']:
            change=abs(point['eye_yaw_step_per_server_tick'])*point['elapsed_server_ticks']
            if change>0:scales.append(change/128)
    io.require(scales,'Actual isolated source eye-step measurements required');scale=statistics.median(scales)
    io.require(.01<scale<.02 and 140<delta<160,'Review source yaw scale or source reversal before a control')
    raw=abs(delta)/(7*scale);io.require(raw<=1536,'Seven bounded ordinary yaw impulses cannot express this estimate')
    start_yaw=before['fields']['m_angEyeAngles'][1];anchor=before['position'];cases=[]
    for sign in(1,-1):
        yaw=sign*start_yaw;angle=math.radians(yaw)
        position=[anchor[0]-100*math.cos(angle),anchor[1]-100*math.sin(angle),-400]
        for end in(1.125,1.15625,1.1875):
            steps={0:['slot3','+forward'],.5:['+jump'],.53125:['-jump'],.875:['slot1'],1.1875:['-forward','+back']}
            for i in range(7):steps.setdefault(end-6/32+i/32,[]).append(f'yaw {-sign*raw:.6f} 1 1')
            steps.setdefault(end+1/32,[]).append('yaw 0 1 1')
            for i in range(8):steps.setdefault(1.375+i/64,[]).append(f'yaw {-sign*17} 1 1')
            actions={i/64:[f'yaw {-sign*17} 1 1']for i in range(26)}
            actions.setdefault(.15625,[]).extend(['-back','+forward']);actions.setdefault(.1875,[]).append('-forward')
            actions[.40625]=['yaw 0 1 1']
            cases.append(dict(name=('positive'if sign>0 else'negative')+'_airturn_end_'+str(round(end*64)),position=position,
                view=dict(pitch=4.38250732421875,yaw=yaw,yaw_amplitude=0,pitch_amplitude=0,frequency_hz=2),settle_seconds=2.,
                warmup_seconds=1.5,warmup=[dict(at_seconds=t,commands=c)for t,c in sorted(steps.items())],duration_seconds=1.5,
                actions=[dict(at_seconds=t,commands=c)for t,c in sorted(actions.items())]))
    prior_ref,prior=io.document(outcome['policy']['path'])
    plan=dict(schema='planned-genuine-weapon-control.2000947.v1',team=2,agent_model='agents/models/tm_phoenix/tm_phoenix.vmdl',
        weapon='ak47',expected_primary_item=7,view_input='ordinary_relative_yaw_axis',repeats=3,cases=cases,
        original_source_trajectory=tr,measured_input_outcome=orr,
        purpose='Original-source-derived full-speed forward jump with airborne view reversal and back-input switch; held landing view then small yaw tracking and counter release. Mirrored signs and three prespecified turn-end brackets; no source/pose guarantee.',
        limits='All18 cases/repeats and20 accepted action-read guard retained. Initial placement approximates100units of pre-jump acceleration. Requested wall times/angle totals are not execution ticks or actual source coverage. Preserve misses and refused cases.',conversion_qualified=False)
    validate(plan);prefix=args.out_prefix;io.require(prefix.is_absolute()and prefix.is_relative_to(io.SCRATCH),'Dockcase source-intent control required');io.ordinary_path(prefix.parent,(io.SCRATCH,))
    pp=Path(str(prefix)+'.plan.json');qp=Path(str(prefix)+'.policy.json');io.require(not prefix.exists()and not pp.exists()and not qp.exists(),'Fresh air-turn control required')
    with pp.open('x',encoding='utf8',newline='')as f:json.dump(plan,f,indent=2);f.write('\n')
    root=Path(__file__).parent/'current_capture_2000939'
    policy=dict(schema='braking-source-only-pilot.2000947.v1',producer=io.pin(__file__),sealed_at_unix_ns=time.time_ns(),
        plan=io.pin(pp),out=str(prefix),parent_policy=prior_ref,parent_plan=prior['plan'],source_support=prior['source_support'],
        target=prior['target'],target_description='Retained late braking target plus the source-derived airborne view reversal and held-view landing intents below.',
        recorder=io.pin(root/'planned_weapon_control_2000947_v14.py'),wrapper=io.pin(root/'capture_planned_weapon_control_2000947_v14.py'),
        original_source_trajectory=tr,measured_input_outcome=orr,ordered_cases=[c['name']for c in cases],repeats_per_case=3,total_windows=18,
        source_intents=dict(takeoff=takeoff,landing=landing,source_pre_takeoff_step=before['planar_displacement_per_source_tick'],
            source_pre_takeoff_position=before['position'],source_pre_takeoff_eye=before['fields']['m_angEyeAngles'],
            source_landing_eye=after['fields']['m_angEyeAngles'],source_airborne_yaw_reversal_degrees=delta),
        measured_yaw_scale=dict(median_degrees_per_input_unit=scale,samples=scales,source_clock='synchronous original input-control packets; no native bone data'),
        requested_yaw_impulse_magnitude=raw,requested_turn_end_seconds=[1.125,1.15625,1.1875],estimated_prejump_distance=100,
        requested_post_landing_tracking_impulse=17,
        turn_impulse_sign='Positive ordinary yaw decreased recorded eye yaw in the retained controls; source-positive reversal requests negative axis impulses.',
        actual_command_delivery_or_collision_guaranteed=False,source_sampler_separation_guaranteed=False,
        changed_inputs=['Full-speed forward acceleration before jump, then seven source-scaled airborne view-reversal impulses.',
            'Source-derived initial heading/placement, three turn-end brackets, forward-to-back switch and post-landing tracking/counter release.'],
        existing130references_preserved=True,existing_five_degree_eye_rule_changed=False,all_cases_and_repeats_required=True,
        existing_calibration_or_thresholds_changed=False,candidate_changed=False,calibration_admission=False,conversion_qualified=False,promoted=False)
    with qp.open('x',encoding='utf8',newline='')as f:json.dump(policy,f,indent=2);f.write('\n')
    for ref in(tr,orr,prior_ref):io.require(io.pin(ref['path'])==ref,'Source-intent control input changed')
    print(json.dumps(dict(plan=io.pin(pp),policy=io.pin(qp),source_yaw_delta=delta,scale=scale,raw_impulse=raw,executed=False)))


if __name__=='__main__':main()
