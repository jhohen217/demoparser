"""A compiled knife idle-cycle template and the pinned weapon driver's timer.

Only the known default-knife topology is accepted. This combines clock
primitives and a numeric variation selector; it is not a graph interpreter.
"""
import math

from .build_viewmodel_draw_timing_v1 import f32,fraction_time,pack_tree,sync_time
from .source_action_timing_v1 import selected_clip_nodes
from .weapon_idle_driver_2000943_v1 import driver_profile


def idle_profile(graph,clips):
    pairs=list(zip(graph['m_nodePaths'],graph['m_nodes']))
    def node(path,kind):
        found=[n for p,n in pairs if p==path and n['_class']==kind]
        if len(found)!=1:raise ValueError('One compiled knife idle template node required: '+path)
        return found[0]
    idle=node('actions/Idle/SM/Idle','CNmStateNode::CDefinition')
    events=idle['m_timedRemainingEvents']
    if (idle['m_bUseActualElapsedTimeInStateForTimedEvents'] or len(events)!=1
        or events[0]['m_ID']!='WPN_IDLE_COMPLETE' or events[0]['m_comparisionOperator']!='LessThanEqual'):
        raise ValueError('Compiled knife idle event is not qualified')
    selector=node('actions/Idle/SM/IdleBreaker/Parameterized Clip Selector','CNmParameterizedClipSelectorNode::CDefinition')
    if (selector['m_bHasWeightsSet'] or selector['m_optionWeights']
        or graph['m_controlParameterIDs'][selector['m_parameterNodeIdx']]!='idle_variation'):
        raise ValueError('Knife idle variation needs a different selection primitive')
    options=[]
    for option_index,index in enumerate(selector['m_optionNodeIndices']):
        selected=graph['m_nodes'][index]
        if selected['_class']!='CNmClipNode::CDefinition':raise ValueError('Direct installed idle clips required')
        if selected['m_nDataSlotIdx']==-1 and selector['m_bIgnoreInvalidOptions']:continue
        resource,clip=selected_clip_nodes(graph,clips,[selected]);sync_time(clip,0)
        options.append(dict(resource=resource,clip=clip,option_index=option_index))
    if not options:raise ValueError('No installed knife idle choices')
    def transition(path):
        value=node(path,'CNmTransitionNode::CDefinition')
        if (value['m_blendWeightEasing']!='Linear' or value['m_transitionOptions']['m_flags']!=0
            or value['m_nDurationOverrideNodeIdx']!=-1 or value['m_timeOffsetOverrideNodeIdx']!=-1
            or value['m_flTimeOffset']!=0 or value['m_flDuration']<=0):
            raise ValueError('Unqualified knife idle transition')
        return value['m_flDuration']
    entering=transition('actions/Idle/SM/Global Transitions/IdleBreaker')
    returning=transition('actions/Idle/SM/Transition Conduit/Transition')
    complete=node('actions/Idle/SM/Transition Conduit/State Completed','CNmStateCompletedConditionNode::CDefinition')
    breaker=node('actions/Idle/SM/IdleBreaker','CNmStateNode::CDefinition')
    if (complete['m_nSourceStateNodeIdx']!=breaker['m_nNodeIdx']
        or complete['m_nTransitionDurationOverrideNodeIdx']!=-1
        or complete['m_flTransitionDurationSeconds']!=returning):
        raise ValueError('Unqualified idle-breaker completion primitive')
    return dict(options=options,enter_duration=entering,return_duration=returning,
        idle_complete_remaining=events[0]['m_flTimeValueSeconds'])


class PureClipTransition:
    """Unsynchronized state-machine transition; previous is not layer history."""
    def __init__(self,source,target,duration,step,*,loops=False):
        self.source,self.target,self.duration,self.step=source,target,duration,step
        self.loops=loops;self.progress=self.target_time=self.time=0.0;self.first=True;self.done=False

    def advance(self):
        previous_target=self.target_time
        self.target_time=f32(self.target_time+f32(self.step/self.target))
        if self.loops and self.target_time>1:self.target_time=f32(self.target_time-int(self.target_time))
        self.progress=f32(self.progress+f32(self.step/self.duration));self.done=self.progress>=1
        if self.first or self.done:
            before,after=previous_target,self.target_time
        else:
            before=self.time
            duration=f32(self.source+f32(f32(self.target-self.source)*self.progress))
            self.time=f32(f32(before+f32(self.step/duration))%1)
            after=self.time
        self.first=False;return before,after


