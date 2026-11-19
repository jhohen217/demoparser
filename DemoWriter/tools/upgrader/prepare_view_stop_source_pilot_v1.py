"""Declare lower-rate yaw stops around measured landing, without pose fitting.

The previous pulse pilot's packet eye/body tracking does not rule out held-eye
motion at separate playback sample clocks. This tests that distinction using
ordinary commands and retains every case, including misses. No calibration is
admitted by acquisition or packet diagnostics.
"""
import argparse
import json
from pathlib import Path
import time

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939.planned_weapon_control_2000947_v14 import validate


def cases():
    result=[]
    for sign in (1,-1):
        for stop in (.875,.90625,.9375):
            name=('positive'if sign>0 else'negative')+'_view_stop_'+str(round(stop*64))
            result.append(dict(name=name,position=[1900,-2200,-400],
                view=dict(pitch=4.38250732421875,yaw=sign*98,yaw_amplitude=0,pitch_amplitude=0,frequency_hz=2),
                settle_seconds=2.,warmup_seconds=1.1,
                warmup=[dict(at_seconds=0,commands=['slot3','+back']),
                    dict(at_seconds=.125,commands=['+jump']),dict(at_seconds=.15625,commands=['-jump']),
                    dict(at_seconds=.5,commands=['slot1']),dict(at_seconds=.75,commands=[f'yaw {sign*288} 1 1']),
                    dict(at_seconds=stop,commands=['yaw 0 1 1'])],
                duration_seconds=.75,actions=[dict(at_seconds=0,commands=['+back']),dict(at_seconds=.03125,commands=['-back'])]))
    return result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('previous-outcome','out-prefix'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);rr,previous=io.document(args.previous_outcome)
    sr,support=io.document(previous['source_support']['path']);pr,parent=io.document(previous['plan']['path'])
    io.require(previous['schema']=='body-catchup-source-pilot-outcome.v1' and sr==previous['source_support']
        and pr==previous['plan'] and previous['quiet_eye_fast_body_pairs']==0 and previous['every_window_jumped_and_landed']
        and not previous['calibration_admission'] and len(previous['windows'])==12,
        'Complete retained prior acquisition and its negative packet result required')
    lands=[]
    for w in previous['windows']:
        takeoff,landing=w['transitions'];lands.append(landing['server_tick']-takeoff['server_tick'])
    io.require(lands==[47]*12,'Observed flight bracket changed; review the declaration')
    plan=dict(schema='planned-genuine-weapon-control.2000947.v1',team=2,
        agent_model='agents/models/tm_phoenix/tm_phoenix.vmdl',weapon='ak47',expected_primary_item=7,
        source_motion=parent['source_motion'],view_input='ordinary_relative_yaw_axis',repeats=3,cases=cases(),
        purpose='Source acquisition: sustained lower ordinary yaw input then hold at three prespecified times around landing; mirrored signs, backward movement. Recorded packet and subsequent sampled-pose clocks are distinct.',
        limits='Existing V14 command bounds. Prior actual flight47ticks locates a wall-time bracket only. Yaw288 requests ordinary input; no degree/tick or target support guarantee. Preserve all18windows; no pose fitting or admission.',
        previous_outcome=rr,source_support=sr,conversion_qualified=False)
    validate(plan);prefix=args.out_prefix;root=Path(__file__).parent/'current_capture_2000939'
    io.require(prefix.is_absolute() and prefix.is_relative_to(io.SCRATCH),'Dockcase source pilot required')
    io.ordinary_path(prefix.parent,(io.SCRATCH,));pp=Path(str(prefix)+'.plan.json');qp=Path(str(prefix)+'.policy.json')
    io.require(not prefix.exists()and not pp.exists()and not qp.exists(),'Fresh source pilot destination required')
    with pp.open('x',encoding='utf8',newline='')as stream:json.dump(plan,stream,indent=2);stream.write('\n')
    policy=dict(schema='view-stop-source-only-pilot.2000947.v1',producer=io.pin(__file__),sealed_at_unix_ns=time.time_ns(),
        source_support=sr,previous_outcome=rr,plan=io.pin(pp),out=str(prefix),target=previous['target'],
        recorder=io.pin(root/'planned_weapon_control_2000947_v14.py'),wrapper=io.pin(root/'capture_planned_weapon_control_2000947_v14.py'),
        ordered_cases=[c['name']for c in plan['cases']],repeats_per_case=3,total_windows=18,
        prior_actual_flight_ticks=lands,requested_times_are_not_execution_ticks=True,requested_yaw_values_are_not_degrees=True,
        zero_quiet_packet_pairs_does_not_rule_out_sampled_eye_scene_driver=True,
        existing130references_preserved=True,existing_five_degree_eye_rule_changed=False,
        existing_calibration_or_thresholds_changed=False,candidate_changed=False,calibration_admission=False,conversion_qualified=False)
    with qp.open('x',encoding='utf8',newline='')as stream:json.dump(policy,stream,indent=2);stream.write('\n')
    io.require(io.pin(args.previous_outcome)==rr,'Prior diagnostic changed')
    print(json.dumps(dict(plan=io.pin(pp),policy=io.pin(qp),windows=18,calibration_admission=False)))


if __name__=='__main__':main()
