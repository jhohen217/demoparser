"""One source-bound weapon timeline with exact pawn and weapon generations.

Compiled resource families select shared clock templates. This composes their
evaluated output; it never evaluates a graph state machine or copies a native
recipe. Unsupported outgoing phases remain explicit qualification gaps.
"""
from .build_viewmodel_draw_timing_v1 import fraction_time,pack_tree
from .gun_timing_clock_v1 import GunTimingClock
from .grenade_timing_clock_v1 import GrenadeTimingClock
from .c4_timing_clock_v1 import C4TimingClock
from .knife_deploy_timing_v1 import deploy_profile
from .knife_attack_timing_v1 import KnifeAttackClock,INTENT_STATES,idle_limit
from .knife_idle_timing_v1 import KnifeIdleClock
from .network_anim_timing_v1 import decode
from .source_action_timing_v1 import select_action_clip
from .viewmodel_sync_catalog_v1 import weapon_branches
from .viewmodel_timing_sequence_v1 import DrawIdleClock,PawnTimingSequence


def compiled_kind(bank,weapon):
    root=bank.get('animation/graphs/viewmodel/viewmodel.vnmgraph')
    branch=weapon_branches(root)['weapons'].get(weapon)
    if branch is None and weapon=='weapon_c4':return 'c4'
    if branch is None:raise ValueError('Unresolved source item graph')
    resource=branch['graph_resource']
    if '/viewmodel_gun.vnmgraph+' in resource:return 'gun'
    if '/viewmodel_knife.vnmgraph+' in resource or branch['node_path'].startswith('WPN/Knives/SM/'):
        return 'knife'
    if '/viewmodel_grenade.vnmgraph+' in resource:return 'grenade'
    raise ValueError('Source weapon needs a different qualified clock family')


def draw_clock(bank,weapon,kind,*,tick,interval,action_scale):
    root,graph,clips=bank.weapon(weapon)
    prefix='actions/Actions/SM' if kind=='gun' else 'actions'
    deploy=deploy_profile(graph,clips) if kind=='knife' else None
    draw=deploy['clip'] if deploy is not None else select_action_clip(graph,clips,prefix+'/Deploying')[1]
    _,idle=select_action_clip(graph,clips,prefix+'/Idle' if kind=='gun' else 'actions/Idle/SM/Idle')
    def node(path):
        found=[n for p,n in zip(graph['m_nodePaths'],graph['m_nodes']) if p==path]
        if len(found)!=1:raise ValueError('One compiled draw/idle action node required')
        return found[0]
    clock=DrawIdleClock(root,graph,draw,idle,node(prefix+'/Deploying'),
        node(prefix+'/Global Transitions/Idle'),weapon,
        first_held_tick=tick,interval=interval,action_scale=action_scale)
    if kind=='knife':
        clock.source_idle_limit=idle_limit(graph,idle,clock.completion,interval,action_scale)
        clock.source_deploy_profile=deploy
    return clock


