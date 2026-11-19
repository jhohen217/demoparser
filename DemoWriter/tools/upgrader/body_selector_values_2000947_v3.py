"""Selector API with the actual movement-type role made explicit.

The already measured numerical branch is unchanged. Resolving actual type
from network/private inputs belongs to the separately bound setter policy.
"""
from .body_selector_values_2000947_v2 import update as measured_update


def update(previous,*,scene_body_yaw,aim_yaw,on_ground,actual_move_type,air_action_pulse,ground_inputs=None):
    return measured_update(previous,scene_body_yaw=scene_body_yaw,aim_yaw=aim_yaw,on_ground=on_ground,
        network_move_type=actual_move_type,air_action_pulse=air_action_pulse,ground_inputs=ground_inputs)
