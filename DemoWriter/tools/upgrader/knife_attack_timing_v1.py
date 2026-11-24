"""Resource-derived knife timing, with explicit accepted inputs.

This emits sync times, not a selected clip or a body pose. Several knife clips
may share one timing signature. That equivalence never licenses choosing an
unknown attack type, hit result, paid-knife variation, or outgoing switch.
"""
from functools import lru_cache
import math
from pathlib import Path

from .build_viewmodel_draw_timing_v1 import sync_time
from .current_capture_2000938 import destination_dockcase_v1 as io
from .source_action_timing_v1 import select_action_clip
from .viewmodel_timing_sequence_v1 import DrawIdleClock
from .knife_idle_timing_v1 import KnifeIdleClock
from .weapon_idle_driver_v2 import driver_profile


INTENT_STATES=dict(primary_hit=500,primary_miss=501,secondary_hit=502,
                   secondary_miss=503,primary_backstab=504,secondary_backstab=505)
ECONOMY_PROOF = Path(__file__).with_name('profiles')/'economy_knife_attacks_2000948.json'


@lru_cache(maxsize=1)
def economy_attack_proof():
    ref, document = io.document(ECONOMY_PROOF)
    io.require(document['schema'] == 'economy-knife-attack-timing.2000948.v1',
               'Unknown economy knife attack proof')
    return ref, document


def certified_economy_attack(bank, weapon, intent):
    _, proof = economy_attack_proof()
    entry = proof['weapons'].get(weapon)
    io.require(entry is not None and intent in entry['intents'],
               'Economy knife attack intent needs a native control')
    binding = getattr(bank, 'legacy_timing_binding', None)
    current = (bank.vpk_ref['sha256'] == proof['vpk_sha256']
               and driver_profile()['client']['sha256'] == proof['client_sha256'])
    rebound = (binding is not None and binding['installed'] == bank.vpk_ref
               and binding['original']['sha256'] == proof['vpk_sha256']
               and binding['original_client']['sha256'] == proof['client_sha256'])
    io.require(current or rebound,
               'Economy knife attack proof requires the reviewed client and assets')
    return entry


def idle_limit(graph,idle,completion,interval,action_scale):
    states=[n for p,n in zip(graph['m_nodePaths'],graph['m_nodes']) if p=='actions/Idle/SM/Idle']
    if len(states)!=1 or states[0]['m_bUseActualElapsedTimeInStateForTimedEvents']:
        raise ValueError('Compiled knife idle completion rule required')
    events=states[0]['m_timedRemainingEvents']
    if (len(events)!=1 or events[0]['m_ID']!='WPN_IDLE_COMPLETE'
            or events[0]['m_comparisionOperator']!='LessThanEqual'
            or not 0<=events[0]['m_flTimeValueSeconds']<idle['m_flDuration']):
        raise ValueError('One bounded knife idle-complete event required')
    # An external idle-reset input may follow this first event. Without that
    # input, looping indefinitely would silently miss native idle-breakers.
    return completion+math.ceil((idle['m_flDuration']-events[0]['m_flTimeValueSeconds'])/(interval*action_scale))


