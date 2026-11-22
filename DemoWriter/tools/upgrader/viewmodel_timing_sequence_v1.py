"""Advance qualified viewmodel clocks once per source tick and pawn lifetime.

These are timing primitives. They do not evaluate Valve's graph state machine.
Switch composition requires the outgoing graph's evaluated state on that tick;
it must not silently repeat yesterday's bytes or extrapolate a quantized value.
"""
from copy import deepcopy

from .build_viewmodel_draw_timing_v1 import (
    build_draw_idle_timing, f32, fraction_time, pack_tree,
)
from .network_anim_timing_v1 import decode


class DrawIdleClock:
    """Bounded-memory, linear-time counterpart of the point draw/idle builder."""

    def __init__(self, root_graph, weapon_graph, draw_clip, idle_clip,
                 draw_state, idle_transition, weapon, *, first_held_tick,
                 interval, action_scale,static_target_sample=None):
        first, proof = build_draw_idle_timing(
            root_graph, weapon_graph, draw_clip, idle_clip, draw_state,
            idle_transition, weapon, tick=first_held_tick,
            first_held_tick=first_held_tick, interval=interval,
            action_scale=action_scale)
        self.first = first_held_tick
        self.next_tick = first_held_tick
        self.interval = interval
        self.scale = action_scale
        self.step = f32(interval * action_scale)
        self.draw = deepcopy(draw_clip)
        self.idle_duration = idle_clip['m_flDuration']
        self.transition_duration = idle_transition['m_flDuration']
        self.completion = proof['completion_tick']
        self.root = decode(first)['root']
        if static_target_sample is not None and (type(static_target_sample) not in (int,float)
            or static_target_sample not in (0,1) or self.idle_duration!=0
            or self.root['children'][0]['node']['records']):
            raise ValueError('Static pose target requires a plain zero-duration state machine')
        self.static_target_sample=static_target_sample
        self.transition_time = self.progress = 0.0
        self.idle_time=0.0 if static_target_sample is None else float(static_target_sample)
        self.phase = 'draw'
        self.last = None
        self.output_time = None
        self.draw_time = 0.0
        self.draw_delta = f32(self.step/self.draw['m_flDuration'])

    def advance(self, tick):
        if type(tick) is not int or tick != self.next_tick:
            raise ValueError('Advance exactly once per consecutive source tick')
        prior_phase = self.phase
        if tick <= self.completion:
            before=self.draw_time
            self.draw_time=f32(self.draw_time+self.draw_delta)
            previous,current=fraction_time(before),fraction_time(self.draw_time)
            self.output_time=self.draw_time
        else:
            idle_previous = self.idle_time
            if self.idle_duration > 0:
                self.idle_time = f32(self.idle_time + f32(self.step / self.idle_duration))
                if self.idle_time > 1:
                    self.idle_time = f32(self.idle_time - int(self.idle_time))
            if self.phase != 'idle':
                self.progress = f32(self.progress + f32(self.step / self.transition_duration))
                if self.progress >= 1:
                    self.phase = 'idle'
            if self.phase == 'idle':
                before, after = idle_previous, self.idle_time
            elif tick == self.completion + 1:
                # Entry exposes the target clock; the transition clock is zero.
                self.phase = 'transition'
                before, after = (0.0 if self.static_target_sample is not None else idle_previous), self.idle_time
            else:
                before = self.transition_time
                blended = f32(self.draw['m_flDuration'] + f32(
                    f32(self.idle_duration - self.draw['m_flDuration']) * self.progress))
                self.transition_time = f32(f32(before + f32(self.step / blended)) % 1)
                after = self.transition_time
            previous, current = fraction_time(before), fraction_time(after)
            self.output_time = after
            if self.idle_duration == 0 and self.static_target_sample is None and (tick == self.completion + 1
                                           or self.phase == 'idle' and prior_phase != 'idle'):
                # A static target retains the outgoing previous time for the
                # boundary update. Copy its serialized value; never advance
                # a clock by extrapolating a quantized delta.
                previous = dict(self.root['b'])
        child = self.root['children'][0]['node']
        if child['records'] and self.last is not None:
            # Unsynchronized gun layers serialize their previous evaluated
            # output, including entry/exit of a looping idle transition.
            previous = dict(self.root['b'])
        self.root['a'] = dict(current)
        self.root['b'] = dict(current)
        child['a'], child['b'] = previous, current
        self.last = pack_tree(self.root)
        self.next_tick += 1
        return self.last

    def snapshot(self):
        """A checkpoint reads the current state without advancing its clock."""
        if self.last is None:
            raise ValueError('No evaluated source update exists yet')
        return self.last


