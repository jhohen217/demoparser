"""Source-confirmed scope interruptions on the stock SSG 08 clock."""

from .gun_timing_clock_v1 import GunTimingClock


class StockSSG08TimingClock(GunTimingClock):
    def __init__(self, root_graph, weapon_graph, clips, weapon, **seed):
        if weapon != 'weapon_ssg08':
            raise ValueError('Stock SSG 08 weapon required')
        super().__init__(root_graph, weapon_graph, clips, weapon, **seed)

    def advance(self,tick,*,action=None,ammo_after_shot=None,ammo_before_reload=None,scope_interrupt=False):
        if type(scope_interrupt) is not bool:
            raise ValueError('Explicit stock scope-interruption decision required')
        if scope_interrupt:
            if (type(tick) is not int or tick != self.next_tick or self.terminal_error
                    or self.phase != 'fire' or tick > self.fire_end or action is not None):
                raise ValueError('Scope interruption requires a moving stock SSG 08 fire clock')
            # The accepted zoom ends the attack early. Leave the previous
            # time intact and let the ordinary compiled return consume the tick.
            self.fire_end = tick-1
        return super().advance(tick,action=action,ammo_after_shot=ammo_after_shot,
                               ammo_before_reload=ammo_before_reload)
