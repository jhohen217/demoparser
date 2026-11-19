"""Repair omitted control-selection metadata before a new source recording.

The superseded recording/plan remain unchanged and cannot be admitted by this
successor. All movement/view/action commands are byte-for-byte equivalent.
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
    parser.add_argument('--policy',type=Path,required=True)
    parser.add_argument('--out-prefix',type=Path,required=True)
    args=parser.parse_args(argv);pr,policy=io.document(args.policy)
    old_entry=next(e for e in policy['plans']if e['role']=='fresh_landing_control')
    old_ref,original=io.document(old_entry['plan']['path'])
    template_ref,template=io.document(policy['settled_plan']['path'])
    io.require(old_ref==old_entry['plan'] and 'source_selection_context'not in original
        and 'independent_selection'not in original,'Exact omitted-metadata predecessor required')
    plan=copy.deepcopy(original)
    plan['source_selection_context']=dict(start_draw_age=23,first_focus_landing_age_range=[4,32],
                                        ground_domain='landing_recovery>landing_recovery')
    plan['independent_selection']=dict(template['independent_selection'],
                                     pool_windows=len(plan['cases'])*plan['repeats'])
    io.require({k:v for k,v in plan.items()if k not in ('source_selection_context','independent_selection')}==original,
               'No control commands or timing may change')
    validate(plan);prefix=args.out_prefix
    io.require(prefix.is_absolute() and prefix.is_relative_to(io.SCRATCH) and not prefix.exists(),
               'Fresh Dockcase successor source output required')
    io.ordinary_path(prefix.parent,(io.SCRATCH,))
    plan_path=Path(str(prefix)+'.plan.json');policy_path=Path(str(prefix)+'.policy.json')
    io.require(not plan_path.exists() and not policy_path.exists(),'Fresh successor metadata required')
    with plan_path.open('x',encoding='utf8',newline='')as stream:json.dump(plan,stream,indent=2);stream.write('\n')
    result=dict(schema='axis-fresh-control-metadata-successor.v1',producer=io.pin(__file__),
        sealed_at_unix_ns=time.time_ns(),parent_acquisition_policy=pr,superseded_plan=old_ref,
        existing_selection_template=template_ref,plan=io.pin(plan_path),out=str(prefix),
        changed_fields=['source_selection_context','independent_selection'],
        control_commands_and_times_unchanged=True,old_source_unmodified=True,
        old_source_cannot_be_admitted_by_successor=True,reason='Missing enforced plan metadata; record a new independent control before native poses.',
        native_pose_outputs_used=False,conversion_qualified=False)
    with policy_path.open('x',encoding='utf8',newline='')as stream:json.dump(result,stream,indent=2);stream.write('\n')
    print(json.dumps(dict(plan=io.pin(plan_path),policy=io.pin(policy_path))))


if __name__=='__main__':main()
