"""Compare a measured Aim-format cutover with unchanged and ablated controls.

Uses existing frozen metrics and limits for diagnosis only. Never changes a
failed gate, qualifies a replacement, or drops earlier failing measurements.
"""
import argparse
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .component_seam_dataset_v1 import load_audit, measured_rows
from .compare_component_observer_seams_v1 import classify
from .native_label_seam_screen_v1 import same_capture


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('before-audit', 'current-audit', 'ablation-audit', 'ablation-build',
                 'design', 'calibration', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH)
               and not args.out.exists(), 'Fresh Dockcase report required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    dr, design = io.document(args.design)
    cr, calibration = io.document(args.calibration)
    br, build = io.document(args.ablation_build)
    io.require(calibration['design'] == dr and build['diagnostic_only']
               and build['structure_and_roundtrip_passed'] and build['events_unchanged']
               and all(e['common_fields_preserved'] and e['opaque_suffix_preserved']
                       for e in build['edits']), 'Exact diagnostic ablation and frozen limits required')
    datasets = {}
    first_native = None
    for name, path in [('before', args.before_audit), ('current', args.current_audit),
                       ('without_extension', args.ablation_audit)]:
        ref, audit, native = load_audit(path)
        if first_native is not None:
            same_capture(first_native, native)
        first_native = native
        starts = [design['candidate_capture']['candidate_start']]
        io.require([w['requested_tick'] for w in native['running_windows']] == starts,
                   'Identical requested capture windows required')
        rows = measured_rows(audit, design['eligibility'], starts, design['clock_policy'])
        for row in rows:
            row['classification'] = classify(row, calibration['groups'])
        datasets[name] = dict(audit=ref, demo=audit['candidate'], accepted_frames=audit['accepted_frames'],
                              rows=rows, diagnostic_only=True)
    io.require(datasets['current']['demo'] == build['source'] == design['candidate']
               and datasets['without_extension']['demo'] == build['candidate'],
               'Controlled source and ablated variant required')
    # The pre-cutover source bytes must match, not merely the player/model.
    def recipe_states(path):
        _, audit, _ = load_audit(path)
        states = {}
        for row in audit['rows']:
            label = row['demo_label']
            wire = row['graph_fields']['_observed_recipe_wire']
            io.require(label not in states or states[label] == wire,
                       'One unchanged resident recipe per source label required')
            states[label] = wire
        return states
    states = [recipe_states(p) for p in (args.before_audit, args.current_audit, args.ablation_audit)]
    first = build['interval'][0]
    before_labels = set(states[0]) & set(states[1]) & set(states[2])
    before_labels = sorted(t for t in before_labels if t < first)
    io.require(before_labels and all(states[0][t] == states[1][t] == states[2][t]
                                    for t in before_labels), 'Unchanged pre-cutover recipes required')
    report = dict(schema='aim-extension-cutover-diagnosis.v1', producer=io.pin(__file__),
                  design=dr, calibration=cr, ablation_build=br, datasets=datasets,
                  identical_pre_cutover_recipe_labels=before_labels,
                  thresholds_changed=False, original_failure_replaced=False,
                  diagnostic_only=True, source_pose_accuracy_qualified=False,
                  bone_evaluation_time_qualified=False, renderer_qualified=False,
                  conversion_qualified=False, promoted=False)
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(report, stream, indent=2); stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), diagnostic_only=True)))
    for name, dataset in datasets.items():
        print(name)
        for row in dataset['rows']:
            if first-2 <= row['demo_label'] <= first+2:
                print(row['demo_label'], row['classification'],
                      json.dumps(row.get('observer_time', {}).get('raw_metrics')))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
