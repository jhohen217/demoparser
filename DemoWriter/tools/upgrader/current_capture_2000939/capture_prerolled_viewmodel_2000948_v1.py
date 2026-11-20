"""Measure the followed viewmodel after a verified ordinary-tick preroll."""

import argparse
from functools import partial
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..exact_seek_console_barrier_v1 import wait_exact_seek
from .capture_readonly_pose_step_2000946_v4 import main as capture
from .normal_step_preroll_2000946_v2 import advance_followed
from .owned_demo_prediction_2000947_v1 import Control
from .owned_frame_time_2000943_v1 import exchange
from .readonly_fixed_camera_lighting_2000948_v2 import boolean, camera, matched_pose
from .readonly_hud_pose_2000948_v1 import hud_pose_links
from .readonly_observer_modes_2000948_v1 import validate_observer_modes
from .readonly_pose_2000948_v1 import OwnedReader
from .readonly_viewmodel_window_2000948_v1 import paused_viewmodel
from .readonly_weapon_identity_2000948_v1 import weapon_identity
from .readonly_weapon_state_2000943_v1 import weapon_state


def camera_checked_viewmodel(process, send, read, tick):
    hud = boolean(send,read,'cl_drawhud')
    before = camera(send,read)
    try:
        if hud:
            exchange(send,read,['cl_drawhud 0'])
            io.require(not boolean(send,read,'cl_drawhud'),'Owned HUD hide was refused')
        start = camera(send,read)
        result = paused_viewmodel(process,send,read,tick)
        after = camera(send,read)
        io.require(matched_pose(before,start) and matched_pose(start,after),'In-eye camera moved during render measurement')
    finally:
        if hud:
            exchange(send,read,['cl_drawhud 1'])
        io.require(boolean(send,read,'cl_drawhud') == hud,'Owned HUD setting was not restored')
    return dict(result,camera_before=start,camera_after=after,camera_return=camera(send,read),
                hud_hidden=True,hud_restored=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--plan',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--ticks',type=int,nargs='+',required=True)
    parser.add_argument('--preroll',type=int,choices=range(1,9),default=8)
    parser.add_argument('--seek-timescale',type=float,choices=(.01,.0625),default=.0625)
    args = parser.parse_args()
    io.require(len(args.ticks) <= 12 and all(t > args.preroll for t in args.ticks),
               'Bounded exact presentation targets required')
    here = Path(__file__).parent
    profile = here.parent/'profiles/weapon_native_state_2000948.json'
    task_readers = {'identity':weapon_identity,'hud':hud_pose_links,
                    'state':partial(weapon_state,profile_path=profile,schema='native-weapon-state-schema.2000948.v1')}
    deps = [here/name for name in ('capture_readonly_pose_step_2000946_v4.py','normal_step_preroll_2000946_v2.py',
            'owned_window_pixels_v1.py','readonly_pose_2000948_v1.py','readonly_weapon_identity_2000948_v1.py',
            'readonly_weapon_state_2000943_v1.py','readonly_observer_modes_2000948_v1.py',
            'readonly_hud_pose_2000948_v1.py','readonly_fixed_camera_lighting_2000948_v2.py',
            'readonly_viewmodel_window_2000948_v1.py','owned_frame_time_2000943_v1.py')]

    def step(send, read, observe, clock, *, start, target, mode, wire, rate):
        return advance_followed(send,read,observe,clock,start=start,target=target,mode=mode,wire=wire,rate=.0625)

    return capture([
        '--source-weapon-plan',str(args.plan),'--out',str(args.out),'--exact-seek','--opening-tick','0',
        '--fast','--paired-owner-inventory','--weapon-identity','--weapon-state','--hud-pose-links',
        '--observer-modes','2','--fps-limit','60','--seek-timescale',str(args.seek_timescale),
        '--observer-preroll-ticks',str(args.preroll),'--probe-ticks',*map(str,args.ticks)
    ], reader_class=OwnedReader,observer_validator=validate_observer_modes,capture_family='2000948',
        adapter_source=Path(__file__),adapter_dependencies=[*deps,profile],task_readers=task_readers,
        console_control=Control(1),exact_seek_waiter=wait_exact_seek,preroll_runner=step,
        paused_render_probe=camera_checked_viewmodel)


if __name__ == '__main__':
    raise SystemExit(main())
