"""Explicit draft body-frame policy; no claim of complete native equivalence.

Packet displacement estimates movement. Air/moving numeric primitives are
known current rules, but source branch selection and the old recoil transfer
remain draft inputs. Stationary motion is retained from the original body.
"""
import math
from .source_aim_values_v1 import f32
from .body_orientation_values_2000947_v1 import angle_difference,moving_yaw
from .recoil_evaluator_values_2000947_v1 import service

def wrap(value):return f32((f32(value)+180.)%360.-180.)

def target_aim(current,previous,server_tick):
    if previous is None:raise ValueError('Immediately preceding recorded source tick required')
    angle=previous['m_aimPunchAngle'];velocity=previous['m_aimPunchAngleVel']
    if any(v is None for v in(angle,velocity,previous['m_aimPunchTickBase'],previous['m_aimPunchTickFraction'])):
        raise ValueError('Explicit recorded legacy recoil base required')
    when=dict(tick=server_tick+1,fraction=0.)
    zero=not any(angle)and not any(velocity)
    punch=[0.,0.,0.]if zero else service(dict(angle=angle,velocity=velocity,time=dict(tick=previous['m_aimPunchTickBase'],fraction=previous['m_aimPunchTickFraction'])),
        dict(angle=[0.,0.,0.],time=when),when,doubled=True)['angle']
    eye=current['m_angEyeAngles'];yaw=wrap(f32(eye[1]+punch[1]));pitch=max(f32(-89.9),min(f32(89.9),wrap(f32(eye[0]+punch[0]))))
    return dict(yaw=yaw,pitch=pitch,punch=punch,evaluation_time=when,zero_base_fast_path=zero,
        translation_role='Legacy single base as current predictable base; target unpredictable branch zero. Explicit draft conversion, not old-engine equivalence.')

def step(*,source_body,previous_source_body,previous_converted_yaw,aim_yaw,displacement_xy,maxspeed,on_ground,move_type):
    if any(type(v)not in(int,float)or not math.isfinite(v)for v in[*source_body,*previous_source_body,*displacement_xy,previous_converted_yaw,aim_yaw]):
        raise ValueError('Finite source-derived body inputs required')
    speed=f32(math.hypot(*displacement_xy)*64.)
    if move_type!=2:
        return dict(yaw=wrap(previous_converted_yaw+angle_difference(source_body[1],previous_source_body[1])),branch='retain_nonwalking_source_turn',estimated_speed=speed,native_branch_qualified=False)
    if speed>1000:
        return dict(yaw=wrap(source_body[1]),branch='source_discontinuity_seed',estimated_speed=speed,native_branch_qualified=False)
    if not on_ground:
        return dict(yaw=wrap(aim_yaw),branch='airborne_copy_with_declared_cleared_initialization',estimated_speed=speed,native_branch_qualified=False)
    if speed<=.01:
        return dict(yaw=wrap(previous_converted_yaw+angle_difference(source_body[1],previous_source_body[1])),branch='retain_stationary_source_turn',estimated_speed=speed,native_branch_qualified=False)
    difference=abs(angle_difference(previous_converted_yaw,aim_yaw))
    if difference<=55./64.:
        # For every nonnegative speed/positive maximum, the current moving
        # approach consumes this difference. No fabricated speed is supplied.
        return dict(yaw=wrap(aim_yaw),branch='moving_speed_independent_finish',estimated_speed=speed,native_branch_qualified=False)
    if maxspeed is None or not 0<maxspeed<=1000:
        return dict(yaw=wrap(previous_converted_yaw+angle_difference(source_body[1],previous_source_body[1])),branch='retain_source_turn_unresolved_weapon_maximum',estimated_speed=speed,native_branch_qualified=False)
    value=moving_yaw(previous_body_yaw=previous_converted_yaw,aim_yaw=aim_yaw,horizontal_speed=speed,maxspeed=maxspeed,elapsed_seconds=1/64)
    return dict(yaw=wrap(value),branch='moving_from_packet_displacement_estimate',estimated_speed=speed,target_weapon_maximum=maxspeed,native_branch_qualified=False)
