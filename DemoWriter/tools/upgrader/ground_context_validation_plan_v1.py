"""Retain the original50windows and full207/207/19scopes in the new domain."""
from .current_capture_2000938 import destination_dockcase_v1 as io
from .source_sampled_validation_plan_v2 import validate_training_schedule as original_schedule
from .source_sampled_validation_plan_v2 import validate_window_labels


def validate_schedule(schedule,training):
    io.require(schedule['schema']=='ground-conditioned-native-training-schedule.v1'and
        schedule['required_additional_windows']==50 and schedule['required_original_windows']==50,
        'Declared full original50plus landing50schedule required')
    old_ref,old=io.document(schedule['original_schedule']['path'])
    io.require(old_ref==schedule['original_schedule'],'Original50-window schedule changed')
    count=len(old['batches']);original_schedule(old,training[:count])
    extra=training[count:]
    io.require(len(extra)==len(schedule['batches'])and sum(len(b['starts'])for b in schedule['batches'])==50,
               'Every declared additional landing window required')
    for actual,expected in zip(extra,schedule['batches']):
        io.require(actual['name']==expected['name']and actual['starts']==expected['starts']and
            actual['reference_recording']==expected['source']and actual['reference_kind']=='genuine'and
            actual['ground_history']==expected['ground_history'],'Original ordered source-only landing schedule required')


def validate_focus(mode,starts,spans,required):
    if mode in ('settled-control','landing-control'):
        io.require(len(starts)==len(spans)==9 and spans==[[start+5,start+27]for start in starts]and not required,
                   'Complete nine-window207-pair control required in each declared domain')
    else:
        io.require(mode=='candidate'and starts==[428]and spans==[[437,455]]and
                   required==[[448,449],[449,450],[450,451]],'Unchanged full19candidate/three-critical-pair scope required')
