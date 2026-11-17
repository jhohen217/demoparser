"""Build task-local hand, action, grip-transition and recovery blends.

Inputs are evaluated action/event booleans and a stateful weapon context.
Source selection, planting/crouch fields, pose caches and graph execution are
separate. Initial values must be explicit; a checkpoint does not restart them.
"""
from .body_aim_context_sequence_v1 import valid_context
from .source_aim_context_transition_v1 import AimContextTransition
from .source_aim_values_v1 import Blend,finite,quantized_unit


class AimOverlayValues:
    def __init__(self,*,hand_ik_seconds,action_seconds,transition_seconds,
                 recovery_in_seconds,recovery_out_seconds,initial_context,
                 initial_hand_enabled,initial_action_active,initial_recovery_active):
        if not valid_context(initial_context):raise ValueError('Explicit initial Aim context required')
        self.hand=Blend(hand_ik_seconds,initial_hand_enabled)
        self.action=Blend(action_seconds,initial_action_active,quad=True)
        self.grip=AimContextTransition(transition_seconds=transition_seconds,initial_context=initial_context)
        self.recovery=Blend(recovery_in_seconds,initial_recovery_active)
        self.recovery_in=finite(recovery_in_seconds,.0001,60)
        self.recovery_out=finite(recovery_out_seconds,.0001,60)

    def step(self,seconds,context,*,hand_enabled,action_active,action_ending):
        seconds=finite(seconds,.001,.05)
        if not valid_context(context)or any(type(v)is not bool for v in(hand_enabled,action_active,action_ending)):
            raise ValueError('Evaluated context and explicit action/event flags required')
        selected={k:context[k]for k in('category','type')}
        changed=selected!=self.grip.current
        self.hand.update(seconds,hand_enabled)
        self.action.update(seconds,action_active)
        grip=self.grip.step(seconds,selected)
        if changed:
            self.recovery.set_duration(self.recovery_out)
            self.recovery.update(0,False)
        elif self.recovery.mode==0 and selected['category']==3 and action_ending:
            self.recovery.set_duration(self.recovery_in)
            self.recovery.update(0,True)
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

    def snapshot(self):
        def state(b):return dict(mode=b.mode,elapsed=b.elapsed,duration=b.duration)
        return dict(hand=state(self.hand),action=state(self.action),grip=self.grip.snapshot(),
                    recovery=state(self.recovery))
