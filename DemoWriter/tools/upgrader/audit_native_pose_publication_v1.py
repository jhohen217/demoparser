"""Audit pose changes between coherent reads of the same native frame."""
import argparse
from collections import defaultdict
from math import dist
from pathlib import Path

from .apply_grounded_fade_cohort_v1 import dump
from .current_capture_2000938.destination_dockcase_v1 import SCRATCH, ordinary_path, pin, require
from .current_capture_2000939.readonly_pose_2000948_v1 import CLIENT_SHA
from .demo_file_io_v1 import pin_demo
from .numeric_report_io_v1 import document


FRAME_FIELDS = ('label', 'frame', 'clock_tick', 'clock_time', 'held', 'item', 'state', 'stamp', 'weapon_sim')
RECIPE_FIELDS = ('instance', 'system', 'task_count', 'applied_header_marker', 'pawn_predictable',
                 'server_graph_epoch', 'server_context_epoch', 'payload', 'payload_clock', 'payload_version')
JOINTS = ('hand_R', 'hand_L', 'arm_lower_R', 'wpn')


def input_state(row):
    return (tuple(row[key] for key in FRAME_FIELDS),
            tuple(row['resident'][key] for key in RECIPE_FIELDS),
            row['pose']['pawn_root'])


def joint_step(first, last):
    left, right = first['resident']['joints'], last['resident']['joints']
    return max((dist(left[joint]['root_relative'], right[joint]['root_relative']), joint)
               for joint in JOINTS)


def audit(rows, first, last):
    """Retain coverage and separate stable-input motion from input changes."""
    require(0 <= first <= last and last - first < 128, 'Bounded source label interval required')
    groups = defaultdict(list)
    prior = None
    for row in rows:
        if first <= row['label'] <= last:
            require(row.get('resident'), 'Every sample needs a paired resident recipe read')
            key = row['label'], row['frame']
            require(prior is None or key >= prior, 'Native frame sequence moved backwards')
            groups[key].append(row)
            prior = key
    labels = [label for label, _ in groups]
    require(labels == [label for label in range(first, last + 1) for _ in range(4)],
            'Expected four measured phases at each consecutive source label')
    frames = [frame for _, frame in groups]
    require(frames == list(range(frames[0], frames[0] + len(frames))),
            'Expected consecutive native display frames')
    result = []
    for (label, frame), samples in groups.items():
        times = [row['sampled_ns_since_frame_seen'] for row in samples]
        require([row['repeated_in_frame'] for row in samples] == list(range(len(samples)))
                and times == sorted(times), 'Repeated samples must be in acquisition order')
        initial = samples[0]
        unchanged = all(input_state(row) == input_state(initial) for row in samples[1:])
        peak, joint = max(joint_step(initial, row) for row in samples)
        result.append(dict(label=label, frame=frame, samples=len(samples), inputs_equal=unchanged,
                           peak_step=peak, joint=joint, elapsed_ns=times[-1]-times[0]))
    repeated = [frame for frame in result if frame['samples'] > 1]
    return dict(frames=result, display_frames=len(result), repeated_frames=len(repeated),
                same_frame_pose_motion_observed=any(frame['inputs_equal'] and frame['peak_step'] > .02
                                                    for frame in repeated),
                max_same_input_step=max((frame['peak_step'] for frame in repeated if frame['inputs_equal']),
                                        default=0.0),
                rendered_frame_qualified=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--capture', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--window', required=True)
    parser.add_argument('--first', type=int, required=True)
    parser.add_argument('--last', type=int, required=True)
    args = parser.parse_args(argv)
    ordinary_path(args.out.parent, (SCRATCH,))
    require(not args.out.exists(), 'Fresh Dockcase publication audit required')
    receipt, capture = document(args.capture)
    require(capture['state'] == 'observations_collected'
            and capture['owned_process_closed'] and capture['alias_removed']
            and capture['source_unchanged'] and capture['runtime_unchanged'] and capture['adapter_sources_unchanged']
            and capture['demo_prediction_control_restored'] and capture['frame_time_controls_restored']
            and capture['modules']['client.dll']['sha256'] == CLIENT_SHA
            and capture['fixed_frame_time'] == .00390625
            and capture['frames_saved'] == capture['process_exit_code'] == 0
            and capture['process_memory_writes'] == capture['engine_function_calls'] == 0
            and not capture['dll_injection'] and not capture['failures']
            and pin_demo(capture['demo']['path']) == capture['demo'], 'Exact closed numeric capture required')
    window, = [row for row in capture['continuous_opening']['windows'] if row['name'] == args.window]
    measurement = audit(window['rows'], args.first, args.last)
    print(dump(args.out, dict(schema='native-pose-publication-audit.v1', producer=pin(__file__),
                             capture=receipt, demo=capture['demo'], first=args.first, last=args.last,
                             window=args.window, **measurement)))


if __name__ == '__main__':
    main()
