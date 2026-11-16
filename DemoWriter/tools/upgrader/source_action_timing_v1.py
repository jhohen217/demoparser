"""Resource-derived clip timing primitives for source weapon actions.

Action selection remains explicit. This does not interpret a graph state
machine, fit a donor vector, or authorize assuming inactive overlay tracks.
"""
import math

from .build_viewmodel_draw_timing_v1 import f32, fraction_time, pack_tree, sync_time
from .viewmodel_sync_catalog_v1 import weapon_branches


def base_layers(graph, start):
    """List evaluated unsynchronized layer nodes along an explicit base chain.

    Stop at the next state machine: the caller supplies selected action states
    separately. This structural walk never evaluates a transition condition.
    """
    result, seen = [], set()
    index = start
    while True:
        if type(index) is not int or not 0 <= index < len(graph['m_nodes']) or index in seen:
            raise ValueError('Acyclic bounded compiled base chain required')
        seen.add(index)
        node = graph['m_nodes'][index]
        if node['m_nNodeIdx'] != index:
            raise ValueError('Compiled node index differs from its graph position')
        kind = node['_class']
        if kind in ('CNmScaleNode::CDefinition', 'CNmSpeedScaleNode::CDefinition', 'CNmStateNode::CDefinition'):
            index = node['m_nChildNodeIdx']
        elif kind == 'CNmLayerBlendNode::CDefinition':
            unsynchronized = [layer for layer in node['m_layerDefinition'] if not layer['m_bIsSynchronized']]
            if any(not layer['m_bIsStateMachineLayer'] for layer in unsynchronized):
                raise ValueError('Non-state-machine overlay needs its own evaluated track')
            if unsynchronized:
                result.append(index)
            index = node['m_nBaseNodeIdx']
        elif kind == 'CNmStateMachineNode::CDefinition':
            return result
        else:
            raise ValueError('Unqualified base-chain node: '+kind)


def make_recipe(root_graph, weapon_graph, weapon, *, previous, current,
                evaluated_states, empty_overlay_tracks):
    if empty_overlay_tracks is not True:
        raise ValueError('Source-qualified inactive overlay tracks required')
    branch = weapon_branches(root_graph)['weapons'].get(weapon)
    # VPK resource paths are lower-case; authored variation labels may retain
    # case (the shipped mp9 resource declares "Mp9"). The payload is selected
    # by its exact resource path before this metadata consistency check.
    if branch is None or (branch['graph_resource'].rsplit('+',1)[-1].removesuffix('.vnmgraph').casefold()
                          != weapon_graph['m_variationID'].casefold()):
        raise ValueError('Explicit installed weapon graph variation required')
    if root_graph['m_skeleton'] != weapon_graph['m_skeleton']:
        raise ValueError('Root and selected weapon graph skeletons differ')
    layers = base_layers(weapon_graph, weapon_graph['m_nRootNodeIdx'])
    for index in evaluated_states:
        if (type(index) is not int or not 0 <= index < len(weapon_graph['m_nodes'])
                or weapon_graph['m_nodes'][index]['_class'] != 'CNmStateNode::CDefinition'):
            raise ValueError('Explicit compiled action state required')
        layers.extend(base_layers(weapon_graph,index))
    ordered = list(dict.fromkeys(layers))
    before, after = fraction_time(previous), fraction_time(current)
    child = dict(a=before,b=after,records=[dict(key=key,tracks=[]) for key in ordered],children=[])
    root = dict(a=dict(after),b=dict(after),records=[],children=[dict(key=branch['node_key'],node=child)])
    return pack_tree(root)


class SingleEventClipClock:
    """One tick at a time; a shot resets current time, retaining output previous."""

    def __init__(self, clip, *, first_tick, interval, action_scale, initial_time):
        sync_time(clip,0)  # Validates the compiled one-full-event sync track.
        if (type(first_tick) is not int or first_tick < 0 or not math.isfinite(interval)
                or not 0 < interval <= .1 or not math.isfinite(action_scale) or action_scale <= 0
                or not math.isfinite(initial_time) or not 0 <= initial_time <= 1):
            raise ValueError('Explicit source clock, positive speed and normalized seed required')
        self.next_tick = first_tick
        self.duration = clip['m_flDuration']
        self.delta = f32(f32(interval*action_scale)/self.duration)
        self.current = f32(initial_time)

    def advance(self, tick, *, reset=False):
        if type(tick) is not int or tick != self.next_tick or type(reset) is not bool:
            raise ValueError('One chronological clip update per source tick required')
        previous = self.current
        if reset: self.current = 0.0
        self.current = min(1.0,f32(self.current+self.delta))
        self.next_tick += 1
        return previous,self.current


