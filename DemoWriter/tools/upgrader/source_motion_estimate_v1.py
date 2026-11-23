"""Declared five-packet motion/intent estimate,not recovered user commands.

Offline conversion permits a two-tick lookahead. A local quadratic fit reduces
position quantization noise. Ground drag inversion is an explicit assumed
physics domain and its residual has a declared uncertainty deadzone.
"""
import math
from statistics import median
from .source_aim_values_v1 import f32,finite
from .source_scene_origin_v1 import origin


def normalized(vector):
    length=math.hypot(*vector)
    return [f32(v/length)for v in vector]if length else [0.,0.,0.]


def local(vector,yaw):
    radians=math.radians(yaw);c,s=math.cos(radians),math.sin(radians)
    return [f32(c*vector[0]+s*vector[1]),f32(-s*vector[0]+c*vector[1]),0.]


def estimate(samples,*,body_yaw,friction,stop_speed,intent_deadzone):
    if len(samples)!=5:raise ValueError('Exactly five consecutive recorded packets required')
    points=[origin(v)for v in samples];now=samples[2]
    friction=finite(friction,0,20);stop=finite(stop_speed,0,1000);dead=finite(intent_deadzone,0,10000)
    entity_friction=finite(now['m_flFriction'],0,10)
    velocity=[f32(sum(w*p[axis]for w,p in zip((-.2,-.1,0.,.1,.2),points))*64.)for axis in(0,1)]
    acceleration=[f32(sum(w*p[axis]for w,p in zip((2.,-1.,-2.,-1.,2.),points))*4096./7.)for axis in(0,1)]
    speed=f32(math.hypot(*velocity));direction=normalized([*velocity,0.])
    if speed>1000 or math.hypot(*acceleration)>30000:raise ValueError('Packet discontinuity exceeds declared motion-estimator domain')
    drag=friction*entity_friction*max(speed,stop)if now['m_fFlags']&1 and speed else 0.
    residual=[f32(a+drag*d)for a,d in zip(acceleration,direction)]
    magnitude=f32(math.hypot(*residual));intent_world=normalized([*residual,0.])if magnitude>dead else [0.,0.,0.]
    intent=local(intent_world,now['m_angEyeAngles'][1]);vdir=local(direction,body_yaw)
    return dict(horizontal_speed=speed,velocity_direction=vdir,intent=intent,
        estimated_world_velocity=velocity,estimated_world_acceleration=acceleration,inferred_acceleration_magnitude=magnitude,
        intent_uncertain_or_zero=magnitude<=dead,lookahead_ticks=2,recorded_usercmd=False,physical_velocity_exact=False)


def fit_ballistic_vertical_velocity(samples, *, takeoff, contact, jump_fraction, gravity_per_tick=12.5):
    """Estimate the server's vertical velocity from a complete 64 Hz source jump.

    Samples are keyed by packet label and contain position, duck amount, and
    movement flags. A full-tick height delta measures average velocity, so
    account for half a tick of gravity. Duck transitions can change the
    recorded origin independently of velocity.
    """
    jump_fraction = finite(jump_fraction, 0.0, 1.0)
    gravity_per_tick = finite(gravity_per_tick, 0.01, 32.0)
    flight = contact - takeoff
    if not 8 <= flight <= 96 or jump_fraction == 1.0:
        raise ValueError('Expected a bounded jump with a recorded subtick press')
    labels = range(takeoff - 1, contact + 1)
    if any(tick not in samples for tick in labels):
        raise ValueError('Complete source jump and contact packets required')
    heights = {tick: finite(samples[tick]['position'][2], -32768.0, 32768.0) for tick in labels}
    duck = {tick: finite(samples[tick]['duck'], 0.0, 1.0) for tick in labels}
    ground = {tick: bool(samples[tick]['flags'] & 1) for tick in labels}
    if not ground[takeoff - 1] or not ground[contact] or any(
            ground[tick] for tick in range(takeoff, contact)):
        raise ValueError('Expected one uninterrupted airborne interval between ground packets')

    starts = []
    for tick in range(takeoff + 1, contact):
        if duck[tick] == duck[tick - 1]:
            average_speed = 64.0 * (heights[tick] - heights[tick - 1])
            starts.append(average_speed + gravity_per_tick * (tick - takeoff - 0.5))
    if len(starts) < 6 or len(starts) * 3 < (flight - 1) * 2:
        raise ValueError('Insufficient full-tick height samples at constant duck amount')
    start_speed = median(starts)
    max_residual = max(abs(speed - start_speed) for speed in starts)
    if not 0.0 < start_speed < 350.0 or max_residual > 1.25:
        raise ValueError('Source height samples do not fit a bounded ballistic jump')

    partial_speed = 64.0 * (heights[takeoff] - heights[takeoff - 1])
    partial_residual = abs(partial_speed - start_speed * (1.0 - jump_fraction))
    if duck[takeoff] != duck[takeoff - 1] or partial_residual > gravity_per_tick:
        raise ValueError('Source takeoff packet does not support the recorded jump fraction')
    contact_step = 64.0 * (heights[contact] - heights[contact - 1])
    contact_rate = start_speed - gravity_per_tick * (flight - 0.5)
    if duck[contact] != duck[contact - 1] or contact_rate >= 0.0 or not contact_rate - 1.25 <= contact_step <= 1.25:
        raise ValueError('Source landing packet does not support the reconstructed descent')

    speed = {tick: f32(start_speed - gravity_per_tick * (tick - takeoff))
             for tick in range(takeoff, contact)}
    speed[contact] = 0.0
    return dict(velocity_z=speed, sample_count=len(starts), max_residual=max_residual,
                takeoff_residual=partial_residual)
