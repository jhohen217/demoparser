"""Create explicit current-build successors for the light history collector.

The native inheritance chain and every pairing guard are unchanged. Pure eye
and ring helpers are extracted without their unrelated diagnostic ancestors.
"""
import argparse
import ast
import json
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io


MODULES = (
    'readonly_clocked_pose_v1', 'readonly_task_wire_state_v1', 'readonly_recipe_epoch_v1',
    'readonly_component_epochs_v1', 'qualify_simulation_primitive_types_v1',
    'readonly_typed_component_epochs_v1', 'readonly_prediction_state_v1',
    'readonly_body_pose_history_v3', 'readonly_body_pose_history_v4',
    'readonly_combined_pose_phase_v1', 'readonly_combined_pose_phase_v2',
    'readonly_combined_pose_phase_v3', 'readonly_combined_pose_phase_v4', 'readonly_combined_pose_phase_v6',
    'normal_step_preroll_v2', 'owned_demo_prediction_v1',
)


def stem(name, build):
    first, version = name.rsplit('_', 1)
    return first+'_'+build+'_'+version


def helper_text(source, functions, cls=None, method=None):
    tree = ast.parse(source)
    pieces = [ast.get_source_segment(source, node) for node in tree.body
              if isinstance(node, ast.FunctionDef) and node.name in functions]
    io.require(len(pieces) == len(functions), 'Exact pure helper function set required')
    if cls is not None:
        original, = [node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == cls]
        selected, = [node for node in original.body if isinstance(node, ast.FunctionDef) and node.name == method]
        lines = source.splitlines()
        # Retain the original method body and its class indentation exactly.
        pieces.append('class EyeImplementation:\n'+ '\n'.join(lines[selected.lineno-1:selected.end_lineno]))
    return ('"""Unchanged pure input/ring helpers for the current light collector."""\n'
            'import math\nimport struct\nfrom ..current_capture_2000938 import destination_dockcase_v1 as io\n'
            'from ..readonly_scene_metadata_v1 import read, pointer, number\n\n\n'+'\n\n\n'.join(pieces)+'\n')


def emit(path, text):
    if path.exists():
        io.require(path.read_bytes() == text.encode('utf8'), 'Existing versioned collector source differs')
    else:
        with path.open('x', encoding='utf8', newline='') as stream:
            stream.write(text)
    return io.pin(path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(), 'Fresh Dockcase receipt required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    receipt_ref, receipt = io.document(io.SCRATCH/'core-history-profile-rebuild-2000947-v1.json')
    mappings = {'39DE4A6D1881EBF9726A43FFCB1E05CE12D007750053AFC52EED5A97B7D21C7D':
                '9E0FD6AA19A8CB491C45AE5E9CE3D13716892A42C578E0C4911CF9C3FFAA67EE'}
    for output in receipt['source_and_profile_outputs']:
        for key in ('previous_profile', 'profile', 'source'):
            io.require(io.pin(output[key]['path']) == output[key], 'Static port dependency changed')
        mappings[output['previous_profile']['sha256']] = output['profile']['sha256']
    root, outputs = Path(__file__).parent, []
    for name in MODULES:
        previous = root/(stem(name, '2000946')+'.py')
        text = previous.read_text(encoding='utf8').replace('2000946', '2000947')
        for old, current in mappings.items():
            text = text.replace(old, current)
        text = text.replace('from .readonly_procedural_eye_2000947_v1 import ProceduralEyeReader as EyeImplementation',
                            'from .procedural_eye_inputs_2000947_v1 import EyeImplementation')
        text = text.replace('from .readonly_qangle_history_2000947_v1 import',
                            'from .qangle_history_records_2000947_v1 import')
        outputs.append(dict(previous_source=io.pin(previous), source=emit(root/(stem(name,'2000947')+'.py'), text)))
    for previous_name, target, functions, cls, method in (
        ('readonly_procedural_eye_2000946_v1.py', 'procedural_eye_inputs_2000947_v1.py',
         {'sample_mode', 'eye_geometry'}, 'ProceduralEyeReader', '_procedural_eye'),
        ('readonly_qangle_history_2000946_v1.py', 'qangle_history_records_2000947_v1.py',
         {'layout', 'entries'}, None, None),
    ):
        previous = root/previous_name
        outputs.append(dict(previous_source=io.pin(previous), source=emit(root/target,
            helper_text(previous.read_text(encoding='utf8'), functions, cls, method))))
    result = dict(schema='light-history-collector-source-port.2000947.v1', producer=io.pin(__file__),
        static_rebuild=receipt_ref, outputs=outputs, pure_helpers_extracted=True,
        all_original_native_pairing_guards_preserved=True, native_execution=False,
        capture_admitted=False, conversion_qualified=False)
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), source_modules=len(outputs))))


if __name__ == '__main__':
    main()
