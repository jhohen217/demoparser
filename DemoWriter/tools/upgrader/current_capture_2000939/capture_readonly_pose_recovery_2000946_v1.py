"""Recover a recorded FPS setting after a failed owned 2000946 capture.

Uses the current v9 reader and fixed normal preroll. This wrapper is for
restoration, not an admitted producer for seam qualification.
"""
import argparse
import sys
from pathlib import Path
from .capture_readonly_pose_step_2000946_v2 import main as capture
from .capture_readonly_pose_2000946_v4 import ALLOWED
from .normal_step_preroll_2000946_v2 import advance_followed
from .readonly_typed_component_epochs_2000946_v1 import TypedComponentReader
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
    io.require(all(not a.startswith('--')or a.split('=',1)[0]in ALLOWED|{'--observer-preroll-ticks','--fps-restore-from'}for a in args),
               'Unqualified normal-step capture option')
    io.require('--fps-restore-from'in args,'A closed owned recovery receipt is required')
    io.require('--skip-owner-inventory'in args and '--exact-seek'in args,'Exact owned observer capture required')
    parser=argparse.ArgumentParser(add_help=False,allow_abbrev=False);parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--observer-preroll-ticks',type=int,required=True)
    parser.add_argument('--seek-timescale',type=float,required=True)
    destination,_=parser.parse_known_args(args)
    io.require(destination.observer_preroll_ticks==2 and destination.seek_timescale==.125,'Fixed two-tick slow normal preroll required')
    def factory(process):return TypedComponentReader(process,proof_path=destination.out/'schema-primitive-types.json')
    return capture(args,reader_class=factory,observer_validator=validate_observer_modes,
        capture_family='2000946',adapter_source=Path(__file__),
        adapter_dependencies=[Path(__file__).with_name(name)for name in(
            'readonly_pose_2000946_v1.py','readonly_clocked_pose_2000946_v1.py','readonly_recipe_epoch_2000946_v1.py',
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
        recording_validator=validate_recording,preroll_runner=advance_followed)


if __name__=='__main__':raise SystemExit(main())
