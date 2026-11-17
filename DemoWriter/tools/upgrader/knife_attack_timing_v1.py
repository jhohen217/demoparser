"""Resource-derived default-knife miss timing, with explicit accepted inputs.

This emits sync times, not a selected clip or a body pose. Several knife clips
may share one timing signature. That equivalence never licenses choosing an
unknown attack type, hit result, paid-knife variation, or outgoing switch.
"""
from .build_viewmodel_draw_timing_v1 import sync_time
from .source_action_timing_v1 import select_action_clip
from .viewmodel_timing_sequence_v1 import DrawIdleClock


def attack_profile(graph, clips):
    nodes = list(zip(graph['m_nodePaths'], graph['m_nodes']))
    def node(path):
        found = [n for p, n in nodes if p == path]
        if len(found) != 1:
            raise ValueError('One compiled knife state or transition required: '+path)
        return found[0]
    choices = [(p, n) for p, n in nodes if p.startswith('actions/Attack/')
               and n['_class'] == 'CNmClipNode::CDefinition' and n['m_nDataSlotIdx'] >= 0]
    if not choices:
        raise ValueError('No installed knife attack clips')
    signatures = []
    resources = set()
    for path, clip_node in choices:
        index = clip_node['m_nDataSlotIdx']
        if (type(index) is not int or index >= len(graph['m_resources'])
                or clip_node['m_flSpeedMultiplier'] != 1 or clip_node['m_nStartSyncEventOffset'] != 0
                or clip_node['m_nResetTimeValueNodeIdx'] != -1
                or clip_node['m_nPlayInReverseValueNodeIdx'] != -1 or clip_node['m_bAllowLooping']):
            raise ValueError('Knife clip speed, reset, reverse or looping is unresolved')
        resource = graph['m_resources'][index]
        clip = clips[resource]
        sync_time(clip, 0)
        if clip['m_skeleton'] != graph['m_skeleton']:
            raise ValueError('Knife attack skeleton differs')
        signatures.append((clip['m_flDuration'], clip['m_nNumFrames'], clip['m_syncTrack']))
        resources.add(resource)
    if any(value != signatures[0] for value in signatures):
        raise ValueError('Knife attack choices have different timing signatures')
    states = [node('actions/Attack/SM/KnifeSlashOptions'+str(i)) for i in (0, 1)]
    for state in states:
        events = state['m_timedRemainingEvents']
        if (state['_class'] != 'CNmStateNode::CDefinition'
                or state['m_bUseActualElapsedTimeInStateForTimedEvents']
                or len(events) != 1 or events[0]['m_ID'] != 'WPN_ACTION_COMPLETE'
                or events[0]['m_comparisionOperator'] != 'LessThanEqual'):
            raise ValueError('Knife attack completion primitive is unresolved')
    if states[0]['m_timedRemainingEvents'] != states[1]['m_timedRemainingEvents']:
        raise ValueError('Knife attack completion choices differ')
    _, idle = select_action_clip(graph, clips, 'actions/Idle/SM/Idle')
    resource = sorted(resources)[0]
    return dict(attack=clips[resource], idle=idle, state=states[0],
                transition=node('actions/Global Transitions/Idle'),
                timing_equivalent_resources=sorted(resources), clip_choice_resolved=False)


class KnifeAttackClock:
    """A source-qualified miss resets its own state-machine previous time.

    Native validation uses default knife primary/secondary
    misses. Hit/backstab gameplay states and other designs remain unqualified.
    """
    def __init__(self, bank, weapon, *, tick, interval, action_scale, intent):
        if weapon not in ('weapon_knife', 'weapon_knife_t') or intent not in ('primary_miss', 'secondary_miss'):
            raise ValueError('An explicit default-knife miss intent is required')
        root, graph, clips = bank.weapon(weapon)
        self.profile = attack_profile(graph, clips)
        self.state = 501 if intent == 'primary_miss' else 503
        self.clock = DrawIdleClock(root, graph, self.profile['attack'], self.profile['idle'],
            self.profile['state'], self.profile['transition'], weapon,
            first_held_tick=tick, interval=interval, action_scale=action_scale)

    def advance(self, tick):
        payload = self.clock.advance(tick)
        phase = dict(draw='attack', transition='attack_return', idle='idle')[self.clock.phase]
        return dict(tick=tick, payload=payload, phase=phase,
                    gameplay_state=50 if tick >= self.clock.completion else self.state,
                    current_time=self.clock.output_time)
