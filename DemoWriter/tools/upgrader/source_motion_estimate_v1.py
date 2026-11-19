"""Declared five-packet motion/intent estimate,not recovered user commands.

Offline conversion permits a two-tick lookahead. A local quadratic fit reduces
position quantization noise. Ground drag inversion is an explicit assumed
physics domain and its residual has a declared uncertainty deadzone.
"""
import math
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
