"""Observe the separate scene-transform sampler alongside body and eye history.

Diagnostic successor; its new context requires independent seam admission.
"""
import argparse
import sys
from pathlib import Path
from .capture_readonly_pose_step_2000946_v4 import main as capture
from .capture_readonly_pose_2000946_v4 import ALLOWED
from .normal_step_preroll_2000946_v2 import advance_followed
from .readonly_combined_pose_phase_2000946_v6 import CombinedReader, PROFILES
from .owned_demo_prediction_2000946_v1 import Control
from .readonly_observer_modes_2000946_v1 import validate_observer_modes
from .readonly_animtask_context_2000946_v1 import task_context
from .readonly_task_wire_state_2000946_v1 import task_wire_state
from .readonly_task_resources_2000946_v1 import task_resources
from .readonly_task_masks_2000946_v1 import task_masks
from .readonly_task_pose_cache_2000946_v1 import task_pose_cache
from .readonly_weapon_identity_2000946_v1 import weapon_identity
from .validate_recorded_reference_2000946_v2 import validate as validate_recording
from ..current_capture_2000938 import destination_dockcase_v1 as io


def main(argv=None):
    args=list(sys.argv[1:]if argv is None else argv)
    io.require(all(not a.startswith('--')or a.split('=',1)[0]in ALLOWED|{'--observer-preroll-ticks','--demo-predict'}for a in args),
               'Unqualified normal-step capture option')
    io.require('--skip-owner-inventory'in args and '--exact-seek'in args,'Exact owned observer capture required')
    parser=argparse.ArgumentParser(add_help=False,allow_abbrev=False);parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--observer-preroll-ticks',type=int,required=True)
    parser.add_argument('--seek-timescale',type=float,required=True)
    parser.add_argument('--demo-predict',type=int,choices=(0,1,2))
    destination,_=parser.parse_known_args(args)
    filtered=[];at=0
    while at<len(args):
        if args[at]=='--demo-predict':at+=2;continue
        if args[at].startswith('--demo-predict='):at+=1;continue
        filtered.append(args[at]);at+=1
    io.require(destination.observer_preroll_ticks==2 and destination.seek_timescale==.125,'Fixed two-tick slow normal preroll required')
    def factory(process):return CombinedReader(process,proof_path=destination.out/'schema-primitive-types.json')
    return capture(filtered,reader_class=factory,observer_validator=validate_observer_modes,
        capture_family='2000946',adapter_source=Path(__file__),
        adapter_dependencies=[Path(__file__).parents[1]/'profiles'/n for n,sha in PROFILES]+[Path(__file__).parents[1]/'profiles/body_pose_history_2000946_v2.json',Path(__file__).parents[1]/'profiles/body_pose_history_2000946_v1.json',Path(__file__).parents[1]/'profiles/runtime_task_status_2000946_v1.json',Path(__file__).parents[1]/'profiles/runtime_aim_modules_2000946_v1.json',Path(__file__).parents[1]/'profiles/runtime_aim_task_2000946_v1.json',Path(__file__).parents[1]/'profiles/demo_prediction_2000946_v1.json',Path(__file__).parents[1]/'profiles/scene_transform_history_2000946_v1.json',Path(__file__).parents[1]/'profiles/scene_transform_history_2000946_v3.json']+[Path(__file__).with_name(name)for name in(
            'capture_readonly_pose_step_2000946_v4.py','readonly_body_pose_history_2000946_v3.py','readonly_body_pose_history_2000946_v4.py','readonly_combined_pose_phase_2000946_v1.py','readonly_combined_pose_phase_2000946_v2.py','readonly_combined_pose_phase_2000946_v3.py','readonly_combined_pose_phase_2000946_v4.py','readonly_combined_pose_phase_2000946_v6.py','readonly_procedural_eye_2000946_v1.py','readonly_qangle_history_2000946_v1.py','readonly_runtime_aim_tasks_2000946_v4.py','readonly_runtime_aim_tasks_2000946_v3.py','readonly_prediction_state_2000946_v1.py',
            'owned_demo_prediction_2000946_v1.py','readonly_pose_2000946_v1.py','readonly_clocked_pose_2000946_v1.py','readonly_recipe_epoch_2000946_v1.py',
            'readonly_component_epochs_2000946_v1.py','readonly_typed_component_epochs_2000946_v1.py',
            'qualify_simulation_primitive_types_2000946_v1.py','capture_readonly_pose_2000946_v4.py',
            'normal_step_preroll_2000946_v2.py','observer_preroll_2000943_v1.py',
            'readonly_scene_owner_2000946_v1.py','follow_observer_target_v1.py','readonly_animtask_context_2000946_v1.py',
            'readonly_task_wire_state_2000946_v1.py','readonly_task_resources_2000946_v1.py',
            'readonly_task_masks_2000946_v1.py','readonly_task_pose_cache_2000946_v1.py',
            'readonly_weapon_identity_2000946_v1.py','validate_recorded_reference_2000946_v1.py',
            'validate_recorded_reference_2000946_v2.py')]+[Path(__file__).parents[1]/'readonly_pose_metrics_v1.py'],
        task_readers=dict(context=task_context,wire=task_wire_state,resources=task_resources,
            masks=task_masks,cache=task_pose_cache,identity=weapon_identity),
        task_inventory=io.SCRATCH/'current-installed-animation-names-2000946-v1.json',
        recording_validator=validate_recording,preroll_runner=advance_followed,console_control=Control(destination.demo_predict))


if __name__=='__main__':raise SystemExit(main())
