"""Compose source-confirmed drops of the C4 and grenade viewmodel graphs."""

from .extract_legacy_action_intents_v1 import event_projection
from .grenade_timing_clock_v1 import GrenadeTimingClock


C4 = 'weapon_c4'
SMOKE = 'weapon_smokegrenade'
MOLOTOV = 'weapon_molotov'
HE = 'weapon_hegrenade'
WEAPONS = frozenset({C4, SMOKE, MOLOTOV, HE})
C4_MODE = 'drop_embedded_c4'
SMOKE_RESTART = 'restart_dropped_smoke_draw'
SMOKE_CONTINUE = 'continue_dropped_smoke'
MOLOTOV_RESTART = 'restart_dropped_molotov_draw'
HE_RESTART = 'restart_dropped_he_draw'
GRENADE_RESTARTS = frozenset({SMOKE_RESTART, MOLOTOV_RESTART, HE_RESTART})
MODES = GRENADE_RESTARTS | {C4_MODE, SMOKE_CONTINUE}

# Each row names incoming graphs measured in the corresponding departure phase.
# The underlying sequence already supports the C4 draw-to-AK control.
C4_TARGETS = {
    'draw': frozenset({'weapon_glock', 'weapon_awp', 'weapon_galilar',
                       'weapon_mac10', 'weapon_tec9', 'weapon_ssg08'}),
    'draw_return': frozenset({'weapon_glock', 'weapon_ak47'}),
    'idle': frozenset({'weapon_glock', 'weapon_ak47'}),
}
SMOKE_TARGETS = {
    'draw': frozenset({'weapon_ak47', 'weapon_awp'}),
    'transition': frozenset({'weapon_tec9'}),
    'idle': frozenset({'weapon_ak47', 'weapon_awp', 'weapon_tec9', 'weapon_ssg08'}),
}
GRENADE_DROPS = {
    SMOKE: ('CSmokeGrenade', 45, SMOKE_TARGETS),
    MOLOTOV: ('CMolotovGrenade', 46, {'draw': frozenset({'weapon_ak47', 'weapon_knife_karambit'})}),
    HE: ('CHEGrenade', 44, {'draw': frozenset({'weapon_knife_karambit'})}),
}


def c4_drop_events(events):
    """Return uniquely bound wire drop events by pawn and bomb slot."""
    unique = set()
    duplicates = set()
    for event in events:
        if event['name'] != 'bomb_dropped':
            continue
        keys = event['keys']
        bomb = keys.get('entindex')
        pawn_wire = keys.get('userid_pawn')
        if type(bomb) is not int or not 0 < bomb < 16384:
            continue
        try:
            pawn = event_projection(pawn_wire)
        except ValueError:
            continue
        key = (event['tick'], pawn['index15'], pawn['serial_low10'], bomb)
        if key in unique:
            duplicates.add(key)
        unique.add(key)
    return unique - duplicates


def departure_mode(previous, departure, *, weapon, incoming, phase, wire, tick, bomb_drops):
    """Admit the exact outgoing generation and the measured inactive operands."""
    if (departure['role'] != 'detached' or not departure['present']
            or departure['field_tick'] != tick or departure['handle'] != previous['handle']):
        return None
    handle = previous['handle']
    before = previous['weapon']
    after = departure['fields']
    if (before.get('m_hOuter') != handle or after.get('m_hOuter') != handle
            or before.get('m_hOwnerEntity') != wire or before.get('m_hParent') != wire
            or after.get('m_hOwnerEntity') != 0xffffff or after.get('m_hParent') != 0xffffff):
        return None
    if weapon == C4 and incoming in C4_TARGETS.get(phase, ()):
        key = (tick, wire & 16383, wire >> 14 & 1023, handle & 16383)
        if (key in bomb_drops and departure['generation']['class_name'] == 'CC4'
                and all(f.get('m_iItemDefinitionIndex') == 49 for f in (before, after))):
            return C4_MODE
    grenade = GRENADE_DROPS.get(weapon)
    if grenade:
        class_name, item, targets = grenade
        if (incoming in targets.get(phase, ()) and departure['generation']['class_name'] == class_name
                and all(f.get('m_iItemDefinitionIndex') == item and f.get('m_bPinPulled') is False
                        and f.get('m_fThrowTime') == f.get('m_flThrowStrength') == 0 for f in (before, after))):
            if weapon == MOLOTOV:
                return MOLOTOV_RESTART
            if weapon == HE:
                return HE_RESTART
            return SMOKE_RESTART if phase == 'draw' else SMOKE_CONTINUE
    return None


def detached_equipment_sequence_type(base):
    class DetachedEquipmentSequence(base):
        detached_equipment = None

        def admit_detached_equipment(self, previous, departure, *, incoming, wire, tick, bomb_drops):
            mode = departure_mode(previous, departure, weapon=self.weapon, incoming=incoming,
                phase=self.last['phase'], wire=wire, tick=tick, bomb_drops=bomb_drops)
            if mode is not None:
                self.detached_equipment = (tick, mode)

        def _outgoing(self, tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon):
            if (disposition == 'dropped_outgoing' and incoming_kind in ('gun', 'knife')
                    and self.detached_equipment is not None and self.detached_equipment[0] == tick):
                mode = self.detached_equipment[1]
                if mode == C4_MODE:
                    return self.clock.advance(tick)['payload'], mode
                clock = self.clock
                if mode in GRENADE_RESTARTS:
                    clock = GrenadeTimingClock(self.bank, self.weapon, first_tick=tick,
                        interval=self.interval, action_scale=self.scale)
                return clock.advance(tick, strength=0)['payload'], mode
            return super()._outgoing(tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon)

    return DetachedEquipmentSequence
