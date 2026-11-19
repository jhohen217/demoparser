"""Read continuous held-weapon poses on the installed client in prediction mode 1."""
import argparse
from pathlib import Path

from .capture_readonly_pose_step_2000946_v4 import main as capture
from .owned_demo_prediction_2000947_v1 import Control
from .readonly_observer_modes_2000947_v1 import validate_observer_modes
from .readonly_pose_2000947_v1 import OwnedReader
from .validate_recorded_reference_2000947_v1 import validate as validate_recording
from ..current_capture_2000938 import destination_dockcase_v1 as io


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--demo', type=Path)
    source.add_argument('--control-recording', type=Path)
    parser.add_argument('--sha256')
    parser.add_argument('--only-pawn', type=int)
    parser.add_argument('--follow-player', required=True)
    parser.add_argument('--starts', type=int, nargs='+', required=True)
    parser.add_argument('--rate', type=float, choices=(.25, 1.), required=True)
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args(argv)
    io.require(1 <= len(args.starts) <= 4 and len(set(args.starts)) == len(args.starts),
               'Bounded unique playback start labels required')
    if args.demo:
        io.require(args.sha256 and args.only_pawn, 'Exact demo and selected source pawn required')
        selected = ['--demo', str(args.demo), '--sha256', args.sha256, '--only-pawn', str(args.only_pawn)]
    else:
        io.require(args.sha256 is None and args.only_pawn is None, 'Use the genuine receipt identity')
        selected = ['--control-recording', str(args.control_recording)]
    root = Path(__file__).parent
    dependencies = [root/name for name in (
        'capture_readonly_pose_step_2000946_v4.py', 'readonly_pose_2000947_v1.py',
        'owned_demo_prediction_2000947_v1.py', 'readonly_scene_owner_2000947_v1.py',
        'readonly_observer_modes_2000947_v1.py', 'follow_observer_target_v1.py',
        'validate_recorded_reference_2000947_v1.py', 'validate_recorded_reference_2000946_v2.py',
        'validate_recorded_reference_2000946_v1.py',
    )]
    # The same 64 source ticks are requested at either rate. Actual coverage
    # is checked against the two console marks and the sampled label sequence.
    forwarded = [*selected, '--follow-player', args.follow_player, '--ticks', *map(str, args.starts),
                 '--fast', '--exact-seek', '--skip-owner-inventory', '--fps-limit', '120',
                 '--run-seconds', str(1 / args.rate), '--run-timescale', str(args.rate),
                 '--run-sample-limit', '900', '--out', str(args.out)]
    return capture(forwarded, reader_class=OwnedReader, observer_validator=validate_observer_modes,
                   capture_family='2000947', adapter_source=Path(__file__), adapter_dependencies=dependencies,
                   task_readers={}, recording_validator=validate_recording, console_control=Control(1))


if __name__ == '__main__':
    raise SystemExit(main())
