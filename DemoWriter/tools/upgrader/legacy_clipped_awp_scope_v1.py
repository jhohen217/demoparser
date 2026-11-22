"""Recover the last settled AWP scope input at a trimmed checkpoint."""

import math

from .build_viewmodel_draw_timing_v1 import f32
from .source_gameplay_timestamp_v1 import state_timestamp


WEAPON = 'weapon_awp'


def settled_unscoped(state, *, server_tick, interval, profile):
    """Separate a scope-only deadline from the clocks that can hold an idle pose."""
    fields, pawn = state['weapon'], state['pawn']
    if (interval != 1/64 or fields.get('m_iItemDefinitionIndex') != 9 or fields.get('m_hSequence') != 5
            or fields.get('m_zoomLevel') != 0 or fields.get('m_weaponMode') != 0
            or fields.get('m_bInReload') is not False or pawn.get('m_bIsScoped') is not False):
        return None
    clocks = []
    for side in ('Primary', 'Secondary'):
        tick = fields.get(f'm_nNext{side}AttackTick')
        ratio = fields.get(f'm_flNext{side}AttackTickRatio')
        if type(tick) is not int or type(ratio) not in (int, float) or not 0 <= ratio < 1:
            return None
        clocks.append(tick + f32(ratio))
    primary, secondary = clocks
    shot, sequence, deploy = (fields.get(k) for k in ('m_fLastShotTime', 'm_flSeqStartTime',
                                                     'm_flTimeSilencerSwitchComplete'))
    if not all(type(n) in (int, float) and math.isfinite(n) for n in (shot, sequence, deploy)):
        return None
    delay = profile['scope_cooldown_seconds']
    accepted = secondary*interval - delay
    if (not 0 < shot < sequence < primary*interval < accepted < server_tick*interval
            or f32(deploy) != f32(primary*interval) or not 0 <= server_tick-secondary < 16):
        return None
    stamp = state_timestamp('gun', 'scope', server_tick=math.ceil(accepted/interval), interval=interval,
                            fields=fields, action_data=profile)
    # Only the readiness check uses this copy. The scope cooldown does not
    # change the qualified static gun clock, and source state stays intact.
    ready_fields = dict(fields, m_nNextSecondaryAttackTick=fields['m_nNextPrimaryAttackTick'],
                        m_flNextSecondaryAttackTickRatio=fields['m_flNextPrimaryAttackTickRatio'])
    return dict(timestamp=stamp, readiness_weapon=ready_fields)
