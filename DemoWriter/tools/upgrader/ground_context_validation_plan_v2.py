"""Require all prior100references plus the ten preselected coverage additions."""
from .current_capture_2000938 import destination_dockcase_v1 as io
from .ground_context_validation_plan_v1 import validate_schedule as original_schedule
from .ground_context_validation_plan_v1 import validate_focus, validate_window_labels


def validate_schedule(schedule, training):
    io.require(schedule['schema'] == 'ground-context-supplementary-training-schedule.v1'
               and schedule['required_original_windows'] == 100
               and schedule['required_additional_windows'] == 10,
               'All prior100windows plus ten supplementary references required')
    parent_ref, parent = io.document(schedule['preserved_schedule']['path'])
    io.require(parent_ref == schedule['preserved_schedule'], 'Preserved100-window schedule changed')
    old_ref, old = io.document(parent['original_schedule']['path'])
    io.require(old_ref == parent['original_schedule'], 'Original50-window schedule changed')
    original_count = len(old['batches'])+len(parent['batches'])
    original_schedule(parent, training[:original_count])
    extra = training[original_count:]
    io.require(len(extra) == len(schedule['batches'])
               and sum(len(b['starts']) for b in schedule['batches']) == 10,
               'Every declared supplementary window required')
    for actual, expected in zip(extra, schedule['batches']):
        io.require(actual['name'] == expected['name'] and actual['starts'] == expected['starts']
                   and actual['reference_recording'] == expected['source']
                   and actual['reference_kind'] == 'genuine'
                   and actual['ground_history'] == expected['ground_history'],
                   'Exact source-only supplementary schedule and ground history required')
