"""Continue an owned, settled HE grenade on the C4 selection tick."""

from .build_viewmodel_draw_timing_v1 import f32
from .grenade_timing_clock_v1 import GrenadeTimingClock


CLIENT = 'AFE9CF1FFD9770831BEDB0E6FC51E3F217B77358B8B537539BA1A1CD38502493'
HE = 'weapon_hegrenade'
C4 = 'weapon_c4'
MODE = 'continue_owned_idle_he_to_c4'


def owned_idle_edge(previous, departure, current, *, wire, tick, server_tick):
    handle = previous['handle']
    if (departure['role'] != 'owned' or not departure['present'] or departure['field_tick'] != tick
            or departure['handle'] != handle or departure['generation']['class_name'] != 'CHEGrenade'
            or current['handle'] == handle):
        return False
    before, after, incoming = previous['weapon'], departure['fields'], current['weapon']
    if not all(row.get('m_hOuter') == handle and row.get('m_hOwnerEntity') == row.get('m_hParent') == wire
               and row.get('m_iItemDefinitionIndex') == 44 and row.get('m_bPinPulled') is False
               and row.get('m_fThrowTime') == row.get('m_flThrowStrength') == 0
               for row in (before, after)):
        return False
    if (incoming.get('m_hOuter') != current['handle'] or incoming.get('m_iItemDefinitionIndex') != 49
            or incoming.get('m_hOwnerEntity') != wire or incoming.get('m_hParent') != wire
            or incoming.get('m_bStartedArming') is not False or incoming.get('m_bBombPlacedAnimation') is not False):
        return False
    departure_time = after.get('m_flSeqStartTime')
    return (before.get('m_nSubclassID') == after.get('m_nSubclassID') == 275615371
            and before.get('m_fLastShotTime') == after.get('m_fLastShotTime') == 0
            and before.get('m_hSequence') == 0 and after.get('m_hSequence') == 11
            and type(departure_time) in (int, float) and f32(departure_time) == f32(server_tick / 64))


def sequence_type(base):
    class OwnedIdleHeSequence(base):
        idle_he_departure = None

        def admit_idle_he(self, previous, departure, current, *, wire, tick, server_tick):
            if (self.weapon == HE and isinstance(self.clock, GrenadeTimingClock)
                    and self.last['phase'] == 'idle' and self.last['gameplay_state'] == 50
                    and self.last['tick'] == tick - 1 and self.handle == previous['handle']
                    and self.interval == 1/64
                    and owned_idle_edge(previous, departure, current, wire=wire, tick=tick, server_tick=server_tick)):
                self.idle_he_departure = tick

        def _outgoing(self, tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon):
            if self.idle_he_departure == tick and disposition == 'owned' and incoming_weapon == C4:
                return self.clock.advance(tick, strength=0)['payload'], MODE
            return super()._outgoing(tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon)

    return OwnedIdleHeSequence
