"""Evaluate the last graph sample of a deleted, settled weapon."""

from .source_weapon_timing_sequence_v1 import draw_clock


RESTART = 'restart_deleted_idle_gun_draw'
CONTINUE = 'continue_deleted_idle_weapon'
MODES = frozenset({RESTART, CONTINUE})

# Only routes with matching complete vectors at the native deletion edge and
# the successor's next update are admitted. The old entity takes no writes.
RESTART_TARGETS = {
    'weapon_ak47': frozenset({'weapon_glock', 'weapon_usp_silencer'}),
    'weapon_awp': frozenset({'weapon_glock'}),
    'weapon_famas': frozenset({'weapon_usp_silencer'}),
    'weapon_m4a1': frozenset({'weapon_usp_silencer'}),
    'weapon_m4a1_silencer': frozenset({'weapon_hkp2000', 'weapon_usp_silencer'}),
    'weapon_mp9': frozenset({'weapon_usp_silencer'}),
}
CONTINUE_TARGETS = frozenset({
    ('weapon_smokegrenade', 'weapon_usp_silencer'),
    ('weapon_deagle', 'weapon_knife_t'),
})


def deleted_idle_switch_sequence_type(base):
    class DeletedIdleSwitchSequence(base):
        def _outgoing(self, tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon):
            if (disposition == 'deleted_predecessor' and self.last['phase'] == 'idle'
                    and self.last['gameplay_state'] == 50):
                if incoming_weapon in RESTART_TARGETS.get(self.weapon, ()):
                    deploy = draw_clock(self.bank, self.weapon, self.kind, tick=tick,
                                        interval=self.interval, action_scale=self.scale)
                    return deploy.advance(tick), RESTART
                if (self.weapon, incoming_weapon) in CONTINUE_TARGETS:
                    if self.kind == 'grenade':
                        return self.clock.advance(tick, strength=0)['payload'], CONTINUE
                    return self.clock.advance(tick)['payload'], CONTINUE
            return super()._outgoing(tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon)

    return DeletedIdleSwitchSequence
