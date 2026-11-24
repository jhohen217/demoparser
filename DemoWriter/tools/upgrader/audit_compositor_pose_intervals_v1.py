"""Join owned-window compositor timestamps to witnessed native pose intervals."""
import argparse
from bisect import bisect_left, bisect_right
from collections import defaultdict
from itertools import groupby
import json
from pathlib import Path
import struct

from .apply_grounded_fade_cohort_v1 import dump
from .audit_native_pose_publication_v1 import input_state, joint_step
from .current_capture_2000938.destination_dockcase_v1 import SCRATCH, opened, ordinary_path, pin, require
from .current_capture_2000939.readonly_pose_2000948_v1 import CLIENT_SHA
from .numeric_report_io_v1 import document


def within(timestamps, frames, start, end):
    return frames[bisect_left(timestamps, start):bisect_right(timestamps, end)]


def ordered_frames(frames):
    times = [frame['present_100ns'] * 100 for frame in frames]
    require(times and times[0] > 0 and times == sorted(times), 'Ordered positive compositor times required')
    timed_frames = []
    identical_duplicates = 0
    conflicting_times = []
    for timestamp, group in groupby(zip(times, frames), key=lambda item: item[0]):
        entries = [frame for _, frame in group]
        if len({frame['fingerprint'] for frame in entries}) > 1:
            conflicting_times.append(timestamp)
            continue
        identical_duplicates += len(entries) - 1
        timed_frames.append((timestamp, entries[0]))
    require(timed_frames, 'No uniquely timed compositor image')
    timestamps, images = zip(*timed_frames, strict=True)
    return timestamps, images, dict(identical_timestamp_duplicates=identical_duplicates,
                                   conflicting_timestamps_ns=conflicting_times)


def compositor_log(witness, pid):
    reference = witness['numeric_stream']
    actual, raw = opened(Path(reference['path']), keep=True)
    require(actual == reference and witness['exit_code'] == 0
            and not witness.get('helper_shutdown_timed_out'), 'Exact closed compositor stream required')
    rows = [json.loads(line) for line in raw.splitlines()]
    require(len(rows) >= 3, 'Compositor stream has no frame records')
    first, *body, last = rows
    frames = [row for row in body if 'native_clock' not in row]
    clocks = [row['native_clock'] for row in body if 'native_clock' in row]
    require(first == witness['ready'] and first['ready'] and first['pid'] == pid
            and (first['width'], first['height']) == (1136, 640)
            and first['qpc_frequency'] > 0 and last == {'closed': True, 'frames': len(frames)},
            'Compositor stream identity, size or closure differs')
    qpc = witness['qpc_check']
    require(qpc['low']-1000 <= qpc['middle'] <= qpc['high']+1000, 'Shared Windows counter required')
    require(all(frame['maximum'] >= 32 and 0 <= frame['lower_center_changed_gt8']
                <= frame['changed_gt8'] <= 1136 * 640 for frame in frames),
            'Nonblank bounded client image measurements required')
    timestamps, images, timing_notes = ordered_frames(frames)
    return timestamps, images, timing_notes, clocks


def observed_clock_intervals(records):
    qualified = {}
    previous_frame = -1
    previous_end = 0
    for row in records:
        require(row['frame'] > previous_frame and previous_end < row['lower_ns'] < row['upper_ns']
                and row['reads'] > 1, 'Independent clock intervals must be disjoint and ordered')
        engine_time = struct.unpack('<f', struct.pack('<f', row['engine_time']))[0]
        qualified[row['frame']] = dict(row, engine_time=engine_time)
        previous_frame, previous_end = row['frame'], row['upper_ns']
    return qualified


