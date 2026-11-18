"""Capture component epochs with an independently inspected loaded primitive type."""
import argparse
import sys
from pathlib import Path
from .capture_readonly_pose_stream_2000946_v1 import main as capture
from .capture_readonly_pose_2000946_v4 import checked_arguments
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
    args=checked_arguments(list(sys.argv[1:]if argv is None else argv))
    parser=argparse.ArgumentParser(add_help=False,allow_abbrev=False);parser.add_argument('--out',type=Path,required=True)
    destination,_=parser.parse_known_args(args)
    def factory(process):return TypedComponentReader(process,proof_path=destination.out/'schema-primitive-types.json')
    return capture(args,reader_class=factory,observer_validator=validate_observer_modes,
        capture_family='2000946',adapter_source=Path(__file__),
        adapter_dependencies=[Path(__file__).with_name(name)for name in(
            'readonly_pose_2000946_v1.py','readonly_clocked_pose_2000946_v1.py','readonly_recipe_epoch_2000946_v1.py',
            'readonly_component_epochs_2000946_v1.py','readonly_typed_component_epochs_2000946_v1.py',
            'qualify_simulation_primitive_types_2000946_v1.py','capture_readonly_pose_2000946_v4.py',
            'readonly_scene_owner_2000946_v1.py','follow_observer_target_v1.py','readonly_animtask_context_2000946_v1.py',
            'readonly_task_wire_state_2000946_v1.py','readonly_task_resources_2000946_v1.py',
            'readonly_task_masks_2000946_v1.py','readonly_task_pose_cache_2000946_v1.py',
            'readonly_weapon_identity_2000946_v1.py','validate_recorded_reference_2000946_v1.py',
            'validate_recorded_reference_2000946_v2.py')]+[Path(__file__).parents[1]/'readonly_pose_metrics_v1.py'],
        task_readers=dict(context=task_context,wire=task_wire_state,resources=task_resources,
            masks=task_masks,cache=task_pose_cache,identity=weapon_identity),
        task_inventory=io.SCRATCH/'current-installed-animation-names-2000946-v1.json',
        recording_validator=validate_recording)


if __name__=='__main__':raise SystemExit(main())
