"""All six current ground branches with explicit movement intent and velocity.

Private inputs remain external roles; this does not invent old-demo usercmds.
Only stationary states use the separately qualified planted-turn cosine port.
"""
import copy
import math
from .source_aim_values_v1 import f32,finite
from .body_orientation_values_2000947_v1 import angle_difference,moving_yaw
from .stationary_body_values_2000947_v2 import normalize,update as stationary

EPS=f32(.01)
CARDINALS=(((1.,0.,0.),5),((-1.,0.,0.),1),((0.,-1.,0.),7),((0.,1.,0.),3))
COMPASS=(5,4,3,2,1,8,7,6,5)


def input_vector(forward,left):
    forward=finite(forward,-10000,10000);left=finite(left,-10000,10000)
    length=f32(math.sqrt(f32(f32(left*left)+f32(forward*forward))))
    if length==0:return [0.,0.,0.]
    inverse=f32(1./length)
    return [f32(forward*inverse),f32(left*inverse),0.]


def compass(vector):
    if len(vector)!=3:raise ValueError('Three-component direction required')
    x,y,z=[finite(v,-2,2)for v in vector]
    if -EPS<x<EPS and -EPS<y<EPS:return 0
    length=f32(math.sqrt(f32(f32(x*x)+f32(y*y))))
    if length==0:x=y=0.
    else:
        inverse=f32(1./length);x=f32(x*inverse);y=f32(y*inverse)
    radians=f32(math.atan2(y,x));sector=round(f32(radians/f32(math.pi/4)))
    if not -4<=sector<=4:raise ValueError('Bounded native compass sector required')
    return COMPASS[sector+4]


def plant_direction(state,*,intent,velocity_direction,duck_amount,tick):
    if all(-EPS<v<EPS for v in intent)or all(-EPS<v<EPS for v in velocity_direction)or duck_amount==1:
        return 0
    desired=compass(intent)
    for vector,direction in CARDINALS:
        same=all(abs(f32(a-b))<EPS for a,b in zip(vector,velocity_direction))
        dot=f32(f32(f32(vector[0]*velocity_direction[0])+f32(vector[1]*velocity_direction[1]))+f32(vector[2]*velocity_direction[2]))
        angle=f32(math.acos(max(-1.,min(1.,dot))))
        if not(same or angle<=f32(math.pi/6))or desired!=direction:continue
        if state['ground_state']==6 and state['direction']==direction and tick-state['plant_start_tick']<10:return 0
        return direction
    return 0


def update(previous,*,scene_body_yaw,aim_yaw,horizontal_speed,maxspeed,body_tick,
           weapon_gameplay_state,intent,velocity_direction,duck_amount):
    required={'ground_state','direction','action_start_tick','static_timer_start_tick','plant_start_tick',
              'turn_angle','previous_aim_yaw','was_stationary','rotation_rate'}
    if type(previous)is not dict or set(previous)!=required or previous['ground_state']not in range(1,7):
        raise ValueError('Complete current six-way ground state required')
    if type(body_tick)is not int or not 0<=body_tick<10000000:raise ValueError('Bounded actual body clock required')
    if len(intent)!=3 or len(velocity_direction)!=3:raise ValueError('Explicit three-component movement inputs required')
    intent=[finite(v,-2,2)for v in intent];velocity_direction=[finite(v,-2,2)for v in velocity_direction]
    speed=finite(horizontal_speed,0,1000);maximum=finite(maxspeed,.001,1000);duck=finite(duck_amount,0,1)
    aim=finite(aim_yaw,-180,180);body=normalize(scene_body_yaw);state=copy.deepcopy(previous);trace=[]
    delta=angle_difference(aim,body)
    if abs(delta)>70:
        body=f32(f32(aim-70.)+1.)if delta>0 else f32(f32(aim+70.)-1.)
        delta=angle_difference(aim,body)
    absolute=f32(abs(delta));velocity=f32(abs(f32(f32(aim-state['previous_aim_yaw'])*64.)))

    def move():
        nonlocal body
        body=moving_yaw(previous_body_yaw=body,aim_yaw=aim,horizontal_speed=speed,maxspeed=maximum,elapsed_seconds=1/64)
        state['was_stationary']=0;trace.append('moving_approach')

    def local_stationary():
        nonlocal body,state
        old={k:v for k,v in state.items()if k!='plant_start_tick'}
        result=stationary(old,scene_body_yaw=body,aim_yaw=aim,horizontal_speed=speed,body_tick=body_tick,
            weapon_gameplay_state=weapon_gameplay_state)
        state=dict(result['state'],plant_start_tick=state['plant_start_tick']);body=result['body_yaw'];trace.extend(result['trace'])

    def choose_or_move():
        direction=plant_direction(state,intent=intent,velocity_direction=velocity_direction,duck_amount=duck,tick=body_tick)
        if direction:
            state.update(ground_state=6,direction=direction,action_start_tick=body_tick,plant_start_tick=body_tick)
            trace.append('begin6');move()
        else:move()

    def idle():
        if speed<=10:local_stationary();return
        if speed<15:
            state.update(ground_state=3,direction=0);trace.append('idle_to3');choose_or_move();return
        state.update(ground_state=2,direction=compass(velocity_direction),action_start_tick=body_tick)
        trace.append('begin2');move()

    def moving():
        trace.append('state3')
        if speed<=10:
            state.update(ground_state=1,direction=0,static_timer_start_tick=0);idle()
        else:choose_or_move()

    kind=state['ground_state']
    if kind==1:idle()
    elif kind==2:
        if body_tick-state['action_start_tick']<=6:trace.append('hold2');move()
        elif speed<=10:
            state.update(ground_state=1,direction=0,static_timer_start_tick=0);idle()
        else:state.update(ground_state=3,direction=0);choose_or_move()
    elif kind==3:moving()
    elif kind in(4,5):
        if speed<=10:local_stationary()
        else:state.update(ground_state=3,direction=0);choose_or_move()
    else:
        direction=plant_direction(state,intent=intent,velocity_direction=velocity_direction,duck_amount=duck,tick=body_tick)
        if direction:
            state.update(ground_state=6,direction=direction,action_start_tick=body_tick,plant_start_tick=body_tick)
            trace.append('restart6');move()
        elif body_tick-state['action_start_tick']>12:state.update(ground_state=3,direction=0);moving()
        else:trace.append('hold6');move()
    state['previous_aim_yaw']=aim
    return dict(state=state,body_yaw=body,computed_signed_difference=delta,computed_absolute_difference=absolute,
        computed_aim_speed=velocity,computed_input_direction=compass(intent),trace=trace,source_inputs_qualified=False)
