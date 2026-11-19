"""Current moving-body approach primitive, separate from branch/clock choice.

The complete43instruction client/server pairing is retained in the static
body-yaw proof. This numerical port does not decide a ground state, evaluate
recoil, select a generation tick or replace the original scene field stream.
Native numerical equivalence is still required before converter admission.
"""
import math

from .source_aim_values_v1 import f32,finite


def angle_difference(destination,source):
    destination=finite(destination,-720,720);source=finite(source,-720,720)
    delta=f32(math.fmod(f32(destination-source),360.))
    if destination>source:
        if delta>=180:delta=f32(delta-360.)
    elif delta<=-180:delta=f32(delta+360.)
    return delta


def moving_yaw(*,previous_body_yaw,aim_yaw,horizontal_speed,maxspeed,elapsed_seconds):
    """Evaluate only the selected moving approach; return an unwrapped yaw."""
    previous_body_yaw=finite(previous_body_yaw,-720,720);aim_yaw=finite(aim_yaw,-360,360)
    horizontal_speed=finite(horizontal_speed,0,1000);maxspeed=finite(maxspeed,.001,1000)
    elapsed_seconds=finite(elapsed_seconds,0,.05)
    delta=angle_difference(previous_body_yaw,aim_yaw)
    delta=max(-45.,min(45.,delta))
    rate=f32(f32(f32(horizontal_speed/maxspeed)*80.)+55.)
    step=f32(elapsed_seconds*rate)
    remaining=min(0.,f32(delta+step))if delta<0 else max(0.,f32(delta-step))
    return f32(aim_yaw+remaining)
