"""Reconstruct relative Aim from source angles at observed sampler times.

This conditions continuity using source inputs, not the measured bone step.
Scene-angle agreement is checked per row; a fitted packet offset is forbidden.
"""
import math

from .current_capture_2000938 import destination_dockcase_v1 as io
from .native_qangle_blend_2000947_v1 import blend
from .source_aim_values_v1 import source_angles


def angular_error(a, b):
    return max(abs((x-y+180)%360-180) for x,y in zip(a,b))


def body_angles(prediction, clock, catalog, constants):
    io.require(prediction['classification'] in ('native_two_snapshot_blend','exact_history_endpoint'),
               'Observed supported body interpolation branch required')
    endpoints = [catalog[str(clock[str(tick)])] for tick in prediction['endpoints']]
    io.require(len(endpoints) in (1,2), 'One or two original source endpoints required')
    return list(endpoints[0]) if len(endpoints)==1 else blend(endpoints[0],endpoints[1],prediction['alpha'],constants)


def direction(relative):
    pitch, yaw = math.radians(relative['pitch']), math.radians(relative['yaw'])
    return [math.cos(pitch)*math.cos(yaw),math.cos(pitch)*math.sin(yaw),-math.sin(pitch)]


def step(before, after, nominal=1/64):
    elapsed = after['observed_time']-before['observed_time']
    io.require(elapsed > 0 and after['label'] == before['label']+1 and nominal == 1/64,
               'Consecutive actual labels and positive observed sampler interval required')
    a,b = direction(before['source_sampled_relative_aim']),direction(after['source_sampled_relative_aim'])
    cross = [a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]]
    change = math.degrees(math.atan2(math.sqrt(sum(v*v for v in cross)),sum(x*y for x,y in zip(a,b))))
    return dict(previous_label=before['label'],label=after['label'],elapsed_global_seconds=elapsed,
                elapsed_nominal_ticks=elapsed/nominal,direction_step_degrees=change,
                direction_step_degrees_per_observer_tick=change/(elapsed/nominal),
                source_clock_added_offset=0,measured_bone_metrics_used=False)


def source_relative(eye_angles, sampled_body_angles):
    return source_angles(eye_angles,sampled_body_angles)
