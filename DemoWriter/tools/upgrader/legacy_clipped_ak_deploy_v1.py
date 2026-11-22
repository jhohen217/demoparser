"""Recover an in-progress AK deploy at a trimmed legacy demo checkpoint."""

import math

from .build_viewmodel_draw_timing_v1 import f32


WEAPON = 'weapon_ak47'
DEPLOY_LOCK_TICKS = 64
DEPLOY_STATE_TICKS = 57


def deploy_start(state, *, pawn_wire, server_tick, interval):
    """Identify the legacy deploy lock that outlives a stale reload flag."""
    if interval != 1/64:
        return None
    weapon = state['weapon']
    pawn = state['pawn']
    handle = state['handle']
    if (pawn.get('m_lifeState') != 0 or pawn.get('m_iHealth', 0) <= 0
            or pawn.get('m_hActiveWeapon') != handle or weapon.get('m_hOuter') != handle
            or pawn_wire not in (weapon.get('m_hOwnerEntity'), weapon.get('m_hParent'))
            or any(pawn.get(key) for key in ('m_bIsScoped', 'm_bIsLookingAtWeapon', 'm_bIsHoldingLookAtWeapon'))):
        return None
    if (weapon.get('m_iItemDefinitionIndex') != 7 or weapon.get('m_hSequence') != 3
            or weapon.get('m_iClip1') != 30 or weapon.get('m_bInReload') is not False
            or weapon.get('m_bReloadVisuallyComplete') is not True
            or weapon.get('m_bBurstMode') is not False or weapon.get('m_weaponMode') != 0):
        return None
    lock = weapon.get('m_nNextPrimaryAttackTick')
    if (type(lock) is not int or weapon.get('m_nNextSecondaryAttackTick') != lock
            or weapon.get('m_flNextPrimaryAttackTickRatio') != 0
            or weapon.get('m_flNextSecondaryAttackTickRatio') != 0):
        return None
    start = lock - DEPLOY_LOCK_TICKS
    if not (0 < start < server_tick and 1 <= server_tick - start < DEPLOY_STATE_TICKS):
        return None
    shot, sequence, deploy_end = (weapon.get(key) for key in
                                  ('m_fLastShotTime', 'm_flSeqStartTime', 'm_flTimeSilencerSwitchComplete'))
    if not all(type(value) in (int, float) and math.isfinite(value) for value in (shot, sequence, deploy_end)):
        return None
    if f32(deploy_end) != f32(lock*interval) or not 0 <= f32(shot) < f32(sequence) <= f32(start*interval):
        return None
    return start


class OpeningDeploy:
    """Evaluate the known pre-clip deploy in recorded server-tick coordinates."""

    def __init__(self, sequence, *, identity, start, first_server_tick, state):
        self.sequence = sequence
        self.identity = identity
        self.handle = state['handle']
        self.fields = state['weapon']
        self.start = start
        self.timestamp = f32(start/64)
        self.phase = None
        self.gameplay_state = 11
        self.ready_for_idle = False
        for tick in range(start, first_server_tick):
            self._advance(tick, seed='draw' if tick == start else None)

    def _advance(self, tick, *, seed=None):
        row = self.sequence.advance(tick=tick, identity=self.identity, weapon_handle=self.handle,
                                    weapon=WEAPON, ammo=self.fields['m_iClip1'], server_tick=tick, seed=seed)
        self.ready_for_idle = self.phase == row['phase'] == 'idle'
        self.phase = row['phase']
        if row['gameplay_state'] != self.gameplay_state:
            self.gameplay_state = row['gameplay_state']
            self.timestamp = f32(tick/64)
        return row

    def advance(self, state, *, tick, server_tick):
        if state['handle'] != self.handle or state['weapon'] != self.fields:
            raise ValueError('Opening deploy lost its unchanged source weapon state')
        return dict(self._advance(server_tick), tick=tick)