class LinearClipTransitionClock:
    """Linear blend clock plus independently advancing target clip clock.

    A layer above a state machine preserves the last output as PreviousTime.
    On entry the machine exposes the target's first update; subsequent updates
    expose the transition clock until the target takes over at completion.
    The transition duration must already be selected from the compiled values.
    """

    def __init__(self, *, first_tick, source_duration, target_duration,
                 transition_duration, interval, action_scale, initial_time,
                 advance_target_on_entry=True,target_loops=False):
        values=(source_duration,target_duration,transition_duration,interval,action_scale,initial_time)
        if (type(first_tick) is not int or first_tick < 0 or not all(math.isfinite(v) for v in values)
                or source_duration < 0 or target_duration < 0 or transition_duration <= 0
                or not 0 < interval <= .1 or action_scale <= 0 or not 0 <= initial_time <= 1
                or type(advance_target_on_entry) is not bool or type(target_loops) is not bool
                or target_loops and target_duration<=0):
            raise ValueError('Finite compiled durations and an explicit source clock required')
        self.first = self.next_tick = first_tick
        self.source_duration,self.target_duration = source_duration,target_duration
        self.transition_duration = transition_duration
        self.step = f32(interval*action_scale)
        self.progress = self.target_time = self.transition_time = 0.0
        self.current = f32(initial_time)
        self.complete = False
        self.advance_target_on_entry = advance_target_on_entry
        self.target_loops = target_loops

    def advance(self, tick):
        if type(tick) is not int or tick != self.next_tick:
            raise ValueError('One chronological transition update per source tick required')
        previous = self.current
        if self.target_duration > 0 and (tick != self.first or self.advance_target_on_entry):
            value=f32(self.target_time+f32(self.step/self.target_duration))
            self.target_time=(f32(value-int(value)) if value>1 else value) if self.target_loops else min(1.0,value)
        if not self.complete:
            self.progress = f32(self.progress+f32(self.step/self.transition_duration))
            self.complete = self.progress >= 1
        if self.complete or tick == self.first:
            self.current = self.target_time
        else:
            blended = f32(self.source_duration+f32(f32(self.target_duration-self.source_duration)*self.progress))
            if blended <= 0:
                raise ValueError('Transition has no advancing blended duration')
            self.transition_time = f32(f32(self.transition_time+f32(self.step/blended)) % 1)
            self.current = self.transition_time
        self.next_tick += 1
        return previous,self.current


def select_action_clip(graph,clips,prefix):
    """Resolve a resource only when every valid clip choice is identical."""
    found=[n for p,n in zip(graph['m_nodePaths'],graph['m_nodes']) if p.startswith(prefix+'/')
               and n['_class']=='CNmClipNode::CDefinition' and n['m_nDataSlotIdx']>=0]
    return selected_clip_nodes(graph,clips,found)


def selected_clip_nodes(graph,clips,found):
    if not found or any(type(n['m_nDataSlotIdx']) is not int
                        or not 0<=n['m_nDataSlotIdx']<len(graph['m_resources']) for n in found):
        raise ValueError('Selected source action has no installed compiled clip')
    if any(n['m_flSpeedMultiplier']!=1 or n['m_nStartSyncEventOffset']!=0
               or n['m_nResetTimeValueNodeIdx']!=-1 or n['m_nPlayInReverseValueNodeIdx']!=-1
               for n in found):
        raise ValueError('Clip speed, reverse or event reset requires source parameter resolution')
    selected={graph['m_resources'][n['m_nDataSlotIdx']] for n in found}
    if len(selected)!=1:raise ValueError('Source action needs a qualified clip variant')
    resource=next(iter(selected));value=clips[resource]
    if value['m_skeleton']!=graph['m_skeleton']:raise ValueError('Action clip skeleton differs')
    if value['m_flDuration']>0:sync_time(value,0)
    return resource,value


