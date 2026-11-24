"""Continue an owned knife's idle variation on the transition tick."""

from .knife_attack_timing_v1 import KnifeAttackClock
from .knife_idle_timing_v1 import KnifeIdleClock


KNIVES = frozenset({
    'weapon_knife', 'weapon_knife_t', 'weapon_bayonet', 'weapon_knife_m9_bayonet',
    'weapon_knife_survival_bowie', 'weapon_knife_push', 'weapon_knife_canis',
})
DEPARTURES = {
    'idle_breaker_enter': frozenset({'gun', 'grenade'}),
    'idle_breaker': frozenset({'gun', 'grenade', 'c4'}),
    'idle_breaker_return': frozenset({'gun', 'c4'}),
}
MODE = 'continue_owned_knife_idle_variation'
T_SMOKE_RETURN_CLIENT = 'AFE9CF1FFD9770831BEDB0E6FC51E3F217B77358B8B537539BA1A1CD38502493'


def knife_idle_switch_sequence_type(base, *, t_smoke_return=False):
    class KnifeIdleSwitchSequence(base):
        def _outgoing(self, tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon):
            phase = self.last['phase']
            measured_smoke = (t_smoke_return and phase == 'idle_breaker_return' and self.weapon == 'weapon_knife_t'
                              and incoming_kind == 'grenade' and incoming_weapon == 'weapon_smokegrenade')
            if (self.kind == 'knife' and self.weapon in KNIVES and disposition == 'owned'
                    and (incoming_kind in DEPARTURES.get(phase, ()) or measured_smoke)
                    and self.last['gameplay_state'] == 50):
                # Attack-seeded idle also uses KnifeIdleClock. On exit the
                # engine evaluates this clock once and serializes its child.
                idle = self.clock.idle if isinstance(self.clock, KnifeAttackClock) else self.clock
                if isinstance(idle, KnifeIdleClock):
                    return self.clock.advance(tick, server_tick=server_tick)['payload'], MODE
            return super()._outgoing(tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon)

    return KnifeIdleSwitchSequence
