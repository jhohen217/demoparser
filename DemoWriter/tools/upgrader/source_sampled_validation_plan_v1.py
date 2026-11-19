"""Keep the complete predeclared training and 207/19 validation scopes."""
from .current_capture_2000938 import destination_dockcase_v1 as io


def validate_training_schedule(schedule, training):
    io.require(schedule['schema'] == 'source-sampled-seam-training-schedule.2000946.v1' and
        sum(len(b['starts']) for b in schedule['batches']) == 50 and len(training) == len(schedule['batches']),
        'All50 original training windows must remain in the declared schedule')
    for declared, actual in zip(schedule['batches'], training):
        io.require(actual['name'] == declared['name'] and actual['starts'] == declared['starts'] and
            actual['reference_recording'] == declared['source'] and actual['reference_kind'] == 'genuine',
            'Every declared source and ordered training window must remain unchanged')


def validate_focus(mode, starts, spans, required):
    if mode == 'independent-control':
        io.require(len(starts) == len(spans) == 9 and
            spans == [[start+5, start+27] for start in starts] and not required,
            'Full nine-window207-pair independent scope required')
    else:
        io.require(mode == 'candidate' and starts == [428] and spans == [[437,455]] and
            required == [[448,449],[449,450],[450,451]], 'Unchanged full19-pair C1 focus and critical pairs required')


def validate_window_labels(native):
    for window in native['running_windows']:
        start = window['requested_tick']
        io.require({row['demo_label'] for row in window['rows']} == set(range(start, start+32)),
                   'All32 selected native labels must be observed in every window')
