"""Check predicted C4 attachment against repeated native playback of a reference demo."""

import argparse
from collections import defaultdict
from math import isfinite
from pathlib import Path

from .apply_grounded_fade_cohort_v1 import dump
from .complete_weapon_presentation_v1 import checked_trials, plant_evidence
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .external_cs2_upgrader_v1 import event_rows
from .numeric_report_io_v1 import document
from .replay_current_body_chain_v1 import same_demo


def attachment_peaks(windows):
    peaks = {}
    for window in windows:
        start, edge = window['start'], window['edge']
        entry = window['entry']
        io.require(entry['destination'] == start and entry['stable_paused_label'] is True
                   and [row['actual_paused_label'] for row in entry['observations'][-2:]] == [start, start],
                   'Exact paused entry required for attachment comparison')
        rows = window['rows']
        frames = [row['frame'] for row in rows]
        io.require(frames and frames == list(range(frames[0], frames[0] + len(rows)))
                   and [row['label'] for row in rows] ==
                   [label for label in range(start + 1, edge + 6) for _ in range(4)][:len(rows)],
                   'Consecutive quarter-tick native phases required')
        held = defaultdict(list)
        for row in rows:
            if row['held'] == window['outgoing']:
                value = row['anchor_distance']
                io.require(isfinite(value) and value >= 0, 'Finite weapon anchor gap required')
                held[row['label']].append(value)
        io.require(list(held) == list(range(start + 1, edge))
                   and all(len(values) == 4 for values in held.values()),
                   'The complete C4 hold needs four consecutive phases at each label')
        io.require(edge not in peaks, 'One window per plant return required')
        peaks[edge] = {label: max(values) for label, values in held.items()}
    return peaks


def compare_peaks(baseline, trial, margin):
    io.require(len(baseline) >= 2 and len(trial) >= 2 and isfinite(margin) and margin >= 0,
               'Repeat both captures and supply a finite nonnegative margin')
    keys = {(edge, label) for edge, rows in baseline[0].items() for label in rows}
    io.require(keys and all(keys == {(edge, label) for edge, rows in capture.items() for label in rows}
                           for capture in (*baseline, *trial)), 'Both cohorts must measure the same held labels')
    result = []
    for edge, label in sorted(keys):
        before = [capture[edge][label] for capture in baseline]
        after = [capture[edge][label] for capture in trial]
        limit = max(before) + margin
        excursions = sum(value > limit for value in after)
        result.append(dict(plant_return=edge, label=label, baseline=before, trial=after,
                           limit=limit, excursions=excursions, passed=excursions == 0))
    return result


def audit(source_path, baseline_path, trial_path, presentation_plan, baseline_reports, trial_reports, margin):
    source, baseline, trial = map(pin_demo, (source_path, baseline_path, trial_path))
    plan_ref, plan = document(presentation_plan)
    metadata, plants, intents = checked_trials(source, plan['current_client'])
    io.require(same_demo(baseline, metadata['candidate']) and plants, 'Exact native-tested reference demo required')
    original_events = event_rows(source_path)
    io.require(event_rows(baseline_path) == original_events == event_rows(trial_path),
               'Both attachment candidates must preserve the original events')
    client = io.pin(io.GAME/'csgo/bin/win64/client.dll')
    runtime = io.pin(io.GAME/'bin/win64/cs2.exe')
    cohorts = []
    reports = []
    for demo, paths in ((baseline, baseline_reports), (trial, trial_reports)):
        captures = []
        for path in paths:
            ref, report = document(path)
            io.require(report['runtime'] == runtime and report['fixed_frame_time'] == 1/256,
                       'Current runtime and quarter-tick native cadence required')
            plant_evidence(plants, report, demo, client)
            captures.append(attachment_peaks(report['continuous_opening']['windows']))
            reports.append(ref)
        cohorts.append(captures)
    io.require(len({ref['sha256'] for ref in reports}) == len(reports),
               'Each repeat must supply an independent native report')
    rows = compare_peaks(*cohorts, margin)
    io.require(all(io.pin(ref['path']) == ref for ref in [plan_ref, intents, client, runtime, *reports])
               and all(pin_demo(ref['path']) == ref for ref in (source, baseline, trial)),
               'An attachment comparison input changed')
    return dict(schema='plant-attachment-regression.v1', producer=io.pin(__file__), source=source,
                baseline=baseline, trial=trial, client=client, plan=plan_ref,
                baseline_reports=reports[:len(baseline_reports)], trial_reports=reports[len(baseline_reports):],
                margin_units=margin, events_preserved=len(original_events), rows=rows,
                passed=all(row['passed'] for row in rows), frames_saved=0)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('source', type=Path)
    for name in ('baseline', 'trial', 'plan', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    for name in ('baseline-reports', 'trial-reports'):
        parser.add_argument('--' + name, type=Path, nargs='+', required=True)
    parser.add_argument('--margin-units', type=float, required=True)
    args = parser.parse_args(argv)
    try:
        io.ordinary_path(args.out.parent, (io.SCRATCH,))
        result = audit(args.source, args.baseline, args.trial, args.plan, args.baseline_reports,
                       args.trial_reports, args.margin_units)
        print(dump(args.out, result))
    except (KeyError, OSError, ValueError) as error:
        parser.exit(1, f'Plant attachment comparison failed: {error}\n')
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
