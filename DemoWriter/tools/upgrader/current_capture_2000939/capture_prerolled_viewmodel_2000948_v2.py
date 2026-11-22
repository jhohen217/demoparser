"""Measure exact in-eye draw labels in converted round clips and genuine controls."""

import argparse
from functools import partial
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..exact_seek_console_barrier_v1 import wait_exact_seek
from .capture_prerolled_viewmodel_2000948_v1 import camera_checked_viewmodel
from .capture_readonly_pose_step_2000946_v4 import main as capture
from .normal_step_preroll_2000946_v2 import advance_followed
from .owned_demo_prediction_2000947_v1 import Control
from .readonly_hud_render_component_2000948_v1 import PROFILE, hud_render_pose_links
from .readonly_observer_modes_2000948_v1 import validate_observer_modes
from .readonly_pose_2000948_v1 import OwnedReader
from .readonly_weapon_identity_2000948_v1 import weapon_identity
from .readonly_weapon_state_2000943_v1 import weapon_state


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    origin = parser.add_mutually_exclusive_group(required=True)
    origin.add_argument('--plan', type=Path)
    origin.add_argument('--control-recording', type=Path)
    parser.add_argument('--follow-player')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--ticks', type=int, nargs='+', required=True)
    parser.add_argument('--opening-tick', type=int, choices=(0, 1), required=True)
    args = parser.parse_args(argv)
    if bool(args.control_recording) != bool(args.follow_player):
        parser.error('--follow-player is required for --control-recording only')
    preroll = 8
    io.require(1 <= len(args.ticks) <= 12 and len(set(args.ticks)) == len(args.ticks) and
               all(t > preroll for t in args.ticks), 'Distinct bounded draw labels required')

    here = Path(__file__).parent
    profile = here.parent/'profiles/weapon_native_state_2000948.json'
    deps = [here/name for name in ('capture_prerolled_viewmodel_2000948_v1.py',
            'capture_readonly_pose_step_2000946_v4.py', 'normal_step_preroll_2000946_v2.py',
            'owned_window_pixels_v1.py', 'readonly_pose_2000948_v1.py', 'readonly_hud_pose_2000948_v1.py',
            'readonly_fixed_camera_lighting_2000948_v2.py', 'readonly_viewmodel_window_2000948_v1.py',
            'readonly_hud_render_component_2000948_v1.py', 'readonly_weapon_identity_2000948_v1.py',
            'readonly_weapon_state_2000943_v1.py', 'readonly_observer_modes_2000948_v1.py',
            'owned_frame_time_2000943_v1.py')]
    options = ['--out', str(args.out), '--exact-seek', '--opening-tick', str(args.opening_tick),
               '--fast', '--paired-owner-inventory', '--weapon-identity', '--weapon-state', '--hud-pose-links',
               '--observer-modes', '2', '--fps-limit', '60', '--seek-timescale', '.01',
               '--observer-preroll-ticks', str(preroll)]
    if args.plan:
        options += ['--source-weapon-plan', str(args.plan), '--probe-ticks', *map(str, args.ticks)]
    else:
        options += ['--control-recording', str(args.control_recording), '--follow-player', args.follow_player,
                    '--ticks', *map(str, args.ticks)]

    def step(send, read, observe, clock, *, start, target, mode, wire, rate):
        return advance_followed(send, read, observe, clock, start=start, target=target, mode=mode, wire=wire, rate=.0625)

    readers = dict(identity=weapon_identity, hud=hud_render_pose_links,
                   state=partial(weapon_state, profile_path=profile, schema='native-weapon-state-schema.2000948.v1'))
    return capture(options, reader_class=OwnedReader, observer_validator=validate_observer_modes,
                   capture_family='2000948', adapter_source=Path(__file__), adapter_dependencies=[*deps, PROFILE, profile],
                   task_readers=readers, console_control=Control(1), exact_seek_waiter=wait_exact_seek,
                   preroll_runner=step, paused_render_probe=camera_checked_viewmodel)


if __name__ == '__main__':
    raise SystemExit(main())
