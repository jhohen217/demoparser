"""Recover a clipped stock T knife attack from the original shared cooldown."""

import math

from .build_viewmodel_draw_timing_v1 import f32

WEAPON = 'weapon_knife_t'
INTENT = 'secondary_miss'
MIN_PRIMARY_LOCK_TICKS = .4 * 64
SECONDARY_MISS_LOCK_TICKS = 64
SECONDARY_HIT_LOCK_TICKS = 1.1 * 64


def secondary_miss_start(weapon, *, server_tick):
    if (weapon.get('m_iItemDefinitionIndex') != 59
            or weapon.get('m_ePlayerFireEventAttackType') != 2 or weapon.get('m_iClip1') != 0
            or weapon.get('m_bInReload') is not False or weapon.get('m_weaponMode') != 0):
        return None
    lock = weapon.get('m_nNextPrimaryAttackTick')
    fraction = weapon.get('m_flNextPrimaryAttackTickRatio')
    prior = weapon.get('m_fLastShotTime')
    if (type(lock) is not int or weapon.get('m_nNextSecondaryAttackTick') != lock
            or type(fraction) not in (int, float) or not 0 <= fraction < 1
            or weapon.get('m_flNextSecondaryAttackTickRatio') != fraction
            or type(prior) not in (int, float) or not math.isfinite(prior) or prior <= 0):
        return None
    fraction = f32(fraction)
    if not (fraction * 64).is_integer():
        return None
    deadline, primary = lock + fraction, f32(prior) * 64
    miss = deadline - SECONDARY_MISS_LOCK_TICKS
    contact = deadline - SECONDARY_HIT_LOCK_TICKS
    earliest = primary + MIN_PRIMARY_LOCK_TICKS
    # Allow a full tick around the stored primary clock and the exact
    # observed tick edge. Both possible contacts share the longer lock.
    if not (contact + 1 < earliest <= miss - 1 and 0 < server_tick - math.ceil(miss) < 61):
        return None
    return miss


class OpeningKnifeAttack:
    """Evaluate the admitted pre-clip attack until the next recorded input."""

    def __init__(self, sequence, *, identity, accepted, first_server_tick, state):
        self.sequence = sequence
        self.identity = identity
        self.handle = state['handle']
        self.weapon_fields = state['weapon']
        self.accepted = accepted
        self.first_evaluation_tick = math.ceil(accepted)
        self.timestamp = f32(accepted / 64)
        self.gameplay_state = None
        for server_tick in range(self.first_evaluation_tick, first_server_tick):
            self._advance(server_tick)

    def _advance(self, server_tick):
        seed = (dict(action=INTENT, seed='knife_attack')
                if server_tick == self.first_evaluation_tick else {})
        row = self.sequence.advance(tick=server_tick, identity=self.identity, weapon_handle=self.handle,
            weapon=WEAPON, ammo=0, server_tick=server_tick, **seed)
        if self.gameplay_state is not None and row['gameplay_state'] != self.gameplay_state:
            self.timestamp = f32(server_tick / 64)
        self.gameplay_state = row['gameplay_state']
        return row

    def advance(self, state, *, tick, server_tick):
        if state['handle'] != self.handle or state['weapon'] != self.weapon_fields:
            raise ValueError('Clipped knife attack lost its unchanged source weapon state')
        return dict(self._advance(server_tick), tick=tick)
