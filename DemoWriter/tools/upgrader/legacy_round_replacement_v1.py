"""Reconstruct the two evaluations at a source-confirmed round reset."""

from collections import Counter, defaultdict

from .build_viewmodel_draw_timing_v1 import f32, pack_tree
from .extract_legacy_action_intents_v1 import event_projection
from .knife_attack_timing_v1 import INTENT_STATES, KnifeAttackClock
from .network_anim_timing_v1 import decode
from .source_weapon_timing_sequence_v1 import draw_clock
from .viewmodel_timing_sequence_v1 import compose_switch


SAME_GRAPH = frozenset({(4, 4), (32, 32), (61, 61)})
RESTART_CHILD = frozenset({(7, 61), (4, 61), (61, 4), (1, 32)})
EMBEDDED_OUT = frozenset({(49, 4)})


def round_pickups(events, roster):
    """Index held-item witnesses only after a unique round and pawn spawn."""
    pawns = defaultdict(list)
    for actor in roster:
        pawns[actor['pawn'], (actor['pawn_wire'] >> 14) & 1023].append(actor['pawn_wire'])
    per_tick = defaultdict(list)
    for event in events:
        if event['name'] in ('round_prestart', 'player_spawn', 'item_equip', 'item_pickup'):
            per_tick[event['tick']].append(event)
    result = {}
    for tick, rows in per_tick.items():
        starts = [i for i, row in enumerate(rows) if row['name'] == 'round_prestart']
        if len(starts) != 1:
            continue
        spawns = []
        for i in range(starts[0] + 1, len(rows)):
            row = rows[i]
            if row['name'] != 'player_spawn':
                continue
            keys = row['keys']
            projected = event_projection(keys['userid_pawn'])
            matching = pawns[projected['index15'], projected['serial_low10']]
            if len(matching) == 1:
                spawns.append((i, matching[0], keys['userid']))
        pawn_counts = Counter(wire for _, wire, _ in spawns)
        user_counts = Counter(user for _, _, user in spawns)
        for index, wire, user in spawns:
            if pawn_counts[wire] != 1 or user_counts[user] != 1:
                continue
            own = [r for r in rows[index + 1:] if r['keys'].get('userid') == user]
            equips = {r['keys']['item'] for r in own if r['name'] == 'item_equip'}
            result[wire, tick] = {r['keys']['defindex'] for r in own
                                 if r['name'] == 'item_pickup' and r['keys']['item'] in equips}
    return result


def qualified_spawn(*, tick, server_tick, wire, state, outgoing, incoming_events, pickup_items, old_kind):
    """Bind a clean incoming draw to packet lifetimes and the original spawn."""
    fields = state['weapon']
    handle = state['handle']
    item = fields.get('m_iItemDefinitionIndex')
    old = outgoing['fields']
    if item not in pickup_items or item not in (4, 32, 49, 61):
        return False
    if item == 32 and (old_kind != 'gun' or old.get('m_iItemDefinitionIndex') not in (1, 32)):
        return False
    if old_kind not in ('gun', 'knife', 'c4') or (item == 49 and old_kind == 'c4'):
        return False
    now = [e for e in incoming_events if e['tick'] == tick]
    if len(now) != 1 or now[0]['kind'] != 'create' or now[0]['checkpoint']:
        return False
    create = now[0]
    if handle != create['entity'] | create['serial'] << 14:
        return False
    start = fields.get('m_flSeqStartTime')
    return (outgoing['handle'] != handle and outgoing['field_tick'] == tick - 1
            and outgoing['role'] == 'deleted_predecessor' and outgoing['present'] is False
            and old.get('m_hOuter') == outgoing['handle'] and fields.get('m_hOuter') == handle
            and wire in (old.get('m_hOwnerEntity'), old.get('m_hParent'))
            and wire in (fields.get('m_hOwnerEntity'), fields.get('m_hParent'))
            and state['pawn'].get('m_lifeState') == 0 and state['pawn'].get('m_iHealth') == 100
            and fields.get('m_hSequence') == 0 and fields.get('m_fLastShotTime') == 0
            and fields.get('m_bInReload', False) is False and fields.get('m_bBurstMode', False) is False
            and type(start) in (int, float) and f32(start) in (f32((server_tick - 1)/64), f32(server_tick/64)))


