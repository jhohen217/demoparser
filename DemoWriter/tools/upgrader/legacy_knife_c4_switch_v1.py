"""Evaluate retiring weapon branches at measured switches involving C4."""

from .c4_timing_clock_v1 import C4TimingClock
from .grenade_timing_clock_v1 import GrenadeTimingClock
from .gun_timing_clock_v1 import GunTimingClock
from .knife_attack_timing_v1 import INTENT_STATES, KnifeAttackClock
from .knife_idle_timing_v1 import KnifeIdleClock
from .source_c4_intents_v1 import c4_intent


MODE = 'continue_owned_knife_attack_to_c4'
GRENADE_MODE = 'restart_owned_grenade_draw_to_c4'
AK_ACTION_MODE = 'continue_owned_ak_action_to_c4'
C4_EXIT_MODE = 'leave_owned_embedded_c4_action'
GRENADES = frozenset({'weapon_smokegrenade', 'weapon_hegrenade', 'weapon_flashbang'})
TARGET_STATES = {
    'weapon_knife_t': frozenset({INTENT_STATES['primary_miss'], INTENT_STATES['secondary_miss']}),
    'weapon_knife_canis': frozenset({INTENT_STATES['primary_miss'], INTENT_STATES['secondary_miss']}),
    'weapon_knife_m9_bayonet': frozenset({INTENT_STATES['primary_miss']}),
}


def owned_c4_exit(previous, departure, *, wire, tick, phase, incoming):
    measured = {('plant', 'weapon_glock'): 'c4_abort', ('abort_return', 'weapon_deagle'): None}
    if (phase, incoming) not in measured:
        return None
    handle = previous['handle']
    if (departure['role'] != 'owned' or not departure['present'] or departure['field_tick'] != tick
            or departure['handle'] != handle or departure['generation']['class_name'] != 'CC4'):
        return None
    before, after = previous['weapon'], departure['fields']
    if any(f.get('m_hOuter') != handle or f.get('m_hOwnerEntity') != wire or f.get('m_hParent') != wire
           or f.get('m_iItemDefinitionIndex') != 49 or f.get('m_bBombPlacedAnimation') is not False
           for f in (before, after)):
        return None
    if (before.get('m_bStartedArming') is not (phase == 'plant')
            or after.get('m_bStartedArming') is not False
            or before.get('m_fArmedTime') != after.get('m_fArmedTime')):
        return None
    action = c4_intent(before, after)
    if action == measured[phase, incoming]:
        return C4_EXIT_MODE, action
    return None


def knife_c4_switch_sequence_type(base):
    class KnifeC4SwitchSequence(base):
        c4_exit = None

        def admit_owned_c4_exit(self, previous, departure, *, wire, tick, incoming):
            if isinstance(self.clock, C4TimingClock):
                measured = owned_c4_exit(previous, departure, wire=wire, tick=tick,
                                         phase=self.last['phase'], incoming=incoming)
                if measured is not None:
                    self.c4_exit = (tick, incoming, measured)

        def _outgoing(self, tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon):
            if (self.kind == 'c4' and disposition == 'owned' and incoming_kind == 'gun'
                    and self.c4_exit is not None and self.c4_exit[:2] == (tick, incoming_weapon)):
                mode, action = self.c4_exit[2]
                # The retiring C4 graph is embedded, so the new pistol
                # supplies the root as the sequence publishes the holster.
                return self.clock.advance(tick, action=action)['payload'], mode
            if (disposition == 'owned' and self.kind == 'grenade' and incoming_kind == 'c4'
                    and incoming_weapon == 'weapon_c4' and self.weapon in GRENADES
                    and self.last['phase'] == 'draw' and isinstance(self.clock, GrenadeTimingClock)):
                reset = GrenadeTimingClock(self.bank, self.weapon, first_tick=tick,
                                           interval=self.interval, action_scale=self.scale)
                return reset.advance(tick, strength=0)['payload'], GRENADE_MODE
            if (disposition == 'owned' and self.kind == 'gun' and incoming_kind == 'c4'
                    and incoming_weapon == 'weapon_c4' and self.weapon == 'weapon_ak47'
                    and self.last['phase'] in ('fire', 'reload') and isinstance(self.clock, GunTimingClock)):
                return self.clock.advance(tick)['payload'], AK_ACTION_MODE
            if (disposition == 'owned' and self.kind == 'knife'
                    and incoming_kind == 'c4' and incoming_weapon == 'weapon_c4'
                    and self.last['phase'] == 'attack' and isinstance(self.clock, (KnifeAttackClock, KnifeIdleClock))
                    and self.last['gameplay_state'] in TARGET_STATES.get(self.weapon, ())):
                # C4 is embedded in the root. The outgoing knife supplies the
                # one referenced child for this switch update.
                return self.clock.advance(tick, server_tick=server_tick)['payload'], MODE
            return super()._outgoing(tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon)

    return KnifeC4SwitchSequence
