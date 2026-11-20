"""Verify whether the retained r22 candidate consumes network recipes at default prediction."""

import argparse
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..exact_seek_console_barrier_v1 import wait_exact_seek
from .capture_readonly_pose_step_2000946_v4 import main as capture
from .capture_stock_recipe_version_ab_2000948_v1 import (
    CONTEXT_PROFILE, ObserveContextControl, current_context, current_wire,
)
from .normal_step_preroll_2000946_v2 import advance_followed
from .readonly_active_task_samples_2000948_v1 import TaskReader
from .readonly_observer_modes_2000948_v1 import validate_observer_modes


CANDIDATE_SHA = '20DACFC0BDEE46CC976F2A897F7C47A327ED10222B2DF99872C036DE29AC906D'


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    receipt = io.SCRATCH / 'r22-planted-contact-2000948-v1/result.json'
    _, report = io.document(receipt)
    demo = report['candidate']
    io.require(report['schema'] == 'r22-planted-contact.v1' and report['events_preserved'] == 768 and
               demo['sha256'] == CANDIDATE_SHA, 'Exact retained r22 candidate required')
    scripts = Path(__file__).parent
    deps = [scripts / name for name in (
        'capture_stock_recipe_version_ab_2000948_v1.py', 'normal_step_preroll_2000946_v2.py',
        'owned_demo_prediction_2000947_v1.py', 'readonly_pose_2000948_v1.py', 'readonly_pose_2000947_v1.py',
        'readonly_scene_owner_2000948_v1.py', 'observer_preroll_2000943_v1.py', 'follow_observer_target_v1.py',
        'readonly_task_wire_state_2000943_v1.py', 'readonly_animtask_context_2000947_v1.py',
    )]
    deps.extend([receipt, CONTEXT_PROFILE, scripts.parent / 'exact_seek_console_barrier_v1.py'])
    return capture(
        ['--demo', demo['path'], '--sha256', demo['sha256'], '--only-pawn', '143', '--follow-player', 'm4d-_-',
         '--ticks', '6161', '6164', '6166', '--observer-modes', '3', '--fps-limit', '30', '--exact-seek',
         '--seek-timescale', '.01', '--observer-preroll-ticks', '2', '--skip-owner-inventory',
         '--task-context', '--task-wire-state', '--task-wire-data', '--out', str(args.out)],
        reader_class=TaskReader, observer_validator=validate_observer_modes, capture_family='2000948',
        adapter_source=Path(__file__), adapter_dependencies=deps, console_control=ObserveContextControl(1),
        exact_seek_waiter=wait_exact_seek, preroll_runner=advance_followed,
        task_readers={'wire': current_wire, 'context': current_context})


if __name__ == '__main__':
    raise SystemExit(main())
