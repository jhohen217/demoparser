"""Preserve the complete source-axis/19-pair gate for registration successors."""
import argparse
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .ground_context_seam_policy_v4 import compare_design,design_at
from .bind_resource_revision_validation_v1 import validate_binding


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('design','calibration','axis-support','input-bounds','settled-result','landing-result','audit','phase-audit','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv)
    dr,design=design_at(args.design);cr,cal=io.document(args.calibration)
    sr,support=document(args.axis_support);lr,landing=document(args.landing_result);rr,settled=document(args.settled_result)
    bounds_ref,bounds=io.document(args.input_bounds);training_ref,training=document(bounds['support']['path'])
    io.require(training_ref==bounds['support'] and training['design']==dr and training['calibration']==cr
               and training['target']==support['target'] and bounds['matched_pairs']==support['matched_native_eligible_pairs']
               and bounds['axis_aligned_ranges_do_not_prove_joint_coverage'],
               'Explicit unchanged continuous source-support limitations required')
    producer=Path(__file__).with_name('audit_native_axis_reference_support_v1.py')
    io.require(support['producer']==io.pin(producer) and support['design']==dr and support['calibration']==cr
               and support['passed'] and support['independent_control_axis_support_qualified']
               and support['matched_native_eligible_pairs']>=support['required_pairs']==30
               and support['early_landing_neighborhood_pairs']>0 and support['independent_control_comparison']==lr
               and support['independent_control_axis_points'] and len(cal['references'])==len(design['training'])
               and all(c['design']==dr and c['calibration']==cr and c['focus_gate']['passed'] for c in (landing,settled)),
               'Exact complete source-axis proof and both full fresh controls required')
    parent,binding=validate_binding(design)
    # Follow the actual retained recoil/source binding, without substituting the
    # passed C3 focus result for the older failed entry result.
    ancestry=binding['prior_source_revision_binding']['prior_source_revision_binding']
    failed_ref,failed=document(ancestry['prior_comparison']['path'])
    io.require(failed_ref==ancestry['prior_comparison'] and binding['entry_remains_unqualified']
               and binding['prior_source_revision_binding']['entry_remains_unqualified']
               and ancestry['entry_remains_unqualified']
               and failed['additional_entry_gate']==ancestry['additional_entry_gate']
               and not failed['additional_entry_gate']['passed'], 'Original failed entry evidence must remain unqualified')
    receipt_path=Path(str(args.out)+'.axis-admission.json')
    io.require(not receipt_path.exists(),'Fresh candidate admission receipt required')
    status=compare_design('candidate',args.design,args.calibration,args.audit,args.phase_audit,
                          args.settled_result,args.landing_result,args.out)
    result_ref,result=document(args.out)
    receipt=dict(schema='axis-qualified-registration-candidate-admission.v1',producer=io.pin(__file__),design=dr,
        calibration=cr,axis_support=sr,input_bounds=bounds_ref,comparison=result_ref,focus_gate=result['focus_gate'],
        registration_chain=binding['registration_chain'],native_resource_audit=binding['native_resource_audit'],
        native_binding_audit=binding['native_binding_audit'],prior_comparison=binding['prior_comparison'],
        original_failed_entry=failed_ref,additional_entry_gate=failed['additional_entry_gate'],entry_remains_unqualified=True,
        full_source_input_interpolation_qualified=False,source_pose_accuracy_qualified=False,
        whole_converter_qualified=False,promoted=False)
    with receipt_path.open('x',encoding='utf8',newline='')as stream:json.dump(receipt,stream,indent=2,allow_nan=False);stream.write('\n')
    print(json.dumps(dict(receipt=io.pin(receipt_path),gate=result['focus_gate'],entry_qualified=False)))
    return status


if __name__=='__main__':raise SystemExit(main())
