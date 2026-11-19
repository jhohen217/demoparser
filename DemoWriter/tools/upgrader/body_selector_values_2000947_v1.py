"""Current outer initialization/ground/air/ladder dispatch, with explicit roles.

This composes the ground controller; it does not infer missing source intent.
Initialization is an input, not guessed from a displayed pose or packet label.
"""
import copy
from .source_aim_values_v1 import f32,finite
from .body_orientation_values_2000947_v1 import angle_difference
from .stationary_body_values_2000947_v2 import normalize
from .ground_body_values_2000947_v1 import update as ground_update

GROUND={'ground_state','direction','action_start_tick','static_timer_start_tick','plant_start_tick',
        'turn_angle','previous_aim_yaw','was_stationary','rotation_rate'}
EXTRA={'current_move_type','was_on_ground','initialization_flag','air_action'}


def update(previous,*,scene_body_yaw,aim_yaw,on_ground,network_move_type,ground_inputs=None):
    if type(previous)is not dict or set(previous)!=GROUND|EXTRA:raise ValueError('Complete explicit selector/ground state required')
    if type(on_ground)is not bool or type(network_move_type)is not int or not 0<=network_move_type<=255:
        raise ValueError('Actual network move type and grounding flag required')
    if previous['initialization_flag']not in(0,1)or previous['was_on_ground']not in(0,1):raise ValueError('Explicit initialization/ground flags required')
    state=copy.deepcopy(previous);aim=finite(aim_yaw,-180,180);body=normalize(scene_body_yaw)
    velocity=f32(abs(f32(f32(aim-state['previous_aim_yaw'])*64.)));delta=angle_difference(aim,body)
    if abs(delta)>70:
        body=f32(f32(aim-70.)+1.)if delta>0 else f32(f32(aim+70.)-1.)
        delta=angle_difference(aim,body)
    state['air_action']=0;trace=[]
    if state['initialization_flag']or not on_ground and network_move_type!=9:
        body=aim;state.update(current_move_type=2,ground_state=1)
        if state['initialization_flag']:state['air_action']=1
        elif state['was_on_ground']:state['air_action']=2
        trace.append('initialization_copy'if state['initialization_flag']else'air_copy')
    elif network_move_type==9:
        body=aim;state.update(current_move_type=3,ground_state=1);trace.append('ladder_copy')
    else:
        if not state['was_on_ground']:state['air_action']=3
        state['current_move_type']=1
        if type(ground_inputs)is not dict:raise ValueError('Normal ground dispatch needs separately bound movement/weapon/clock inputs')
        result=ground_update({k:state[k]for k in GROUND},scene_body_yaw=scene_body_yaw,aim_yaw=aim,**ground_inputs)
        state.update(result['state']);body=result['body_yaw'];trace.extend(result['trace'])
    state.update(was_on_ground=int(on_ground),initialization_flag=0,previous_aim_yaw=aim)
    return dict(state=state,body_yaw=body,computed_signed_difference=delta,computed_absolute_difference=f32(abs(delta)),
        computed_aim_speed=velocity,trace=trace,source_inputs_qualified=False)
