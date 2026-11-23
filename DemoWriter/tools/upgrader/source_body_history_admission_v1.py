"""Conservative forgetting bounds for the modeled Aim scalar primitives.

This is conditional on the existing body samples and qualified source actions.
It never infers missing actions, native graph resets, or original pose accuracy.
The starting scalar state may be any valid state: all 256 packed contexts,
arbitrary bounded blend progress/direction and arbitrary previous grip context.
Only actual published body updates may call advance; elapsed demo ticks alone
cannot satisfy these bounds.
"""
from .body_aim_context_sequence_v1 import valid_context
from .source_aim_values_v1 import f32,finite


def settling_updates(duration,interval):
    """Worst progress starts at zero; float32 addition is monotone here."""
    duration=finite(duration,.0001,60);interval=finite(interval,.001,.05)
    elapsed=0.;count=0
    while elapsed<duration:
        elapsed=f32(elapsed+interval);count+=1
        if count>100000:raise ValueError('Bounded blend settling count required')
    return count


class HistoryAdmission:
    def __init__(self,contexts,*,interval,settings,initial_context=None):
        """An exact prior context can narrow the starting set of contexts."""
        if initial_context is not None and not valid_context(initial_context):
            raise ValueError('Explicit bounded prior Aim context required')
        self.initial_context = None if initial_context is None else dict(initial_context)
        self.mapping=contexts;self.interval=finite(interval,.001,.05)
        self.required={
            'hand':settling_updates(settings['hand_ik_seconds'],interval),
            'action':settling_updates(settings['action_seconds'],interval),
            # Unknown previous/current grip can first finish an incoming blend,
            # then return to zero. Two extra updates cover the direction change.
            'grip':2*settling_updates(settings['transition_seconds'],interval)+2,
            'recovery':settling_updates(settings['recovery_out_seconds'],interval),
        }
        self.contexts={(category,kind)for category in range(8)for kind in range(32)}
        if self.initial_context is not None:
            self.contexts = {(self.initial_context['category'], self.initial_context['type'])}
        self.previous_flags={};self.runs={'hand':0,'action':0,'grip':0}
        self.known_at={};self.recovery_run=None;self.recovery_reset_tick=None
        self.last_tick=None;self.updates=0;self.certain_context_changes=[]

    def advance(self,tick,*,weapon,hand_enabled,action_active,action_ending):
        if type(tick)is not int or tick<1 or self.last_tick is not None and tick<=self.last_tick:
            raise ValueError('One ordered published body update required')
        if any(type(v)is not bool for v in (hand_enabled,action_active,action_ending)):
            raise ValueError('Exact evaluated source event flags required')
        selected=set()
        for category,kind in self.contexts:
            row=self.mapping.get(weapon,previous=dict(category=category,type=kind))
            selected.add((row['category'],row['type']))
        if not selected or any(type(v)is not int or not 0<=v<bound
            for row in selected for v,bound in zip(row,(8,32))):
            raise ValueError('Bounded current source contexts required')
        forced=self.contexts.isdisjoint(selected)
        for name,flag in (('hand',hand_enabled),('action',action_active)):
            self.runs[name]=self.runs[name]+1 if self.previous_flags.get(name)==flag else 1
            self.previous_flags[name]=flag
            if self.runs[name]>=self.required[name]:self.known_at.setdefault(name,tick)
        if len(selected)==1:
            self.known_at.setdefault('context',tick)
            self.runs['grip']=self.runs['grip']+1 if selected==self.contexts else 1
            if self.runs['grip']>=self.required['grip']:self.known_at.setdefault('grip',tick)
        else:self.runs['grip']=0
        if forced:
            self.certain_context_changes.append(tick)
            self.recovery_run=1;self.recovery_reset_tick=tick
        elif self.recovery_run is not None:
            # A settled member can start recovering before an unsettled member.
            # Refuse to infer convergence through that conditional trigger.
            if action_ending and any(category==3 for category,_ in selected):
                self.recovery_run=None;self.recovery_reset_tick=None
            else:self.recovery_run+=1
        if self.recovery_run is not None and self.recovery_run>=self.required['recovery']:
            self.known_at.setdefault('recovery',tick)
        self.contexts=selected;self.last_tick=tick;self.updates+=1
        return self.ready

    @property
    def ready(self):
        return set(self.known_at)=={'context','hand','action','grip','recovery'}

    def receipt(self):
        result = dict(required_published_updates=dict(self.required),known_at=dict(self.known_at),
            published_updates=self.updates,last_tick=self.last_tick,ready=self.ready,
            possible_contexts=[dict(category=c,type=t)for c,t in sorted(self.contexts)],
            certain_context_changes=list(self.certain_context_changes),
            recovery_reset_tick=self.recovery_reset_tick,
            initial_state_scope='All256packed current contexts,any valid previous grip context,all blend directions and every bounded progress value. Persistent hand/action targets saturate; known constant grip settles through both possible directions. Recovery requires a certain context change followed by a trigger-free out-duration.',
            native_graph_initialization_qualified=False,source_pose_accuracy_qualified=False)
        if self.initial_context is not None:
            result.update(initial_context=dict(self.initial_context),
                          initial_state_scope='Exact supplied current context with unknown previous grip context and blend states')
        return result
