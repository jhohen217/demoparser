"""Read source-selected body and held-model poses on the installed client."""

import argparse
from pathlib import Path

from ..exact_seek_console_barrier_v1 import wait_exact_seek
from .capture_readonly_pose_step_2000946_v4 import main as capture
from .owned_demo_prediction_2000947_v1 import Control
from .readonly_hud_pose_2000948_v1 import hud_pose_links
from .readonly_observer_modes_2000948_v1 import validate_observer_modes
from .readonly_pose_2000948_v1 import OwnedReader
from .readonly_weapon_identity_2000948_v1 import weapon_identity


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    recording = parser.add_mutually_exclusive_group(required=True)
    recording.add_argument('--plan', type=Path)
    recording.add_argument('--control-recording', type=Path)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument('--classes', nargs='+')
    selection.add_argument('--running-starts', type=int, nargs='+')
    selection.add_argument('--ticks', type=int, nargs='+')
    parser.add_argument('--follow-player')
    parser.add_argument('--hud-pose-links', action='store_true')
    parser.add_argument('--hud-render-components', action='store_true')
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    if args.control_recording and not (args.follow_player and args.ticks):
        parser.error('--control-recording requires --follow-player and --ticks')
    if args.plan and args.follow_player:
        parser.error('--plan supplies its own follow targets')
    if args.running_starts and args.hud_pose_links:
        parser.error('--hud-pose-links measures paused probes')
    if args.hud_render_components and not args.hud_pose_links:
        parser.error('--hud-render-components requires --hud-pose-links')
    here = Path(__file__).parent
    sources = [here/name for name in ('capture_readonly_pose_step_2000946_v4.py',
        'owned_demo_prediction_2000947_v1.py', 'readonly_observer_modes_2000948_v1.py',
        'readonly_pose_2000947_v1.py', 'readonly_pose_2000948_v1.py', 'readonly_scene_owner_2000948_v1.py',
        'readonly_weapon_identity_2000948_v1.py', 'follow_observer_target_v1.py',
        'weapon_probe_schedule_2000943_v1.py')]
    sources += [here.parent/'exact_seek_console_barrier_v1.py',
                here.parent/'profiles/observer_modes_2000948.json',
                here.parent/'profiles/weapon_identity_2000948.json',
                here.parent/'readonly_pose_metrics_v1.py']
    forwarded = ['--exact-seek', '--weapon-identity', '--paired-owner-inventory', '--fast', '--out', str(args.out)]
    if args.plan:
        forwarded += ['--source-weapon-plan', str(args.plan)]
    else:
        forwarded += ['--control-recording', str(args.control_recording), '--follow-player', args.follow_player]
    if args.hud_pose_links:
        forwarded += ['--hud-pose-links']
        sources += [here/'readonly_hud_pose_2000948_v1.py', here.parent/'profiles/hud_links_2000948.json']
    hud_reader = hud_pose_links
    if args.hud_render_components:
        from .readonly_hud_render_component_2000948_v1 import PROFILE, hud_render_pose_links
        hud_reader = hud_render_pose_links
        sources += [here/'readonly_hud_render_component_2000948_v1.py', PROFILE]
    if args.running_starts:
        forwarded += ['--probe-ticks', *map(str, args.running_starts), '--observer-modes', '3',
                      '--fps-limit', '120', '--label-boundaries', '--run-seconds', '3.2',
                      '--run-timescale', '.25']
    else:
        forwarded += ['--observer-modes', '2', '3', '--fps-limit', '60']
        if args.classes:
            forwarded += ['--probe-classes', *args.classes]
        else:
            forwarded += ['--probe-ticks' if args.plan else '--ticks', *map(str, args.ticks)]
    return capture(forwarded, reader_class=OwnedReader, observer_validator=validate_observer_modes,
                   capture_family='2000948', adapter_source=Path(__file__), adapter_dependencies=sources,
                   task_readers={'identity': weapon_identity, 'hud': hud_reader}, console_control=Control(1),
                   exact_seek_waiter=wait_exact_seek)


if __name__ == '__main__':
    raise SystemExit(main())
