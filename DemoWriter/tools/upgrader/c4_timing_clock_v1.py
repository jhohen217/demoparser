"""Timing template for C4, whose states live in the root viewmodel graph.

Unlike referenced gun/knife graphs, this template emits the root clock itself.
It uses compiled clips and the shared linear-transition primitive; no native
timing vectors or gameplay states seed it. Source arming edges start/abort a
plant; inspect, early draw interruptions and completion deletion stay explicit
qualification gaps rather than falling back to idle.
"""
import math

from .build_viewmodel_draw_timing_v1 import fraction_time,pack_tree
from .source_action_timing_v1 import select_action_clip,SingleEventClipClock,LinearClipTransitionClock


def c4_profile(root,clips):
    paths,nodes=root['m_nodePaths'],root['m_nodes']
    if len(paths)!=len(nodes) or any(n['m_nNodeIdx']!=i for i,n in enumerate(nodes)):
        raise ValueError('Ordered C4 root graph required')
    def node(path,kind):
        selected=[n for p,n in zip(paths,nodes) if p==path and n['_class']==kind]
        if len(selected)!=1:raise ValueError('Unique compiled C4 node required: '+path)
        return selected[0]
    prefix='WPN/Equipment/SM/C4/SM'
    state=node('WPN/Equipment/SM/C4','CNmStateNode::CDefinition')
    machine=node(prefix,'CNmStateMachineNode::CDefinition')
    equipment=node('WPN/Equipment/SM','CNmStateMachineNode::CDefinition')
    selected=[s for s in equipment['m_stateDefinitions'] if s['m_nStateNodeIdx']==state['m_nNodeIdx']]
    if len(selected)!=1:raise ValueError('One compiled C4 equipment selection required')
    condition=nodes[selected[0]['m_nEntryConditionNodeIdx']]
    if (condition['_class']!='CNmIDComparisonNode::CDefinition'
        or root['m_controlParameterIDs'][condition['m_nInputValueNodeIdx']]!='weapon_type'
        or condition['m_comparison']!='Matches' or condition['m_comparisionIDs']!=['weapon_c4']):
        raise ValueError('Explicit compiled C4 weapon selection required')
    if (state['m_nChildNodeIdx']!=machine['m_nNodeIdx'] or
        sum(s['m_nStateNodeIdx']==state['m_nNodeIdx'] and s['m_nEntryConditionNodeIdx']==condition['m_nNodeIdx']
            for s in equipment['m_stateDefinitions'])!=1):
        raise ValueError('C4 is not the selected embedded state machine')
    draw_state=node(prefix+'/Deploying','CNmStateNode::CDefinition')
    idle_state=node(prefix+'/Idle','CNmStateNode::CDefinition')
    draw_resource,draw=select_action_clip(root,clips,prefix+'/Deploying')
    idle_resource,idle=select_action_clip(root,clips,prefix+'/Idle')
    plant_resource,plant=select_action_clip(root,clips,prefix+'/Plant')
    idle_node=node(prefix+'/Idle/idle','CNmClipNode::CDefinition')
    transition=node(prefix+'/Global Transitions/Idle','CNmTransitionNode::CDefinition')
    event=[e for e in draw_state['m_timedRemainingEvents'] if e['m_ID']=='WPN_ACTION_COMPLETE']
    if (len(event)!=1 or event[0]['m_comparisionOperator']!='LessThanEqual'
        or draw_state['m_bUseActualElapsedTimeInStateForTimedEvents']
        or not 0<=event[0]['m_flTimeValueSeconds']<draw['m_flDuration']
        or idle_state['m_nChildNodeIdx']!=idle_node['m_nNodeIdx'] or not idle_node['m_bAllowLooping']
        or idle['m_flDuration']<=0 or transition['m_nTargetStateNodeIdx']!=idle_state['m_nNodeIdx']
        or transition['m_blendWeightEasing']!='Linear' or transition['m_transitionOptions']['m_flags']!=0
        or transition['m_nDurationOverrideNodeIdx']!=-1 or transition['m_timeOffsetOverrideNodeIdx']!=-1
        or transition['m_flTimeOffset']!=0 or not math.isfinite(transition['m_flDuration'])
        or transition['m_flDuration']<=0):
        raise ValueError('Unqualified embedded C4 draw/idle template')
    plant_state=node(prefix+'/Plant','CNmStateNode::CDefinition')
    plant_node=node(prefix+'/Plant/plant','CNmClipNode::CDefinition')
    plant_transition=node(prefix+'/Global Transitions/Plant','CNmTransitionNode::CDefinition')
    draw_nodes=[n for path,n in zip(paths,nodes) if path.startswith(prefix+'/Deploying/')
                and n['_class']=='CNmClipNode::CDefinition']
    if (not draw_nodes or any(n['m_bAllowLooping'] for n in draw_nodes) or plant_node['m_bAllowLooping']
        or plant_state['m_nChildNodeIdx']!=plant_node['m_nNodeIdx']
        or plant_transition['m_nTargetStateNodeIdx']!=plant_state['m_nNodeIdx']
        or any(plant_transition[k]!=transition[k] for k in ('m_blendWeightEasing','m_transitionOptions',
            'm_nDurationOverrideNodeIdx','m_timeOffsetOverrideNodeIdx','m_flTimeOffset','m_flDuration'))):
        raise ValueError('Unqualified embedded C4 plant transition')
    return dict(draw=draw,idle=idle,plant=plant,draw_resource=draw_resource,idle_resource=idle_resource,plant_resource=plant_resource,
        completion_remaining=event[0]['m_flTimeValueSeconds'],transition_seconds=transition['m_flDuration'])


