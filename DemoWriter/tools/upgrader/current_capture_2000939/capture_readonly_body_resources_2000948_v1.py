"""Read complete body resource tables at bounded, exact r22 playback labels."""

import argparse
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..exact_seek_console_barrier_v1 import wait_exact_seek
from .capture_readonly_pose_step_2000946_v4 import main as capture
from .owned_demo_prediction_2000947_v1 import Control
from .readonly_animtask_context_2000947_v1 import task_context
from .readonly_observer_modes_2000948_v1 import validate_observer_modes
from .readonly_pose_2000948_v1 import OwnedReader
from .readonly_task_resources_2000947_v1 import task_resources


PROFILES = Path(__file__).parents[1]/'profiles'
CONTEXT_PROFILE = PROFILES/'animtask_context_2000948_v2.json'
RESOURCE_PROFILE = PROFILES/'task_resource_bindings_2000948.json'


def current_context(observer, actor):
    return task_context(observer, actor, profile_path=CONTEXT_PROFILE,
                        profile_sha='EE79B8948339111403272FEEB13853DD4D90CDB8EC23E6C9B81B7B656BE5EACE',
                        schema='readonly-animtask-context-profile.2000948.v2')


def current_resources(observer, actor, context, allowed_resources, indices=None):
    return task_resources(observer, actor, context, allowed_resources, indices, profile_path=RESOURCE_PROFILE,
                          profile_sha='893457FDE156AEBCB91CA57F64D9FAD6FD51E25AC1C8422835AF884FC62C942F',
                          schema='readonly-task-resource-bindings-profile.2000948.v1')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--demo', type=Path, required=True)
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--ticks', nargs='+', type=int, required=True)
    parser.add_argument('--only-pawn', type=int, required=True)
    parser.add_argument('--follow-player', required=True)
    args = parser.parse_args(argv)
    io.require(0 < len(args.ticks) <= 8 and len(set(args.ticks)) == len(args.ticks),
               'One to eight unique body-resource labels required')
    here = Path(__file__).parent
    inventory = io.SCRATCH/'current-installed-animation-names-2000948-v1.json'
    dependencies = [here/name for name in ('capture_readonly_pose_step_2000946_v4.py',
        'readonly_pose_2000948_v1.py','readonly_pose_2000947_v1.py','readonly_observer_modes_2000948_v1.py',
        'readonly_scene_owner_2000948_v1.py','readonly_animtask_context_2000947_v1.py',
        'readonly_task_resources_2000947_v1.py','owned_demo_prediction_2000947_v1.py',
        'follow_observer_target_v1.py')]
    dependencies.extend([CONTEXT_PROFILE, RESOURCE_PROFILE, inventory,
                         here.parent/'exact_seek_console_barrier_v1.py',
                         here.parent/'profiles/observer_modes_2000948.json'])
    forwarded = ['--demo', str(args.demo), '--sha256', args.sha256, '--out', str(args.out),
                 '--only-pawn', str(args.only_pawn), '--follow-player', args.follow_player,
                 '--ticks', *map(str, args.ticks), '--fps-limit', '30', '--exact-seek', '--fast',
                 '--skip-owner-inventory', '--task-context', '--task-resources', '--observer-modes', '3']
    return capture(forwarded, reader_class=OwnedReader, observer_validator=validate_observer_modes,
                   capture_family='2000948', adapter_source=Path(__file__), adapter_dependencies=dependencies,
                   task_readers={'context': current_context, 'resources': current_resources},
                   task_inventory=inventory, console_control=Control(1),
                   exact_seek_waiter=wait_exact_seek)


if __name__ == '__main__':
    raise SystemExit(main())
