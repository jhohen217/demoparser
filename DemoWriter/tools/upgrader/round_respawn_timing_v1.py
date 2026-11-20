"""Compose the current Bayonet-to-Glock timing at an exact round respawn."""

from .viewmodel_timing_sequence_v1 import compose_switch


class BayonetGlockRespawn:
    """Advance the retired knife through the Glock's first evaluated tick.

    The caller binds the round-spawn events and both weapon generations.
    Only the pawn timing vector contains outgoing data. The deleted weapon
    receives no gameplay state or timestamp update.
    """

    def __init__(self, *, tick, knife_clock, glock_clock):
        if type(tick) is not int or tick < 1 or glock_clock.first != tick + 1:
            raise ValueError('Glock draw must start one tick after its round respawn')
        self.edge = self.next_tick = tick
        self.knife = knife_clock
        self.glock = glock_clock

    def advance(self, tick, *, server_tick):
        if tick != self.next_tick:
            raise ValueError('Consecutive round respawn timing required')
        if tick == self.edge:
            knife = self.knife.advance(tick, server_tick=server_tick)
            if knife['phase'] not in ('idle', 'attack'):
                raise ValueError('Round respawn requires a measured outgoing knife phase')
            row = dict(tick=tick, payload=knife['payload'], gameplay_state=11,
                       phase='draw', outgoing_gameplay_state=None,
                       outgoing_mode='round_respawn_advance_retired_knife')
        else:
            row = dict(self.glock.advance(tick), outgoing_gameplay_state=None, outgoing_mode=None)
            if tick == self.edge + 1:
                knife = self.knife.advance(tick, server_tick=server_tick)
                if knife['phase'] not in ('idle', 'attack'):
                    raise ValueError('First Glock draw crosses an unmeasured knife phase')
                row['payload'] = compose_switch(row['payload'], knife['payload'])
                row['outgoing_mode'] = 'round_respawn_first_glock_evaluation'
                self.knife = None
        self.next_tick += 1
        return row
