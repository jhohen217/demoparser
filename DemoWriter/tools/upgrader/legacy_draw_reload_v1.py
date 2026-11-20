"""Source-qualified ordinary reloads that interrupt a gun's draw return."""

import math

from .gun_timing_clock_v1 import GunTimingClock
from .source_gameplay_timestamp_v1 import legacy_reload_start


# Item definition, magazine capacity, and bounds from native draw-age controls.
WEAPONS = {
    'weapon_ak47': (7, 30, 64, 67),
    'weapon_awp': (9, 5, 82, 84),
    'weapon_m4a1_silencer': (60, 20, 73, 76),
    'weapon_mp9': (34, 30, 77, 80),
}


def cancel_draw_return(clock, tick):
    """Keep the evaluated time as the regular reload takes over the draw."""
    if (not isinstance(clock, GunTimingClock) or clock.weapon not in WEAPONS
            or clock.phase != 'draw_return' or clock.terminal_error or clock.next_tick != tick):
        raise ValueError('Reload interrupts an unqualified draw transition')
    _, _, first_age, last_age = WEAPONS[clock.weapon]
    if not first_age <= tick - clock.first <= last_age:
        raise ValueError('Reload interrupts draw outside the measured transition ages')
    clock.phase = 'idle'


def admit_legacy_reload(clock, tick, fields, previous, *, server_tick, rule, action_data):
    item, capacity, _, _ = WEAPONS[clock.weapon]
    ammo = fields.get('m_iClip1')
    if (type(ammo) is not int or not 0 <= ammo < capacity or previous.get('m_iClip1') != ammo
            or previous.get('m_iItemDefinitionIndex') != item
            or previous.get('m_fLastShotTime') != fields.get('m_fLastShotTime')
            or fields.get('m_bIsInStealthReload') is True):
        raise ValueError('Reload interrupts draw without a qualified source edge')
    if rule is None:
        seconds = action_data.get('m_flDisallowAttackAfterReloadStartDuration')
        if type(seconds) not in (int, float) or not math.isfinite(seconds) or seconds <= 0:
            raise ValueError('Reload interrupts draw without an installed reload duration')
        rule = dict(item=item, reload_lock_seconds=seconds)
    stamp = legacy_reload_start(fields, previous, server_tick=server_tick,
                                interval=clock.interval, rule=rule)
    if stamp is None:
        raise ValueError('Reload interrupts draw without corroborated source locks')
    cancel_draw_return(clock, tick)
    return stamp