def compose_switch(incoming, outgoing, *, incoming_embedded=False, outgoing_embedded=False,
                   same_graph_previous=False):
    """Serialize outgoing then incoming, as native evaluation visits them.

    Both vectors must already describe this update. The caller owns action
    selection, including a possible reset in the outgoing graph. Its old root
    clock is discarded; the incoming graph supplies the root clock. An explicit
    embedded layout (C4) has no referenced child to retain at the switch.
    A qualified same-graph restart keeps one incoming child and carries the
    prepared outgoing child's previous sample into it.
    """
    new = decode(incoming)
    old = decode(outgoing)
    if any(type(flag) is not bool for flag in (incoming_embedded,outgoing_embedded,same_graph_previous)):
        raise ValueError('Explicit switch layout flags required')
    if incoming_embedded and outgoing_embedded:
        raise ValueError('An embedded-to-embedded switch needs its own qualified reset rule')
    for document,embedded in ((old,outgoing_embedded),(new,incoming_embedded)):
        if (len(document['root']['children']) != (0 if embedded else 1) or document['root']['records']
                or document['padding_value'] != 0 or document['padding_bits'] > 7):
            raise ValueError('One generated weapon branch with accounted-for padding required')
    root = new['root']
    if same_graph_previous:
        if (incoming_embedded or outgoing_embedded
                or old['root']['children'][0]['key'] != root['children'][0]['key']):
            raise ValueError('Previous-sample carry requires the same referenced graph')
        root['children'][0]['node']['a'] = old['root']['children'][0]['node']['a']
        return pack_tree(root)
    if not outgoing_embedded:
        old_child = old['root']['children'][0]
        if not incoming_embedded and old_child['key'] == root['children'][0]['key']:
            raise ValueError('A same-graph item switch needs its own qualified reset rule')
        root['children'].insert(0, old_child)
    return pack_tree(root)


class PawnTimingSequence:
    """One explicit pawn generation and full weapon handles; no slot-only reuse."""

    def __init__(self, *, pawn_index, class_id, serial):
        if any(type(v) is not int or v < 0 for v in (pawn_index, class_id, serial)) or pawn_index >= 16384:
            raise ValueError('Exact pawn index, class and serial required')
        self.identity = (pawn_index, class_id, serial)
        self.last_tick = self.weapon_handle = self.last = None
        self.embedded_root = False

    def emit(self, *, tick, identity, weapon_handle, incoming, outgoing=None, embedded_root=False,
             same_graph_previous=False):
        if tuple(identity) != self.identity:
            raise ValueError('A new pawn generation needs a new sequence')
        if (type(tick) is not int or tick < 0 or
                (self.last_tick is not None and tick != self.last_tick + 1)):
            raise ValueError('One chronological update per source tick required')
        if type(weapon_handle) is not int or not 0 <= weapon_handle < 0xffffff:
            raise ValueError('Exact non-null source weapon wire handle required')
        if type(embedded_root) is not bool or type(same_graph_previous) is not bool:
            raise ValueError('Explicit switch layout flags required')
        if self.weapon_handle==weapon_handle and self.embedded_root!=embedded_root:
            raise ValueError('Same weapon generation changed its timing layout')
        switched = self.weapon_handle is not None and self.weapon_handle != weapon_handle
        if switched != (outgoing is not None):
            raise ValueError('A switch requires this tick\'s outgoing graph and only on that tick')
        if same_graph_previous and not switched:
            raise ValueError('A same-graph carry requires an exact generation change')
        if switched:
            old_handle, old_tick, old_payload = outgoing
            if old_handle != self.weapon_handle or old_tick != tick:
                raise ValueError('Outgoing graph must belong to the previous exact handle and current tick')
            result = compose_switch(incoming, old_payload,incoming_embedded=embedded_root,
                                    outgoing_embedded=self.embedded_root,same_graph_previous=same_graph_previous)
        else:
            document = decode(incoming)
            if (len(document['root']['children']) != (0 if embedded_root else 1)
                or document['root']['records'] or document['padding_value']!=0 or document['padding_bits']>7):
                raise ValueError('Ordinary updates must contain one selected weapon graph')
            result = incoming
        self.last_tick, self.weapon_handle, self.last = tick, weapon_handle, result
        self.embedded_root = embedded_root
        return result

    def snapshot(self, *, tick, identity):
        if tuple(identity) != self.identity or tick != self.last_tick or self.last is None:
            raise ValueError('Checkpoint requires the evaluated tick and exact pawn generation')
        return self.last
