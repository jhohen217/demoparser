"""Seal all original50 and additional50 source-selected native training windows."""
import argparse
import collections
import json
from pathlib import Path
import time

from .current_capture_2000938 import destination_dockcase_v1 as io
from . import ground_context_seam_dataset_v1 as dataset
from .source_player_name_v1 import resolve


def write(path, data):
    io.require(path.is_absolute() and path.is_relative_to(io.SCRATCH) and not path.exists(),
               'Fresh Dockcase training artifact required')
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
    sr, selection = io.document(args.selection)
    io.require(selection['schema'] == 'landing-training-source-only-selection.2000947.v1'
               and selection['complete'] and selection['selected_windows'] == 50
               and len(selection['selected']) == 50 and not selection['native_pose_outputs_used']
               and selection['producer'] == io.pin(Path(__file__).with_name('select_landing_training_sources_v2.py')),
               'Complete exact pre-native source-only fifty-window selection required')
    policy_ref, policy = io.document(selection['policy']['path'])
    io.require(policy_ref == selection['policy'], 'Predeclared source policy changed')
    old_ref, old = io.document(policy['previous_training_schedule']['path'])
    io.require(old_ref == policy['previous_training_schedule']
               and sum(len(b['starts']) for b in old['batches']) == 50,
               'Complete original fifty-window schedule required')
    for ref in old['producers']:
        io.require(io.pin(ref['path']) == ref, 'Frozen original training producer changed')
    template_ref, template = io.document(io.SCRATCH/'landing-draw-diagnostic-2000947-v1.plan.json')
    root = Path(__file__).parent
    producers = dataset.dependencies() + [io.pin(root/name) for name in (
        'ground_context_seam_dataset_v1.py', 'ground_context_seam_policy_v1.py',
        'prepare_ground_conditioned_training_v1.py', 'source_player_name_v1.py',
        'run_ground_conditioned_training_v1.py',
        'select_landing_training_sources_v1.py', 'select_landing_training_sources_v2.py',
        'inspect_draw_control_coverage_v3.py',
        'audit_history_control_2000947_v3.py',
        'current_capture_2000939/capture_readonly_pose_2000947_v5.py')]
    grouped = collections.OrderedDict()
    for row in selection['selected']:
        io.require(not row['source_ineligibility'], 'Rejected source repetition cannot enter training')
        grouped.setdefault(row['source']['sha256'], []).append(row)
    batches, identities = [], []
    for rows in grouped.values():
        source = rows[0]['source']
        gr, ground = io.document(rows[0]['ground_history']['path'])
        io.require(gr == rows[0]['ground_history'] and ground['source'] == source,
                   'Same original source ground history required')
        identity = resolve(source, ground['pawn'], ground['pawn_wire_handle'], rows[0]['start'],
                           args.out.with_name(args.out.stem+'.name-query.json'))
        identities.append(identity)
        starts = [r['start'] for r in rows]
        io.require(starts == sorted(set(starts)), 'Unique increasing source windows required')
        for offset in range(0, len(rows), 2):
            selected = rows[offset:offset+2]
            name = args.out.stem+f'-batch{len(batches):02d}'
            prefix = args.out.with_name(name)
            io.require(not prefix.exists(), 'Native training output must not predate its schedule')
            plan = dict(template, source=source, original_source=source, previous=template_ref,
                        windows=[dict(start=r['start'], end=r['end']) for r in selected],
                        source_selection=sr, source_previously_inspected=True,
                        purpose='Additional genuine landing calibration, selected from source before native poses. Original50windows,numeric formulas and complete207/207/19validation scopes retained.',
                        candidate_run=False, calibration=True, conversion_qualified=False)
            plan_ref = write(Path(str(prefix)+'.plan.json'), plan)
            batches.append(dict(name=name, source=source, control_recording=selected[0]['control'],
                                starts=[r['start'] for r in selected], output_prefix=str(prefix),
                                ground_history=gr, follow_player=identity['name'], capture_plan=plan_ref))
    io.require(sum(len(b['starts']) for b in batches) == 50, 'Full additional50-window native schedule required')
    io.require(all(io.pin(ref['path']) == ref for ref in producers+old['producers'])
               and io.pin(args.selection) == sr, 'Frozen inputs changed while preparing schedule')
    result = dict(schema='ground-conditioned-native-training-schedule.v1', producer=io.pin(__file__),
                  sealed_at_unix_ns=time.time_ns(), original_schedule=old_ref,
                  original_producers=old['producers'], producers=producers, source_selection=sr,
                  source_policy=policy_ref, ground_context_profile=policy['ground_context_profile'],
                  required_original_windows=50, required_additional_windows=50,
                  batches=batches, recorded_player_identities=identities,
                  eligibility=old['eligibility'], calibration=old['calibration'],
                  clock_policy=old['clock_policy'], minimum_frames_per_window=64,
                  candidate=old['candidate'], angle_design=old['angle_design'],
                  capture_wrapper=template['wrapper'],
                  native_training_qualified=False, conversion_qualified=False, promoted=False)
    ref = write(args.out, result)
    print(json.dumps(dict(report=ref, additional_windows=50, batches=len(batches))))


if __name__ == '__main__':
    main()