class KnifeIdleClock:
    def __init__(self,base,graph,clips,*,weapon_index,interval,action_scale,active_state,attack):
        if type(weapon_index) is not int or not 0<weapon_index<16384:
            raise ValueError('Exact knife entity index required for idle variation')
        self.base=base;self.profile=idle_profile(graph,clips);self.driver=driver_profile()
        self.index=weapon_index;self.interval=interval;self.step=f32(interval*action_scale)
        self.active_state=active_state;self.attack=attack;self.next_tick=base.next_tick
        self.root=base.root;self.mode='base';self.pending=False;self.variation=None
        self.idle_seconds=0.0;self.idle_time=0.0;self.last_server_tick=None
        self.transition=None;self.breaker_time=0.0;self.breaker_duration=None;self.events=[]

    def _start_breaker(self,tick):
        choice=math.floor(abs(self.variation))%len(self.profile['options'])
        option=self.profile['options'][choice];self.breaker_duration=option['clip']['m_flDuration']
        self.transition=PureClipTransition(self.base.idle_duration,self.breaker_duration,
            self.profile['enter_duration'],self.step)
        self.mode='to_breaker';self.pending=False
        self.events.append(dict(tick=tick,variation=self.variation,option=option['option_index'],resource=option['resource']))

    def _returning(self):
        self.transition=PureClipTransition(self.breaker_duration,self.base.idle_duration,
            self.profile['return_duration'],self.step,loops=True)
        self.mode='to_idle'

    def advance(self,tick,*,server_tick=None):
        if tick!=self.next_tick:raise ValueError('One consecutive knife clock update required')
        if server_tick is not None:
            if type(server_tick) is not int or server_tick<0 or self.last_server_tick is not None and server_tick!=self.last_server_tick+1:
                raise ValueError('One exact source server tick per knife update required')
            self.last_server_tick=server_tick
        if self.variation is None and tick>self.base.source_idle_limit:
            raise ValueError('Knife idle-breaker intent required: missing source server clock')
        if tick==self.base.completion and server_tick is not None:
            time=f32(server_tick*self.interval)
            stamp=int(f32(f32(time*self.driver['timestamp_rate'])+self.driver['timestamp_rounding']))
            self.variation=f32(stamp+self.index);self.idle_seconds=0.0
        elif tick>self.base.completion:self.idle_seconds=f32(self.idle_seconds+f32(self.interval))
        if self.pending:self._start_breaker(tick)
        normal_time=None
        if self.mode=='base':
            payload=self.base.advance(tick);phase=self.base.phase;current=self.base.output_time
            if tick>self.base.completion:normal_time=self.base.idle_time
            if self.attack:phase=dict(draw='attack',transition='attack_return',idle='idle')[phase]
        else:
            if self.mode in ('to_breaker','to_idle'):
                before,current=self.transition.advance()
                if self.mode=='to_breaker':
                    self.breaker_time=self.transition.target_time
                    if self.transition.done:self.mode='breaker'
                else:
                    self.idle_time=self.transition.target_time;normal_time=self.idle_time
                    if self.transition.done:self.mode='idle'
            elif self.mode=='breaker':
                before=self.breaker_time
                self.breaker_time=f32(before+f32(self.step/self.breaker_duration));current=self.breaker_time
            else:
                before=self.idle_time;self.idle_time=f32(before+f32(self.step/self.base.idle_duration))
                if self.idle_time>1:self.idle_time=f32(self.idle_time-int(self.idle_time))
                current=normal_time=self.idle_time
            if self.mode in ('to_breaker','breaker'):
                point=f32(1-f32(self.profile['return_duration']/self.breaker_duration))
                if self.breaker_time>=point:
                    self._returning();before,current=self.transition.advance()
                    self.idle_time=self.transition.target_time;normal_time=self.idle_time
            phase=dict(to_breaker='idle_breaker_enter',breaker='idle_breaker',to_idle='idle_breaker_return',idle='idle')[self.mode]
            child=self.root['children'][0]['node'];child['a']=fraction_time(before);child['b']=fraction_time(current)
            self.root['a']=dict(child['b']);self.root['b']=dict(child['b']);payload=pack_tree(self.root)
        if normal_time is not None and self.variation is not None:
            remaining=f32(f32(1-normal_time)*self.base.idle_duration)
            if remaining<=self.profile['idle_complete_remaining'] and self.idle_seconds>self.driver['minimum_idle_seconds']:
                self.variation=f32(self.variation+self.driver['variation_increment']);self.idle_seconds=0.0;self.pending=True
        self.next_tick+=1
        return dict(tick=tick,payload=payload,phase=phase,current_time=current,
            gameplay_state=50 if tick>=self.base.completion else self.active_state)
