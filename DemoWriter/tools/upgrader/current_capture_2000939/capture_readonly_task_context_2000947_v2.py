"""Bind paired current-build task and item observations to prediction mode 1."""
import sys
from pathlib import Path

from . import capture_readonly_task_context_2000947_v1 as previous
from .owned_demo_prediction_2000947_v1 import Control
from .readonly_weapon_identity_2000947_v1 import PROFILE, weapon_identity
from ..current_capture_2000938 import destination_dockcase_v1 as io


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    io.require(all(args.count(flag) == 1 for flag in ('--weapon-identity', '--task-wire-state', '--task-wire-data')),
               'Complete typed item and task payload observations required')
    previous.checked_arguments([arg for arg in args if arg != '--weapon-identity'])
    root = Path(__file__).parent
    _, prepared = io.document(io.SCRATCH/'task-reader-family-preparation-2000947-v1.json')
    io.require(all(io.pin(entry['path']) == entry for entry in prepared['outputs']), 'Prepared task family changed')
    dependencies = [Path(entry['path']) for entry in prepared['outputs']]
    dependencies += [root/name for name in ('capture_readonly_task_context_2000947_v1.py',
        'readonly_pose_2000947_v1.py', 'readonly_scene_owner_2000947_v1.py',
        'readonly_observer_modes_2000947_v1.py', 'validate_recorded_reference_2000947_v1.py',
        'validate_recorded_reference_2000946_v2.py', 'validate_recorded_reference_2000946_v1.py',
        'follow_observer_target_v1.py', 'capture_readonly_pose_step_2000946_v4.py',
        'readonly_weapon_identity_2000947_v1.py', 'owned_demo_prediction_2000947_v1.py')]
    dependencies.append(PROFILE)
    return previous.capture(
        args, reader_class=previous.OwnedReader, observer_validator=previous.validate_observer_modes,
        capture_family='2000947', adapter_source=Path(__file__), adapter_dependencies=dependencies,
        task_readers=dict(context=previous.task_context, wire=previous.task_wire_state, resources=previous.task_resources,
                          masks=previous.task_masks, cache=previous.task_pose_cache, identity=weapon_identity),
        task_inventory=io.SCRATCH/'current-installed-animation-names-2000947-v1.json',
        recording_validator=previous.validate_recording, console_control=Control(1),
    )


if __name__ == '__main__':
    raise SystemExit(main())
