"""Append source-selected reference windows without replacing any ancestor."""
import argparse
import collections
import json
from pathlib import Path
import time

from .current_capture_2000938 import destination_dockcase_v1 as io
from . import ground_context_seam_dataset_v1 as dataset
from .ground_reference_ancestry_v1 import frozen, total_windows, checked_batches, INHERITED
from .source_player_name_v1 import resolve


def write(path, data):
    io.require(path.is_absolute() and path.is_relative_to(io.SCRATCH) and not path.exists(),
               'Fresh Dockcase reference artifact required')
    io.ordinary_path(path.parent, (io.SCRATCH,))
    with path.open('x', encoding='utf8', newline='') as stream:
        json.dump(data, stream, indent=2)
        stream.write('\n')
    return io.pin(path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--selection', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    selection_ref, selection = io.document(args.selection)
    io.require(selection['schema'] == 'normal-axis-source-only-selection.2000947.v1'
               and selection['complete'] and selection['source_only']
               and not selection['native_pose_outputs_used']
               and selection['selected_windows'] == selection['required_windows'] == len(selection['selected']),
               'Complete source-only pre-native selection required')
    policy_ref, policy = io.document(selection['policy']['path'])
    io.require(policy_ref == selection['policy'], 'Predeclared acquisition policy changed')
    parent_ref, parent = io.document(selection['preserved_schedule']['path'])
    io.require(parent_ref == selection['preserved_schedule'] == policy['preserved_schedule'],
               'The entire selected reference ancestry must remain pinned')
    frozen(parent_ref, parent)
    parent_count = total_windows(parent)
    io.require(selection['preserved_training_windows'] == parent_count, 'Preserved reference total differs')
    cohort_ref, cohort = io.document(policy['preserved_cohort']['path'])
    io.require(cohort_ref == policy['preserved_cohort'], 'Preserved native cohort changed')
    checked_batches(parent_ref, parent, cohort_ref, cohort)
    template_ref, template = io.document(io.SCRATCH/'landing-draw-diagnostic-2000947-v1.plan.json')
    grouped = collections.OrderedDict()
    for row in selection['selected']:
        io.require(not row['source_ineligibility'], 'Rejected source rows cannot enter a reference append')
        grouped.setdefault(row['source']['sha256'], []).append(row)
    batches, identities = [], []
    for rows in grouped.values():
        source = rows[0]['source']
        gr, ground = io.document(rows[0]['ground_history']['path'])
        io.require(gr == rows[0]['ground_history'] and ground['source'] == source,
                   'Exact source ground history required')
        identity = resolve(source, ground['pawn'], ground['pawn_wire_handle'], rows[0]['start'],
                           args.out.with_name(args.out.stem+'.name-query.json'))
        identities.append(identity)
        io.require([r['start'] for r in rows] == sorted({r['start'] for r in rows}),
                   'Unique ordered source windows required')
        for offset in range(0, len(rows), 2):
            selected = rows[offset:offset+2]
            name = args.out.stem+f'-batch{len(batches):02d}'
            prefix = args.out.with_name(name)
            io.require(not prefix.exists(), 'Native output cannot predate its declared schedule')
            plan = dict(template, source=source, original_source=source, previous=template_ref,
                        windows=[dict(start=r['start'], end=r['end']) for r in selected],
                        source_selection=selection_ref, source_previously_inspected=True,
                        purpose='Source-selected genuine reference append. Preserve all ancestor windows,numerical formulas and full207/207/19scopes.',
                        candidate_run=False, calibration=True, conversion_qualified=False)
            plan_ref = write(Path(str(prefix)+'.plan.json'), plan)
            batches.append(dict(name=name, source=source, control_recording=selected[0]['control'],
                                starts=[r['start'] for r in selected], output_prefix=str(prefix),
                                ground_history=gr, follow_player=identity['name'], capture_plan=plan_ref))
    count = selection['required_windows']
    io.require(sum(len(b['starts']) for b in batches) == count, 'Every preselected reference window required')
    root = Path(__file__).parent
    producers = dataset.dependencies()+[io.pin(root/name) for name in (
        'ground_context_seam_dataset_v1.py', 'ground_reference_ancestry_v1.py',
        'prepare_ground_reference_extension_v1.py', 'run_ground_reference_extension_v1.py',
        'select_normal_axis_reference_sources_v1.py', 'source_player_name_v1.py',
        'audit_history_control_2000947_v3.py', 'current_capture_2000939/capture_readonly_pose_2000947_v5.py')]
    result = dict(schema='ground-context-reference-extension-schedule.v1', producer=io.pin(__file__),
                  sealed_at_unix_ns=time.time_ns(), preserved_schedule=parent_ref, preserved_cohort=cohort_ref,
                  required_original_windows=parent_count, required_additional_windows=count,
                  source_selection=selection_ref, source_policy=policy_ref, batches=batches,
                  recorded_player_identities=identities, producers=producers, original_producers=[],
                  **{k: parent[k] for k in INHERITED}, native_training_qualified=False,
                  conversion_qualified=False, promoted=False)
    frozen(parent_ref, parent)
    io.require(all(io.pin(ref['path']) == ref for ref in producers) and io.pin(args.selection) == selection_ref,
               'Source selection or reference producers changed')
    ref = write(args.out, result)
    frozen(ref, result)
    print(json.dumps(dict(schedule=ref, retained_windows=parent_count, appended_windows=count,
                          total_windows=total_windows(result), batches=len(batches))))


if __name__ == '__main__':
    main()
