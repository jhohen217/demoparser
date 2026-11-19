"""Version the current-source audit path without changing frozen training code.

Only declared module/producer bindings and the additional V5 admission family
change. Arithmetic, rows, source epochs, observation controls and limits stay
identical. The retained V4 path remains independently loadable.
"""
import argparse
import ast
import json
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io
from .prepare_history_audits_2000947_v1 import emit, substitute


MODULES = {
    'component_seam_epoch_proof_v7': 'component_seam_epoch_proof_v8',
    'capture_source_roles_v2': 'capture_source_roles_v3',
    'audit_running_pose_components_v8': 'audit_running_pose_components_v9',
    'audit_body_pose_history_v8': 'audit_body_pose_history_v9',
    'audit_qangle_history_v9': 'audit_qangle_history_v10',
    'audit_scene_rotation_history_v5': 'audit_scene_rotation_history_v6',
    'audit_combined_pose_phase_v5': 'audit_combined_pose_phase_v6',
    'component_seam_dataset_v7': 'component_seam_dataset_current_admission_2000947_v1',
    'audit_history_control_2000947_v1': 'audit_history_control_2000947_v2',
}
FAMILY = "('capture_readonly_pose_2000947_v5.py','capture_readonly_pose_step_2000946_v4.py','normal_step_preroll_2000947_v4.py')"


def project_previous(text):
    """Undo only the enumerated producer links and additional input family."""
    text = text.replace(',' + FAMILY, '')
    return substitute(text, {new: old for old, new in MODULES.items()})


def prepare(root):
    outputs = []
    for old, new in MODULES.items():
        previous = root / (old + '.py')
        original = previous.read_text(encoding='utf8')
        text = substitute(original, MODULES)
        if old == 'component_seam_epoch_proof_v7':
            marker = "('capture_readonly_pose_2000947_v4.py','capture_readonly_pose_step_2000946_v4.py','normal_step_preroll_2000947_v4.py')]"
            io.require(text.count(marker) == 1, 'One explicit existing V4 epoch family required')
            text = text.replace(marker, marker[:-1] + ',' + FAMILY + ']')
        io.require(ast.dump(ast.parse(project_previous(text))) == ast.dump(ast.parse(original)),
                   'Audit successor changes exceed source admission and declared producer links')
        outputs.append(dict(previous_source=io.pin(previous), source=emit(root/(new+'.py'), text),
                            previous_ast_after_binding_projection=True))
    return outputs


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase gate-port receipt required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    outputs = prepare(Path(__file__).parents[1])
    result = dict(schema='current-source-history-gate-port.2000947.v1', producer=io.pin(__file__),
                  outputs=outputs, retained_training_sources_modified=False,
                  measurement_math_changed=False, observations_relabelled=False,
                  native_execution=False, current_source_native_qualified=False,
                  conversion_qualified=False)
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), modules=len(outputs))))


if __name__ == '__main__':
    main()
