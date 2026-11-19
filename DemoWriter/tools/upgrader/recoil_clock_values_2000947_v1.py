"""Conditional nonpredictable-pawn clock, including GameRules pause accounting."""
import math


def nonpredictable_time(tick, fraction, *, world_group, total_paused_ticks,
                       pause_start_tick, game_paused, rules_present):
    for value in (tick, world_group, total_paused_ticks, pause_start_tick):
        if type(value) is not int or not -(1 << 31) <= value < 1 << 31:
            raise ValueError('Signed32 native clock fields required')
    if type(fraction) not in (int, float) or not math.isfinite(fraction) or not 0 <= fraction < 1:
        raise ValueError('Normalized native fraction required')
    if type(game_paused) is not bool or type(rules_present) is not bool:
        raise ValueError('Explicit native branch booleans required')
    if world_group == 0 and rules_present:
        if game_paused and pause_start_tick > 0:
            tick = min(tick, pause_start_tick)
        tick -= total_paused_ticks
    tick += 1
    if not -(1 << 31) <= tick < 1 << 31:
        raise ValueError('Native clock arithmetic overflow refused')
    return dict(tick=tick, fraction=fraction)
