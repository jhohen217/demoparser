"""Rebuild the measured AK-to-Glock switch when the AK is dropped during draw."""


def ak_draw_drop_sequence_type(base):
    class AKDrawDropSequence(base):
        def _outgoing(self, tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon):
            if (disposition == 'dropped_outgoing' and self.weapon == 'weapon_ak47'
                    and incoming_weapon == 'weapon_glock' and incoming_kind == 'gun'
                    and self.last['phase'] == 'draw' and 19 <= tick - self.clock.first <= 24):
                # Both departures evaluate the same draw sampler. The caller
                # still publishes the dropped weapon's gameplay state.
                payload, mode = super()._outgoing(tick, incoming_kind, 'owned', server_tick,
                                                  incoming_strength, incoming_weapon)
                if mode != 'restart_owned_gun_draw':
                    raise ValueError('Dropped AK draw requires the measured restart sampler')
                return payload, 'restart_dropped_ak_draw'
            return super()._outgoing(tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon)

    return AKDrawDropSequence
