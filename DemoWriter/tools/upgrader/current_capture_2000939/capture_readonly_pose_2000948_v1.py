"""Small genuine-reference control for the newly ported basic pose reader.

No animation-history, task, seam, prediction or converter qualification is
implied. Those interfaces require their own 2000948 port and native controls.
"""
import argparse
import sys
from pathlib import Path

from .capture_readonly_pose_step_2000946_v4 import main as capture
from .readonly_pose_2000948_v1 import OwnedReader
from .readonly_observer_modes_2000948_v1 import validate_observer_modes
from .validate_recorded_reference_2000946_v2 import validate as validate_recording
from ..current_capture_2000938 import destination_dockcase_v1 as io


ALLOWED = {'--out', '--control-recording', '--follow-player', '--ticks',
           '--skip-owner-inventory', '--fast', '--exact-seek', '--fps-limit'}


def checked_arguments(args):
    io.require(all(not arg.startswith('--') or arg.split('=', 1)[0] in ALLOWED for arg in args),
               'Unported capture option refused')
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--control-recording', type=Path, required=True)
    parser.add_argument('--follow-player', required=True)
    parser.add_argument('--ticks', type=int, nargs='+', required=True)
    parser.add_argument('--skip-owner-inventory', action='store_true', required=True)
    parser.add_argument('--fast', action='store_true', required=True)
    parser.add_argument('--exact-seek', action='store_true', required=True)
    parser.add_argument('--fps-limit', type=int, choices=(30,), required=True)
    selected = parser.parse_args(args)
    io.require(1 <= len(selected.ticks) <= 8 and len(set(selected.ticks)) == len(selected.ticks), 'Small unique paused-label control required')
    return args


def main(argv=None):
    args = checked_arguments(list(sys.argv[1:] if argv is None else argv))
    here = Path(__file__).parent
    return capture(args, reader_class=OwnedReader, observer_validator=validate_observer_modes,
        capture_family='2000948', adapter_source=Path(__file__),
        adapter_dependencies=[here/name for name in ('readonly_pose_2000948_v1.py', 'readonly_pose_2000947_v1.py',
            'readonly_scene_owner_2000948_v1.py', 'readonly_observer_modes_2000948_v1.py',
            'capture_readonly_pose_step_2000946_v4.py', 'validate_recorded_reference_2000946_v2.py',
            'validate_recorded_reference_2000946_v1.py', 'follow_observer_target_v1.py')]+
            [here.parents[0]/'profiles/observer_modes_2000948.json', here.parents[0]/'readonly_pose_metrics_v1.py'],
        task_readers={}, recording_validator=validate_recording)


if __name__ == '__main__':
    raise SystemExit(main())
