"""Recover the source timestamp for a settled 14055 Deagle reload."""

import math

from .source_gameplay_timestamp_v1 import legacy_reload_start


WEAPON = 'weapon_deagle'
_LOCK = {'item': 1, 'reload_lock_seconds': 67 / 30}


def settled_reload_start(fields, previous, *, server_tick, interval, prior_phase, reload_event):
    """Require the measured ammo, action, and unchanged shot clock."""
    shot = fields.get('m_fLastShotTime')
    if (not reload_event or prior_phase != 'idle'
            or fields.get('m_iClip1') != 2 or previous.get('m_iClip1') != 2
            or previous.get('m_iItemDefinitionIndex') != _LOCK['item']
            or type(shot) not in (int, float) or not math.isfinite(shot)
            or shot != previous.get('m_fLastShotTime')):
        return None
    return legacy_reload_start(fields, previous, server_tick=server_tick, interval=interval, rule=_LOCK)
