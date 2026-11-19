"""Require fresh yaw-axis control evidence before the unchanged19-pair gate."""
import argparse
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .ground_context_seam_policy_v4 import compare_design, design_at


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('design','calibration','axis-support','input-bounds','settled-result','landing-result','audit','phase-audit','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv)
    dr,design=design_at(args.design);cr,cal=io.document(args.calibration)
    sr,support=document(args.axis_support);lr,landing=document(args.landing_result)
    rr,settled=document(args.settled_result)
    bounds_ref,bounds=io.document(args.input_bounds)
    training_support_ref,training_support=document(bounds['support']['path'])
    io.require(training_support_ref==bounds['support'] and training_support['design']==dr
        and training_support['calibration']==cr and training_support['target']==support['target']
        and bounds['matched_pairs']==support['matched_native_eligible_pairs']
        and bounds['axis_aligned_ranges_do_not_prove_joint_coverage'],
        'Explicit continuous source-support limitations required alongside grouped admission')
    producer=Path(__file__).with_name('audit_native_axis_reference_support_v1.py')
    io.require(support['producer']==io.pin(producer) and support['design']==dr and support['calibration']==cr
        and support['passed'] and support['independent_control_axis_support_qualified']
        and support['matched_native_eligible_pairs']>=support['required_pairs']==30
        and support['early_landing_neighborhood_pairs']>0
        and support['independent_control_comparison']==lr and support['independent_control_axis_points']
        and len(cal['references'])==len(design['training'])
        and all(c['design']==dr and c['calibration']==cr and c['focus_gate']['passed']for c in (landing,settled)),
        'Exact complete source-axis reference proof and both fresh full control passes required')
    binding=design['source_revision_binding'];br,build=io.document(binding['construction']['path'])
    old_ref,old=document(binding['prior_comparison']['path'])
    io.require(br==binding['construction'] and old_ref==binding['prior_comparison']
        and build['candidate']==design['candidate']==io.pin(design['candidate']['path'])
        and not binding['candidate_bytes_changed'] and not binding['prior_failed_results_replaced']
        and binding['entry_remains_unqualified'] and not old['additional_entry_gate']['passed'],
        'Unchanged source candidate and unwaived prior entry failures required')
    receipt_path=Path(str(args.out)+'.axis-admission.json')
    io.require(not receipt_path.exists(),'Fresh candidate admission receipt required')
    status=compare_design('candidate',args.design,args.calibration,args.audit,args.phase_audit,
                          args.settled_result,args.landing_result,args.out)
    result_ref,result=document(args.out)
    receipt=dict(schema='axis-qualified-native-candidate-gate.v1',producer=io.pin(__file__),
        design=dr,calibration=cr,axis_support=sr,input_bounds=bounds_ref,settled_result=rr,landing_result=lr,
        candidate_comparison=result_ref,original19_gate=result['focus_gate'],
        unchanged_candidate=design['candidate'],prior_failed_comparison=old_ref,
        additional_entry_gate=binding['additional_entry_gate'],entry_remains_unqualified=True,
        full_source_input_interpolation_qualified=False,source_pose_accuracy_qualified=False,
        whole_converter_qualified=False,promoted=False)
    with receipt_path.open('x',encoding='utf8',newline='')as stream:json.dump(receipt,stream,indent=2);stream.write('\n')
    print(json.dumps(dict(receipt=io.pin(receipt_path),gate=result['focus_gate'],entry_qualified=False)))
    return status


if __name__=='__main__':raise SystemExit(main())
