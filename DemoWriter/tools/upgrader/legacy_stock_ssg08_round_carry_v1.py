"""Reconstruct the observed stock SSG 08 carry into a new round."""

from dataclasses import dataclass

from .build_viewmodel_draw_timing_v1 import f32
from .legacy_stock_ssg08_reload_v1 import WEAPON
from .source_knife_opening_v1 import deploy_deadline


@dataclass(frozen=True)
class RetainedStockSSG08:
    tick: int
    handle: int
    timestamp: float
    idle_payload: bytes

    mode = 'retained_stock_ssg08'

    def spawn_row(self):
        return dict(payload=self.idle_payload, gameplay_state=11, phase='draw',
                    outgoing_gameplay_state=None, outgoing_mode=None)

    def finish(self, row, *, tick, handle, kind):
        if (tick != self.tick + 1 or handle != self.handle or kind != 'gun'
                or row['phase'] != 'draw' or row['gameplay_state'] != 11):
            raise ValueError('Retained rifle must begin its first draw on the next tick')
        return row


def qualified_carry(sequence, previous, state, *, tick, server_tick, wire, interval, pickups):
    """Bind an unchanged generation to a unique round spawn without pickups."""
    if (pickups != set() or sequence is None or sequence.weapon != WEAPON or sequence.last is None
            or sequence.last['tick'] != tick - 1 or sequence.last['phase'] != 'idle'
            or sequence.last['gameplay_state'] != 50 or sequence.clock.profile['idle']['m_flDuration'] != 0):
        return None
    handle, before, after = state['handle'], previous['weapon'], state['weapon']
    required = {'m_iItemDefinitionIndex', 'm_nSubclassID', 'm_iClip1', 'm_zoomLevel', 'm_weaponMode',
                'm_fLastShotTime', 'm_flSeqStartTime', 'm_hSequence', 'm_flTimeSilencerSwitchComplete',
                'm_hOuter', 'm_hOwnerEntity', 'm_hParent', 'm_bInReload', 'm_bBurstMode'}
    if not before or not after or not required <= before.keys() or not required <= after.keys():
        return None
    if (previous['handle'] != handle or sequence.handle != handle
            or before['m_iItemDefinitionIndex'] != 40 or after['m_iItemDefinitionIndex'] != 40
            or before['m_nSubclassID'] != after['m_nSubclassID']
            or type(before['m_iClip1']) is not int or not 0 <= before['m_iClip1'] < 10
            or after['m_iClip1'] != 10 or before['m_zoomLevel'] != 1 or after['m_zoomLevel'] != 0
            or before['m_weaponMode'] != 1 or after['m_weaponMode'] != 0
            or before['m_fLastShotTime'] != after['m_fLastShotTime']
            or before['m_flSeqStartTime'] != after['m_flSeqStartTime']
            or before['m_hSequence'] != after['m_hSequence']
            or before['m_flTimeSilencerSwitchComplete'] == after['m_flTimeSilencerSwitchComplete']
            or deploy_deadline(after, interval) != server_tick + 64):
        return None
    if not all(fields['m_hOuter'] == handle and fields['m_hOwnerEntity'] == fields['m_hParent'] == wire
               and fields['m_bInReload'] is False and fields['m_bBurstMode'] is False
               for fields in (before, after)):
        return None
    old_pawn, pawn = previous['pawn'], state['pawn']
    required_pawn = {'m_hActiveWeapon', 'm_hController', 'm_iHealth', 'm_lifeState', 'm_bIsScoped'}
    if not required_pawn <= old_pawn.keys() or not required_pawn <= pawn.keys():
        return None
    if (old_pawn['m_hActiveWeapon'] != handle or pawn['m_hActiveWeapon'] != handle
            or old_pawn['m_hController'] != pawn['m_hController'] or not 0 < old_pawn['m_iHealth'] <= 100
            or old_pawn['m_lifeState'] != 0 or pawn['m_lifeState'] != 0 or pawn['m_iHealth'] != 100
            or old_pawn['m_bIsScoped'] is not True or pawn['m_bIsScoped'] is not False):
        return None
    return RetainedStockSSG08(tick, handle, f32(server_tick * interval), sequence.last['payload'])
