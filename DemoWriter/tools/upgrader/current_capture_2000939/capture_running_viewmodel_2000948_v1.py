"""Measure viewmodel visibility during three matched, uninterrupted passes."""

import argparse
from collections import Counter
from pathlib import Path
import re
import time

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..exact_seek_console_barrier_v1 import wait_exact_seek
from ..numeric_report_io_v1 import document
from .capture_readonly_pose_step_2000946_v4 import main as capture
from .follow_observer_target_v1 import follow
from .owned_demo_prediction_2000947_v1 import Control
from .owned_frame_time_2000943_v1 import exchange
from .owned_window_pixels_v1 import read_window
from .readonly_observer_modes_2000948_v1 import validate_observer_modes
from .readonly_pose_2000948_v1 import OwnedReader
from .readonly_viewmodel_window_2000948_v1 import measure, rgb
from .readonly_weapon_identity_2000948_v1 import weapon_identity


def viewmodel_value(send, read):
    reply = exchange(send, read, ['r_drawviewmodel'])
    values = re.findall(r'(?m)^\s*r_drawviewmodel\s*=\s*(true|false|[01])\s*$', reply)
    io.require(len(values) == 1, 'One viewmodel visibility readback required')
    return values[0] in ('1', 'true')


def label(observer):
    return observer.demo_clock()['normalized_tick_readonly_candidate']


