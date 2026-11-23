"""Source-driven sync timing for an uninterrupted AG2 weapon draw.

The source active-weapon transition starts the clip. The update that receives
the transition advances one tick immediately, as witnessed in three genuine
current-build draws. Graph keys, layer keys, clip duration and sync events come
from the installed resources. No donor timing bytes are used.

The timeline primitive includes the compiled linear return to a static or
looping idle. Fire, reload, inspect, weapon-switch carryover and unsynchronized
overlays require their own source intents and timing updates.
"""
import math
import struct

from .network_anim_timing_v1 import encode
from .viewmodel_sync_catalog_v1 import weapon_branches, layer_records


def f32(value):
    return struct.unpack('<f', struct.pack('<f', value))[0]


def fraction_time(percentage):
    if not math.isfinite(percentage) or not 0 <= percentage <= 1:
        raise ValueError('Sync position lies outside its normalized track')
    quantized = math.floor(f32(percentage * 65535.0) + .5)
    return dict(code_u8=0, fraction_u16=quantized)


def sync_time(clip, seconds):
    duration = clip['m_flDuration']
    track = clip['m_syncTrack']
    events = track['m_syncEvents']
    if (not math.isfinite(duration) or duration <= 0 or len(events) != 1
            or track['m_nStartEventOffset'] != 0
            or events[0]['m_startTime']['m_flValue'] != 0
            or events[0]['m_duration']['m_flValue'] != 1):
        raise ValueError('Qualified standalone draw requires one full-length sync event')
    percentage = f32(f32(seconds) / duration)
    return fraction_time(percentage)


def draw_times(clip,updates,interval,action_scale):
    """Advance the native f32 normalized clock, without elapsed-time division."""
    sync_time(clip,0)
    if type(updates) is not int or not 1<=updates<=4096:
        raise ValueError('Bounded uninterrupted draw clock required')
    delta=f32(f32(interval*action_scale)/clip['m_flDuration'])
    previous=current=0.0
    for _ in range(updates):
        previous=current;current=f32(current+delta)
    if current>1:raise ValueError('Draw extends beyond its unlooped clip')
    return previous,current


def pack_tree(root):
    def width(node):
        return (64 + sum(23 + 53 * len(record['tracks']) for record in node['records'])
                + sum(16 + width(child['node']) for child in node['children']))
    bits = width(root)
    count = (bits + 7) // 8
    return encode(dict(root=root, consumed_bits=bits, padding_bits=count * 8 - bits,
                       padding_value=0, byte_count=count))


def matches_graph_variation(branch, graph):
    resource = branch['graph_resource']
    _, separator, variation = resource.rpartition('+')
    if separator:
        expected = variation.removesuffix('.vnmgraph')
    elif (branch['node_path'].startswith('WPN/Knives/SM/')
          and resource.startswith('animation/graphs/viewmodel/viewmodel_knife_')
          and resource.endswith('.vnmgraph')):
        # Standalone knife graphs have their own root slot and use the default variation.
        expected = 'Default'
    else:
        return False
    return expected.casefold() == graph['m_variationID'].casefold()


def build_standalone_draw(root_graph, weapon_graph, clip, weapon, *,
                          tick, first_held_tick, interval, action_scale,
                          source_gameplay_state):
    if (type(tick) is not int or type(first_held_tick) is not int or first_held_tick < 0
            or tick < first_held_tick or source_gameplay_state != 11):
        raise ValueError('Explicit source transition and standalone deploying state required')
    if not math.isfinite(interval) or not 0 < interval <= .1 or not math.isfinite(action_scale) or action_scale <= 0:
        raise ValueError('Recorded tick interval and positive weapon action playback rate required')
    branch = weapon_branches(root_graph)['weapons'].get(weapon)
    if branch is None:
        raise ValueError('Weapon requires an unresolved installed graph selection')
    if not matches_graph_variation(branch, weapon_graph):
        raise ValueError('Weapon graph variation differs from the selected installed resource')
    if root_graph['m_skeleton'] != weapon_graph['m_skeleton'] or weapon_graph['m_skeleton'] != clip['m_skeleton']:
        raise ValueError('Draw clip and graphs do not share the compiled skeleton')
    layers = layer_records(weapon_graph)
    if any(not layer['state_machine_layer'] for node in layers for layer in node['layers']):
        raise ValueError('Unqualified non-state-machine draw overlay')
    age = tick - first_held_tick
    before,after=draw_times(clip,age+1,interval,action_scale)
    previous,current=fraction_time(before),fraction_time(after)
    child = dict(a=previous, b=current,
                 records=[dict(key=node['node_key'], tracks=[]) for node in layers], children=[])
    root = dict(a=dict(current), b=dict(current), records=[],
                children=[dict(key=branch['node_key'], node=child)])
    return pack_tree(root), dict(weapon=weapon, source_tick=tick, first_held_tick=first_held_tick,
                                 interval=interval, action_scale=action_scale, clip_duration=clip['m_flDuration'],
                                 graph_node=branch['node_key'], layer_nodes=[n['node_key'] for n in layers],
                                 source_derived=True, donor_bytes_copied=False,
                                 full_action_timeline_qualified=False)