def correlate(rows, timestamps, frames, first, last, clock_intervals=()):
    """Keep differences outside a witnessed frame interval as adjacent evidence."""
    require(0 <= first <= last and last - first < 128, 'Bounded source labels required')
    groups = defaultdict(list)
    clocks = observed_clock_intervals(clock_intervals)
    previous_frame = None
    previous_time = None
    for row in rows:
        number = row['frame']
        begin, end = row['body_start_ns'], row['body_end_ns']
        require(begin < end and (previous_time is None or begin >= previous_time)
                and (previous_frame is None or number >= previous_frame), 'Pose read order changed')
        groups[number].append(row)
        previous_frame, previous_time = number, end
    known = []
    transitions = []
    labels = []
    for number, samples in groups.items():
        start, end = samples[0]['body_start_ns'], samples[-1]['body_end_ns']
        label = samples[0]['label']
        if not first <= label <= last:
            continue
        require(all(row.get('resident') and row['label'] == label for row in samples),
                'Every selected pose needs its resident recipe and exact label')
        labels.append(label)
        renders = within(timestamps, frames, start, end)
        clock = clocks.get(number)
        clock_renders = []
        if clock is not None:
            require(all((row['clock_tick'],row['clock_time']) == (clock['tick'],clock['engine_time'])
                        for row in samples), 'Independent interval must match the pose clock')
            clock_renders = within(timestamps, frames, clock['lower_ns'], clock['upper_ns'])
        known.append(dict(label=label, frame=number, pose_reads=len(samples),
                          compositor_frames=len(renders), changed_frames=sum(r['changed_gt8'] > 0 for r in renders),
                          independent_clock_interval=clock, compositor_frames_in_clock_interval=len(clock_renders)))
        for early, late in zip(samples, samples[1:]):
            if input_state(early) != input_state(late):
                continue
            delta, joint = joint_step(early, late)
            if delta <= .02:
                continue
            before = groups.get(number-1)
            after = groups.get(number+1)
            adjacent = None
            if before and after:
                # A sample from each neighboring frame bounds the possible
                # residence of this frame more broadly than the direct reads.
                adjacent = within(timestamps, frames, before[-1]['body_end_ns'], after[0]['body_start_ns'])
            transitions.append(dict(label=label, frame=number, joint=joint, step=delta,
                read_span_ns=[early['body_start_ns'], late['body_end_ns']],
                renders_during_known_frame=renders,
                renders_during_pose_change=within(timestamps, frames, early['body_end_ns'], late['body_start_ns']),
                renders_between_adjacent_frame_reads=adjacent,
                renders_in_independently_witnessed_frame=clock_renders))
    require(labels == [label for label in range(first, last + 1) for _ in range(4)],
            'All four phases at each label must be witnessed')
    return dict(pose_frames=len(known), pose_reads=sum(row['pose_reads'] for row in known),
                compositor_frames_in_witnessed_pose_intervals=sum(row['compositor_frames'] for row in known),
                pose_frames_with_compositor_observations=sum(row['compositor_frames'] > 0 for row in known),
                pose_frames_in_independent_clock_intervals=sum(row['independent_clock_interval'] is not None
                                                              for row in known),
                compositor_frames_in_independent_clock_intervals=sum(row['compositor_frames_in_clock_interval']
                                                                    for row in known),
                windows=known, pose_changes=transitions)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--capture', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--first', type=int, required=True)
    parser.add_argument('--last', type=int, required=True)
    args = parser.parse_args(argv)
    ordinary_path(args.out.parent, (SCRATCH,))
    require(not args.out.exists(), 'Fresh Dockcase compositor audit required')
    reference, session = document(args.capture)
    require(session['state'] == 'observations_collected'
            and session['owned_process_closed'] and session['alias_removed']
            and session['source_unchanged'] and session['runtime_unchanged']
            and session['adapter_sources_unchanged'] and session['frame_time_controls_restored']
            and session['demo_prediction_control_restored'] and session['process_exit_code'] == 0
            and session['frames_saved'] == session['engine_function_calls'] == session['process_memory_writes'] == 0
            and not session['dll_injection'] and not session['failures']
            and session['modules']['client.dll']['sha256'] == CLIENT_SHA,
            'Exact restored frame-free playback capture required')
    window, = [row for row in session['continuous_opening']['windows'] if 'compositor' in row]
    witness = window['compositor']
    timestamps, frames, timing_notes, clocks = compositor_log(witness, session['pid'])
    correlation = correlate(window['rows'], timestamps, frames, args.first, args.last,
                            clocks or window.get('clock_intervals', ()))
    print(dump(args.out, dict(schema='native-compositor-pose-intervals.v1', producer=pin(__file__),
                             capture=reference, stream=witness['numeric_stream'], usable_compositor_frames=len(frames),
                             timing_notes=timing_notes,
                             exact_engine_submission_pose_qualified=False, frames_saved=0, **correlation)))


if __name__ == '__main__':
    main()
