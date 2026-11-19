"""Retain full nine-window evidence with an explicit bounded numeric reader.

The existing 64 MiB reader and sealed training path stay untouched. Only
declared reader/producer links change; native observations and all audit
arithmetic/limits are identical. The new reader caps complete JSON at256MiB.
"""
import argparse
import ast
import json
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io
from .prepare_history_audits_2000947_v1 import emit, substitute


MODULES = {
    'numeric_report_io_v2':'numeric_report_io_v3',
    'audit_native_recipe_epochs_v4':'audit_native_recipe_epochs_v5',
    'audit_component_state_epochs_v4':'audit_component_state_epochs_v5',
    'component_seam_epoch_proof_v8':'component_seam_epoch_proof_v9',
    'capture_source_roles_v3':'capture_source_roles_v4',
    'audit_running_pose_components_v9':'audit_running_pose_components_v10',
    'audit_body_pose_history_v9':'audit_body_pose_history_v10',
    'audit_qangle_history_v10':'audit_qangle_history_v11',
    'audit_scene_rotation_history_v6':'audit_scene_rotation_history_v7',
    'audit_combined_pose_phase_v6':'audit_combined_pose_phase_v7',
    'component_seam_dataset_current_admission_2000947_v1':'component_seam_dataset_current_admission_2000947_v2',
    'audit_history_control_2000947_v2':'audit_history_control_2000947_v3',
}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase full-window audit receipt required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    root=Path(__file__).parents[1];outputs=[]
    base=Path(io.__file__);base_text=base.read_text(encoding='utf8')
    functions=[ast.get_source_segment(base_text,node)for node in ast.parse(base_text).body
               if isinstance(node,ast.FunctionDef)and node.name in ('opened','pin')]
    io.require(len(functions)==2,'Both original bounded physical-file functions required')
    helper=('"""Explicit256MiB numeric evidence hashing; original small-document IO stays unchanged."""\n'
        'import hashlib\nimport os\nfrom pathlib import Path\nimport stat\n'
        'from .current_capture_2000938.destination_dockcase_v1 import (ROOT,GAME,BUNDLE,SCRATCH,LEGACY_SCRATCH,\n'
        '    HISTORICAL_PUBLIC_SCRATCH,require,ordinary_path,unique_pairs,document)\nMAX_FILE=256*1024**2\n\n'+
        '\n\n'.join(functions)+'\n')
    helper_ref=emit(root/'numeric_evidence_destination_2000947_v1.py',helper)
    for old,new in MODULES.items():
        previous=root/(old+'.py');original=previous.read_text(encoding='utf8')
        text=substitute(original,MODULES)
        if old=='numeric_report_io_v2':
            text=text.replace('at most 64 MiB','at most 256 MiB').replace('io.opened(path,64*1024**2','io.opened(path,256*1024**2')
            reverse=text.replace('at most 256 MiB','at most 64 MiB').replace('io.opened(path,256*1024**2','io.opened(path,64*1024**2')
        else:reverse=substitute(text,{new:old for old,new in MODULES.items()})
        io.require(ast.dump(ast.parse(reverse))==ast.dump(ast.parse(original)),
                   'Audit changes exceed complete-document capacity and declared bindings')
        text=text.replace('from .current_capture_2000938 import destination_dockcase_v1 as io',
                          'from . import numeric_evidence_destination_2000947_v1 as io')
        outputs.append(dict(previous_source=io.pin(previous),source=emit(root/(new+'.py'),text),
                            original_ast_after_capacity_binding_projection=True))
    result=dict(schema='full-window-history-audit-capacity.2000947.v1',producer=io.pin(__file__),outputs=outputs,
        physical_evidence_reader=helper_ref,original_physical_reader=io.pin(base),
        previous_numeric_cap_bytes=64*1024**2,numeric_cap_bytes=256*1024**2,small_document_cap_changed=False,
        duplicate_nonfinite_and_race_guards_unchanged=True,observation_rows_filtered=False,
        native_measurements_changed=False,numerical_limits_changed=False,native_execution=False,conversion_qualified=False)
    with args.out.open('x',encoding='utf8',newline='')as stream:
        json.dump(result,stream,indent=2);stream.write('\n')
    print(json.dumps(io.pin(args.out)))


if __name__=='__main__':main()
