"""Observe persistent Aim cache entries after direct seek or ordinary demo steps."""
import argparse
from pathlib import Path

from .capture_readonly_pose_step_2000946_v4 import main as capture
from .normal_step_preroll_2000947_v4 import advance_followed
from .owned_demo_prediction_2000947_v1 import Control
from .readonly_animtask_context_2000947_v1 import task_context
from .readonly_observer_modes_2000947_v1 import validate_observer_modes
from .readonly_pose_2000947_v1 import OwnedReader
from .readonly_task_pose_cache_2000947_v1 import task_pose_cache
from .readonly_task_wire_state_2000947_v1 import task_wire_state
from ..current_capture_2000938 import destination_dockcase_v1 as io
from .. import exact_seek_console_barrier_v1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--demo', type=Path, required=True)
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--only-pawn', type=int, required=True)
    parser.add_argument('--follow-player', required=True)
    parser.add_argument('--ticks', type=int, nargs='+', required=True)
    parser.add_argument('--warm-steps', type=int, choices=range(9), default=0)
    parser.add_argument('--fenced-seek', action='store_true')
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    io.require(1 <= len(args.ticks) <= 8 and len(set(args.ticks)) == len(args.ticks)
               and all(tick > args.warm_steps + 1 for tick in args.ticks),
               'Bounded unique exact cache sample labels required')
    root = Path(__file__).parent
    _, prepared = io.document(io.SCRATCH/'task-reader-family-preparation-2000947-v1.json')
    io.require(all(io.pin(entry['path']) == entry for entry in prepared['outputs']),
               'Prepared task reader family changed')
    dependencies = [Path(entry['path']) for entry in prepared['outputs']]
    if args.fenced_seek:
        dependencies.append(Path(exact_seek_console_barrier_v1.__file__))
    dependencies += [root/name for name in (
        'capture_readonly_pose_step_2000946_v4.py', 'normal_step_preroll_2000947_v4.py',
        'normal_step_preroll_2000947_v2.py', 'normal_step_preroll_2000946_v2.py',
        'observer_preroll_2000943_v1.py', 'owned_demo_prediction_2000947_v1.py',
        'readonly_pose_2000947_v1.py', 'readonly_scene_owner_2000947_v1.py',
        'readonly_observer_modes_2000947_v1.py', 'follow_observer_target_v1.py',
    )]
    forwarded = ['--demo', str(args.demo), '--sha256', args.sha256, '--only-pawn', str(args.only_pawn),
                 '--follow-player', args.follow_player, '--ticks', *map(str, args.ticks), '--out', str(args.out),
                 '--fast', '--exact-seek', '--seek-timescale', '.125', '--skip-owner-inventory', '--fps-limit', '30',
                 '--task-context', '--task-wire-state', '--task-wire-data', '--task-pose-cache',
                 '--observer-preroll-ticks', str(args.warm_steps)]
    return capture(forwarded, reader_class=OwnedReader, observer_validator=validate_observer_modes,
                   capture_family='2000947', adapter_source=Path(__file__), adapter_dependencies=dependencies,
                   task_readers=dict(context=task_context, cache=task_pose_cache, wire=task_wire_state),
                   preroll_runner=advance_followed, console_control=Control(1),
                   exact_seek_waiter=exact_seek_console_barrier_v1.wait_exact_seek if args.fenced_seek else None)


if __name__ == '__main__':
    raise SystemExit(main())
