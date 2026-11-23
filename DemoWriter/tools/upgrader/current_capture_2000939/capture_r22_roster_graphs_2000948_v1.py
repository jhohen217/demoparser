"""Read exact-label graph contexts and cached bones for the r22 roster."""

import argparse
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..exact_seek_console_barrier_v1 import wait_exact_seek
from .capture_readonly_body_resources_2000948_v1 import CONTEXT_PROFILE, current_context
from .capture_readonly_pose_step_2000946_v4 import main as capture
from .owned_demo_prediction_2000947_v1 import Control
from .readonly_observer_modes_2000948_v1 import validate_observer_modes
from .readonly_pose_2000948_v1 import OwnedReader


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--demo', type=Path, required=True)
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--ticks', nargs='+', type=int, required=True)
    a = parser.parse_args(argv)
    io.require(1 <= len(a.ticks) <= 8 and len(set(a.ticks)) == len(a.ticks), 'Bounded unique roster samples required')
    here = Path(__file__).parent
    dependencies = [here / name for name in ('capture_readonly_pose_step_2000946_v4.py',
                    'readonly_pose_2000948_v1.py', 'capture_readonly_body_resources_2000948_v1.py',
                    'readonly_animtask_context_2000947_v1.py', 'owned_demo_prediction_2000947_v1.py')]
    dependencies.append(CONTEXT_PROFILE)
    return capture(['--demo', str(a.demo), '--sha256', a.sha256, '--out', str(a.out), '--ticks', *map(str, a.ticks),
                    '--fps-limit', '30', '--exact-seek', '--fast', '--skip-owner-inventory', '--task-context',
                    '--observer-modes', '3'], reader_class=OwnedReader, capture_family='2000948',
                   observer_validator=validate_observer_modes, adapter_source=Path(__file__),
                   adapter_dependencies=dependencies, task_readers={'context': current_context},
                   console_control=Control(1), exact_seek_waiter=wait_exact_seek)


if __name__ == '__main__':
    raise SystemExit(main())
