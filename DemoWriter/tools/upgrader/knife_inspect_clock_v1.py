"""Compile stock knife inspect timing from the witnessed preceding phase."""

from .build_viewmodel_draw_timing_v1 import f32, fraction_time, pack_tree
from .knife_attack_timing_v1 import attack_profile
from .knife_deploy_timing_v1 import deploy_profile
from .knife_idle_timing_v1 import PureClipTransition
from .network_anim_timing_v1 import decode
from .viewmodel_sync_catalog_v1 import weapon_branches


STOCK_T_KNIFE = 'weapon_knife_t'
STOCK_CT_KNIFE = 'weapon_knife'
INSPECT_EVENTS = ('WPN_INSPECT_INTRO', 'WPN_INSPECT_LOOP', 'WPN_INSPECT_OUTRO')


def inspect_time(events, normalized_time):
    if not 0 <= normalized_time < 1:
        raise ValueError('Inspect clock reached an unqualified clip exit')
    for index in range(len(events) - 1, -1, -1):
        start, width = events[index]
        if normalized_time >= start:
            time = fraction_time(f32(f32(normalized_time - start) / width))
            return dict(time, code_u8=index)
    raise ValueError('Inspect sync track has no opening marker')


def inspect_profile(bank, prior_phase, *, weapon=STOCK_T_KNIFE):
    if weapon != STOCK_T_KNIFE and (weapon != STOCK_CT_KNIFE or prior_phase != 'draw'):
        raise ValueError('No measured inspect entry phase for the selected knife')
    root, graph, clips = bank.weapon(weapon)
    nodes = dict(zip(graph['m_nodePaths'], graph['m_nodes'], strict=True))
    inspect = nodes['actions/Inspect/Inspects']
    slot = graph['m_referencedGraphSlots'][inspect['m_nReferencedGraphIdx']]
    if slot['m_nNodeIdx'] != inspect['m_nNodeIdx']:
        raise ValueError('Inspect graph slot differs from the compiled knife node')
    graph_name = graph['m_resources'][slot['m_dataSlotIdx']]
    referenced = bank.get(graph_name)
    resources = {
        referenced['m_resources'][node['m_nDataSlotIdx']]
        for name, node in zip(referenced['m_nodePaths'], referenced['m_nodes'], strict=True)
        if name.startswith('Inspect/') and node['_class'] == 'CNmClipNode::CDefinition'
        and node['m_nDataSlotIdx'] >= 0
    }
    clip_name, = resources
    clip = bank.get(clip_name)
    track = clip['m_syncTrack']
    events = track['m_syncEvents']
    if (track['m_nStartEventOffset'] != 0 or tuple(e['m_ID'] for e in events) != INSPECT_EVENTS
            or not root['m_skeleton'] == graph['m_skeleton'] == referenced['m_skeleton'] == clip['m_skeleton']):
        raise ValueError('Stock inspect graph and clip sync track differ')
    segments = tuple((event['m_startTime']['m_flValue'], event['m_duration']['m_flValue']) for event in events)
    if segments[0][0] != 0 or any(not 0 < width <= 1 for _, width in segments):
        raise ValueError('Positive inspect sync segments required')
    transition = nodes['actions/Global Transitions/Inspect']
    override = graph['m_nodes'][transition['m_nDurationOverrideNodeIdx']]
    condition = graph['m_nodes'][override['m_nSwitchValueNodeIdx']]
    duration_key = 'm_nTrueValueNodeIdx' if prior_phase == 'settled_idle' else 'm_nFalseValueNodeIdx'
    duration = graph['m_nodes'][override[duration_key]]
    if (transition['m_blendWeightEasing'] != 'Linear' or transition['m_transitionOptions']['m_flags'] != 0
            or override['_class'] != 'CNmFloatSwitchNode::CDefinition'
            or condition['m_conditions'] != [{'m_eventID': 'WPN_STATE_IDLE', 'm_eventTypeCondition': 'FullyInState'}]
            or duration['_class'] != 'CNmConstFloatNode::CDefinition' or duration['m_flValue'] <= 0):
        raise ValueError('Unqualified transition into stock knife inspect')
    if prior_phase == 'draw':
        source = deploy_profile(graph, clips)['clip']
    else:
        prior = {'secondary_miss': 'attack', 'recent_idle_after_secondary': 'idle',
                 'settled_idle': 'idle'}.get(prior_phase)
        if prior is None:
            raise ValueError('Inspect entry needs a witnessed preceding knife phase')
        source = attack_profile(graph, clips)[prior]
    return dict(weapon_key=weapon_branches(root)['weapons'][weapon]['node_key'],
                inspect_key=inspect['m_nNodeIdx'], source_seconds=source['m_flDuration'],
                inspect_seconds=clip['m_flDuration'], blend_seconds=duration['m_flValue'],
                segments=segments, graph=graph_name, clip=clip_name)


def timing_node(before, after, children=()):
    return dict(a=before, b=after, records=[], children=list(children))


class KnifeInspectClock:
    """Evaluate the measured entry and unlooped inspect phase until interruption."""

    def __init__(self, bank, *, first_tick, prior_phase, interval, weapon=STOCK_T_KNIFE):
        if type(first_tick) is not int or first_tick < 0 or interval != 1 / 64:
            raise ValueError('Exact stock inspect entry label and 64 Hz clock required')
        self.next_tick = first_tick
        self.profile = inspect_profile(bank, prior_phase, weapon=weapon)
        self.transition = PureClipTransition(self.profile['source_seconds'], self.profile['inspect_seconds'],
                                             self.profile['blend_seconds'], interval)
        self.cancelled = False

    def _advance(self, tick):
        if self.cancelled or type(tick) is not int or tick != self.next_tick:
            raise ValueError('One consecutive active inspect update required')
        previous_target = self.transition.target_time
        first = self.transition.first
        before, after = self.transition.advance()
        segments = self.profile['segments']
        current = inspect_time(segments, after)
        previous = current if first or self.transition.done else inspect_time(segments, before)
        target = timing_node(inspect_time(segments, previous_target),
                             inspect_time(segments, self.transition.target_time))
        child = dict(key=self.profile['inspect_key'], node=target)
        self.next_tick += 1
        return previous, current, child

    def advance(self, tick):
        previous, current, child = self._advance(tick)
        weapon = dict(key=self.profile['weapon_key'], node=timing_node(previous, current, [child]))
        return pack_tree(timing_node(current, current, [weapon]))

    def cancel_into_attack(self, tick, attack_payload):
        """Retain the outgoing inspect child on the first primary or secondary miss."""
        root = decode(attack_payload)['root']
        if root['records'] or len(root['children']) != 1:
            raise ValueError('Expected one active knife attack timing node')
        weapon = root['children'][0]
        if weapon['key'] != self.profile['weapon_key'] or weapon['node']['children'] or weapon['node']['records']:
            raise ValueError('Expected standalone incoming stock knife timing')
        _, _, outgoing = self._advance(tick)
        weapon['node']['children'].append(outgoing)
        self.cancelled = True
        return pack_tree(root)

    def cancel_into_primary(self, tick, primary_payload):
        return self.cancel_into_attack(tick, primary_payload)
