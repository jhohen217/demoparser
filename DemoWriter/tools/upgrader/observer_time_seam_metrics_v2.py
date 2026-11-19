"""Proposed observer-time seam measurements; no production gate admission.

Keep every raw all-bone/joint distance/angle maximum and its diagnostic names.
Rates use the independently observed global interval, never world displacement
or pose error. This clock is not a qualified bone-evaluation timestamp. Genuine
calibration and independent held-out playback are required before using rates.
"""
import math
import struct

from .current_capture_2000938 import destination_dockcase_v1 as io
from .paired_clock_sampling_diagnostic_2000947_v1 import describe_pair

METRICS=('root_relative_max_bone_step','root_relative_max_angle_degrees',
         'root_relative_max_joint_step','root_relative_max_joint_angle_degrees')


def float32_ulp(value):
    io.require(type(value)in (int,float)and math.isfinite(value),'Finite native float clock required')
    bits=struct.unpack('<I',struct.pack('<f',abs(value)))[0];exponent=(bits>>23)&255
    io.require(exponent<255,'Finite representable native float clock required')
    return 2.**(-149 if exponent==0 else exponent-127-23)


def measure(previous,row,policy):
    nominal=policy['seconds_per_nominal_tick'];lo=policy['minimum_elapsed_nominal_ticks'];hi=policy['maximum_elapsed_nominal_ticks']
    uncertainty=policy['maximum_clock_quantization_fraction']
    io.require(type(nominal)in (int,float)and math.isfinite(nominal)and .001<=nominal<=.05 and
        type(lo)in (int,float)and type(hi)in (int,float)and .1<=lo<hi<=4 and
        type(uncertainty)in (int,float)and 0<uncertainty<=.1,'Predeclared bounded observer interval policy required')
    pair=describe_pair(previous,row)
    # The retained monotonic wall timer can repeat at its platform resolution.
    # It is a diagnostic only; it never supplies the native-time denominator.
    wall_refusals=[r for r in pair['clock_interval_refusals']if r=='nonpositive_wall_time_delta']
    reasons=[r for r in pair['clock_interval_refusals']if r!='nonpositive_wall_time_delta']
    if pair['label_delta']!=1:reasons.append('skipped_demo_labels')
    elapsed=pair['native_global_time_delta_seconds'];ticks=elapsed/nominal
    if not lo<=ticks<=hi:reasons.append('outside_observer_interval_bounds')
    # Both native timestamps are float32. Bound total endpoint rounding error;
    # a long server uptime must not silently supply an imprecise denominator.
    rounding=.5*(float32_ulp(pair['native_clock_before']['time_candidate'])+
                   float32_ulp(pair['native_clock_after']['time_candidate']))
    fraction=rounding/elapsed if elapsed>0 else None
    if fraction is None or fraction>uncertainty:reasons.append('coarse_native_clock_quantization')
    raw={name:pair['raw_metrics'][name]for name in METRICS}
    io.require(all(type(v)in (int,float)and math.isfinite(v)and v>=0 for v in raw.values()),
               'All four complete nonnegative raw metric families required')
    rates={name+'_per_observer_tick':value/ticks for name,value in raw.items()}if not reasons else None
    return dict(raw_metrics=raw,raw_maximum_bone=pair['maximum_bone'],
        elapsed_global_seconds=elapsed,elapsed_nominal_ticks=ticks,
        clock_rounding_error_bound_seconds=rounding,clock_rounding_error_fraction=fraction,
        observer_time_metrics=rates,eligible=not reasons,refusals=reasons,
        wall_clock_diagnostics=wall_refusals,wall_clock_used_as_denominator=False,
        metric_count=len(raw),all_bone_maximum_retained=True,
        raw_metrics_changed=False,bone_evaluation_timestamp_qualified=False,
        classification_produced=False,production_gate_qualified=False)