def running_pass(observer, process, send, read, *, start, end, pawn, wire):
    frames = {}
    handles = {}
    errors = Counter()
    send('demo_timescale .0625', 'demo_resume')
    deadline = time.monotonic()+18
    try:
        while time.monotonic() < deadline:
            tick = label(observer)
            if tick > end:
                break
            if tick < start or tick in frames:
                time.sleep(.004)
                continue
            try:
                before = observer.observer_target()
                actor = observer.bound_actor(pawn, wire)
                pixels = read_window(process)
                after = observer.observer_target(before['local'])
                if label(observer) != tick:
                    errors['label_changed_during_window_read'] += 1
                    continue
                io.require(all(x['mode'] == 2 and x['target_wire_handle'] == wire
                               for x in (before, after)), 'In-eye target changed during playback')
                io.require(before['target_full_handle'] == after['target_full_handle'] == actor['pawn_full_handle'],
                           'Followed pawn generation changed during window read')
                frames[tick] = rgb(pixels)
                handles[tick] = actor['active_weapon_wire_handle']
            except (ValueError, OSError) as error:
                errors[str(error)] += 1
    finally:
        send('demo_pause')
        read(.3)
    end_actual = label(observer)
    io.require(end_actual > end, 'Continuous playback did not cross the requested window')
    witness = wait_exact_seek(send, read, end_actual)
    held_edges = []
    for tick, handle in sorted(handles.items()):
        if not held_edges or held_edges[-1]['handle'] != handle:
            held_edges.append(dict(label=tick, handle=handle))
    return frames, handles, dict(start=start, end=end_actual, labels=sorted(frames),
                                 held_edges=held_edges, end_console_equal=witness['stable_paused_label'],
                                 refusals=dict(errors))


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--plan', type=Path)
    source.add_argument('--control-recording', type=Path)
    parser.add_argument('--follow-player')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--windows', type=int, nargs='+', required=True, metavar='LABEL')
    parser.add_argument('--opening-tick', type=int, choices=(0, 1), default=0)
    parser.add_argument('--retain-held-mismatches', action='store_true',
                        help='Record disagreed labels and measure pixels only where all three held handles agree')
    args = parser.parse_args()
    if bool(args.control_recording) != bool(args.follow_player):
        parser.error('--follow-player is required for stock controls only')
    io.require(len(args.windows) in (2,4,6),'One to three continuous windows required')
    windows = dict(zip(args.windows[::2],args.windows[1::2],strict=True))
    io.require(len(windows)*2 == len(args.windows) and all(2 <= a < b < 1_000_000 and b-a <= 44
               for a,b in windows.items()), 'Distinct bounded continuous windows required')
    points = {}
    if args.plan:
        _, plan = document(args.plan)
        controllers = {row['pawn']: row['controller'] for row in plan['roster']}
        for start in windows:
            [point] = [p for p in plan['points'] if p['tick'] == start]
            points[start] = point
        playback = ['--source-weapon-plan', str(args.plan), '--probe-ticks', *map(str, windows)]
    else:
        recording_ref, control = document(args.control_recording)
        local = control['local_player']
        point = dict(pawn=local['pawn_index'], pawn_wire_handle=local['pawn_wire_handle'],
                     player=args.follow_player)
        controllers = {point['pawn']: local['controller_full_handle'] & 0x7fff}
        points = dict.fromkeys(windows, point)
        playback = ['--control-recording', recording_ref['path'], '--follow-player', args.follow_player,
                    '--ticks', *map(str, windows)]

    observer = None

    def reader(process):
        nonlocal observer
        observer = OwnedReader(process)
        return observer

    def probe(process, send, read, start):
        end = windows[start]
        point = points[start]
        pawn, wire = point['pawn'], point['pawn_wire_handle']
        player = point['player']
        original = viewmodel_value(send, read)
        io.require(original and label(observer) == start, 'Exact paused starting label and enabled viewmodel required')

        def rewind():
            for tick in (args.opening_tick, start):
                send('demo_timescale .01', f'demo_goto {tick} 0 1')
                wait_exact_seek(send,read,tick)
            follow(send,read,observer.observer_target,player=player,mode=2,wire=wire,
                   controller_index=controllers[pawn])
            io.require(label(observer) == start, 'Exact running preroll label required')

        passes = []
        try:
            for i, enabled in enumerate((True,False,True)):
                if i:
                    rewind()
                exchange(send,read,['r_drawviewmodel '+str(int(enabled))])
                io.require(viewmodel_value(send,read) == enabled, 'Viewmodel visibility did not match test setup')
                frames, handles, witness = running_pass(observer,process,send,read,start=start,end=end,pawn=pawn,wire=wire)
                passes.append((frames,handles,dict(witness,viewmodel_enabled=enabled)))
        finally:
            exchange(send,read,['r_drawviewmodel 1'])
            io.require(viewmodel_value(send,read) and original, 'Viewmodel visibility restoration failed')
        rewind()

        (on, h1, w1), (off, h2, w2), (repeat, h3, w3) = passes
        rows = []
        mismatches = []
        for tick in sorted(on.keys() & off.keys() & repeat.keys()):
            if h1[tick] != h2[tick] or h1[tick] != h3[tick]:
                io.require(args.retain_held_mismatches, 'Running replay held generations differ')
                mismatches.append(dict(tick=tick, enabled=h1[tick], disabled=h2[tick], repeated=h3[tick]))
                continue
            rows.append(dict(tick=tick, active_handle=h1[tick], **measure(on[tick],off[tick],repeat[tick])))
        io.require(rows, 'No paired in-eye running pixels obtained')
        return dict(start=start,last_requested=end,timescale=.0625,rows=rows,passes=[w1,w2,w3],
                    held_mismatches=mismatches, settings_restored=True,frames_saved=0)

    here = Path(__file__).parent
    dependencies = [here / name for name in ('owned_window_pixels_v1.py','readonly_viewmodel_window_2000948_v1.py',
                    'owned_frame_time_2000943_v1.py','capture_readonly_pose_step_2000946_v4.py',
                    'readonly_pose_2000948_v1.py','readonly_weapon_identity_2000948_v1.py',
                    'owned_demo_prediction_2000947_v1.py','follow_observer_target_v1.py')]
    return capture([*playback,'--out',str(args.out),
                    '--exact-seek','--opening-tick',str(args.opening_tick),
                    '--fast', '--paired-owner-inventory','--weapon-identity','--observer-modes','2','--fps-limit','60',
                    '--seek-timescale','.01'], reader_class=reader,
                   observer_validator=validate_observer_modes,capture_family='2000948',
                   adapter_source=Path(__file__),adapter_dependencies=dependencies,task_readers={'identity':weapon_identity},
                   console_control=Control(1),exact_seek_waiter=wait_exact_seek,paused_render_probe=probe)


if __name__ == '__main__':
    raise SystemExit(main())
