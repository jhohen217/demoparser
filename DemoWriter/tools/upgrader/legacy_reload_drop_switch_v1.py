"""Compose the retiring firearm branch on a source-observed reload drop."""


MODE = 'restart_dropped_gun_reload'
SAME_GRAPH = 'restart_same_graph_dropped_gun_reload'
MODES = frozenset({MODE, SAME_GRAPH})
TARGETS = {
    'weapon_ak47': frozenset({'weapon_ak47', 'weapon_awp', 'weapon_glock'}),
    'weapon_awp': frozenset({'weapon_ak47'}),
    'weapon_m4a1_silencer': frozenset({'weapon_ak47', 'weapon_awp'}),
}


def reload_drop_switch_sequence_type(base):
    class ReloadDropSwitchSequence(base):
        same_graph_previous_mode = SAME_GRAPH

        def _outgoing(self, tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon):
            if (disposition == 'dropped_outgoing' and self.kind == incoming_kind == 'gun'
                    and self.last['phase'] == 'reload'
                    and incoming_weapon in TARGETS.get(self.weapon, ())):
                # Native starts the deploy sampler with the reload's last
                # evaluated time. The outer sequence publishes drop state 1.
                payload, mode = super()._outgoing(tick, incoming_kind, 'owned', server_tick,
                                                  incoming_strength, incoming_weapon)
                if mode != 'restart_gun_draw_owned':
                    raise ValueError('Reload drop requires the native-measured deploy sampler')
                return payload, SAME_GRAPH if incoming_weapon == self.weapon else MODE
            return super()._outgoing(tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon)

    return ReloadDropSwitchSequence
