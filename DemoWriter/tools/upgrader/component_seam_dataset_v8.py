"""Preserve complete source/phase loading; bind the current clock label for rates."""
import bisect
from pathlib import Path
from .current_capture_2000938 import destination_dockcase_v1 as io
from .component_seam_dataset_v7 import load_audit, complete_partitions, direction, AIM_BINS
from .component_seam_dataset_v7 import dependencies as original_dependencies
from .source_sampled_aim_v3 import step
from . import component_source_direction_metrics_2000947_v1 as previous

def dependencies():
    return original_dependencies()+[io.pin(Path(__file__).with_name(name)) for name in
        ('component_seam_dataset_v7.py','paired_clock_sampling_diagnostic_2000947_v1.py',
         'observer_time_seam_metrics_v2.py','component_source_direction_metrics_2000947_v1.py')]

def check_dependencies(expected):
    io.require(expected == dependencies(), 'Frozen current clock-format dataset dependencies changed')

def measured_rows(audit, eligibility, starts, policy):
    io.require(eligibility.get('eye_step_bins') is None and eligibility['relative_aim_step_bins'] == AIM_BINS and
               eligibility['aim_step_clock'] == 'observed_source_samplers', 'Predeclared actual source sampler conditioning required')
    rules = {k: v for k, v in eligibility.items() if k not in ('relative_aim_step_bins', 'aim_step_clock')}
    source = {}
    for row in audit['source_phase_rows']:
        source.setdefault(row['label'], row)
    result = []
    for row in previous.measured_rows(audit, rules, starts, policy):
        value = dict(row)
        if value['group'] is not None:
            sampled = step(source[row['previous_demo_label']], source[row['demo_label']])
            io.require(sampled['elapsed_global_seconds'] == value['observer_time']['elapsed_global_seconds'],
                       'Source inputs and native metrics must share the same observed interval')
            index = bisect.bisect_left(AIM_BINS, sampled['direction_step_degrees_per_observer_tick'])
            value['source_sampled_relative_aim_step'] = sampled
            value['group'] += '|sampled_relative_aim_step:' + str(index)
        result.append(value)
    return result
