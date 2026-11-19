"""Declare a source-only acquisition pilot before observing its native poses.

Yaw 320 is an explicit successor input bound, not a change to the frozen
256-unit recordings or the five-degree source eligibility rule. Both mirrored
cases and all three repeats must be retained, including refusals.
"""
import argparse
import copy
import json
import time
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939.planned_weapon_control_2000947_v13 import validate


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('parent-plan','source-support','source-axes','native-writer','calibration','out-prefix'):
        parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv)
    pr,parent=io.document(args.parent_plan)
    sr,support=io.document(args.source_support);ar,axes=io.document(args.source_axes)
    nr,writer=io.document(args.native_writer);cr,calibration=io.document(args.calibration)
    io.require(axes['support']==sr and support['calibration']==cr
        and support['total_declared_windows']==120
        and not axes['measured_bone_values_used']
        and writer['schema']=='native-pawn-aim-parameter-writer-diagnostic.v1',
        'Exact source-only support diagnosis and installed writer required')
    plan=copy.deepcopy(parent);plan['view_input']='ordinary_relative_yaw_axis';plan['repeats']=3
    plan['cases']=[]
    for turn in ('negative','positive'):
        case=copy.deepcopy(parent['cases'][0]);case['name']=turn+'_landing_yaw_320'
        for phase in ('warmup','actions'):
            for step in case[phase]:
                commands=[]
                for command in step['commands']:
                    if command.startswith('pitch '):
                        commands.append('yaw '+('-320' if ' -' in command else '320')+' 1 1')
                    elif turn=='negative' and command in ('+turnleft','-turnleft'):
                        commands.append(command.replace('turnleft','turnright'))
                    else:commands.append(command)
                step['commands']=commands
        plan['cases'].append(case)
    validate(plan)
    prefix=args.out_prefix
    io.require(prefix.is_absolute() and prefix.is_relative_to(io.SCRATCH),'Dockcase pilot prefix required')
    io.ordinary_path(prefix.parent,(io.SCRATCH,))
    destination=Path(str(prefix)+'.plan.json');policy_path=Path(str(prefix)+'.policy.json')
    io.require(not destination.exists() and not policy_path.exists() and not prefix.exists(),
               'Fresh source acquisition destinations required')
    with destination.open('x',encoding='utf8',newline='')as stream:
        json.dump(plan,stream,indent=2);stream.write('\n')
    root=Path(__file__).parent/'current_capture_2000939'
    policy=dict(schema='source-only-yaw-axis-acquisition-pilot.2000947.v1',
        sealed_at_unix_ns=time.time_ns(),producer=io.pin(__file__),parent_plan=pr,
        source_support=sr,source_axes=ar,native_writer=nr,preserved_calibration=cr,
        plan=io.pin(destination),out=str(prefix),
        recorder=io.pin(root/'planned_weapon_control_2000947_v13.py'),
        wrapper=io.pin(root/'capture_planned_weapon_control_2000947_v13.py'),
        declared_input_extension=dict(frozen_yaw_axis_bound=256,pilot_yaw_axis_bound=320,
            unchanged_pitch_bound=256,reason='Broader ordinary yaw input for the source-yaw support gap; not pose fitting.'),
        ordered_cases=[case['name']for case in plan['cases']],repeats_per_case=3,
        total_windows=6,source_authority='Actual untouched SourceTV recording, not requested wall-clock command times.',
        admission='Source-only diagnostic; no window is admitted to calibration by this pilot.',
        retain_all_repeats_and_refusals=True,existing_120_references_preserved=True,
        existing_five_degree_source_eye_rule_changed=False,seam_limits_changed=False,
        candidate_changed=False,native_pose_outputs_used=False,conversion_qualified=False)
    with policy_path.open('x',encoding='utf8',newline='')as stream:
        json.dump(policy,stream,indent=2);stream.write('\n')
    print(json.dumps(dict(plan=io.pin(destination),policy=io.pin(policy_path))))


if __name__=='__main__':main()
