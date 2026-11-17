"""Source-driven Aim values for the observed standing idle-C4 -> AK draw.

This builds scalar task inputs, not the animation graph state machine. The
compiled graph supplies blend durations and the hand-IK-disable event window;
the selected draw clip supplies its action-ending event. No recipe bytes are
borrowed. Other actions, initial conditions, crouch and interrupted transitions
remain outside this pilot's admitted scope.
"""
import math
import struct


def f32(value):
    return struct.unpack('<f',struct.pack('<f',value))[0]


def finite(value,low,high):
    if type(value)not in(int,float)or not math.isfinite(value)or not low<=value<=high:
        raise ValueError('Finite bounded animation value required')
    return f32(value)


def quantized_unit(value,bits):
    value=finite(value,0,1)
    if bits not in(8,16):raise ValueError('Observed8/16-bit unit primitive required')
    return math.trunc(f32(f32(value*((1<<bits)-1))+.5))


def angle_raw16(degrees):
    degrees=finite(degrees,-90,90)
    return quantized_unit(f32(f32(degrees-f32(-90))/f32(180)),16)


def source_angles(eye,body):
    """Non-planting source yaw/pitch, with explicitly upright body rotation."""
    if len(eye)!=3 or len(body)!=3:raise ValueError('Three-component source eye/body angles required')
    eye=[finite(v,-360,360)for v in eye];body=[finite(v,-360,360)for v in body]
    if body[0]!=0 or body[2]!=0:raise ValueError('Upright source body required for this aim mapping')
    yaw=(f32(eye[1]-body[1])+180)%360-180
    pitch=(eye[0]+180)%360-180
    yaw=max(-89,min(89,yaw));pitch=max(-89,min(89,pitch))
    return dict(yaw=yaw,pitch=pitch,member74_raw16=angle_raw16(yaw),member78_raw16=angle_raw16(pitch))


class Blend:
    """Current primitive's linear/quad easing, preserving progress on reversal."""
    def __init__(self,duration,initial,*,quad=False):
        self.duration=finite(duration,.0001,60)
        if type(initial)is not bool or type(quad)is not bool:raise ValueError('Explicit blend flags required')
        self.mode=3 if initial else 0;self.elapsed=0.;self.quad=quad

    def weight(self):
        if self.mode==0:return 0.
        if self.mode==3:return 1.
        t=f32(self.elapsed/self.duration)
        if self.quad:
            twice=f32(t+t)
            if t<.5:t=f32(f32(twice*twice)*.5)
            else:
                back=f32(1-f32(twice-1))
                t=f32(f32(f32(1-f32(back*back))*.5)+.5)
        return f32(1-t)if self.mode==1 else t

    def update(self,seconds,enabled):
        seconds=finite(seconds,0,1)
        if type(enabled)is not bool:raise ValueError('Explicit blend target required')
        if (self.mode==0 and enabled)or(self.mode==3 and not enabled):
            self.mode=2 if enabled else 1;self.elapsed=0.
        elif (self.mode==1 and enabled)or(self.mode==2 and not enabled):
            self.mode=2 if enabled else 1;self.elapsed=f32(self.duration-self.elapsed)
        if self.mode in(1,2):
            self.elapsed=f32(self.elapsed+seconds)
            if self.elapsed>=self.duration:
                self.mode=3 if self.mode==2 else 0;self.elapsed=0.
        return self.weight()


class StandingC4AKDraw:
    """One continuous source-clock sequence; initial settled state is required.

    Member names remain runtime offsets. This does not qualify an entity-field
    writer, resource map, complete recipe or other action/weapon histories.
    """
    def __init__(self,*,hand_ik_seconds,action_seconds,transition_seconds,
                 disable_until,action_ending_at,recovery_seconds):
        self.hand=Blend(hand_ik_seconds,True)
        self.action=Blend(action_seconds,False,quad=True)
        from .source_aim_context_transition_v1 import AimContextTransition
        self.transition=AimContextTransition(transition_seconds=transition_seconds,
                                             initial_context=dict(category=5,type=9))
        self.recovery=Blend(recovery_seconds,False)
        self.disable_until=finite(disable_until,0,60)
        self.action_ending_at=finite(action_ending_at,0,60)
        self.age=0.;self.current_context=dict(category=3,type=15)
        self.recovery_started=False

    def step(self,seconds):
        seconds=finite(seconds,.001,.05);self.age=f32(self.age+seconds)
        ending=self.age>=self.action_ending_at
        self.hand.update(seconds,self.age>self.disable_until)
        self.action.update(seconds,not ending)
        grip=self.transition.step(seconds,self.current_context)
        if ending and not self.recovery_started:
            self.recovery.update(0,True);self.recovery_started=True
        if self.recovery.mode in(1,2):self.recovery.update(seconds,self.recovery.mode==2)
        return {
            'member80.raw8':quantized_unit(self.hand.weight(),8),
            'member84.raw8':quantized_unit(self.action.weight(),8),
            'member8c.raw8':quantized_unit(self.recovery.weight(),8),
            'member90.raw8':grip['member90_raw8'],
            'member95.raw3':grip['member95_raw3'],
            'member96.raw5':grip['member96_raw5'],
            'member94.raw1':int(self.hand.mode==2),
        }
