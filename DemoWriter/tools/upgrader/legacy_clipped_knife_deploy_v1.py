"""Recover a clipped stock CT knife draw from the original deploy lock."""

import math

from .build_viewmodel_draw_timing_v1 import f32
from .source_knife_opening_v1 import deploy_deadline


WEAPON = 'weapon_knife'
STOCK_CT_SUBCLASS = 294910436
DEPLOY_LOCK_TICKS = 64


def deploy_start(state, *, pawn_wire, server_tick, interval):
    pawn, fields, handle = state['pawn'], state['weapon'], state['handle']
    if (pawn.get('m_lifeState') != 0 or pawn.get('m_iHealth', 0) <= 0
            or pawn.get('m_hActiveWeapon') != handle
            or any(pawn.get(key) is not False for key in (
                'm_bIsScoped', 'm_bIsLookingAtWeapon', 'm_bIsHoldingLookAtWeapon'))
            or fields.get('m_hOuter') != handle
            or fields.get('m_hOwnerEntity') != pawn_wire or fields.get('m_hParent') != pawn_wire
            or fields.get('m_iItemDefinitionIndex') != 42 or fields.get('m_nSubclassID') != STOCK_CT_SUBCLASS
            or fields.get('m_hSequence') != 19
            or fields.get('m_iClip1') != 0 or fields.get('m_weaponMode') != 0
            or fields.get('m_bInReload') is not False or fields.get('m_bBurstMode') is not False):
        return None
    deadline = deploy_deadline(fields, interval)
    start = deadline - DEPLOY_LOCK_TICKS if deadline is not None else 0
    if not 0 < start < server_tick < deadline:
        return None
    clocks = fields.get('m_flSeqStartTime'), fields.get('m_fLastShotTime')
    if not all(type(value) in (float, int) and math.isfinite(value) for value in clocks):
        return None
    if all(0 <= f32(value) <= f32(start * interval) for value in clocks):
        return start
    return None


def warm_clock(clock, *, start, first_server_tick, label):
    """Advance the unobserved draw, then place its next evaluation at the clip label."""
    if not start < first_server_tick <= clock.base.completion:
        raise ValueError('Clipped knife draw must still be in its compiled deploy state')
    for tick in range(start, first_server_tick):
        if clock.advance(tick, server_tick=tick)['phase'] != 'draw':
            raise ValueError('Clipped knife history crossed an unobserved phase')
    delta = label - first_server_tick
    clock.next_tick += delta
    clock.base.first += delta
    clock.base.next_tick += delta
    clock.base.completion += delta
    clock.base.source_idle_limit += delta
    return clock


def with_clipped_knife_draw(base_type):
    class ClippedKnifeDrawSequence(base_type):
        clipped_knife_draw = None

        def _new(self, weapon, kind, tick, seed, ammo, seed_start_tick, action, weapon_handle):
            history = self.clipped_knife_draw
            self.clipped_knife_draw = None
            if history is None:
                return super()._new(weapon, kind, tick, seed, ammo, seed_start_tick, action, weapon_handle)
            if weapon != WEAPON or kind != 'knife' or seed != 'draw' or action is not None:
                raise ValueError('Clipped draw must open the verified stock CT knife graph')
            start, first_server_tick = history
            clock = super()._new(weapon, kind, start, seed, ammo, seed_start_tick, action, weapon_handle)
            return warm_clock(clock, start=start, first_server_tick=first_server_tick, label=tick)

    return ClippedKnifeDrawSequence
