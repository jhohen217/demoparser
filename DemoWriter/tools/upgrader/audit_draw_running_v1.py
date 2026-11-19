"""Measure weapon-anchor convergence across continuous playback and exact seeks."""
import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path

from .audit_running_pose_v1 import packet_server_clock
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .numeric_report_io_v1 import document
from .numeric_report_io_v3 import document as native_document


DISTANCE = 'weapon_root_to_pawn_wpn_distance'
ROTATION = 'weapon_root_to_pawn_wpn_angle_degrees'


def span(rows, field):
    values = [row[field] for row in rows]
    io.require(all(type(value) in (int, float) and math.isfinite(value) and value >= 0 for value in values),
               'Finite nonnegative pose measurements required')
    return [min(values), max(values)] if values else None


def by_label(buckets, lower, upper, switch):
    measured = []
    for label in range(lower, upper + 1):
        all_rows = buckets.get(label, ())
        by_handle = defaultdict(list)
        for row in all_rows:
            by_handle[row['active_weapon_wire_handle']].append(row)
        measured.append(dict(label=label, relative_to_source_switch=label-switch, samples=len(all_rows),
                             handles=[dict(wire=handle, frames=len(rows), distance=span(rows, DISTANCE),
                                           angle=span(rows, ROTATION), models=sorted({r['weapon_model'] for r in rows}))
                                      for handle, rows in sorted(by_handle.items())]))
    return measured


def window_summary(window, source, labels, margin, packet_clock):
    switch = source['switch']
    lower, upper = (switch + label for label in labels)
    io.require(window['paused_end_clock_matches_console'] and window['paused_start_label'] < switch,
               'Console-calibrated pre-switch start and end required')
    frames = window['rows']
    io.require(all(row['observer_target_bracketed'] for row in frames) and
               all(a['demo_label'] <= b['demo_label'] for a, b in zip(frames, frames[1:])),
               'Ordered native pose reads with a stable observer target required')
    io.require(len({(row['pawn'], row['pawn_wire_handle']) for row in frames}) == 1,
               'Exact followed pawn lifetime required')
    buckets = defaultdict(list)
    native_buckets = defaultdict(list)
    clock_differences = Counter()
    for row in frames:
        label = row['demo_label']
        packet_label = packet_clock.get(row['client_tick'])
        if packet_label is not None and lower <= packet_label <= upper:
            native_buckets[packet_label].append(row)
        if lower <= label <= upper:
            buckets[label].append(row)
            difference = str(packet_label - label) if packet_label is not None else 'unmatched'
            clock_differences[difference] += 1
    incoming = [row for row in frames if lower <= row['demo_label'] <= upper
                and row['active_weapon_wire_handle'] == source['incoming']]
    before = [row for row in frames if lower <= row['demo_label'] <= upper
              and row['active_weapon_wire_handle'] == source['prior']]
    first = incoming[0]['demo_label'] if incoming else None
    first_close = next((row['demo_label'] for row in incoming if row[DISTANCE] <= margin), None)
    # An observed settled tail may still contain unsampled labels. Report
    # them explicitly and keep the first consistently close label separate.
    far = [row['demo_label'] for row in incoming if row[DISTANCE] > margin]
    first_all_close = next((row['demo_label'] for row in incoming
                            if row[DISTANCE] <= margin and (not far or row['demo_label'] > far[-1])), None)
    return dict(source=source, console_start=window['paused_start_label'],
                console_end=window['paused_end_console_labels'][0], frames_in_focus=sum(len(v) for v in buckets.values()),
                unsampled_labels=[label for label in range(lower, upper+1) if not buckets[label]],
                first_outgoing_observed=before[0]['demo_label'] if before else None,
                last_outgoing_observed=before[-1]['demo_label'] if before else None,
                first_incoming_observed=first, at_first_incoming_distance=span(
                    [row for row in incoming if row['demo_label'] == first], DISTANCE),
                source_switch_label_incoming_distance=span(
                    [row for row in incoming if row['demo_label'] == switch], DISTANCE),
                incoming_distance=span(incoming, DISTANCE), incoming_angle=span(incoming, ROTATION),
                first_close_sample=first_close, last_above_threshold=far[-1] if far else None,
                first_subsequent_label_with_only_close_samples=first_all_close, threshold=margin,
                client_packet_label_minus_demo_label=dict(clock_differences), refusals=window['refusals'],
                samples_by_label=by_label(buckets, lower, upper, switch),
                samples_by_client_packet_label=by_label(native_buckets, lower, upper, switch))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--plan', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase report required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    plan_ref, plan = document(args.plan)
    io.require(plan['schema'] == 'r22-draw-running-native-plan.v1' and plan['prediction_mode'] == 1,
               'Pinned continuous draw capture plan required')
    seek_ref, seeks = document(Path(plan['source_seek_comparison']['path']))
    io.require(seek_ref == plan['source_seek_comparison'] and seeks['build'] == plan['candidate_build']
               and seeks['exact_native_recipe_reads'], 'Matched exact-seek baseline and subtype probe required')
    results = {}
    for role, selection in plan['criteria'].items():
        path = args.plan.parent/role/'result.json'
        native_ref, native = native_document(path)
        io.require(native['demo'] == selection['demo'] and pin_demo(native['demo']['path']) == native['demo'],
                   'Native observation has different demo bytes')
        io.require(native['frames_saved'] == 0 and native['process_memory_writes'] == 0
                   and not native['dll_injection'], 'Read-only numeric observations required')
        io.require(native['owned_process_closed'] and native['alias_removed'] and native['runtime_unchanged']
                   and native['fps_limit_controls_restored'] and native['demo_prediction_control_restored']
                   and native['source_unchanged'], 'Restore owned settings and terminate player before auditing')
        if native['failures'] or native['state'] != 'observations_collected' or native['process_exit_code'] != 0:
            results[role] = dict(observation=native_ref, failures=native['failures'], windows=[], native_run_pass=False)
            continue
        io.require(native['demo_prediction_control']['actual'] == 1 and native['adapter_sources_unchanged'],
                   'Verified installed prediction mode and exact reader required')
        switches = selection['windows']
        io.require([str(row['paused_start_label']) for row in native['running_windows']] == list(switches),
                   'Exact planned start labels required')
        demo = Path(native['demo']['path'])
        labels = {label for start in map(int, switches)
                  for label in range(start-8, start+80)}
        clock = packet_server_clock(demo.read_bytes(), labels)
        windows = []
        for row in native['running_windows']:
            io.require(row['timescale'] == selection['rate'], 'Playback rate differs from plan')
            source = switches[str(row['paused_start_label'])]
            windows.append(window_summary(row, source, plan['analysis_relative_range'],
                                          plan['position_settled_units'], clock))
        results[role] = dict(observation=native_ref, runtime=native['runtime'], rate=selection['rate'],
                             native_run_pass=True, windows=windows)
    result = dict(schema='r22-draw-running-native-audit.v1', producer=io.pin(__file__), plan=plan_ref,
                  seek_comparison=seek_ref, seek_draw=seeks['rows']['409'], seek_after_draw=seeks['rows']['427'],
                  results=results, frames_saved=0, conversion_qualified=False)
    io.require(all(io.pin(row['observation']['path']) == row['observation'] for row in results.values()),
               'Native evidence changed')
    with args.out.open('x', encoding='utf8') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), roles={
        role: [dict(first=w['first_incoming_observed'], peak=w['incoming_distance'],
                    steady=w['first_subsequent_label_with_only_close_samples'], gaps=len(w['unsampled_labels']))
               for w in row['windows']] for role, row in results.items()})))


if __name__ == '__main__':
    main()
