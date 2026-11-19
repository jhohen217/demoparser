"""Unchanged source-direction grouping with the current clock-format binding."""
import math
from .current_capture_2000938 import destination_dockcase_v1 as io
from .native_label_seam_screen_v1 import boundary_rows
from .observer_time_seam_metrics_v2 import measure

def direction(row):
    motion = row['source_kinematics']
    speed = motion['planar_step_per_server_tick']
    io.require(type(speed) in (int, float) and math.isfinite(speed) and speed >= 0,
               'Finite recorded planar motion required')
    if speed <= .01:
        return 'stationary'
    angle = motion['movement_relative_body_degrees']
    io.require(type(angle) in (int, float) and math.isfinite(angle) and -180 <= angle <= 180,
               'Recorded movement relative to body yaw required')
    if -45 <= angle < 45:
        return 'forward'
    if 45 <= angle < 135:
        return 'left'
    if -135 <= angle < -45:
        return 'right'
    return 'backward'


def measured_rows(audit, eligibility, starts, policy):
    io.require(eligibility['movement_clock'] == 'source_packet_origins'
               and eligibility['motion_direction_sectors'] is True,
               'Explicit recorded body-motion direction conditioning required')
    io.require(policy['seconds_per_nominal_tick'] == audit['epoch_proof']['declared_server_interval'],
               'Observer rate units must use the actual declared server interval')
    first = {}
    for row in audit['rows']:
        first.setdefault(row['demo_label'], row)
    output = []
    for row in boundary_rows(audit, eligibility, starts):
        value = dict(row)
        if row['group'] is not None:
            previous, current = first[row['previous_demo_label']], first[row['demo_label']]
            before, after = direction(previous), direction(current)
            # Sector boundaries are continuous motion, not exclusions. Keep
            # their metrics and classify by the current recorded direction.
            value['movement_direction_transition'] = before != after
            value['group'] += '|direction:' + after
            value['observer_time'] = measure(previous, current, policy)
            if not value['observer_time']['eligible']:
                value['group'], value['exclusion'] = None, 'observer_clock_interval'
        output.append(value)
    return output
