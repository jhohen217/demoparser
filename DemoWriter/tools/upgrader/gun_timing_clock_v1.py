"""One continuous resource-driven gun clock, independent of native templates.

The caller binds source events, source generation, opening phase and inactive
overlays. This composes existing qualified primitives rather than interpreting
the compiled graph state machine. Unsupported interruptions stop the clock;
they must be reported as coverage gaps before any conversion is qualified.
"""
import math

from .build_viewmodel_draw_timing_v1 import f32

from .source_action_timing_v1 import (
    SingleEventClipClock,LinearClipTransitionClock,gun_action_profile,make_recipe,select_action_clip,reload_add_ammo_time,
)
from .viewmodel_timing_sequence_v1 import DrawIdleClock


class ReloadDuringReturnClock:
    """Two action clocks: fire return outside an idle-to-reload transition.

    The returning outer node keeps advancing against the newly selected
    action's clip duration. The inner reload advances independently; when the
    outer transition ends, its output becomes the exposed clock. This is a
    source-selected timing template, not graph condition evaluation.
    """
    def __init__(self,outer,inner):
        if (not isinstance(outer,LinearClipTransitionClock) or
            not isinstance(inner,LinearClipTransitionClock) or outer.complete or
            outer.target_duration!=0 or inner.source_duration!=0 or
            outer.next_tick!=inner.next_tick or inner.advance_target_on_entry):
            raise ValueError('Reload interrupts an unqualified nested return clock')
        self.outer,self.inner=outer,inner
        self.current=outer.current

    @property
    def target_time(self):return self.inner.target_time

    @property
    def complete(self):return self.inner.complete

    def advance(self,tick):
        before=self.current
        self.inner.advance(tick)
        if self.outer is not None:
            progress=f32(self.outer.progress+f32(self.outer.step/self.outer.transition_duration))
            if progress>=1:
                self.outer=None
            else:
                self.outer.target_duration=self.inner.target_duration
                self.outer.advance(tick)
        self.current=self.inner.current if self.outer is None else self.outer.current
        return before,self.current


