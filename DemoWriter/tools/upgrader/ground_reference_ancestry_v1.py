"""Preserve every reference ancestor when appending source-selected coverage."""
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .ground_context_validation_plan_v1 import validate_schedule as validate_root
from .ground_context_validation_plan_v1 import validate_focus, validate_window_labels
from .run_ground_conditioned_training_v1 import frozen as frozen_root

ROOT_SCHEMA = 'ground-conditioned-native-training-schedule.v1'
LEGACY_EXTENSION = 'ground-context-supplementary-training-schedule.v1'
EXTENSION = 'ground-context-reference-extension-schedule.v1'
INHERITED = ('ground_context_profile', 'eligibility', 'calibration', 'clock_policy',
             'angle_design', 'capture_wrapper', 'minimum_frames_per_window', 'candidate')


def own_count(scope):
    count = scope['required_additional_windows']
    io.require(type(count) is int and count > 0
               and sum(len(b['starts']) for b in scope['batches']) == count,
               'Every declared appended window required')
    return count


def chain(scope):
    """Return oldest-to-newest scopes, rejecting cycles and changed parents."""
    scopes, seen = [scope], set()
    while scopes[-1]['schema'] != ROOT_SCHEMA:
        child = scopes[-1]
        io.require(child['schema'] in (LEGACY_EXTENSION, EXTENSION), 'Known reference ancestry required')
        ref = child['preserved_schedule']
        io.require(ref['path'] not in seen, 'Reference ancestry cannot contain a cycle')
        seen.add(ref['path'])
        actual, parent = io.document(ref['path'])
        io.require(actual == ref, 'Pinned parent reference schedule changed')
        scopes.append(parent)
    scopes.reverse()
    root = scopes[0]
    io.require(root['required_original_windows'] == root['required_additional_windows'] == 50,
               'The original50 plus landing50 root must remain')
    total = 100
    for parent, child in zip(scopes, scopes[1:]):
        io.require(child['required_original_windows'] == total
                   and all(child[k] == parent[k] for k in INHERITED),
                   'All parent windows and original numeric/capture policy must remain exact')
        count = own_count(child)
        if child['schema'] == LEGACY_EXTENSION:
            io.require(total == 100 and count == 10, 'Frozen original110-window extension required')
        else:
            ref, selection = io.document(child['source_selection']['path'])
            io.require(ref == child['source_selection'] and selection['complete']
                       and selection['preserved_schedule'] == child['preserved_schedule']
                       and selection['preserved_training_windows'] == total
                       and selection['required_windows'] == selection['selected_windows'] == count
                       and len(selection['selected']) == count and selection['source_only']
                       and not selection['native_pose_outputs_used']
                       and selection['producer'] == io.pin(Path(__file__).with_name('select_normal_axis_reference_sources_v1.py')),
                       'Exact complete pre-native source selection required for every append')
        total += count
    return scopes


def total_windows(scope):
    scopes = chain(scope)
    return 100+sum(own_count(s) for s in scopes[1:])


def frozen(ref, scope):
    io.require(io.pin(ref['path']) == ref, 'Reference schedule changed')
    scopes = chain(scope)
    root = scopes[0]
    root_ref = ref if len(scopes) == 1 else scopes[1]['preserved_schedule']
    frozen_root(root_ref, root)
    for item in scopes[1:]:
        for producer in item['producers']+item['original_producers']:
            io.require(io.pin(producer['path']) == producer, 'Frozen reference dependency changed')


def validate_schedule(scope, training):
    scopes = chain(scope)
    _, original = io.document(scopes[0]['original_schedule']['path'])
    count = len(original['batches'])+len(scopes[0]['batches'])
    validate_root(scopes[0], training[:count])
    for item in scopes[1:]:
        end = count+len(item['batches'])
        actual = training[count:end]
        io.require(len(actual) == len(item['batches']), 'All appended reference batches required')
        for entry, expected in zip(actual, item['batches']):
            io.require(entry['name'] == expected['name'] and entry['starts'] == expected['starts']
                       and entry['reference_recording'] == expected['source']
                       and entry['reference_kind'] == 'genuine'
                       and entry['ground_history'] == expected['ground_history'],
                       'Every ancestor and appended source/window must remain in original order')
        count = end
    io.require(count == len(training), 'Undeclared reference entries cannot enter calibration')


def checked_batches(scope_ref, scope, cohort_ref, cohort):
    count = own_count(scope)
    state = {ROOT_SCHEMA: 'all_additional50_windows_cold_checked',
             LEGACY_EXTENSION: 'all_supplementary10_windows_cold_checked',
             EXTENSION: 'all_declared_windows_cold_checked'}[scope['schema']]
    io.require(io.pin(cohort_ref['path']) == cohort_ref and cohort['schedule'] == scope_ref
               and cohort['state'] == state and cohort['completed_windows'] == count
               and len(cohort['batches']) == len(scope['batches']),
               'Complete terminal native cohort required for every ancestor')
    entries = []
    for declared, actual in zip(scope['batches'], cohort['batches']):
        io.require(actual['name'] == declared['name'] and actual['starts'] == declared['starts']
                   and actual['ground_history'] == declared['ground_history']
                   and actual['all_requested_labels_present'] and actual['all_source_phase_rows_cold_recomputed']
                   and all(io.pin(actual[k]['path']) == actual[k] for k in ('audit', 'phase_audit', 'observation')),
                   'Exact complete native/source/phase parents required for every batch')
        entries.append(dict(name=declared['name'], reference_kind='genuine',
                            reference_recording=declared['source'], reference_qualification=None,
                            audit=actual['audit'], phase_audit=actual['phase_audit'],
                            starts=declared['starts'], ground_history=declared['ground_history']))
    return entries


def collect_training(scope_ref, scope, cohort_ref, cohort, original_entries):
    if scope['schema'] == ROOT_SCHEMA:
        entries = list(original_entries)
    else:
        parent_ref, parent = io.document(scope['preserved_schedule']['path'])
        parent_cohort_ref, parent_cohort = io.document(scope['preserved_cohort']['path'])
        io.require(parent_ref == scope['preserved_schedule'] and
                   parent_cohort_ref == scope['preserved_cohort'], 'Preserved cohort or schedule changed')
        entries = collect_training(parent_ref, parent, parent_cohort_ref, parent_cohort, original_entries)
    entries.extend(checked_batches(scope_ref, scope, cohort_ref, cohort))
    validate_schedule(scope, entries)
    return entries
