"""Bind all110 training windows and both fresh207-pair controls before sealing."""
import argparse
import json
from pathlib import Path
import time

from .current_capture_2000938 import destination_dockcase_v1 as io
from . import ground_context_seam_dataset_v1 as dataset
from . import ground_context_seam_policy_v3 as policy
from .ground_context_validation_plan_v2 import validate_schedule, validate_focus
from .run_ground_context_supplementary_training_v1 import frozen
from .source_player_name_v1 import resolve


def write(path, value):
    io.require(path.is_absolute() and path.is_relative_to(io.SCRATCH) and not path.exists(),
               'Fresh Dockcase validation artifact required')
    io.ordinary_path(path.parent, (io.SCRATCH,))
    with path.open('x', encoding='utf8', newline='') as stream:
        json.dump(value, stream, indent=2)
        stream.write('\n')
    return io.pin(path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('schedule', 'training-cohort', 'settled-selection', 'landing-selection', 'out-prefix'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args(argv)
    sr, schedule = io.document(args.schedule)
    frozen(sr, schedule)
    cohort_ref, cohort = io.document(args.training_cohort)
    io.require(cohort['schedule'] == sr and cohort['state'] == 'all_supplementary10_windows_cold_checked'
               and cohort['completed_windows'] == 10 and len(cohort['batches']) == len(schedule['batches']),
               'Complete ten-window supplemental cohort required before validation design')
    old_ref, old = io.document(io.SCRATCH/'source-sampled-seam-validation-2000947-v2.design.json')
    hr, histories = io.document(io.SCRATCH/'flat-reference-ground-history-2000947-v2.cohort.json')
    history_by_source = {entry['entry']['source']['sha256']: entry['ground_history']
                         for entry in histories['receipts']}
    training = [dict(entry, ground_history=history_by_source[entry['reference_recording']['sha256']])
                for entry in old['training']]
    base_ref, base = io.document(schedule['preserved_schedule']['path'])
    base_cohort_ref, base_cohort = io.document(schedule['preserved_cohort']['path'])
    io.require(base_ref == schedule['preserved_schedule'] and
               base_cohort_ref == schedule['preserved_cohort'] and base_cohort['schedule'] == base_ref and
               base_cohort['state'] == 'all_additional50_windows_cold_checked' and
               base_cohort['completed_windows'] == 50 and len(base_cohort['batches']) == len(base['batches']),
               'Every prior100 training window must remain complete')
    for declared, actual in zip(base['batches'], base_cohort['batches']):
        io.require(actual['name'] == declared['name'] and actual['starts'] == declared['starts'] and
                   actual['ground_history'] == declared['ground_history'] and
                   actual['all_requested_labels_present'] and actual['all_source_phase_rows_cold_recomputed'] and
                   all(io.pin(actual[name]['path']) == actual[name] for name in ('audit', 'phase_audit', 'observation')),
                   'All original landing reference parents and source histories must remain exact')
        training.append(dict(name=declared['name'], reference_kind='genuine',
                             reference_recording=declared['source'], reference_qualification=None,
                             audit=actual['audit'], phase_audit=actual['phase_audit'],
                             starts=declared['starts'], ground_history=declared['ground_history']))
    for declared, actual in zip(schedule['batches'], cohort['batches']):
        io.require(actual['name'] == declared['name'] and actual['starts'] == declared['starts']
                   and actual['ground_history'] == declared['ground_history']
                   and actual['all_requested_labels_present'] and actual['all_source_phase_rows_cold_recomputed']
                   and all(io.pin(actual[name]['path']) == actual[name]
                           for name in ('audit', 'phase_audit', 'observation')),
                   'Every declared complete landing batch and exact cold-checked parent required')
        training.append(dict(name=declared['name'], reference_kind='genuine',
                             reference_recording=declared['source'], reference_qualification=None,
                             audit=actual['audit'], phase_audit=actual['phase_audit'],
                             starts=declared['starts'], ground_history=declared['ground_history']))
    validate_schedule(schedule, training)
    io.require(args.out_prefix.is_absolute() and args.out_prefix.is_relative_to(io.SCRATCH),
               'Dockcase validation prefix required')
    io.ordinary_path(args.out_prefix.parent, (io.SCRATCH,))
    template_ref, template = io.document(io.SCRATCH/'landing-draw-diagnostic-2000947-v1.plan.json')
    controls, capture_plans, selection_refs = {}, {}, []
    sources = set()
    for mode, path in (('settled', args.settled_selection), ('landing', args.landing_selection)):
        xr, selection = io.document(path)
        io.require(selection['schema'] == 'ground-context-independent-source-selection.2000947.v1'
                   and selection['producer'] in [io.pin(Path(__file__).with_name(name)) for name in
                       ('select_ground_context_controls_v1.py', 'select_ground_context_controls_v2.py')]
                   and selection['mode'] == mode and selection['source_only']
                   and not selection['native_pose_outputs_used'] and selection['required_pairs'] == 207,
                   'Exact pre-native source-only full control selection required')
        source = selection['source']
        key = source['bytes'], source['sha256']
        io.require(key not in sources and all(key != (e['reference_recording']['bytes'],
                   e['reference_recording']['sha256']) for e in training),
                   'Each fresh control source must differ from every training source and the other control')
        sources.add(key)
        name = mode+'-control'
        starts, spans = selection['starts'], selection['focus_spans']
        validate_focus(name, starts, spans, [])
        observation = str(args.out_prefix)+'-'+name
        io.require(not Path(observation).exists(), 'Independent native output cannot predate its seal')
        ground_ref, ground = io.document(selection['ground_history']['path'])
        io.require(ground_ref == selection['ground_history'] and ground['source'] == source,
                   'Exact fresh-control original ground history required')
        identity = resolve(source, ground['pawn'], ground['pawn_wire_handle'], starts[0],
                           Path(str(args.out_prefix)+'.name-query.json'))
        capture_plans[name] = write(Path(str(args.out_prefix)+'.'+name+'-plan.json'),
            dict(template, source=source, original_source=source, previous=template_ref,
                 windows=[dict(start=start, end=start+31) for start in starts], source_selection=xr,
                 candidate_run=False, calibration=False, source_previously_inspected=False,
                 purpose='Fresh full207-pair '+mode+' source control. Native process must start after the contextual calibration seal.'))
        controls[name] = dict(reference_kind='genuine', reference_recording=source,
            reference_qualification=None, control_recording=selection['control_recording'],
            starts=starts, focus_spans=spans, observation=str(Path(observation)/'result.json'),
            source_selection=xr, ground_history=ground_ref,
            expected_ground_domain=selection['expected_ground_domain'], follow_player=identity['name'],
            recorded_player_identity=identity, require_fresh_process_after_calibration=True)
        selection_refs.append(xr)
    original = io.document(io.ROOT/'DemoWriter/reports/build-transition-2000938-20261029/DICER-r22-full-source-boundaries-v1.json')[1]['source']
    candidate_history = io.pin(io.SCRATCH/'r22-pawn152-ground-history-2000947-v2/result.json')
    candidate_observation = Path(str(args.out_prefix)+'-candidate')/'result.json'
    io.require(not candidate_observation.parent.exists(), 'Candidate native output cannot predate its seal')
    capture_plans['candidate'] = write(Path(str(args.out_prefix)+'.candidate-plan.json'),
        dict(template, source=schedule['candidate'], original_source=original, previous=template_ref,
             windows=[dict(start=428, end=459)], candidate_run=True, calibration=False,
             source_previously_inspected=True, purpose='Unchanged C1full19-pair test after both full207-pair controls pass.'))
    root = Path(__file__).parent
    context_ref, context_requirements = io.document(io.SCRATCH/'ground-context-complete100-calibration-readiness-2000947-v1.json')
    design = dict(schema='ground-context-seam-validation-design.2000947.v1', producer=io.pin(__file__),
        sealed_at_unix_ns=time.time_ns(), previous_policy=old_ref, original_ground_cohort=hr,
        policy_producer=io.pin(policy.__file__), dataset=io.pin(dataset.__file__),
        scope_validator=io.pin(root/'ground_context_validation_plan_v2.py'),
        source_context_requirements=context_ref, required_landing_control_groups=context_requirements['candidate_source_groups_required'],
        dataset_dependencies=dataset.dependencies(), training_schedule=sr, training_cohort=cohort_ref,
        training=training, ground_context_profile=schedule['ground_context_profile'],
        required_ground_domains=list(dataset.REQUIRED_DOMAINS),
        calibration_math=io.pin(root/'calibrate_component_observer_seams_v8.py'),
        comparison_math=io.pin(root/'compare_component_observer_seams_v8.py'),
        preserved_settled_calibration=io.pin(io.SCRATCH/'source-sampled-seam-validation-2000947-v2.calibration.json'),
        preserved_independent_result=io.pin(io.SCRATCH/'source-sampled-seam-validation-2000947-v2.independent-result.json'),
        preserved_candidate_result=io.pin(io.SCRATCH/'source-sampled-seam-validation-2000947-v2.candidate-result.json'),
        eligibility=old['eligibility'], clock_policy=old['clock_policy'], calibration=old['calibration'],
        minimum_frames_per_window=64, capture_wrappers=old['capture_wrappers'], controls=controls,
        candidate=schedule['candidate'], candidate_capture=dict(old['candidate_capture'],
            candidate_observation=str(candidate_observation), ground_history=candidate_history),
        capture_plans=capture_plans, all_original_numeric_formulas_and_scopes_retained=True,
        global_converter_qualified=False, promoted=False)
    validate_focus('candidate', [428], [design['candidate_capture']['focus_labels']],
                   design['candidate_capture']['required_focus_pairs'])
    frozen(sr, schedule)
    io.require(io.pin(args.training_cohort) == cohort_ref and all(io.pin(ref['path']) == ref
               for ref in selection_refs), 'Completed cohort or source selections changed')
    result = write(Path(str(args.out_prefix)+'.design.json'), design)
    policy.design_at(result['path'])
    print(json.dumps(dict(design=result, training_windows=110,
                          independent_pairs_each=207, candidate_pairs=19)))


if __name__ == '__main__':
    main()
