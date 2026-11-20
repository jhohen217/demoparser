"""Ordinary reload during the AWP's draw-to-idle transition."""

from .gun_timing_clock_v1 import GunTimingClock
from .source_gameplay_timestamp_v1 import legacy_reload_start


WEAPON = 'weapon_awp'


def cancel_draw_return(clock, tick):
    """Keep the preceding evaluated time for the ordinary reload entry."""
    if (not isinstance(clock, GunTimingClock) or clock.weapon != WEAPON
            or clock.phase != 'draw_return' or clock.terminal_error
            or clock.next_tick != tick or not 82 <= tick - clock.first <= 84):
        raise ValueError('Reload interrupts an unqualified AWP draw transition')
    clock.phase = 'idle'


def admit_legacy_reload(clock, tick, fields, previous, *, server_tick, rule):
    """Require the original reload edge, ammo continuity and both old locks."""
    ammo = fields.get('m_iClip1')
    if (type(ammo) is not int or not 0 <= ammo < 5 or previous.get('m_iClip1') != ammo
            or previous.get('m_iItemDefinitionIndex') != 9
            or previous.get('m_fLastShotTime') != fields.get('m_fLastShotTime')
            or fields.get('m_bIsInStealthReload') is True):
        raise ValueError('Reload interrupts draw without a qualified AWP source edge')
    stamp = legacy_reload_start(fields, previous, server_tick=server_tick,
                                interval=clock.interval, rule=rule)
    if stamp is None:
        raise ValueError('Reload interrupts draw without corroborated AWP source locks')
    cancel_draw_return(clock, tick)
    return stamp
