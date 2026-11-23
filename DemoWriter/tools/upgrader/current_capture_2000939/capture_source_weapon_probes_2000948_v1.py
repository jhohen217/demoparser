"""Read source-selected body and held-model poses on the installed client."""

import argparse
from functools import partial
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..exact_seek_console_barrier_v1 import wait_exact_seek
from .capture_readonly_pose_step_2000946_v4 import main as capture
from .owned_demo_prediction_2000947_v1 import Control
from .readonly_hud_pose_2000948_v1 import hud_pose_links
from .readonly_observer_modes_2000948_v1 import validate_observer_modes
from .readonly_pose_2000948_v1 import OwnedReader
from .readonly_weapon_identity_2000948_v1 import weapon_identity


class TransitionReader(OwnedReader):
    @staticmethod
    def cached_weapon_pose(cached, bound):
        replacement = cached.get('replacement_weapons', {}).get(bound['active_weapon_full_handle'])
        if replacement is None:
            return OwnedReader.cached_weapon_pose(cached, bound)
        io.require(bound['weapon_entity'] == replacement['entity'],
                   'Pre-observed weapon lifetime changed')
        return replacement


def prepare_transition_reader(plan, starts):
    windows = {window['start']: window for window in plan['transition_windows']}
    io.require(len(windows) == len(plan['transition_windows']) and set(starts) <= windows.keys(),
               'Fixed frame-time sampling requires original source transitions at every requested start')

    def prepare(observer, pawn, wire):
        label = observer.demo_clock()['normalized_tick_readonly_candidate']
        window = windows[label]
        io.require(window['pawn'] == pawn and window['pawn_wire'] == wire,
                   'Source transition pawn changed before capture')
        cached = observer.actor_once(pawn, wire)
        io.require(cached['active_weapon_wire_handle'] == window['edges'][0]['outgoing'],
                   'Source outgoing weapon changed before capture')
        alternates = {}
        reports = []
        for handle in dict.fromkeys(edge['incoming'] for edge in window['edges']):
            if handle == cached['active_weapon_wire_handle']:
                continue
            snapshot, receipt = observer.prime_held_switch(pawn, wire, handle)
            io.require(snapshot['pawn_full_handle'] == cached['pawn_full_handle'] and
                       snapshot['active_weapon_full_handle'] == cached['active_weapon_full_handle'] and
                       receipt['owned_by_pawn_when_observed'], 'Replacement weapon must already belong to the source pawn')
            alternate = snapshot['alternate_weapon']
            alternates[alternate['full']] = alternate['pose']
            reports.append(receipt)
        return dict(cached, replacement_weapons=alternates), reports

    return prepare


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
    parser.add_argument('--opening-tick', type=int, choices=(0, 1), default=1,
                        help='First full checkpoint in the recording')
    parser.add_argument('--demo-prediction', type=int, choices=(0, 1), default=1,
                        help='Use 0 for a prediction-off diagnostic')
    parser.add_argument('--fixed-running-frame-time', action='store_true',
                        help='Sample named joints and hold a fixed frame time during continuous chase')
    parser.add_argument('--hud-pose-links', action='store_true')
    parser.add_argument('--weapon-state', action='store_true', help='Record loaded weapon timing fields at the selected labels')
    parser.add_argument('--hud-render-components', action='store_true')
    parser.add_argument('--window-viewmodel', action='store_true', help='Measure viewmodel visibility in memory in-eye')
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    if args.control_recording and not (args.follow_player and args.ticks):
        parser.error('--control-recording requires --follow-player and --ticks')
    if args.plan and args.follow_player:
        parser.error('--plan supplies its own follow targets')
    if args.running_starts and (args.hud_pose_links or args.window_viewmodel):
        parser.error('--hud-pose-links and --window-viewmodel measure paused probes')
    if args.hud_render_components and not args.hud_pose_links:
        parser.error('--hud-render-components requires --hud-pose-links')
    if args.running_starts and args.weapon_state:
        parser.error('--weapon-state reads paused labels')
    if args.fixed_running_frame_time and not args.running_starts:
        parser.error('--fixed-running-frame-time requires --running-starts')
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
    readers = {'identity': weapon_identity}
    if args.weapon_state:
        from .readonly_weapon_state_2000943_v1 import weapon_state
        profile = here.parent/'profiles/weapon_native_state_2000948.json'
        forwarded += ['--weapon-state']
        sources += [here/'readonly_weapon_state_2000943_v1.py', profile]
        readers['state'] = partial(weapon_state, profile_path=profile, schema='native-weapon-state-schema.2000948.v1')
    if args.opening_tick == 0:
        forwarded += ['--opening-tick', '0', '--seek-timescale', '.01']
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
    paused_render_probe = None
    recording_validator = None
    prepare = None
    reader_class = OwnedReader
    if args.window_viewmodel:
        from .readonly_viewmodel_window_2000948_v1 import paused_viewmodel
        paused_render_probe = paused_viewmodel
        sources += [here/name for name in ('readonly_viewmodel_window_2000948_v1.py', 'owned_window_pixels_v1.py',
                                           'owned_frame_time_2000943_v1.py')]
        if args.control_recording:
            from .validate_recorded_reference_2000947_v1 import validate
            recording_validator = validate
            sources.append(here/'validate_recorded_reference_2000947_v1.py')
    if args.running_starts:
        forwarded += ['--probe-ticks', *map(str, args.running_starts), '--observer-modes', '3',
                      '--fps-limit', '120', '--label-boundaries']
        if args.fixed_running_frame_time:
            _, plan = io.document(args.plan)
            prepare = prepare_transition_reader(plan, args.running_starts)
            reader_class = TransitionReader
            forwarded += ['--fixed-frame-time', '.00390625', '--fixed-frame-time-during-run',
                          '--named-joints', '--run-seconds', '2.5', '--run-timescale', '.125']
            sources.append(here/'owned_frame_time_2000943_v1.py')
        else:
            forwarded += ['--run-seconds', '3.2', '--run-timescale', '.25']
    else:
        modes = ['2'] if args.window_viewmodel else ['2', '3']
        forwarded += ['--observer-modes', *modes, '--fps-limit', '60']
        if args.classes:
            forwarded += ['--probe-classes', *args.classes]
        else:
            forwarded += ['--probe-ticks' if args.plan else '--ticks', *map(str, args.ticks)]
    readers['hud'] = hud_reader
    return capture(forwarded, reader_class=reader_class, observer_validator=validate_observer_modes,
                   capture_family='2000948', adapter_source=Path(__file__), adapter_dependencies=sources,
                   task_readers=readers, console_control=Control(args.demo_prediction),
                   exact_seek_waiter=wait_exact_seek, paused_render_probe=paused_render_probe,
                   recording_validator=recording_validator, prepare_running_actor=prepare)


if __name__ == '__main__':
    raise SystemExit(main())
