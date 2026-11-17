"""Build Aim grip-context blends from ordered evaluated weapon contexts.

This is the small native Aim-task blend primitive, not graph evaluation.
The caller supplies an explicit initial context and one step per actual graph
update. A serialization checkpoint copies this state without restarting it.
"""
from .body_aim_context_sequence_v1 import valid_context
from .source_aim_values_v1 import Blend,finite,quantized_unit


class AimContextTransition:
    def __init__(self,*,transition_seconds,initial_context):
        if not valid_context(initial_context):raise ValueError('Explicit initial Aim context required')
        self.duration=finite(transition_seconds,.0001,60)
        self.current={k:initial_context[k]for k in('category','type')}
        self.previous=dict(self.current)
        self.blend=Blend(self.duration,False)

    def step(self,seconds,context):
        seconds=finite(seconds,.001,.05)
        if not valid_context(context):raise ValueError('Evaluated source Aim context required')
        context={k:context[k]for k in('category','type')}
        if context!=self.current:
            # A second switch captures the last current grip and restarts this
            # blend. It does not keep the previous switch's older grip.
            self.previous=dict(self.current)
            self.current=context
            self.blend=Blend(self.duration,False)
        self.blend.update(seconds,self.previous!=self.current)
        if self.blend.mode not in(1,2):self.previous=dict(self.current)
        return dict(member90_raw8=quantized_unit(self.blend.weight(),8),
                    member95_raw3=self.previous['category'],member96_raw5=self.previous['type'])

    def snapshot(self):
        return dict(current=dict(self.current),previous=dict(self.previous),
                    mode=self.blend.mode,elapsed=self.blend.elapsed,duration=self.duration)
