"""Paused current-build resource, mask and persistent-cache qualification.

Uses the unchanged owned-session host. Running/history modes remain separate;
this wrapper admits only the freshly ported task readers and basic poses.
"""
import argparse
from pathlib import Path
import sys

from .capture_readonly_pose_step_2000946_v4 import main as capture
from .readonly_pose_2000947_v1 import OwnedReader
from .readonly_observer_modes_2000947_v1 import validate_observer_modes
from .readonly_animtask_context_2000947_v1 import task_context
from .readonly_task_wire_state_2000947_v1 import task_wire_state
from .readonly_task_resources_2000947_v1 import task_resources
from .readonly_task_masks_2000947_v1 import task_masks
from .readonly_task_pose_cache_2000947_v1 import task_pose_cache
from .validate_recorded_reference_2000947_v1 import validate as validate_recording
from ..current_capture_2000938 import destination_dockcase_v1 as io


ALLOWED = {'--out', '--ticks', '--demo', '--sha256', '--control-recording', '--follow-player',
           '--only-pawn', '--skip-owner-inventory', '--fast', '--exact-seek', '--fps-limit',
           '--task-context', '--task-wire-state', '--task-wire-data', '--task-resources',
           '--task-mask-bindings', '--task-pose-cache'}


def checked_arguments(argv):
    io.require(all(not value.startswith('--') or value.split('=', 1)[0] in ALLOWED for value in argv),
               'Unported current task capture option refused')
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument('--ticks', type=int, nargs='+', required=True)
    parser.add_argument('--fps-limit', type=int, choices=(30,), required=True)
    for name in ('skip-owner-inventory', 'fast', 'exact-seek', 'task-context',
                 'task-resources', 'task-mask-bindings', 'task-pose-cache'):
        parser.add_argument('--'+name, action='store_true', required=True)
    args, _ = parser.parse_known_args(argv)
    io.require(1 <= len(args.ticks) <= 8 and len(set(args.ticks)) == len(args.ticks),
               'Small unique paused source-label selection required')
    return argv


def main(argv=None):
    args = checked_arguments(list(sys.argv[1:] if argv is None else argv))
    root = Path(__file__).parent
    _, prepared = io.document(io.SCRATCH/'task-reader-family-preparation-2000947-v1.json')
    dependencies = [Path(r['path']) for r in prepared['outputs']]
    io.require(all(io.pin(r['path'])==r for r in prepared['outputs']), 'Prepared task family changed')
    dependencies += [root/name for name in ('readonly_pose_2000947_v1.py',
        'readonly_scene_owner_2000947_v1.py', 'readonly_observer_modes_2000947_v1.py',
        'validate_recorded_reference_2000947_v1.py', 'validate_recorded_reference_2000946_v2.py',
        'validate_recorded_reference_2000946_v1.py', 'follow_observer_target_v1.py',
        'capture_readonly_pose_step_2000946_v4.py')]
    return capture(args, reader_class=OwnedReader, observer_validator=validate_observer_modes,
        capture_family='2000947', adapter_source=Path(__file__), adapter_dependencies=dependencies,
        task_readers=dict(context=task_context, wire=task_wire_state, resources=task_resources,
                          masks=task_masks, cache=task_pose_cache),
        task_inventory=io.SCRATCH/'current-installed-animation-names-2000947-v1.json',
        recording_validator=validate_recording)


if __name__ == '__main__':
    raise SystemExit(main())
