"""Declare yaw training pools and fresh controls before observing their poses."""
import argparse
import copy
import json
import time
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939.planned_weapon_control_2000947_v13 import validate
from .ground_reference_ancestry_v1 import frozen, total_windows, checked_batches


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('pilot-policy','serialized','parent-schedule','parent-cohort','out-prefix'):
        parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv)
    pr,pilot=io.document(args.pilot_policy);sr,serialized=io.document(args.serialized)
    ar,axis=io.document(serialized['source_axis']['path']);io.require(axis['policy']==pr,'Same yaw pilot required')
    parent_ref,parent=io.document(args.parent_schedule);cohort_ref,cohort=io.document(args.parent_cohort)
    frozen(parent_ref,parent);checked_batches(parent_ref,parent,cohort_ref,cohort)
    io.require(total_windows(parent)==120 and serialized['full_vector_roundtrips_pass']
        and len(serialized['windows'])==6 and all(w['serialized_fast_yaw_packet_pairs']>0 for w in serialized['windows']),
        'All120 ancestors and source-proven serialized yaw motion required')
    template_ref,template=io.document(pilot['plan']['path'])
    pitch_ref,pitch=io.document(pilot['parent_plan']['path'])
    settled_ref,settled=io.document(io.SCRATCH/'ground-conditioned-fresh-settled-source-2000947-v2.plan.json')
    prefix=args.out_prefix
    io.require(prefix.is_absolute() and prefix.is_relative_to(io.SCRATCH),'Dockcase acquisition prefix required')
    io.ordinary_path(prefix.parent,(io.SCRATCH,))
    policy_path=Path(str(prefix)+'.policy.json');io.require(not policy_path.exists(),'Fresh acquisition policy required')
    plans=[]
    def save_plan(plan,name,role,pool=None):
        validate(plan);out=Path(str(prefix)+'-'+name);path=Path(str(out)+'.plan.json')
        io.require(not out.exists() and not path.exists(),'Fresh source acquisition output required')
        with path.open('x',encoding='utf8',newline='')as stream:json.dump(plan,stream,indent=2);stream.write('\n')
        row=dict(role=role,plan=io.pin(path),out=str(out))
        if pool is not None:row['pool']=pool
        plans.append(row)
    for pool in (0,1):
        plan=copy.deepcopy(template);plan['repeats']=8
        save_plan(plan,'pool'+str(pool),'training_extension',pool)
    plan=copy.deepcopy(template);plan['repeats']=7;plan['view_input']='ordinary_relative_yaw_pitch_axes'
    plan['cases'].append(copy.deepcopy(pitch['cases'][0]));save_plan(plan,'fresh-landing','fresh_landing_control')
    save_plan(copy.deepcopy(settled),'fresh-settled','fresh_settled_control')
    root=Path(__file__).parent/'current_capture_2000939'
    result=dict(schema='normal-axis-reference-acquisition-policy.2000947.v1',producer=io.pin(__file__),
        sealed_at_unix_ns=time.time_ns(),pilot_policy=pr,serialized_pilot=sr,source_axis_pilot=ar,
        parent_plan=template_ref,pitch_plan=pitch_ref,settled_plan=settled_ref,plans=plans,
        preserved_schedule=parent_ref,preserved_cohort=cohort_ref,preserved_native_windows=120,
        required_additional_training_windows=10,required_per_training_case=5,
        source_selection='First5source-eligible repetitions per signed-direction case across ordered pools0then1; retain all32pool windows and every refusal.',
        yaw_axis_input_limit=320,unchanged_pitch_axis_input_limit=256,
        recorder=io.pin(root/'planned_weapon_control_2000947_v13.py'),
        capture_wrapper=io.pin(root/'capture_planned_weapon_control_2000947_v13.py'),
        unchanged_source_eye_step_degrees=5,unchanged_first_focus_landing_age=[4,32],
        source_window_start_draw_age=23,focus_offsets=[5,27],window_labels=32,
        required_independent_pairs_each=207,required_candidate_pairs=19,
        additional_support_requirements=dict(minimum_native_pairs=30,
            domain='landing_recovery>landing_recovery',direction='backward',
            axes='Classify yaw/pitch using original source on the actual observed samplers; require fast-yaw negative-direction support for436->437.',
            independent_control='Fresh landing control must actually exercise fast-yaw negative-direction support and all required candidate source groups.'),
        original_calibration_constants_changed=False,native_pose_outputs_used=False,
        candidate_changed=False,conversion_qualified=False)
    with policy_path.open('x',encoding='utf8',newline='')as stream:json.dump(result,stream,indent=2);stream.write('\n')
    print(json.dumps(dict(policy=io.pin(policy_path),plans=plans)))


if __name__=='__main__':main()