def gun_action_profile(graph, clips, *, weapon=None, source_ammo=None,allow_looping_idle=False):
    """Select unambiguous compiled clips and transition values, without donors."""
    paths,nodes=graph['m_nodePaths'],graph['m_nodes']
    def node(path,kind):
        matches=[n for p,n in zip(paths,nodes) if p==path and n['_class']==kind]
        if len(matches)!=1:raise ValueError('Unique compiled action node required: '+path)
        return matches[0]
    def clip(prefix):return select_action_clip(graph,clips,prefix)
    def transition(path,flags):
        result=node(path,'CNmTransitionNode::CDefinition')
        if (result['m_blendWeightEasing']!='Linear' or result['m_transitionOptions']['m_flags']!=flags
                or result['m_timeOffsetOverrideNodeIdx']!=-1 or result['m_flTimeOffset']!=0):
            raise ValueError('Unqualified compiled transition primitive: '+path)
        return result
    attack=node('actions/Attack','CNmStateNode::CDefinition')
    actions=node('actions/Actions','CNmStateNode::CDefinition')
    if source_ammo is None:shoot_resource,shoot=clip('actions/Attack')
    else:
        from .source_fire_clip_selection_v1 import select_source_fire_clip
        shoot_resource,shoot=select_source_fire_clip(graph,clips,weapon=weapon,ammo_after_shot=source_ammo)
    if source_ammo is None:reload_clip=clip
    else:
        from .source_reload_clip_selection_v1 import select_source_reload_clip
        reload_clip=lambda prefix:select_source_reload_clip(graph,clips,prefix=prefix,ammo_before_reload=source_ammo)
    reload_resource,reload=reload_clip('actions/Actions/SM/Reload/SM/Reload0')
    if reload_clip('actions/Actions/SM/Reload/SM/Reload1')[0]!=reload_resource:
        raise ValueError('Reload stages need distinct clip selection')
    idle_resource,idle=clip('actions/Actions/SM/Idle')
    if idle['m_flDuration']>0:
        idle_nodes=[n for p,n in zip(paths,nodes) if p.startswith('actions/Actions/SM/Idle/')
            and n['_class']=='CNmClipNode::CDefinition' and n['m_nDataSlotIdx']>=0]
        if allow_looping_idle is not True or any(not n['m_bAllowLooping'] for n in idle_nodes):
            raise ValueError('This action window requires an explicitly seeded static idle or a source-seeded looping clock')
    elif idle['m_flDuration']!=0 or idle['m_nNumFrames']!=1:
        raise ValueError('Invalid compiled static idle')
    events=[e for e in attack['m_timedRemainingEvents'] if e['m_ID']=='WPN_ACTION_COMPLETE']
    if (len(events)!=1 or events[0]['m_comparisionOperator']!='LessThanEqual'
            or attack['m_bUseActualElapsedTimeInStateForTimedEvents']):
        raise ValueError('Compiled attack completion rule required')
    returning=transition('actions/Global Transitions/Actions',0)
    override=returning['m_nDurationOverrideNodeIdx']
    def return_duration(action):
        if override<0:return returning['m_flDuration']
        switch=nodes[override]
        if switch['_class']!='CNmFloatSwitchNode::CDefinition':
            raise ValueError('Unknown action return duration override')
        condition=nodes[switch['m_nSwitchValueNodeIdx']]
        if (condition['_class']!='CNmIDComparisonNode::CDefinition'
                or graph['m_controlParameterIDs'][condition['m_nInputValueNodeIdx']]!='action'
                or condition['m_comparison']!='Matches'):
            raise ValueError('Return duration is not selected by the source action')
        index=switch['m_nTrueValueNodeIdx'] if action in condition['m_comparisionIDs'] else switch['m_nFalseValueNodeIdx']
        selected=nodes[index]
        if selected['_class']!='CNmConstFloatNode::CDefinition':raise ValueError('Compiled constant duration required')
        return selected['m_flValue']
    reload_transition=transition('actions/Actions/SM/Global Transitions/Reload',40)
    idle_transition=transition('actions/Actions/SM/Global Transitions/Idle',0)
    if reload_transition['m_nDurationOverrideNodeIdx']!=-1 or idle_transition['m_nDurationOverrideNodeIdx']!=-1:
        raise ValueError('Reload/idle duration override requires source parameter resolution')
    return dict(shoot=shoot,reload=reload,idle=idle,attack_state=attack['m_nNodeIdx'],
        actions_state=actions['m_nNodeIdx'],attack_complete_remaining=events[0]['m_flTimeValueSeconds'],
        return_duration=return_duration('action_idle'),attack_to_reload_duration=return_duration('action_reload'),
        reload_transition_duration=reload_transition['m_flDuration'],
        reload_return_duration=idle_transition['m_flDuration'],
        reload_add_ammo_time=reload_add_ammo_time(reload),
        resources=dict(shoot=shoot_resource,reload=reload_resource,idle=idle_resource))


