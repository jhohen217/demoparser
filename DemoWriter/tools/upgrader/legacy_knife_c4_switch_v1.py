"""Carry the active knife attack clock into a source-observed C4 equip."""

from .knife_attack_timing_v1 import INTENT_STATES, KnifeAttackClock


MODE = 'continue_owned_knife_attack_to_c4'
TARGET_STATES = {
    'weapon_knife_t': frozenset({INTENT_STATES['primary_miss'], INTENT_STATES['secondary_miss']}),
    'weapon_knife_canis': frozenset({INTENT_STATES['primary_miss'], INTENT_STATES['secondary_miss']}),
    'weapon_knife_m9_bayonet': frozenset({INTENT_STATES['primary_miss']}),
}


def knife_c4_switch_sequence_type(base):
    class KnifeC4SwitchSequence(base):
        def _outgoing(self, tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon):
            if (disposition == 'owned' and self.kind == 'knife'
                    and incoming_kind == 'c4' and incoming_weapon == 'weapon_c4'
                    and self.last['phase'] == 'attack' and isinstance(self.clock, KnifeAttackClock)
                    and self.clock.state == self.last['gameplay_state']
                    and self.clock.state in TARGET_STATES.get(self.weapon, ())):
                # C4 is embedded in the root. The outgoing knife supplies the
                # one referenced child for this switch update.
                return self.clock.advance(tick, server_tick=server_tick)['payload'], MODE
            return super()._outgoing(tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon)

    return KnifeC4SwitchSequence