class GunTimingClock:
    def __init__(self,root_graph,weapon_graph,clips,weapon,*,first_tick,interval,action_scale,
                 seed,empty_overlay_tracks,initial_ammo=None):
        if (type(first_tick) is not int or first_tick<0 or seed not in ('draw','static_idle')
                or not math.isfinite(interval) or not 0<interval<=.1
                or not math.isfinite(action_scale) or action_scale<=0 or empty_overlay_tracks is not True):
            raise ValueError('Explicit source seed, clock and inactive overlays required')
        self.root,self.graph,self.clips,self.weapon=root_graph,weapon_graph,clips,weapon
        self.profile=gun_action_profile(weapon_graph,clips,weapon=weapon,source_ammo=initial_ammo,allow_looping_idle=True)
        if seed=='static_idle' and self.profile['idle']['m_flDuration']!=0:
            raise ValueError('Looping idle requires a source-observed draw or an independently qualified phase seed')
        self.source_ammo_required=initial_ammo is not None
        self.first=self.next_tick=first_tick
        self.interval,self.scale=interval,action_scale
        self.step=f32(interval*action_scale)
        self.phase='idle' if seed=='static_idle' else 'draw'
        self.return_from=None
        self.current=0.0
        self.clock=None
        self.last=None
        self.terminal_error=None
        if seed=='draw':
            _,draw=select_action_clip(weapon_graph,clips,'actions/Actions/SM/Deploying')
            def node(path):
                matches=[n for p,n in zip(weapon_graph['m_nodePaths'],weapon_graph['m_nodes']) if p==path]
                if len(matches)!=1:raise ValueError('One compiled draw action node required')
                return matches[0]
            self.clock=DrawIdleClock(root_graph,weapon_graph,draw,self.profile['idle'],
                node('actions/Actions/SM/Deploying'),node('actions/Actions/SM/Global Transitions/Idle'),
                weapon,first_held_tick=first_tick,interval=interval,action_scale=action_scale)

    def _transition(self,tick,source_duration,target_duration,duration,*,advance_entry=True,target_loops=False):
        return LinearClipTransitionClock(first_tick=tick,source_duration=source_duration,
            target_duration=target_duration,transition_duration=duration,interval=self.interval,
            action_scale=self.scale,initial_time=self.current,advance_target_on_entry=advance_entry,target_loops=target_loops)

    def advance(self,tick,*,action=None,ammo_after_shot=None,ammo_before_reload=None):
        if self.terminal_error:
            raise ValueError('Timing continuity was lost: '+self.terminal_error)
        if type(tick) is not int or tick!=self.next_tick or action not in (None,'fire','reload'):
            raise ValueError('One chronological source update and a supported action required')
        profile=self.profile
        evaluated=[profile['actions_state']]
        try:
            if action=='fire':
                if self.source_ammo_required:
                    from .source_fire_clip_selection_v1 import select_source_fire_clip
                    resource,clip=select_source_fire_clip(self.graph,self.clips,
                        weapon=self.weapon,ammo_after_shot=ammo_after_shot)
                    changed=resource!=profile['resources']['shoot']
                    profile['shoot']=clip;profile['resources']['shoot']=resource
                else:changed=False
                old_phase=self.phase
                if old_phase!='fire' or changed:
                    self.clock=SingleEventClipClock(profile['shoot'],first_tick=tick,
                        interval=self.interval,action_scale=self.scale,initial_time=self.current)
                before,self.current=self.clock.advance(tick,reset=True)
                self.phase='fire'
                self.fire_end=tick+math.ceil((profile['shoot']['m_flDuration']-
                    profile['attack_complete_remaining'])/(self.interval*self.scale))-1
                evaluated=[profile['attack_state']]+([profile['actions_state']] if old_phase!='fire' else [])
            elif action=='reload':
                returning=self.phase=='return' and self.return_from=='fire'
                if self.phase not in ('idle','fire') and not returning:
                    raise ValueError('Reload interrupts an unqualified draw/return/reload transition')
                if self.source_ammo_required:
                    from .source_reload_clip_selection_v1 import select_source_reload_clip
                    selected=[select_source_reload_clip(self.graph,self.clips,
                        prefix='actions/Actions/SM/Reload/SM/'+stage,ammo_before_reload=ammo_before_reload)
                        for stage in ('Reload0','Reload1')]
                    if selected[0][0]!=selected[1][0]:raise ValueError('Reload stages need distinct clip selection')
                    resource,clip=selected[0];profile['reload']=clip;profile['resources']['reload']=resource
                    profile['reload_add_ammo_time']=reload_add_ammo_time(clip)
                attack=self.phase=='fire'
                outer=self.clock if returning else None
                new_clock=self._transition(tick,profile['shoot']['m_flDuration'] if attack else profile['idle']['m_flDuration'],
                    profile['reload']['m_flDuration'],profile['attack_to_reload_duration']
                    if attack else profile['reload_transition_duration'],advance_entry=attack)
                self.clock=ReloadDuringReturnClock(outer,new_clock) if returning else new_clock
                self.reload_end=tick+math.ceil(profile['reload']['m_flDuration']/
                    (self.interval*self.scale))-int(attack)
                before,self.current=self.clock.advance(tick);self.phase='reload'
            elif self.phase in ('draw','draw_return'):
                data=self.clock.advance(tick)
                self.current=self.clock.output_time
                self.phase='draw_return' if self.clock.phase=='transition' else self.clock.phase
                state=50 if tick>=self.clock.completion else 11
                self.last=dict(tick=tick,phase=self.phase,payload=data,current_time=self.current,
                               gameplay_state=state)
                self.next_tick+=1
                return dict(self.last)
            elif self.phase=='fire' and tick<=self.fire_end:
                before,self.current=self.clock.advance(tick)
                evaluated=[profile['attack_state']]
            elif self.phase=='fire' or self.phase=='reload' and tick>self.reload_end:
                attack=self.phase=='fire'
                self.clock=self._transition(tick,profile['shoot']['m_flDuration'] if attack
                    else profile['reload']['m_flDuration'],profile['idle']['m_flDuration'],profile['return_duration']
                    if attack else profile['reload_return_duration'],target_loops=profile['idle']['m_flDuration']>0)
                before,self.current=self.clock.advance(tick);self.phase='return'
                self.return_from='fire' if attack else 'reload'
            elif self.phase in ('return','reload'):
                before,self.current=self.clock.advance(tick)
                if self.phase=='return' and self.clock.complete:self.phase='idle'
            else:
                before=self.current
                duration=profile['idle']['m_flDuration']
                if duration>0:
                    self.current=f32(self.current+f32(self.step/duration))
                    if self.current>1:self.current=f32(self.current-int(self.current))
                else:self.current=0.0
            data=make_recipe(self.root,self.graph,self.weapon,previous=before,current=self.current,
                             evaluated_states=evaluated,empty_overlay_tracks=True)
            state=50
            if self.phase=='fire' and tick<self.fire_end:state=100
            elif self.phase=='reload' and tick<self.reload_end:
                threshold=profile['reload_add_ammo_time']
                state=(None if threshold is None else
                       801 if self.clock.target_time>=threshold else 800)
            self.last=dict(tick=tick,phase=self.phase,payload=data,current_time=self.current,
                           gameplay_state=state)
            self.next_tick+=1
            return dict(self.last)
        except Exception as error:
            self.terminal_error=str(error)
            raise

    def snapshot(self):
        if self.last is None or self.terminal_error:
            raise ValueError('No continuous evaluated source state is available')
        return dict(self.last)