def typed_attack_clips(nodes, states, attack_id):
    """Resolve the attack type through both alternating slash states."""
    def linked(index, kind=None):
        if type(index) is not int or not 0 <= index < len(nodes):
            raise ValueError('Knife attack node index is unresolved')
        path, node = nodes[index]
        if node['m_nNodeIdx'] != index or (kind is not None and node['_class'] != kind):
            raise ValueError('Knife attack node type is unresolved')
        return path, node

    choices = []
    for state in states:
        _, machine = linked(state['m_nChildNodeIdx'], 'CNmStateMachineNode::CDefinition')
        branches = []
        for entry in machine['m_stateDefinitions']:
            if entry['m_nEntryConditionNodeIdx'] == -1:
                continue
            _, condition = linked(entry['m_nEntryConditionNodeIdx'], 'CNmIDComparisonNode::CDefinition')
            if condition['m_comparison'] != 'Matches' or attack_id not in condition['m_comparisionIDs']:
                continue
            path, _ = linked(condition['m_nInputValueNodeIdx'], 'CNmControlParameterIDNode::CDefinition')
            if path == 'attack_type':
                branches.append(entry['m_nStateNodeIdx'])
        if len(branches) != 1:
            raise ValueError('One compiled knife branch required for '+attack_id)
        _, branch = linked(branches[0], 'CNmStateNode::CDefinition')
        path, child = linked(branch['m_nChildNodeIdx'])
        if child['_class'] == 'CNmParameterizedSelectorNode::CDefinition':
            parameter, _ = linked(child['m_parameterNodeIdx'], 'CNmControlParameterFloatNode::CDefinition')
            if parameter != 'attack_variation' or not child['m_optionNodeIndices']:
                raise ValueError('Knife attack variation is unresolved')
            choices.extend(linked(i, 'CNmClipNode::CDefinition') for i in child['m_optionNodeIndices'])
        elif child['_class'] == 'CNmClipNode::CDefinition':
            choices.append((path, child))
        else:
            raise ValueError('Knife attack clip selector is unresolved')
    return choices


def attack_profile(graph, clips, *, attack_id=None):
    nodes = list(zip(graph['m_nodePaths'], graph['m_nodes']))
    def node(path):
        found = [n for p, n in nodes if p == path]
        if len(found) != 1:
            raise ValueError('One compiled knife state or transition required: '+path)
        return found[0]
    states = [node('actions/Attack/SM/KnifeSlashOptions'+str(i)) for i in (0, 1)]
    choices = (typed_attack_clips(nodes, states, attack_id) if attack_id else
               [(p, n) for p, n in nodes if p.startswith('actions/Attack/')
                and n['_class'] == 'CNmClipNode::CDefinition' and n['m_nDataSlotIdx'] >= 0])
    if not choices:
        raise ValueError('No installed knife attack clips')
    signatures = []
    resources = set()
    for path, clip_node in choices:
        index = clip_node['m_nDataSlotIdx']
        if (type(index) is not int or not 0 <= index < len(graph['m_resources'])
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
    """An accepted attack resets its own state-machine previous time.

    Each accepted economy intent has a native exact-vector control.
    """
    def __init__(self, bank, weapon, *, tick, interval, action_scale, intent,weapon_index=None):
        io.require(intent in INTENT_STATES, 'An explicit knife attack intent is required')
        evidence = None if weapon in ('weapon_knife', 'weapon_knife_t') else certified_economy_attack(bank,weapon,intent)
        root, graph, clips = bank.weapon(weapon)
        group = evidence.get('attack_groups', {}).get(intent) if evidence is not None else None
        self.profile = attack_profile(graph, clips, attack_id=group['attack_id'] if group else None)
        if evidence is not None:
            expected_seconds = group['attack_seconds'] if group else evidence['attack_seconds']
            io.require(self.profile['attack']['m_flDuration'] == expected_seconds,
                       'Economy knife attack timing differs from the native control')
        self.state = INTENT_STATES[intent]
        self.clock = DrawIdleClock(root, graph, self.profile['attack'], self.profile['idle'],
            self.profile['state'], self.profile['transition'], weapon,
            first_held_tick=tick, interval=interval, action_scale=action_scale)
        self.source_idle_limit=idle_limit(graph,self.profile['idle'],self.clock.completion,interval,action_scale)
        self.clock.source_idle_limit=self.source_idle_limit
        self.idle=(KnifeIdleClock(self.clock,graph,clips,weapon_index=weapon_index,interval=interval,
            action_scale=action_scale,active_state=self.state,attack=True) if weapon_index is not None else None)

    def advance(self, tick,*,server_tick=None):
        if self.idle is not None:return self.idle.advance(tick,server_tick=server_tick)
        if tick>self.source_idle_limit:raise ValueError('Knife idle-breaker intent required')
        payload = self.clock.advance(tick)
        phase = dict(draw='attack', transition='attack_return', idle='idle')[self.clock.phase]
        return dict(tick=tick, payload=payload, phase=phase,
                    gameplay_state=50 if tick >= self.clock.completion else self.state,
                    current_time=self.clock.output_time)
