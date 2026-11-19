"""Current stationary body states1/4/5; movement and initialization are external.

Every input is explicit. No native output angle or timer seeds an update.
The installed updater's outer angle clamp precedes the selected ground branch.
"""
import copy
import math
from .source_aim_values_v1 import f32,finite
from .tier0_cosf_values_2000947_v1 import cosf
from .body_orientation_values_2000947_v1 import angle_difference


def normalize(value):
    value=finite(value,-100000,100000)
    if -180<=value<=180:return value
    cycles=math.floor(f32(f32(value*f32(1/360))+.5))
    return f32(max(-180.,min(180.,f32(value-f32(f32(cycles)*360.)))))


def ease(value):
    """Literal scalar order of the47-tick branch; using the byte-bound tier0 cosine port."""
    value=f32(value);twice=f32(value+value);halfpi=f32(math.pi/2)
    if value<.5:return f32(f32(1.-cosf(f32(twice*halfpi)))*.5)
    x=f32(f32(1.-f32(twice-1.))*halfpi)
    cosine=cosf(x);back=f32(1.-cosine)
    return f32(f32(f32(1.-back)*.5)+.5)


def update(previous,*,scene_body_yaw,aim_yaw,horizontal_speed,body_tick,weapon_gameplay_state):
    required={'ground_state','direction','action_start_tick','static_timer_start_tick',
              'turn_angle','previous_aim_yaw','was_stationary','rotation_rate'}
    if type(previous)is not dict or set(previous)!=required:raise ValueError('Complete explicit stationary state required')
    if previous['ground_state']not in(1,4,5):raise ValueError('Only stationary states1/4/5 are implemented')
    if type(body_tick)is not int or not 0<=body_tick<10000000:raise ValueError('Actual bounded body clock required')
    if weapon_gameplay_state is not None and(type(weapon_gameplay_state)is not int or not 0<=weapon_gameplay_state<65536):
        raise ValueError('Explicit current weapon gameplay state or absent weapon required')
    speed=finite(horizontal_speed,0,10);aim=finite(aim_yaw,-180,180);body=normalize(scene_body_yaw)
    oldaim=finite(previous['previous_aim_yaw'],-180,180)
    velocity=f32(abs(f32(f32(aim-oldaim)*64.)))
    delta=angle_difference(aim,body)
    if abs(delta)>70:
        body=f32(f32(aim-70.)+1.)if delta>0 else f32(f32(aim+70.)-1.)
        delta=angle_difference(aim,body)
    absolute=f32(abs(delta));state=copy.deepcopy(previous)
    trace=[]

    def begin(kind):
        state.update(ground_state=kind,direction=0,action_start_tick=body_tick,turn_angle=delta)

    def turn():
        nonlocal body
        elapsed=body_tick-state['action_start_tick']
        if elapsed<0:raise ValueError('Turn clock cannot precede its start')
        rate=f32(f32(absolute*.5)*16.)
        if elapsed<12:rate=f32(f32(f32(elapsed+1)/12.)*f32(rate-0.))
        step=min(f32(f32(1/64)*rate),absolute)
        if delta<0:step=f32(-step)
        body=f32(body+step);state['rotation_rate']=f32(step/f32(1/64))
        if abs(state['rotation_rate'])<16:state.update(ground_state=1,direction=0,static_timer_start_tick=0)
        else:state['was_stationary']=1
        trace.append('turn5')

    def idle():
        trace.append('idle1')
        if absolute<=5:
            state['static_timer_start_tick']=0;state['was_stationary']=1;return
        if absolute>30 or velocity>=45:begin(5);turn();return
        if not(velocity<5 and state['static_timer_start_tick']!=0):state['static_timer_start_tick']=body_tick
        if body_tick-state['static_timer_start_tick']<96:state['was_stationary']=1;return
        if weapon_gameplay_state==300 or delta>=30 or velocity>=45:begin(5);turn();return
        begin(4);plant()

    def plant():
        nonlocal body
        trace.append('plant4')
        if absolute>30 or velocity>=45:begin(5);turn();return
        elapsed=body_tick-state['action_start_tick']
        if elapsed<0:raise ValueError('Plant clock cannot precede its start')
        if elapsed>85:
            state.update(ground_state=1,direction=0,static_timer_start_tick=0);idle();return
        before=ease(f32(f32(elapsed)/47.));after=ease(f32(f32(elapsed+1)/47.))
        weight=max(f32(after-before),0.)
        body=f32(f32(weight*state['turn_angle'])+body);state['was_stationary']=1

    if state['ground_state']==1:idle()
    elif state['ground_state']==4:plant()
    else:turn()
    state['previous_aim_yaw']=aim
    return dict(state=state,body_yaw=body,computed_signed_difference=delta,
        computed_absolute_difference=absolute,computed_aim_speed=velocity,trace=trace,
        horizontal_speed=speed,source_branch_selection_qualified=False)
