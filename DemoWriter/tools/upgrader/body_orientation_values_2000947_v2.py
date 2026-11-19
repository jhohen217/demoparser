"""Scoped moving/airborne body primitives; generation inputs remain external."""
from .body_orientation_values_2000947_v1 import angle_difference,moving_yaw
from .source_aim_values_v1 import finite


def airborne_yaw(*,effective_aim_yaw,initialization_flag):
    """The current airborne copy branch, after initialization has cleared."""
    if type(initialization_flag)is not int or initialization_flag!=0:
        raise ValueError('Observed cleared initialization flag required for airborne copy')
    return finite(effective_aim_yaw,-360,360)
