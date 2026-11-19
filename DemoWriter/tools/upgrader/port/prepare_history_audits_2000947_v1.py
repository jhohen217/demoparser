"""Create explicit source-aware audit successors for the rebuilt history port.

Numeric formulas, limits, source clocks and complete-row requirements remain
unchanged. Only versioned producers, native profiles and coefficient keys move.
"""
import argparse
import ast
import json
from pathlib import Path
import re

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..numeric_report_io_v2 import document


MODULES = {
    'audit_native_recipe_epochs_v3': 'audit_native_recipe_epochs_v4',
    'audit_component_state_epochs_v3': 'audit_component_state_epochs_v4',
    'qualify_component_identity_epoch_v2': 'qualify_component_identity_epoch_v3',
    'component_seam_epoch_proof_v6': 'component_seam_epoch_proof_v7',
    'capture_source_roles_v1': 'capture_source_roles_v2',
    'audit_running_pose_components_v7': 'audit_running_pose_components_v8',
    'audit_body_pose_history_v7': 'audit_body_pose_history_v8',
    'audit_qangle_history_v8': 'audit_qangle_history_v9',
    'audit_scene_rotation_history_v4': 'audit_scene_rotation_history_v5',
    'audit_combined_pose_phase_v4': 'audit_combined_pose_phase_v5',
    'source_sampled_aim_v2': 'source_sampled_aim_v3',
    'source_sampled_aim_v1': 'source_sampled_aim_2000947_v1',
    'replay_body_pose_history_v1': 'replay_body_pose_history_2000947_v1',
    'replay_scene_rotation_history_v1': 'replay_scene_rotation_history_v3',
    'replay_scene_rotation_history_v2': 'replay_scene_rotation_history_v4',
    'qangle_replay_policy_v3': 'qangle_replay_policy_v4',
    'component_seam_dataset_v6': 'component_seam_dataset_v7',
    'verify_procedural_eye_geometry_v1': 'verify_procedural_eye_geometry_2000947_v1',
}


def substitute(text, replacements):
    pattern = r'(?<![A-Za-z_0-9])(?:'+'|'.join(re.escape(key) for key in sorted(replacements,key=len,reverse=True))+r')(?![A-Za-z_0-9])'
    return re.sub(pattern, lambda match: replacements[match[0]], text)


def emit(path, text):
    ast.parse(text, filename=str(path))
    if path.exists():
        io.require(path.read_bytes() == text.encode('utf8'), 'Existing source-aware audit port differs')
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
    rr, rebuild = io.document(io.SCRATCH/'core-history-profile-rebuild-2000947-v1.json')
    root = Path(__file__).parents[1]
    hashes = {}
    for result in rebuild['source_and_profile_outputs']:
        io.require(all(io.pin(result[k]['path']) == result[k] for k in ('previous_profile','profile','source')), 'Static profile port changed')
        hashes[result['previous_profile']['sha256']] = result['profile']['sha256']
    rvas = {row['previous']:row['current'] for row in rebuild['mappings']}
    old_keys = json.loads((root/'profiles/qangle_history_2000946_v4.json').read_text(encoding='utf8'))['blend_constants']
    key_map = {key:rvas[key] for key in old_keys}
    output = []
    modules = dict(MODULES)
    modules['native_qangle_blend_2000946_v1'] = 'native_qangle_blend_2000947_v1'
    for old_name, new_name in modules.items():
        previous = root/(old_name+'.py')
        text = substitute(previous.read_text(encoding='utf8'), MODULES).replace('2000946', '2000947')
        for before, after in hashes.items():
            text = text.replace(before, after)
        if old_name in ('native_qangle_blend_2000946_v1','replay_scene_rotation_history_v1'):
            text = substitute(text, key_map)
        text = text.replace('from .audit_qangle_history_v1 import prediction as interpolate',
                            'from .interpolate_qangle_history_2000947_v1 import prediction as interpolate')
        text = text.replace('readonly_qangle_history_2000947_v1 import layout', 'qangle_history_records_2000947_v1 import layout')
        text = text.replace('readonly_procedural_eye_2000947_v1 import sample_mode, eye_geometry, PROFILE_SHA',
                            'procedural_eye_inputs_2000947_v1 import sample_mode, eye_geometry\nPROFILE_SHA = '+
                            repr(hashes['40F9B14BC1983157DDC1D628197843B96AAFD534F3083812093740B37A81F678']))
        if old_name == 'component_seam_epoch_proof_v6':
            text = text.replace('capture_readonly_pose_2000947_v33.py', 'capture_readonly_pose_2000947_v2.py')
            text = text.replace('capture_readonly_pose_step_2000947_v4.py', 'capture_readonly_pose_step_2000946_v4.py')
            text = text.replace("families=[('capture_readonly_pose_2000947_v2.py','capture_readonly_pose_step_2000946_v4.py','normal_step_preroll_2000947_v2.py')]",
                "families=[('capture_readonly_pose_2000947_v2.py','capture_readonly_pose_step_2000946_v4.py','normal_step_preroll_2000947_v2.py'),"
                "('capture_readonly_pose_2000947_v3.py','capture_readonly_pose_step_2000946_v4.py','normal_step_preroll_2000947_v3.py'),"
                "('capture_readonly_pose_2000947_v4.py','capture_readonly_pose_step_2000946_v4.py','normal_step_preroll_2000947_v4.py')]")
        output.append(dict(previous_source=io.pin(previous),source=emit(root/(new_name+'.py'),text)))
    previous = root/'audit_qangle_history_v1.py'
    source = previous.read_text(encoding='utf8')
    tree = ast.parse(source)
    function, = [node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name=='prediction']
    text = ('"""Unchanged bounded native QAngle history interpolation with current coefficient keys."""\n'
            'from .native_qangle_blend_2000947_v1 import blend, f32\n\n'+ast.get_source_segment(source,function)+'\n')
    output.append(dict(previous_source=io.pin(previous),source=emit(root/'interpolate_qangle_history_2000947_v1.py',text)))
    result = dict(schema='source-aware-history-audit-port.2000947.v1',producer=io.pin(__file__),
        static_rebuild=rr,coefficient_instruction_keys=key_map,outputs=output,
        numerical_limits_changed=False,source_clock_offsets_added=False,rows_filtered=False,
        native_execution=False,conversion_qualified=False)
    with args.out.open('x',encoding='utf8',newline='') as stream:
        json.dump(result,stream,indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),source_modules=len(output))))


if __name__ == '__main__':
    main()
