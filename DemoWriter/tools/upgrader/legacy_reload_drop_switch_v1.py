"""Compose retiring firearm branches for measured reload, fire and idle drops."""


MODE = 'restart_dropped_gun_reload'
SAME_GRAPH = 'restart_same_graph_dropped_gun_reload'
MODES = frozenset({MODE, SAME_GRAPH})
FIRE = 'restart_dropped_gun_fire'
SAME_FIRE = 'restart_same_graph_dropped_gun_fire'
IDLE_KNIFE = 'continue_dropped_idle_gun_to_knife'
SAME_IDLE = 'restart_same_graph_dropped_idle_gun'
FIRE_IDLE_MODES = frozenset({FIRE, SAME_FIRE, IDLE_KNIFE, SAME_IDLE})
IDLE_KNIFE_PAIRS = {
    ('weapon_ak47', 'weapon_knife'), ('weapon_deagle', 'weapon_knife_karambit'),
    ('weapon_tec9', 'weapon_knife_m9_bayonet'), ('weapon_usp_silencer', 'weapon_knife_butterfly'),
}
TARGETS = {
    'weapon_ak47': frozenset({'weapon_ak47', 'weapon_awp', 'weapon_glock'}),
    'weapon_awp': frozenset({'weapon_ak47'}),
    'weapon_m4a1_silencer': frozenset({'weapon_ak47', 'weapon_awp'}),
}
FIRE_TARGETS = {
    'weapon_mp9': frozenset({'weapon_ak47', 'weapon_usp_silencer'}),
    'weapon_ak47': frozenset({'weapon_ak47'}),
}


def reload_drop_switch_sequence_type(base):
    class ReloadDropSwitchSequence(base):
        same_graph_previous_modes = frozenset({SAME_GRAPH, SAME_FIRE, SAME_IDLE})

        def _outgoing(self, tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon):
            if disposition == 'dropped_outgoing' and self.kind == 'gun':
                phase = self.last['phase']
                same_weapon = incoming_weapon == self.weapon
                result = None
                expected = 'restart_gun_draw_owned'
                if incoming_kind == 'gun':
                    if phase == 'reload' and incoming_weapon in TARGETS.get(self.weapon, ()):
                        result = SAME_GRAPH if same_weapon else MODE
                    elif phase == 'fire' and incoming_weapon in FIRE_TARGETS.get(self.weapon, ()):
                        result = SAME_FIRE if same_weapon else FIRE
                    elif (phase == 'idle' and self.weapon == incoming_weapon == 'weapon_ak47'
                          and self.last['current_time'] == 0):
                        result = SAME_IDLE
                elif phase == 'idle' and incoming_kind == 'knife' and (self.weapon, incoming_weapon) in IDLE_KNIFE_PAIRS:
                    result, expected = IDLE_KNIFE, 'continue_owned_idle_gun'
                if result:
                    # Compute the measured graph operand. The outer sequence
                    # still publishes the retiring entity's dropped state.
                    payload, mode = super()._outgoing(tick, incoming_kind, 'owned', server_tick,
                                                      incoming_strength, incoming_weapon)
                    if mode != expected:
                        raise ValueError('Firearm drop requires the native-measured departure sampler')
                    return payload, result
            return super()._outgoing(tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon)

    return ReloadDropSwitchSequence
