"""Evaluate measured draw and idle exits for a deleted weapon."""

from .source_weapon_timing_sequence_v1 import draw_clock


RESTART = 'restart_deleted_idle_gun_draw'
CONTINUE = 'continue_deleted_idle_weapon'
DRAW = 'restart_deleted_weapon_draw'
DRAW_RETURN = 'continue_deleted_gun_draw_return'
GRENADE_DRAW_RETURN = 'continue_deleted_grenade_draw_return'
MODES = frozenset({RESTART, CONTINUE, DRAW, DRAW_RETURN, GRENADE_DRAW_RETURN})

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
DRAW_TARGETS = {
    'weapon_awp': frozenset({'weapon_usp_silencer'}),
    'weapon_mp9': frozenset({'weapon_usp_silencer'}),
    'weapon_flashbang': frozenset({'weapon_ak47', 'weapon_mp9'}),
}
DRAW_RETURN_TARGETS = frozenset({
    ('weapon_famas', 'weapon_usp_silencer'),
    ('weapon_deagle', 'weapon_knife_canis'),
    ('weapon_m4a1_silencer', 'weapon_usp_silencer'),
})


def deleted_idle_switch_sequence_type(base):
    class DeletedIdleSwitchSequence(base):
        def _outgoing(self, tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon):
            if disposition == 'deleted_predecessor':
                phase = self.last['phase']
                if phase == 'draw' and incoming_weapon in DRAW_TARGETS.get(self.weapon, ()):
                    # The graph still evaluates its draw restart when the
                    # outgoing generation is deleted on this packet.
                    payload, mode = super()._outgoing(tick, incoming_kind, 'owned', server_tick,
                                                      incoming_strength, incoming_weapon)
                    if mode != 'restart_owned_' + self.kind + '_draw':
                        raise ValueError('Deleted draw requires the measured restart sampler')
                    return payload, DRAW
                if phase == 'draw_return' and (self.weapon, incoming_weapon) in DRAW_RETURN_TARGETS:
                    return self.clock.advance(tick)['payload'], DRAW_RETURN
                if (phase == 'transition' and self.last['gameplay_state'] == 50
                        and (self.weapon, incoming_weapon) == ('weapon_molotov', 'weapon_ssg08')):
                    return self.clock.advance(tick, strength=0)['payload'], GRENADE_DRAW_RETURN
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