def reload_add_ammo_time(reload):
    add_ammo=[e['m_flStartTime']['m_flValue'] for e in reload.get('m_events',[])
              if e['_class']=='CNmIDEvent' and e.get('m_ID')=='WPN_RELOAD_ADD_AMMO']
    if len(add_ammo)>1 or any(not 0<=t<=1 for t in add_ammo):
        raise ValueError('Reload ammo stage requires an explicit compiled event rule')
    return add_ammo[0] if add_ammo else None


def build_fire_reload_window(root_graph, weapon_graph, clips, weapon, *, first_tick,
                            last_tick, fire_ticks, reload_tick, interval, action_scale,
                            initial_source_state, empty_overlay_tracks):
    """Build a static-idle, fire, return, ordinary-reload, return sequence.

    This explicit source-intent path supports reload directly from firing or
    static idle. It refuses an interrupted return transition, stealth reload,
    looping idle and unknown variants.
    Those need qualified primitives before a production timeline can use them.
    """
    profile=gun_action_profile(weapon_graph,clips)
    if (initial_source_state!=50 or type(first_tick) is not int or type(last_tick) is not int
            or not 0<=first_tick<=last_tick or last_tick-first_tick>4096
            or not fire_ticks or list(fire_ticks)!=sorted(set(fire_ticks))
            or any(type(t) is not int for t in fire_ticks)
            or not first_tick<fire_ticks[0]<=fire_ticks[-1]<reload_tick<=last_tick
            or empty_overlay_tracks is not True):
        raise ValueError('A bounded source-seeded static-idle fire/reload window required')
    if not math.isfinite(interval) or not 0<interval<=.1 or not math.isfinite(action_scale) or action_scale<=0:
        raise ValueError('Recorded source interval and positive action speed required')
    threshold=profile['attack_complete_remaining'];shoot_duration=profile['shoot']['m_flDuration']
    if not 0<=threshold<shoot_duration:raise ValueError('Attack completion lies outside its clip')
    fire_set=set(fire_ticks);phase='idle';current=0.0;clock=None;result=[]
    for tick in range(first_tick,last_tick+1):
        evaluated=[profile['actions_state']]
        if tick in fire_set:
            previous_phase=phase
            if phase!='fire':
                clock=SingleEventClipClock(profile['shoot'],first_tick=tick,interval=interval,
                                          action_scale=action_scale,initial_time=current)
            previous,current=clock.advance(tick,reset=True);phase='fire'
            fire_end=tick+math.ceil((shoot_duration-threshold)/(interval*action_scale))-1
            evaluated=[profile['attack_state']]+([profile['actions_state']] if previous_phase!='fire' else [])
        elif tick==reload_tick:
            if phase not in ('idle','fire'):
                raise ValueError('Reload interrupting a return transition remains unqualified')
            from_attack=phase=='fire'
            duration=(profile['attack_to_reload_duration'] if from_attack else profile['reload_transition_duration'])
            clock=LinearClipTransitionClock(first_tick=tick,source_duration=shoot_duration if from_attack else 0,
                target_duration=profile['reload']['m_flDuration'],
                transition_duration=duration,interval=interval,
                action_scale=action_scale,initial_time=current,advance_target_on_entry=from_attack)
            reload_end=tick+math.ceil(profile['reload']['m_flDuration']/(interval*action_scale))-int(from_attack)
            previous,current=clock.advance(tick);phase='reload'
        elif phase=='fire' and tick<=fire_end:
            previous,current=clock.advance(tick)
            evaluated=[profile['attack_state']]
        elif phase=='fire' or phase=='reload' and tick>reload_end:
            source_duration=shoot_duration if phase=='fire' else profile['reload']['m_flDuration']
            duration=profile['return_duration'] if phase=='fire' else profile['reload_return_duration']
            clock=LinearClipTransitionClock(first_tick=tick,source_duration=source_duration,
                target_duration=0,transition_duration=duration,interval=interval,
                action_scale=action_scale,initial_time=current)
            previous,current=clock.advance(tick);phase='return'
        elif phase in ('return','reload'):
            previous,current=clock.advance(tick)
            if phase=='return' and clock.complete:phase='idle'
        else:
            previous=current=0.0
        vector=make_recipe(root_graph,weapon_graph,weapon,previous=previous,current=current,
                           evaluated_states=evaluated,empty_overlay_tracks=empty_overlay_tracks)
        result.append(dict(tick=tick,phase=phase,payload=vector))
    return result,dict(profile_resources=profile['resources'],source_fire_ticks=list(fire_ticks),
        source_reload_tick=reload_tick,initial_source_state=initial_source_state,
        source_derived=True,donor_timing_bytes_copied=False,full_action_timeline_qualified=False)
