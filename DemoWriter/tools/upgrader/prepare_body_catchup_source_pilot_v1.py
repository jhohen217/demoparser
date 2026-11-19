"""Declare ordinary-input catch-up/braking controls before observing poses.

All existing130 references, calibration and candidate results remain frozen.
The SourceTV recording is authoritative; requested wall times are not ticks.
"""
import argparse
import json
from pathlib import Path
import time

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939.planned_weapon_control_2000947_v14 import validate


def cases():
    result=[]
    for sign,side in ((1,'right'),(-1,'left')):
        for magnitude in (768,1024):
            name=('positive' if sign>0 else 'negative')+f'_catchup_{magnitude}'
            move=['+back','+'+side]
            result.append(dict(name=name,position=[1900,-2200,-400],
                view=dict(pitch=4.38250732421875,yaw=sign*98,yaw_amplitude=0,pitch_amplitude=0,frequency_hz=2),
                settle_seconds=2.0,warmup_seconds=1.1,
                warmup=[dict(at_seconds=0,commands=['slot3',*move]),
                    dict(at_seconds=.125,commands=['+jump']),dict(at_seconds=.15625,commands=['-jump']),
                    dict(at_seconds=.5,commands=['slot1']),
                    dict(at_seconds=.75,commands=[f'yaw {sign*magnitude} 1 1']),
                    dict(at_seconds=.78125,commands=[f'yaw {sign*magnitude} 1 1']),
                    dict(at_seconds=.8125,commands=['yaw 0 1 1'])],
                duration_seconds=.75,
                actions=[dict(at_seconds=0,commands=move),
                    dict(at_seconds=.03125,commands=['-back','-'+side]),
                    dict(at_seconds=.25,commands=[f'yaw {sign*32} 1 1']),
                    dict(at_seconds=.28125,commands=[f'yaw {-sign*32} 1 1']),
                    dict(at_seconds=.3125,commands=['yaw 0 1 1'])]))
    return result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('support','parent-plan','out-prefix'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv)
    sr,support=io.document(args.support);pr,parent=io.document(args.parent_plan)
    io.require(support['schema']=='remaining-source-input-support.v1' and support['native_sampler_selection_used']
               and not support['measured_bone_values_used'] and not support['candidate_changed']
               and sum(row['windows']for row in support['reference_parents'])==130,
               'Complete source-only support audit required')
    target=[row for row in support['targets']if row['target']['pair']==[435,436]]
    io.require(len(target)==1 and target[0]['target']['source_sampler_driver']=='eye_unchanged_scene_rotated'
               and target[0]['same_source_sampler_driver_pairs']==0,'Actual unsupported catch-up source pattern required')
    root=Path(__file__).parent/'current_capture_2000939'
    plan=dict(schema='planned-genuine-weapon-control.2000947.v1',team=2,
        agent_model='agents/models/tm_phoenix/tm_phoenix.vmdl',weapon='ak47',expected_primary_item=7,
        source_motion=parent['source_motion'],view_input='ordinary_relative_yaw_axis',repeats=3,cases=cases(),
        purpose='Source-only diagnostic: premove, jump, brief ordinary yaw input then held view; later release movement and use small view input during braking. Mirrored cases separate input direction. No pose fitting or calibration admission.',
        limits='Existing V14 yaw1536/pitch256 bounds. Initial placement only; subsequent movement/view/actions use ordinary console input. Preserve all four cases and all three repeats, including refusals.',
        source_support=sr,previous_input_plan=pr,conversion_qualified=False)
    validate(plan)
    prefix=args.out_prefix
    io.require(prefix.is_absolute() and prefix.is_relative_to(io.SCRATCH),'Dockcase source pilot required')
    io.ordinary_path(prefix.parent,(io.SCRATCH,))
    plan_path=Path(str(prefix)+'.plan.json');policy_path=Path(str(prefix)+'.policy.json')
    io.require(not prefix.exists() and not plan_path.exists() and not policy_path.exists(),'Fresh source acquisition outputs required')
    with plan_path.open('x',encoding='utf8',newline='')as stream:json.dump(plan,stream,indent=2);stream.write('\n')
    policy=dict(schema='body-catchup-source-only-pilot.2000947.v1',producer=io.pin(__file__),sealed_at_unix_ns=time.time_ns(),
        source_support=sr,parent_plan=pr,plan=io.pin(plan_path),out=str(prefix),target=target[0]['target'],
        recorder=io.pin(root/'planned_weapon_control_2000947_v14.py'),
        wrapper=io.pin(root/'capture_planned_weapon_control_2000947_v14.py'),
        ordered_cases=[row['name']for row in plan['cases']],repeats_per_case=3,total_windows=12,
        native_sampler_selection_used_for_source_diagnosis=True,measured_bone_values_used=False,
        source_authority='Untouched SourceTV DEM; actual eye/body yaw, origins, ground flags, weapon state and events determine coverage.',
        requested_yaw_values_are_not_degrees_or_tick_guarantees=True,existing130references_preserved=True,
        existing_five_degree_eye_rule_changed=False,existing_calibration_or_thresholds_changed=False,
        candidate_changed=False,calibration_admission=False,conversion_qualified=False)
    with policy_path.open('x',encoding='utf8',newline='')as stream:json.dump(policy,stream,indent=2);stream.write('\n')
    io.require(io.pin(args.support)==sr and io.pin(args.parent_plan)==pr,'Source declaration parents changed')
    print(json.dumps(dict(plan=io.pin(plan_path),policy=io.pin(policy_path),windows=12,calibration_admission=False)))


if __name__=='__main__':main()