def build_draw_idle_timing(root_graph, weapon_graph, draw_clip, idle_clip,
                           draw_state, idle_transition, weapon, *, tick,
                           first_held_tick, interval, action_scale):
    """An uninterrupted draw, its linear transition, and a looping idle clip.

    This is a transition primitive, not a graph state-machine interpreter.
    Timed completion, clip durations and easing come from the actual resources.
    Fire, reload, inspect, weapon switches and other interruptions supersede it.
    """
    events = [e for e in draw_state['m_timedRemainingEvents'] if e['m_ID'] == 'WPN_ACTION_COMPLETE']
    if (len(events) != 1 or events[0]['m_comparisionOperator'] != 'LessThanEqual'
            or draw_state['m_bUseActualElapsedTimeInStateForTimedEvents']
            or idle_clip['m_flDuration'] < 0 or idle_clip['m_nNumFrames'] < 1
            or idle_clip['m_skeleton'] != weapon_graph['m_skeleton']
            or idle_transition['m_blendWeightEasing'] != 'Linear'
            or idle_transition['m_transitionOptions']['m_flags'] != 0
            or idle_transition['m_nDurationOverrideNodeIdx'] != -1
            or idle_transition['m_timeOffsetOverrideNodeIdx'] != -1
            or idle_transition['m_flTimeOffset'] != 0):
        raise ValueError('Unqualified draw completion, transition or idle resource')
    idle_track = idle_clip['m_syncTrack']
    if (idle_track['m_nStartEventOffset'] != 0 or len(idle_track['m_syncEvents']) != 1
            or idle_track['m_syncEvents'][0]['m_startTime']['m_flValue'] != 0
            or idle_track['m_syncEvents'][0]['m_duration']['m_flValue'] != 1):
        raise ValueError('Qualified idle requires one full-length sync event')
    if not math.isfinite(interval) or not 0 < interval <= .1 or not math.isfinite(action_scale) or action_scale <= 0:
        raise ValueError('Positive recorded interval and action speed required')
    threshold = events[0]['m_flTimeValueSeconds']
    duration = draw_clip['m_flDuration']
    transition_duration = idle_transition['m_flDuration']
    if not 0 <= threshold < duration or not math.isfinite(transition_duration) or transition_duration <= 0:
        raise ValueError('Finite compiled draw completion and transition duration required')
    completion_tick = first_held_tick + math.ceil((duration - threshold) / (interval * action_scale)) - 1
    if tick <= completion_tick:
        payload, proof = build_standalone_draw(root_graph, weapon_graph, draw_clip, weapon,
            tick=tick, first_held_tick=first_held_tick, interval=interval,
            action_scale=action_scale, source_gameplay_state=11)
        return payload, dict(proof, phase='draw', completion_tick=completion_tick)

    # Construct the resource-selected tree, then replace its sync positions.
    payload, proof = build_standalone_draw(root_graph, weapon_graph, draw_clip, weapon,
        tick=first_held_tick, first_held_tick=first_held_tick, interval=interval,
        action_scale=action_scale, source_gameplay_state=11)
    from .network_anim_timing_v1 import decode
    document = decode(payload)
    root = document['root']
    child = root['children'][0]['node']
    elapsed = tick - completion_tick
    previous = current = progress = 0.0
    phase = 'transition'
    step = f32(interval * action_scale)
    increment = f32(step / transition_duration)
    # Completion is emitted after the draw's update. The next update starts
    # the transition at time zero; later updates advance its blended clock.
    for update in range(1, min(elapsed, 4096) + 1):
        progress = f32(progress + increment)
        if progress >= 1:
            last_transition_time = current
            phase = 'idle'
            previous = current = 0.0
            idle_duration = idle_clip['m_flDuration']
            if idle_duration > 0:
                if elapsed > 1_000_000:
                    raise ValueError('Idle exceeds the bounded point-evaluation budget')
                idle_delta = f32(step / idle_duration)
                for _ in range(elapsed):
                    previous = current
                    current = f32(current + idle_delta)
                    # A looping clip retains the 100% endpoint for one update.
                    if current > 1:
                        current = f32(current - int(current))
            elif elapsed == update:
                # A zero-duration target keeps the outgoing clock's previous
                # time on the completion update, then reports zero afterwards.
                previous = last_transition_time
            break
        if update == 1:
            continue
        previous = current
        blended = f32(duration + f32(f32(idle_clip['m_flDuration'] - duration) * progress))
        current = f32(f32(current + f32(step / blended)) % 1)
    else:
        if elapsed > 4096:
            raise ValueError('Transition exceeds its bounded integration budget')
    if phase == 'transition' and elapsed == 1 and idle_clip['m_flDuration'] > 0:
        # On entry the state machine exposes the newly updated target state's
        # times, although the transition's own clock initializes at zero.
        # Subsequent updates expose the transition clock. This is explicit in
        # VRF StateMachineNode.EvaluateTransitions and witnessed by native knife.
        previous = 0.0
        current = f32(step / idle_clip['m_flDuration'])
        if current > 1:
            current = f32(current - int(current))
    elif phase == 'transition' and elapsed == 1:
        # Unlike a running target clip, a static target does not update its
        # previous clock on entry. Preserve the draw's last evaluated time.
        previous = draw_times(draw_clip,completion_tick-first_held_tick+1,interval,action_scale)[1]
    if child['records']:
        # A gun's layer previous time follows the evaluated output. A plain
        # state machine (e.g. a knife) retains its distinct transition history.
        idle_first = f32(step/idle_clip['m_flDuration']) if idle_clip['m_flDuration']>0 else 0.0
        if idle_first>1:idle_first=f32(idle_first-int(idle_first))
        if elapsed==1:
            previous=draw_times(draw_clip,completion_tick-first_held_tick+1,interval,action_scale)[1]
        elif phase=='transition' and elapsed==2:
            previous=idle_first
        elif phase=='idle' and elapsed==update:
            previous=idle_first if update==2 else last_transition_time
    root['a'] = root['b'] = fraction_time(current)
    child['a'], child['b'] = fraction_time(previous), fraction_time(current)
    return pack_tree(root), dict(proof, source_tick=tick, phase=phase,
                                completion_tick=completion_tick,
                                transition_duration=transition_duration)
