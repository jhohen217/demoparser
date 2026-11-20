"""Read source-selected body and held-model poses on the installed client."""

import argparse
from pathlib import Path

from ..exact_seek_console_barrier_v1 import wait_exact_seek
from .capture_readonly_pose_step_2000946_v4 import main as capture
from .owned_demo_prediction_2000947_v1 import Control
from .readonly_observer_modes_2000947_v1 import validate_observer_modes
from .readonly_pose_2000947_v1 import OwnedReader
from .readonly_weapon_identity_2000947_v1 import weapon_identity


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--plan', type=Path, required=True)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument('--classes', nargs='+')
    selection.add_argument('--running-starts', type=int, nargs='+')
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    here = Path(__file__).parent
    sources = [here/name for name in ('capture_readonly_pose_step_2000946_v4.py',
        'owned_demo_prediction_2000947_v1.py', 'readonly_observer_modes_2000947_v1.py',
        'readonly_pose_2000947_v1.py', 'readonly_scene_owner_2000947_v1.py',
        'readonly_weapon_identity_2000947_v1.py', 'follow_observer_target_v1.py',
        'weapon_probe_schedule_2000943_v1.py')]
    sources += [here.parent/'exact_seek_console_barrier_v1.py',
                here.parent/'profiles/observer_modes_2000947.json',
                here.parent/'profiles/weapon_identity_2000947.json',
                here.parent/'readonly_pose_metrics_v1.py']
    forwarded = ['--source-weapon-plan', str(args.plan), '--exact-seek', '--weapon-identity',
                 '--paired-owner-inventory', '--fast', '--out', str(args.out)]
    if args.running_starts:
        forwarded += ['--probe-ticks', *map(str, args.running_starts), '--observer-modes', '3',
                      '--fps-limit', '120', '--label-boundaries', '--run-seconds', '3.2',
                      '--run-timescale', '.25']
    else:
        forwarded += ['--probe-classes', *args.classes, '--observer-modes', '2', '3',
                      '--fps-limit', '60']
    return capture(forwarded, reader_class=OwnedReader, observer_validator=validate_observer_modes,
                   capture_family='2000947', adapter_source=Path(__file__), adapter_dependencies=sources,
                   task_readers={'identity': weapon_identity}, console_control=Control(1),
                   exact_seek_waiter=wait_exact_seek)


if __name__ == '__main__':
    raise SystemExit(main())
