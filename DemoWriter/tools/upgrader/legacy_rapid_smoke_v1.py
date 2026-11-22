"""Recover a short legacy smoke release when its deadline uses the pin clock."""

import math

from .build_viewmodel_draw_timing_v1 import f32


WEAPON = 'weapon_smokegrenade'


def release_timestamp(previous, current, *, server_tick, interval, charge_ticks, fire_event):
    if (interval != 1 / 64 or type(server_tick) is not int or server_tick < 2
            or charge_ticks != 2 or not fire_event
            or previous.get('m_iItemDefinitionIndex') != 45 or current.get('m_iItemDefinitionIndex') != 45
            or previous.get('m_bPinPulled') is not True or current.get('m_bPinPulled') is not False
            or previous.get('m_fThrowTime') != 0
            or previous.get('m_flThrowStrength') != 1 or current.get('m_flThrowStrength') != 1):
        return None
    shot = f32((server_tick - 1) * interval)
    launch = f32((server_tick - 2) * interval + f32(.1))
    clocks = (previous.get('m_fLastShotTime'), current.get('m_fLastShotTime'), current.get('m_fThrowTime'))
    expected = (shot, shot, launch)
    if any(type(value) not in (int, float) or not math.isfinite(value) or f32(value) != limit
           for value, limit in zip(clocks, expected, strict=True)):
        return None
    for side in ('Primary', 'Secondary'):
        if (current.get('m_nNext'+side+'AttackTick') != server_tick + 31
                or current.get('m_flNext'+side+'AttackTickRatio') != 0):
            return None
    return shot
