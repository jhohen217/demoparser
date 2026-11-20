"""Observe paired first-person and chase HUD links on installed CS2 2000948."""

import argparse
from pathlib import Path
import sys

from ..current_capture_2000938 import destination_dockcase_v1 as io
from .capture_readonly_pose_step_2000946_v4 import main as capture
from .owned_demo_prediction_2000947_v1 import Control
from .readonly_hud_pose_2000948_v1 import hud_pose_links
from .readonly_observer_modes_2000948_v1 import validate_observer_modes
from .readonly_pose_2000948_v1 import OwnedReader
from .validate_recorded_reference_2000947_v1 import validate


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(allow_abbrev=False)
    recordings = parser.add_mutually_exclusive_group(required=True)
    recordings.add_argument('--control-recording', type=Path)
    recordings.add_argument('--demo', type=Path)
    parser.add_argument('--sha256')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--follow-player', required=True)
    parser.add_argument('--only-pawn', type=int)
    parser.add_argument('--ticks', type=int, nargs='+', required=True)
    parser.add_argument('--hud-render-components', action='store_true')
    parser.add_argument('--window-viewmodel', action='store_true', help='Measure visible in-eye viewmodel pixels in RAM')
    selected = parser.parse_args(args)
    io.require(bool(selected.demo) == bool(selected.sha256) and 1 <= len(set(selected.ticks)) == len(selected.ticks) <= 4,
               'Pin the r22 candidate and select at most four unique paused labels')
    io.require(not selected.demo or selected.only_pawn is not None, 'Select one r22 pawn for the HUD probe')
    here = Path(__file__).parent
    dependencies = [here/name for name in (
        'readonly_pose_2000947_v1.py', 'readonly_pose_2000948_v1.py',
        'readonly_hud_pose_2000948_v1.py', 'readonly_scene_owner_2000948_v1.py',
        'readonly_observer_modes_2000948_v1.py', 'validate_recorded_reference_2000947_v1.py',
        'capture_readonly_pose_step_2000946_v4.py',
    )]
    dependencies += [here.parent/name for name in (
        'profiles/observer_modes_2000948.json', 'profiles/hud_links_2000948.json', 'readonly_scene_metadata_v1.py',
    )]
    hud_reader = hud_pose_links
    if selected.hud_render_components:
        from .readonly_hud_render_component_2000948_v1 import PROFILE, hud_render_pose_links
        hud_reader = hud_render_pose_links
        dependencies += [here/'readonly_hud_render_component_2000948_v1.py', PROFILE]
    paused_render_probe = None
    if selected.window_viewmodel:
        from .readonly_viewmodel_window_2000948_v1 import paused_viewmodel
        paused_render_probe = paused_viewmodel
        dependencies += [here/name for name in ('readonly_viewmodel_window_2000948_v1.py', 'owned_window_pixels_v1.py',
                                               'owned_frame_time_2000943_v1.py', 'owned_demo_prediction_2000947_v1.py')]
    modes = ['2'] if selected.window_viewmodel else ['2', '3']
    forwarded = [arg for arg in args if arg not in ('--hud-render-components', '--window-viewmodel')]
    return capture(forwarded + ['--observer-modes', *modes, '--hud-pose-links', '--paired-owner-inventory',
                          '--exact-seek', '--fast', '--fps-limit', '30'],
                   reader_class=OwnedReader, observer_validator=validate_observer_modes,
                   capture_family='2000948', adapter_source=Path(__file__), adapter_dependencies=dependencies,
                   recording_validator=validate, task_readers={'hud': hud_reader},
                   console_control=Control(1) if selected.window_viewmodel else None,
                   paused_render_probe=paused_render_probe)


if __name__ == '__main__':
    raise SystemExit(main())
