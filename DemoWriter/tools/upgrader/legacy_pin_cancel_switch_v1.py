"""Build owned grenade pin cancellations from exact source state and measured policies."""

from .build_viewmodel_draw_timing_v1 import f32
from .grenade_timing_clock_v1 import GrenadeTimingClock


CONTINUE = 'continue_owned_grenade_on_cancel'
RESTART = 'restart_owned_grenade_on_cancel'
MODES = frozenset({CONTINUE, RESTART})
IDENTITIES = {
    'weapon_flashbang': ('CFlashbang', 43),
    'weapon_hegrenade': ('CHEGrenade', 44),
    'weapon_smokegrenade': ('CSmokeGrenade', 45),
    'weapon_incgrenade': ('CIncendiaryGrenade', 48),
}
POLICIES = {
    ('weapon_hegrenade', 'weapon_knife', 'ready', 1): CONTINUE,
    ('weapon_smokegrenade', 'weapon_knife', 'ready', 1): CONTINUE,
    ('weapon_smokegrenade', 'weapon_knife_karambit', 'ready', 1): CONTINUE,
    ('weapon_smokegrenade', 'weapon_knife_stiletto', 'ready', 1): CONTINUE,
    ('weapon_smokegrenade', 'weapon_knife_butterfly', 'charge_return', 1): CONTINUE,
    ('weapon_flashbang', 'weapon_knife_butterfly', 'ready', 1): CONTINUE,
    ('weapon_flashbang', 'weapon_knife_stiletto', 'ready', 1): CONTINUE,
    ('weapon_incgrenade', 'weapon_m4a1_silencer', 'ready', 1): CONTINUE,
    ('weapon_flashbang', 'weapon_awp', 'ready', 0): CONTINUE,
    ('weapon_flashbang', 'weapon_knife_canis', 'charge', 1): CONTINUE,
    ('weapon_flashbang', 'weapon_ak47', 'charge', 1): CONTINUE,
    ('weapon_incgrenade', 'weapon_hegrenade', 'charge', 1): RESTART,
    ('weapon_incgrenade', 'weapon_hegrenade', 'charge_return', 1): RESTART,
    ('weapon_flashbang', 'weapon_hegrenade', 'charge', 1): RESTART,
}


def cancellation_mode(previous, departure, *, old, new, phase, wire, tick, server_tick):
    """Require a same-generation, still-owned pin release without a throw."""
    if (departure['role'] != 'owned' or not departure['present']
            or departure['handle'] != previous['handle'] or departure['field_tick'] != tick):
        return None
    identity = IDENTITIES.get(old)
    if identity is None or departure['generation']['class_name'] != identity[0]:
        return None
    before, after = previous['weapon'], departure['fields']
    strength = before.get('m_flThrowStrength')
    if type(strength) not in (int, float):
        return None
    mode = POLICIES.get((old, new, phase, strength))
    if mode is None:
        return None
    handle = departure['handle']
    if any(f.get('m_hOuter') != handle or f.get('m_hOwnerEntity') != wire
           or f.get('m_hParent') != wire or f.get('m_iItemDefinitionIndex') != identity[1]
           or f.get('m_fThrowTime') != 0 or f.get('m_flThrowStrength') != strength
           for f in (before, after)):
        return None
    if before.get('m_bPinPulled') is not True or after.get('m_bPinPulled') is not False:
        return None
    prior, current, start = (before.get('m_fLastShotTime'), after.get('m_fLastShotTime'),
                             after.get('m_flSeqStartTime'))
    if any(type(value) not in (int, float) for value in (prior, current, start)):
        return None
    if f32(start) != f32(server_tick / 64):
        return None
    if strength == 0:
        return mode if prior == current == 0 else None
    if f32(prior) == f32((server_tick-1)/64) and f32(current) == f32(start):
        return mode
    return None


def grenade_cancel_sequence_type(base):
    class GrenadeCancelSequence(base):
        cancellation = None

        def admit_grenade_cancel(self, previous, departure, *, incoming, wire, tick, server_tick):
            if self.kind != 'grenade' or not isinstance(self.clock, GrenadeTimingClock):
                return
            mode = cancellation_mode(previous, departure, old=self.weapon, new=incoming,
                                     phase=self.last['phase'], wire=wire, tick=tick, server_tick=server_tick)
            if mode is not None:
                self.cancellation = (tick, incoming, mode)

        def _outgoing(self, tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon):
            if (disposition == 'owned' and incoming_strength in (None, 0) and self.cancellation is not None
                    and self.cancellation[:2] == (tick, incoming_weapon)):
                mode = self.cancellation[2]
                clock = self.clock
                if mode == RESTART:
                    clock = GrenadeTimingClock(self.bank, self.weapon, first_tick=tick,
                                               interval=self.interval, action_scale=self.scale)
                return clock.advance(tick, strength=0)['payload'], mode
            return super()._outgoing(tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon)

    return GrenadeCancelSequence
