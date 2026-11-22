"""Build the last grenade operand after a source-witnessed deletion."""

from .grenade_timing_clock_v1 import GrenadeTimingClock


MODE = 'restart_deleted_grenade_draw'
TARGETS = {
    'weapon_hegrenade': frozenset({'weapon_flashbang', 'weapon_smokegrenade', 'weapon_incgrenade'}),
    'weapon_flashbang': frozenset({'weapon_hegrenade'}),
    'weapon_smokegrenade': frozenset({'weapon_flashbang', 'weapon_hegrenade'}),
    'weapon_incgrenade': frozenset({'weapon_hegrenade'}),
}


def deleted_grenade_switch_sequence_type(base):
    class DeletedGrenadeSwitchSequence(base):
        def _outgoing(self, tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon):
            if (disposition == 'deleted_predecessor' and self.kind == incoming_kind == 'grenade'
                    and self.last['phase'] == 'throw' and isinstance(self.clock, GrenadeTimingClock)
                    and incoming_weapon in TARGETS.get(self.weapon, ())):
                # The graph is sampled once at the verified deletion edge.
                # Its entity is gone, so the outer sequence emits no scalar writes.
                deploy = GrenadeTimingClock(self.bank, self.weapon, first_tick=tick,
                                            interval=self.interval, action_scale=self.scale)
                return deploy.advance(tick, strength=incoming_strength)['payload'], MODE
            return super()._outgoing(tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon)

    return DeletedGrenadeSwitchSequence