class C4TimingClock:
    def __init__(self,bank,*,first_tick,interval,action_scale,seed='draw'):
        self.root=bank.get('animation/graphs/viewmodel/viewmodel.vnmgraph')
        clips={}
        for path,n in zip(self.root['m_nodePaths'],self.root['m_nodes']):
            if path.startswith('WPN/Equipment/SM/C4/SM/') and n['_class']=='CNmClipNode::CDefinition':
                resource=self.root['m_resources'][n['m_nDataSlotIdx']];clips[resource]=bank.get(resource)
        self.profile=c4_profile(self.root,clips);p=self.profile
        self.next_tick=first_tick;self.interval,self.scale=interval,action_scale
        self.clock=SingleEventClipClock(p['draw'],first_tick=first_tick,interval=interval,
            action_scale=action_scale,initial_time=0)
        self.completion=first_tick+math.ceil((p['draw']['m_flDuration']-p['completion_remaining'])/(interval*action_scale))-1
        self.mode='draw';self.last=None
        if seed=='plant_idle':self.mode='idle';self.clock=None
        elif seed!='draw':raise ValueError('Explicit observed C4 draw or source-qualified idle plant seed required')

    def _transition(self,tick,source_duration,target):
        p=self.profile
        self.clock=LinearClipTransitionClock(first_tick=tick,source_duration=source_duration,
            target_duration=p[target]['m_flDuration'],transition_duration=p['transition_seconds'],
            interval=self.interval,action_scale=self.scale,initial_time=0,target_loops=target=='idle')

    def _duration(self):
        if self.mode=='draw':return self.profile['draw']['m_flDuration']
        if self.mode=='idle':return self.profile['idle']['m_flDuration']
        # A global transition out of an existing draw return uses its target
        # state (Idle), rather than the intermediate blended duration. Native
        # early-redraw controls distinguish this from nesting the old blend.
        return self.clock.target_duration

    def advance(self,tick,*,action=None):
        if type(tick) is not int or tick!=self.next_tick:raise ValueError('One consecutive embedded C4 update required')
        p=self.profile
        if action=='c4_plant':
            if self.mode not in ('idle','draw_return'):
                raise ValueError('C4 plant interrupts an unqualified phase')
            duration=self._duration();self._transition(tick,duration,'plant');self.mode='plant'
        elif action=='c4_abort':
            if self.mode!='plant' or not self.clock.complete:raise ValueError('C4 abort interrupts an unqualified phase')
            self._transition(tick,p['plant']['m_flDuration'],'idle');self.mode='abort_return'
        elif action is not None:raise ValueError('C4 action requires a qualified source-intent template')
        if self.mode=='draw' and tick<=self.completion:
            before,after=self.clock.advance(tick);phase='draw'
        else:
            if self.mode=='draw':
                self._transition(tick,p['draw']['m_flDuration'],'idle');self.mode='draw_return'
            target_before,transition_before=self.clock.target_time,self.clock.transition_time
            _,after=self.clock.advance(tick)
            # An embedded state machine exposes its own previous clock. Unlike
            # a layer wrapper, it does not retain the prior evaluated output
            # across entry/completion of the linear transition.
            before=target_before if self.clock.complete or tick==self.clock.first else transition_before
            phase=self.mode if not self.clock.complete else ('plant' if self.mode=='plant' else 'idle')
            if phase=='idle':self.mode='idle'
        payload=pack_tree(dict(a=fraction_time(before),b=fraction_time(after),records=[],children=[]))
        self.next_tick+=1
        self.last=dict(tick=tick,payload=payload,phase=phase,current_time=after,
            gameplay_state=300 if self.mode=='plant' else 11 if self.mode=='draw' and tick<self.completion else 50)
        return dict(self.last)