class SourceWeaponTimingSequence:
    same_graph_previous_modes = frozenset()

    @classmethod
    def weapon_kind(cls, bank, weapon):
        return compiled_kind(bank, weapon)

    def __init__(self,bank,*,pawn_index,class_id,serial,interval,action_scale,empty_overlay_tracks):
        if empty_overlay_tracks is not True:raise ValueError('Source-qualified inactive overlays required')
        self.bank,self.interval,self.scale=bank,interval,action_scale
        self.sequence=PawnTimingSequence(pawn_index=pawn_index,class_id=class_id,serial=serial)
        self.clock=self.kind=self.weapon=self.handle=self.last=None
        self.error=None

    def _new(self,weapon,kind,tick,seed,ammo,seed_start_tick,action,weapon_handle):
        if kind=='c4':
            if seed not in ('draw','c4_plant'):raise ValueError('C4 requires a source-observed draw or qualified idle plant')
            return C4TimingClock(self.bank,first_tick=tick,interval=self.interval,action_scale=self.scale,
                seed='plant_idle' if seed=='c4_plant' else 'draw')
        if kind=='gun':
            root,graph,clips=self.bank.weapon(weapon)
            first=seed_start_tick if seed=='draw_history' else tick
            if type(first) is not int or not 0<=first<=tick or tick-first>4096:
                raise ValueError('Bounded source draw-history start required')
            clock=GunTimingClock(root,graph,clips,weapon,first_tick=first,interval=self.interval,
                action_scale=self.scale,seed='draw' if seed=='draw_history' else seed,
                initial_ammo=ammo,empty_overlay_tracks=True)
            for t in range(first,tick):clock.advance(t)
            return clock
        if kind=='grenade':
            if seed not in ('draw','grenade_charge'):raise ValueError('Grenade requires a source-observed draw or accepted charge seed')
            return GrenadeTimingClock(self.bank,weapon,first_tick=tick,interval=self.interval,action_scale=self.scale)
        if seed=='knife_attack':
            return KnifeAttackClock(self.bank,weapon,tick=tick,interval=self.interval,
                action_scale=self.scale,intent=action,weapon_index=weapon_handle&16383)
        if seed!='draw':raise ValueError('Knife requires a source-observed draw or accepted attack seed')
        base=draw_clock(self.bank,weapon,kind,tick=tick,interval=self.interval,action_scale=self.scale)
        _,graph,clips=self.bank.weapon(weapon)
        return KnifeIdleClock(base,graph,clips,weapon_index=weapon_handle&16383,interval=self.interval,
            action_scale=self.scale,active_state=11,attack=False)

    def _advance(self,tick,action,ammo,server_tick,weapon_handle,throw_strength):
        if self.kind=='c4':return self.clock.advance(tick,action=action)
        if self.kind=='gun':
            return self.clock.advance(tick,action=action,ammo_after_shot=ammo if action=='fire' else None,
                                      ammo_before_reload=ammo if action=='reload' else None)
        if self.kind=='grenade':return self.clock.advance(tick,action=action,strength=throw_strength)
        if action is not None:
            if action not in INTENT_STATES:
                raise ValueError('Knife action needs an explicitly qualified source intent')
            self.clock=KnifeAttackClock(self.bank,self.weapon,tick=tick,interval=self.interval,
                action_scale=self.scale,intent=action,weapon_index=weapon_handle&16383)
        if isinstance(self.clock,(KnifeAttackClock,KnifeIdleClock)):return self.clock.advance(tick,server_tick=server_tick)
        if tick>self.clock.source_idle_limit:raise ValueError('Knife idle-breaker intent required')
        data=self.clock.advance(tick)
        return dict(tick=tick,phase=self.clock.phase,payload=data,current_time=self.clock.output_time,
                    gameplay_state=50 if tick>=self.clock.completion else 11)

    def _outgoing(self,tick,incoming_kind,disposition,server_tick,incoming_strength,incoming_weapon):
        if disposition=='deleted_predecessor' and self.kind=='c4' and self.last['phase']=='plant' and incoming_kind=='gun':
            # The embedded C4 graph has no referenced branch to serialize at
            # the switch. The caller proves the exact deletion; no current C4
            # scalar state exists or may be written.
            return self.clock.advance(tick)['payload'],'leave_deleted_embedded_c4'
        if (disposition=='deleted_predecessor' and self.kind=='grenade'
            and self.last['phase']=='throw' and incoming_kind in ('gun','knife')):
            # The removed entity has no current scalar snapshot, but the
            # outgoing graph is still evaluated once on the switch tick.
            # Incoming non-grenades supply zero strength, as on owned exits.
            return self.clock.advance(tick,strength=0)['payload'],'continue_deleted_grenade_throw'
        if disposition not in ('owned','dropped_outgoing'):raise ValueError('Source departure role required')
        if (disposition=='owned' and self.last['phase']=='draw'
            and self.kind in ('gun','knife','grenade') and (incoming_kind in ('gun','knife','grenade')
                or self.kind=='gun'and incoming_kind=='c4')):
            # On an interrupted draw the outgoing action sampler restarts.
            # Guns retain their previous evaluated time; synchronized knife
            # and grenade nodes restart both times. Continue-versus-reset was
            # checked on complete native vectors, not fitted packed bytes.
            if self.kind=='grenade':
                reset=GrenadeTimingClock(self.bank,self.weapon,first_tick=tick,interval=self.interval,action_scale=self.scale)
                data=reset.advance(tick,strength=0 if incoming_strength is None else incoming_strength)['payload']
            else:
                reset=draw_clock(self.bank,self.weapon,self.kind,tick=tick,interval=self.interval,action_scale=self.scale)
                data=reset.advance(tick)
                if self.kind=='gun':
                    tree=decode(data)['root'];tree['children'][0]['node']['a']=fraction_time(self.last['current_time'])
                    data=pack_tree(tree)
            mode=('restart_drawing_gun_to_knife' if self.kind=='gun' and incoming_kind=='knife' else
                  'restart_drawing_knife' if self.kind=='knife' and incoming_kind=='gun' else
                  'restart_owned_'+self.kind+'_draw')
            return data,mode
        if self.kind=='c4':
            phase=self.last['phase']
            owned_switch=disposition=='owned' and incoming_kind in ('gun','knife','grenade') and phase in ('draw','draw_return','idle')
            draw_drop=disposition=='dropped_outgoing' and incoming_weapon=='weapon_ak47' and phase=='draw'
            if not (owned_switch or draw_drop):
                raise ValueError('Outgoing C4 phase/ownership needs native qualification')
            # Embedded C4 contributes no referenced child to the composed
            # vector. Advance its source clock once; the incoming graph owns
            # the root clock. Keep ownership/scalar handling explicit.
            mode='drop_embedded_c4_draw' if draw_drop else 'leave_embedded_c4_'+phase
            return self.clock.advance(tick)['payload'],mode
        if self.kind=='gun':
            if self.last['phase']=='draw_return' and incoming_kind in ('gun','knife','grenade','c4'):
                return self.clock.advance(tick)['payload'],'continue_gun_draw_return'
            phase=self.last['phase']
            if disposition=='owned' and (phase=='fire' and incoming_kind in('knife','grenade')
                or phase=='reload' and incoming_kind in('knife','grenade')):
                return self.clock.advance(tick)['payload'],'continue_owned_gun_'+phase
            if phase!='idle' and not(disposition=='owned' and incoming_kind=='gun' and phase in('fire','reload')):
                raise ValueError('Outgoing gun action/draw phase needs native qualification')
            if incoming_kind in ('knife','grenade','c4'):
                if disposition!='owned':raise ValueError('Dropped-gun-to-knife transition is not qualified')
                return self.clock.advance(tick)['payload'],'continue_owned_idle_gun'
            reset=draw_clock(self.bank,self.weapon,self.kind,tick=tick,interval=self.interval,action_scale=self.scale)
            data=reset.advance(tick)
            if disposition=='owned':
                tree=decode(data)['root']
                tree['children'][0]['node']['a']=fraction_time(self.last['current_time'])
                data=pack_tree(tree)
            return data,'restart_gun_draw_'+disposition
        if self.kind=='grenade':
            if (disposition=='owned'and incoming_kind=='grenade'and self.last['phase']in('transition','idle')):
                reset=GrenadeTimingClock(self.bank,self.weapon,first_tick=tick,interval=self.interval,action_scale=self.scale)
                return reset.advance(tick,strength=0 if incoming_strength is None else incoming_strength)['payload'],'restart_owned_grenade_'+self.last['phase']
            if disposition!='owned' or incoming_kind not in ('gun','knife') or self.last['phase'] not in ('idle','throw','transition'):
                raise ValueError('Outgoing grenade phase/ownership needs native qualification')
            # The incoming non-grenade supplies a zero throw-strength input
            # while the outgoing reference is evaluated on the switch tick.
            return self.clock.advance(tick,strength=0 if incoming_strength is None else incoming_strength)['payload'],'continue_grenade_'+self.last['phase']
        if (self.last['phase']=='attack' and disposition=='owned' and incoming_kind in('gun','grenade')):
            return self.clock.advance(tick,server_tick=server_tick)['payload'],'continue_owned_knife_attack'
        if incoming_kind in ('grenade','gun','c4') and disposition=='owned' and self.last['phase']=='idle':
            return self.clock.advance(tick,server_tick=server_tick)['payload'],'continue_owned_idle_knife'
        if incoming_kind in('c4','gun','grenade') and disposition=='owned' and self.last['phase']=='transition':
            return self.clock.advance(tick,server_tick=server_tick)['payload'],'continue_knife_draw_return_to_'+incoming_kind
        if incoming_kind not in ('gun','c4') or disposition!='owned' or self.last['phase']!='draw':
            raise ValueError('Outgoing knife idle/action or same-family switch needs native qualification')
        reset=draw_clock(self.bank,self.weapon,self.kind,tick=tick,interval=self.interval,action_scale=self.scale)
        return reset.advance(tick),'restart_drawing_knife'

    def advance(self,*,tick,identity,weapon_handle,weapon,ammo,action=None,seed=None,
                outgoing_disposition='owned',seed_start_tick=None,server_tick=None,throw_strength=None):
        if self.error:raise ValueError('Source sequence continuity was lost: '+self.error)
        try:
            if tuple(identity)!=self.sequence.identity:raise ValueError('Pawn lifetime changed')
            if type(tick) is not int or tick<0 or self.last is not None and tick!=self.last['tick']+1:
                raise ValueError('One consecutive source update required')
            if type(weapon_handle) is not int or not 0<=weapon_handle<0xffffff:
                raise ValueError('Exact non-null weapon handle required')
            changed=self.handle!=weapon_handle
            if outgoing_disposition!='owned' and (not changed or self.handle is None):
                raise ValueError('A departure requires an observed exact-handle switch')
            outgoing=None;mode=None
            if changed:
                if seed not in ('draw','static_idle','draw_history','knife_attack','grenade_charge','c4_plant') or self.handle is not None and seed!='draw':
                    raise ValueError('Explicit source opening seed or observed weapon draw required')
                kind=self.weapon_kind(self.bank,weapon)
                if seed=='knife_attack' and (kind!='knife' or self.handle is not None):
                    raise ValueError('Accepted knife attack can only seed an already-held opening context')
                if seed=='grenade_charge' and (kind!='grenade' or action!='grenade_charge' or self.handle is not None):
                    raise ValueError('Accepted grenade charge can only seed an already-held opening context')
                if seed=='c4_plant' and (kind!='c4' or action!='c4_plant' or self.handle is not None):
                    raise ValueError('Qualified idle plant can only seed an already-held C4 opening context')
                if kind=='knife' and action is not None and seed!='knife_attack':
                    raise ValueError('Knife draw/switch coincides with an unqualified attack')
                if self.handle is not None:
                    payload,mode=self._outgoing(tick,kind,outgoing_disposition,server_tick,throw_strength,weapon)
                    outgoing=(self.handle,tick,payload)
                if seed!='draw_history' and seed_start_tick is not None:raise ValueError('Unexpected source history seed')
                self.clock=self._new(weapon,kind,tick,seed,ammo,seed_start_tick,action,weapon_handle)
                self.kind,self.weapon=kind,weapon
            elif weapon!=self.weapon or seed is not None or seed_start_tick is not None:
                raise ValueError('Same generation changed item identity or was reseeded')
            row=self._advance(tick,None if seed=='knife_attack' else action,ammo,server_tick,weapon_handle,throw_strength)
            data=self.sequence.emit(tick=tick,identity=identity,weapon_handle=weapon_handle,
                                    incoming=row['payload'],outgoing=outgoing,embedded_root=self.kind=='c4',
                                    same_graph_previous=mode in self.same_graph_previous_modes)
            self.handle=weapon_handle
            self.last=dict(row,payload=data,weapon=weapon,weapon_handle=weapon_handle,outgoing_mode=mode,
                outgoing_gameplay_state=(1 if outgoing_disposition=='dropped_outgoing' else 10)
                    if outgoing and outgoing_disposition!='deleted_predecessor' else None)
            return dict(self.last)
        except Exception as error:
            self.error=str(error);raise

    def snapshot(self,*,tick,identity):
        if self.error:raise ValueError('Source sequence continuity was lost')
        data=self.sequence.snapshot(tick=tick,identity=identity)
        return dict(self.last,payload=data)