class RoundReplacement:
    """Keep the retiring clock for spawn while the new clock starts one tick later."""

    def __init__(self, sequence, *, identity, tick, server_tick, outgoing, incoming_handle, incoming_item, incoming_kind):
        self.tick = tick
        self.handle = incoming_handle
        self.server_tick = server_tick
        self.identity = identity
        self.outgoing = outgoing
        self.sequence = sequence
        self.mode = None
        self.spawn_payload = None
        fields = outgoing['fields']
        pair = fields['m_iItemDefinitionIndex'], incoming_item
        if (sequence is None or sequence.handle != outgoing['handle'] or sequence.last is None
                or sequence.last['tick'] != tick - 1):
            return
        phase, gameplay_state = sequence.last['phase'], sequence.last['gameplay_state']
        measured_attack = pair == (500, 4) and phase == 'attack' and gameplay_state == INTENT_STATES['secondary_miss']
        measured_t_attack = (
            pair == (59, 4) and isinstance(sequence.clock, KnifeAttackClock)
            and (phase, gameplay_state, sequence.clock.state) in (
                ('attack', INTENT_STATES['secondary_miss'], INTENT_STATES['secondary_miss']),
                ('attack_return', 50, INTENT_STATES['secondary_hit']),
            )
        )
        measured_draw = pair == (9, 61) and (phase, gameplay_state) == ('draw', 11)
        measured_fire = (pair == (4, 61) and (phase, gameplay_state) == ('fire', 100)
                         and fields.get('m_iClip1') == 19 and fields.get('m_bBurstMode', False) is False)
        if (phase, gameplay_state) != ('idle', 50) and not (
                measured_attack or measured_t_attack or measured_draw or measured_fire):
            return
        self.phase, self.gameplay_state = phase, gameplay_state
        if pair in SAME_GRAPH:
            self.mode = 'same_graph'
        elif ((sequence.kind == 'knife' and incoming_kind in ('gun', 'c4'))
                or (sequence.kind == 'gun' and incoming_kind == 'c4')):
            # These layouts share the same continued outgoing reference.
            # Each weapon clock still selects and evaluates its own installed graph.
            self.mode = 'carry_child'
        elif measured_draw or pair in RESTART_CHILD:
            self.mode = 'restart_child'
        elif pair in EMBEDDED_OUT:
            self.mode = 'embedded_out'
        if self.mode is not None:
            self.spawn_payload = self._advance_retiring(tick)['payload']

    def _advance_retiring(self, tick):
        row = self.sequence.advance(tick=tick, identity=self.identity, weapon_handle=self.outgoing['handle'],
            weapon=self.sequence.weapon, ammo=self.outgoing['fields'].get('m_iClip1'),
            server_tick=self.server_tick + tick - self.tick)
        if (row['phase'], row['gameplay_state']) != (self.phase, self.gameplay_state):
            raise ValueError('Round reset leaves the measured retiring phase')
        return row

    def spawn_row(self):
        return dict(payload=self.spawn_payload, gameplay_state=11, phase='draw',
                    outgoing_gameplay_state=None, outgoing_mode='round_replacement_spawn' if self.mode else None)

    def _carry_previous_time(self, draw_payload):
        old, draw = (decode(data)['root'] for data in (self.spawn_payload, draw_payload))
        [old_child], [draw_child] = old['children'], draw['children']
        if old_child['key'] != draw_child['key']:
            raise ValueError('Retiring time and draw evaluation require a shared graph reference')
        draw_child['node']['a'] = old_child['node']['b']
        return pack_tree(draw)

    def finish(self, row, *, tick, handle, kind):
        if tick != self.tick + 1 or handle != self.handle or row['gameplay_state'] != 11:
            raise ValueError('Round reset requires the exact first incoming draw evaluation')
        payload = row['payload']
        if self.mode == 'same_graph':
            payload = self._carry_previous_time(payload)
        elif self.mode == 'carry_child':
            old = self._advance_retiring(tick)['payload']
            payload = compose_switch(payload, old, incoming_embedded=kind == 'c4')
        elif self.mode == 'restart_child':
            seq = self.sequence
            clock = draw_clock(seq.bank, seq.weapon, seq.kind, tick=tick, interval=seq.interval, action_scale=seq.scale)
            payload = compose_switch(payload, self._carry_previous_time(clock.advance(tick)))
        return dict(row, payload=payload, outgoing_mode='round_replacement_first_evaluation' if self.mode else None)
