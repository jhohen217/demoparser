"""Compile a detached gun's draw branch for native-measured successor pairs."""


MODE = 'restart_dropped_gun_draw'
TARGETS = {
    'weapon_ak47': frozenset({'weapon_glock', 'weapon_usp_silencer', 'weapon_deagle', 'weapon_p250'}),
    'weapon_awp': frozenset({'weapon_glock', 'weapon_usp_silencer', 'weapon_ak47', 'weapon_m4a1_silencer'}),
    'weapon_m4a1_silencer': frozenset({'weapon_usp_silencer', 'weapon_knife_karambit'}),
    'weapon_mp9': frozenset({'weapon_usp_silencer'}),
    'weapon_mac10': frozenset({'weapon_p250'}),
    'weapon_p250': frozenset({'weapon_awp'}),
    'weapon_usp_silencer': frozenset({'weapon_ak47', 'weapon_bayonet', 'weapon_knife_karambit', 'weapon_knife_stiletto'}),
    'weapon_glock': frozenset({'weapon_knife_t', 'weapon_deagle', 'weapon_knife_survival_bowie',
                               'weapon_knife_karambit', 'weapon_knife_butterfly'}),
    'weapon_deagle': frozenset({'weapon_knife_canis', 'weapon_knife_karambit', 'weapon_knife_butterfly'}),
    'weapon_tec9': frozenset({'weapon_knife_butterfly'}),
}


def cross_slot_gun_drop_sequence_type(base):
    class CrossSlotGunDropSequence(base):
        def _outgoing(self, tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon):
            if (disposition == 'dropped_outgoing' and self.kind == 'gun'
                    and self.last['phase'] == 'draw' and incoming_weapon in TARGETS.get(self.weapon, ())):
                # The compiled child restarts the draw clock and retains the
                # previous sample in its first operand. Ownership changes the
                # published scalar state, which the outer sequence sets to 1.
                payload, mode = super()._outgoing(tick, incoming_kind, 'owned', server_tick,
                                                  incoming_strength, incoming_weapon)
                if mode not in ('restart_owned_gun_draw', 'restart_drawing_gun_to_knife'):
                    raise ValueError('Detached gun draw requires the measured restart sampler')
                return payload, MODE
            return super()._outgoing(tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon)

    return CrossSlotGunDropSequence
