"""Port calibration wiring while preserving every numeric/scope decision."""
import argparse
import ast
import json
from pathlib import Path

from .prepare_history_audits_2000947_v1 import substitute, emit
from ..current_capture_2000938 import destination_dockcase_v1 as io


MODULES = {
    'capture_equivalence_2000946_v2':'capture_equivalence_2000947_v1',
    'source_sampled_validation_plan_v1':'source_sampled_validation_plan_v2',
    'calibrate_component_observer_seams_v4':'calibrate_component_observer_seams_v5',
    'compare_component_observer_seams_v4':'compare_component_observer_seams_v5',
    'run_source_sampled_training_v1':'run_source_sampled_training_v2',
}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),'Fresh Dockcase receipt required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    root=Path(__file__).parents[1]
    rewrites=dict(MODULES,component_seam_dataset_v6='component_seam_dataset_v7',
        audit_native_recipe_epochs_v3='audit_native_recipe_epochs_v4',
        audit_component_state_epochs_v3='audit_component_state_epochs_v4',
        audit_running_pose_components_v7='audit_running_pose_components_v8',
        audit_body_pose_history_v7='audit_body_pose_history_v8',audit_qangle_history_v8='audit_qangle_history_v9',
        audit_scene_rotation_history_v4='audit_scene_rotation_history_v5',audit_combined_pose_phase_v4='audit_combined_pose_phase_v5')
    outputs=[]
    for old_name,new_name in MODULES.items():
        previous=root/(old_name+'.py')
        text=substitute(previous.read_text(encoding='utf8'),rewrites).replace('2000946','2000947')
        text=text.replace('capture_readonly_pose_2000947_v33.py','capture_readonly_pose_2000947_v4.py')
        text=text.replace('capture_readonly_pose_2000947_v33\'', 'capture_readonly_pose_2000947_v4\'')
        text=text.replace('capture_readonly_pose_step_2000947_v4.py','capture_readonly_pose_step_2000946_v4.py')
        text=text.replace('from .native_label_seam_screen_v1 import validate_reference',
                          'from .native_reference_binding_2000947_v1 import validate_reference')
        if old_name.startswith('capture_equivalence_'):
            text=text.replace('\n\ndef same_capture', '\n    check_paused_start_barriers(native)\n\ndef same_capture')
            text+='''

def check_paused_start_barriers(native):
    capture = Path(__file__).parent/'current_capture_2000939'
    for sample in native['samples']:
        witness = sample['observer_preroll_witness']
        barrier = witness['paused_start_barrier']
        start = sample['requested_tick']-2
        io.require(witness['producer'] == io.pin(capture/'normal_step_preroll_2000947_v4.py') and
            witness['native_step_producer'] == io.pin(capture/'normal_step_preroll_2000947_v2.py') and
            barrier['command'] == 'demo_pause' and barrier['start'] == start and barrier['stable'] and
            barrier['late_target_pause'] is False and len(barrier['checks']) == 2,
            'Exact explicit paused-start collector required')
        for check in barrier['checks']:
            io.require(check['before']['normalized_tick_readonly_candidate'] ==
                check['after']['normalized_tick_readonly_candidate'] == start and
                check['console_labels'] == [str(start)], 'Both original paused-start labels required')
'''
        outputs.append(dict(previous_source=io.pin(previous),source=emit(root/(new_name+'.py'),text)))
    previous=root/'native_label_seam_screen_v1.py';text=previous.read_text(encoding='utf8');tree=ast.parse(text)
    pieces=[ast.get_source_segment(text,node) for node in tree.body if isinstance(node,ast.FunctionDef) and
            node.name in ('reference_recording','validate_reference')]
    io.require(len(pieces)==2,'Complete original native reference binding required')
    text='"""Keep genuine and separately qualified model-derived current references distinct."""\nfrom .current_capture_2000938 import destination_dockcase_v1 as io\nGENUINE_SCHEMAS = {\'owned-readonly-genuine-control-playback.2000947.v1\'}\n\n'+'\n\n'.join(pieces)+'\n'
    text=text.replace('owned-readonly-derived-control-playback.2000946.v1','owned-readonly-derived-control-playback.2000947.v1')
    text=text.replace('model-only-reference-native-qualification.2000946.v1','model-only-reference-native-qualification.2000947.v1')
    outputs.append(dict(previous_source=io.pin(previous),source=emit(root/'native_reference_binding_2000947_v1.py',text)))
    value=dict(schema='source-sampled-seam-policy-port.2000947.v1',producer=io.pin(__file__),outputs=outputs,
        numerical_policy_changed=False,required_training_windows=50,independent_pairs=207,candidate_pairs=19,
        native_execution=False,conversion_qualified=False)
    with args.out.open('x',encoding='utf8',newline='') as f:json.dump(value,f,indent=2);f.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),sources=len(outputs))))


if __name__=='__main__':
    main()
