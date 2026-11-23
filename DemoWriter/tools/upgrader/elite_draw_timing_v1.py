"""Timings for the installed Dual Berettas draw and unprompted idle."""

import math

from .build_viewmodel_draw_timing_v1 import fraction_time, pack_tree
from .source_action_timing_v1 import (
    LinearClipTransitionClock,
    SingleEventClipClock,
    base_layers,
    select_action_clip,
)
from .viewmodel_sync_catalog_v1 import weapon_branches


ELITE = 'weapon_elite'
RESOURCE = 'animation/graphs/viewmodel/viewmodel_gun_elites.vnmgraph'
MODE = 'restart_owned_elite_draw'
BOWIE = 'weapon_knife_survival_bowie'


def elite_draw_profile(bank):
    root, graph, clips = bank.weapon(ELITE)
    branch = weapon_branches(root)['weapons'][ELITE]
    if (branch['graph_resource'] != RESOURCE or graph['m_variationID'] != 'Default'
            or graph['m_skeleton'] != root['m_skeleton']):
        raise ValueError('The installed default Elite graph is required')
    nodes = graph['m_nodes']

    def node(path, kind):
        matches = [
            n for p, n in zip(graph['m_nodePaths'], nodes)
            if p == path and n['_class'] == kind
        ]
        if len(matches) != 1:
            raise ValueError('Unique compiled Elite node required: ' + path)
        return matches[0]

    prefix = 'actions/Actions/SM/'
    _, draw = select_action_clip(graph, clips, prefix + 'Deploying')
    _, idle = select_action_clip(graph, clips, prefix + 'Idle')
    actions = node('actions/Actions', 'CNmStateNode::CDefinition')
    root_node = nodes[graph['m_nRootNodeIdx']]
    default = root_node['m_stateDefinitions'][root_node['m_nDefaultStateIndex']]
    if default['m_nStateNodeIdx'] != actions['m_nNodeIdx']:
        raise ValueError('The compiled Elite default is not Actions')
    layers = tuple(base_layers(graph, root_node['m_nNodeIdx']) + base_layers(graph, actions['m_nNodeIdx']))
    deploying = node(prefix + 'Deploying', 'CNmStateNode::CDefinition')
    complete = [e for e in deploying['m_timedRemainingEvents'] if e['m_ID'] == 'WPN_ACTION_COMPLETE']
    idle_transition = node(prefix + 'Global Transitions/Idle', 'CNmTransitionNode::CDefinition')
    if (len(layers) != 1 or len(complete) != 1 or deploying['m_bUseActualElapsedTimeInStateForTimedEvents']
            or complete[0]['m_comparisionOperator'] != 'LessThanEqual'
            or not 0 <= complete[0]['m_flTimeValueSeconds'] < draw['m_flDuration']
            or idle['m_flDuration'] != 0 or idle_transition['m_blendWeightEasing'] != 'Linear'
            or idle_transition['m_transitionOptions']['m_flags'] != 0
            or idle_transition['m_nDurationOverrideNodeIdx'] != -1
            or idle_transition['m_timeOffsetOverrideNodeIdx'] != -1 or idle_transition['m_flTimeOffset'] != 0):
        raise ValueError('The Elite draw or static idle uses an unmeasured clock')
    return branch['node_key'], layers[0], draw, complete[0]['m_flTimeValueSeconds'], idle_transition['m_flDuration']


class EliteDrawClock:
    def __init__(self, profile, *, tick, interval, scale):
        self.key, self.layer, self.clip, remaining, self.transition_duration = profile
        self.first = self.next_tick = tick
        self.interval, self.scale = interval, scale
        self.clock = SingleEventClipClock(self.clip, first_tick=tick, interval=interval,
            action_scale=scale, initial_time=0)
        self.completion = tick + math.ceil((self.clock.duration - remaining) / (interval * scale)) - 1
        self.transition = None
        self.current = 0.0

    def payload(self, previous, current):
        before, after = fraction_time(previous), fraction_time(current)
        leaf = dict(a=before, b=after, records=[dict(key=self.layer, tracks=[])], children=[])
        return pack_tree(dict(a=after, b=after, records=[], children=[dict(key=self.key, node=leaf)]))

    def advance(self, tick, *, action=None, ammo_after_shot=None, ammo_before_reload=None):
        if tick != self.next_tick or action is not None:
            raise ValueError('Only a consecutive unprompted Elite draw or idle is qualified')
        before = self.current
        if tick <= self.completion:
            _, self.current = self.clock.advance(tick)
            phase = 'draw'
        else:
            if self.transition is None:
                self.transition = LinearClipTransitionClock(first_tick=tick,
                    source_duration=self.clock.duration, target_duration=0,
                    transition_duration=self.transition_duration, interval=self.interval,
                    action_scale=self.scale, initial_time=before)
            _, current = self.transition.advance(tick)
            # The static one-frame idle samples at full time on both
            # boundaries of the transition. Its elapsed duration is zero.
            self.current = 1.0 if tick == self.transition.first or self.transition.complete else current
            phase = 'idle' if self.transition.complete else 'draw_return'
        self.next_tick += 1
        return dict(tick=tick, phase=phase, payload=self.payload(before, self.current),
                    current_time=self.current, gameplay_state=11 if tick < self.completion else 50)

    def restart(self, tick):
        draw = SingleEventClipClock(self.clip, first_tick=tick, interval=self.interval,
            action_scale=self.scale, initial_time=0)
        return self.payload(self.current, draw.advance(tick)[1])


def elite_draw_sequence_type(base):
    class EliteDrawSequence(base):
        @classmethod
        def weapon_kind(cls, bank, weapon):
            if weapon == ELITE:
                elite_draw_profile(bank)
                return 'gun'
            return super().weapon_kind(bank, weapon)

        def _new(self, weapon, kind, tick, seed, ammo, seed_start_tick, action, weapon_handle):
            if weapon == ELITE:
                if kind != 'gun' or seed != 'draw' or action is not None:
                    raise ValueError('The Elite clock requires a source-observed draw')
                return EliteDrawClock(elite_draw_profile(self.bank), tick=tick, interval=self.interval, scale=self.scale)
            return super()._new(weapon, kind, tick, seed, ammo, seed_start_tick, action, weapon_handle)

        def _outgoing(self, tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon):
            if self.weapon == ELITE:
                if disposition == 'owned' and incoming_kind == 'knife':
                    phase = self.last['phase']
                    if phase == 'draw':
                        return self.clock.restart(tick), 'restart_drawing_gun_to_knife'
                    if phase in ('draw_return', 'idle'):
                        return self.clock.advance(tick)['payload'], 'continue_owned_elite_' + phase
                if (disposition == 'owned' and incoming_weapon == 'weapon_ak47'
                        and self.last['phase'] in ('draw', 'idle')):
                    return self.clock.restart(tick), MODE
                raise ValueError('Outgoing Elite phase or destination requires native qualification')
            if incoming_weapon == ELITE:
                if not (disposition == 'owned' and self.kind == 'knife' and
                        (self.last['phase'] == 'idle' or self.weapon == BOWIE and self.last['phase'] == 'idle_breaker')):
                    raise ValueError('Incoming Elite switch requires a qualified owned knife departure')
            return super()._outgoing(tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon)

    return EliteDrawSequence
