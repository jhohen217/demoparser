"""Prove the prepared fresh-source extension changes input admission only.

This does not admit a collector to calibration or replace a native control.
Actual wrapper identities remain distinct in all retained observations.
"""
import argparse
import ast
import json
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io


class OldAdmissionShape(ast.NodeTransformer):
    def visit_ImportFrom(self,node):
        if node.module=='validate_recorded_reference_2000947_v1':
            node.module='validate_recorded_reference_2000946_v2'
        return self.generic_visit(node)

    def visit_Tuple(self,node):
        node=self.generic_visit(node)
        node.elts=[element for element in node.elts if not(isinstance(element,ast.Constant) and
            element.value in ('validate_recorded_reference_2000947_v1.py','native-weapon-idle-control.2000947.v1'))]
        return node


def same_original_shape(old,new):
    return ast.dump(ast.parse(old))==ast.dump(OldAdmissionShape().visit(ast.parse(new)))


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),'Fresh Dockcase source proof required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    root=Path(__file__).parents[1]/'current_capture_2000939'
    pairs=[('capture_readonly_pose_2000947_v4.py','capture_readonly_pose_2000947_v5.py'),
           ('validate_recorded_reference_2000946_v2.py','validate_recorded_reference_2000947_v1.py')]
    rows=[]
    for old,new in pairs:
        a,b=root/old,root/new
        io.require(same_original_shape(a.read_text(encoding='utf8'),b.read_text(encoding='utf8')),
                   'Changes extend beyond the explicit current-source admission contract')
        rows.append(dict(previous_source=io.pin(a),source=io.pin(b),original_ast_after_admission_projection=True))
    result=dict(schema='fresh-source-admission-only-proof.2000947.v1',producer=io.pin(__file__),sources=rows,
        allowed_additions=['Closed genuine native-weapon-idle-control.2000947.v1 receipts',
                           'Explicit current-source validator import and adapter-source pin'],
        native_measurement_implementation_unchanged=True,observations_relabelled=False,
        native_execution=False,new_collector_native_qualified=False,seam_policy_admitted=False,conversion_qualified=False,
        required_next='Keep the sealed V4 training code untouched. Explicitly integrate the distinct V5 wrapper/epoch/dataset '
        'identities and any proven measurement equivalence before calibration seal; validate V5 natively. '
        'Never rewrite retained reader identities or accept an old schema label for a new recording.')
    with args.out.open('x',encoding='utf8',newline='') as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(io.pin(args.out)))


if __name__=='__main__':
    main()
