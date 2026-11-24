"""Continue outgoing clocks for measured legacy owned-weapon departures."""

from .build_viewmodel_draw_timing_v1 import f32
from .grenade_timing_clock_v1 import GrenadeTimingClock
from .knife_attack_timing_v1 import KnifeAttackClock
from .knife_idle_timing_v1 import KnifeIdleClock
from .legacy_knife_idle_switch_v1 import MODE as KNIFE_MODE


FLASH = 'weapon_flashbang'
MP9 = 'weapon_mp9'
FLASH_MODE = 'continue_owned_flash_charge_on_cancel'
FLASH_THROW_HE = 'restart_owned_flash_throw_to_he'
FLASH_THROW_HE_CLIENT = 'AFE9CF1FFD9770831BEDB0E6FC51E3F217B77358B8B537539BA1A1CD38502493'
HE_GRENADE = 'weapon_hegrenade'
KNIFE_PHASES = {
    'weapon_knife': 'idle_breaker_return',
    'weapon_knife_ursus': 'idle_breaker',
}


def flash_pin_cancel(previous, departure, *, wire, tick, server_tick):
    """Check the exact still-owned flash generation and its cancellation edge."""
    before = previous['weapon']
    after = departure['fields']
    if (departure['role'] != 'owned' or not departure['present']
            or departure['field_tick'] != tick or departure['handle'] != previous['handle']
            or departure['generation']['class_name'] != 'CFlashbang'):
        return False
    if any(weapon.get('m_hOuter') != previous['handle']
           or weapon.get('m_hOwnerEntity') != wire or weapon.get('m_hParent') != wire
           or weapon.get('m_iItemDefinitionIndex') != 43
           or weapon.get('m_fThrowTime') != 0 or weapon.get('m_flThrowStrength') != 1
           for weapon in (before, after)):
        return False
    if before.get('m_bPinPulled') is not True or after.get('m_bPinPulled') is not False:
        return False
    prior_shot = before.get('m_fLastShotTime')
    new_shot = after.get('m_fLastShotTime')
    sequence_start = after.get('m_flSeqStartTime')
    if any(type(value) not in (int, float) for value in (prior_shot, new_shot, sequence_start)):
        return False
    return (f32(prior_shot) == f32((server_tick - 1) / 64)
            and f32(new_shot) == f32(sequence_start) == f32(server_tick / 64))


def flash_throw_to_he(previous, departure, current, *, wire, tick, server_tick):
    handle = previous['handle']
    if (departure['role'] != 'owned' or not departure['present'] or departure['field_tick'] != tick
            or departure['handle'] != handle or departure['generation']['class_name'] != 'CFlashbang'
            or current['handle'] == handle):
        return False
    before, after, incoming = previous['weapon'], departure['fields'], current['weapon']
    if not all(row.get('m_hOuter') == handle and row.get('m_hOwnerEntity') == row.get('m_hParent') == wire
               and row.get('m_iItemDefinitionIndex') == 43 and row.get('m_bPinPulled') is False
               and row.get('m_flThrowStrength') == 1 for row in (before, after)):
        return False
    if (incoming.get('m_hOuter') != current['handle'] or incoming.get('m_iItemDefinitionIndex') != 44
            or incoming.get('m_hOwnerEntity') != wire or incoming.get('m_hParent') != wire
            or incoming.get('m_bPinPulled') is not False
            or incoming.get('m_fThrowTime') != 0 or incoming.get('m_flThrowStrength') != 0):
        return False
    deadline, holster, shot = before.get('m_fThrowTime'), after.get('m_flSeqStartTime'), before.get('m_fLastShotTime')
    return (all(type(value) in (int, float) for value in (deadline, holster, shot))
            and f32((server_tick-1)/64) < f32(deadline) <= f32(server_tick/64)
            and after.get('m_fThrowTime') == 0 and f32(holster) == f32(server_tick/64)
            and before.get('m_hSequence') == 0 and after.get('m_hSequence') == 11
            and after.get('m_fLastShotTime') == shot and f32(shot) == f32((server_tick-7)/64))


def owned_switch_sequence_type(base):
    class OwnedSwitchSequence(base):
        flash_cancel_tick = None
        flash_throw_he_tick = None

        def admit_flash_cancel(self, previous, departure, *, wire, tick, server_tick):
            if (self.weapon == FLASH and self.last['phase'] == 'charge'
                    and isinstance(self.clock, GrenadeTimingClock)
                    and tick - self.clock.clock.first in (2, 3, 5, 7)
                    and flash_pin_cancel(previous, departure, wire=wire, tick=tick, server_tick=server_tick)):
                self.flash_cancel_tick = tick

        def admit_flash_throw_he(self, previous, departure, current, *, wire, tick, server_tick):
            if (self.weapon == FLASH and self.interval == 1/64 and isinstance(self.clock, GrenadeTimingClock)
                    and self.last['phase'] == 'throw' and self.last['tick'] == tick - 1
                    and self.clock.band == 'overhand'
                    and flash_throw_to_he(previous, departure, current, wire=wire, tick=tick, server_tick=server_tick)):
                self.flash_throw_he_tick = tick

        def _outgoing(self, tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon):
            if disposition == 'owned':
                if incoming_weapon == HE_GRENADE and tick == self.flash_throw_he_tick:
                    restart = GrenadeTimingClock(self.bank, FLASH, first_tick=tick,
                                                 interval=self.interval, action_scale=self.scale)
                    return restart.advance(tick, strength=0)['payload'], FLASH_THROW_HE
                if (incoming_weapon == 'weapon_hegrenade' and self.kind == 'knife'
                        and self.last['phase'] == KNIFE_PHASES.get(self.weapon)
                        and self.last['gameplay_state'] == 50):
                    idle = self.clock.idle if isinstance(self.clock, KnifeAttackClock) else self.clock
                    if isinstance(idle, KnifeIdleClock):
                        return self.clock.advance(tick, server_tick=server_tick)['payload'], KNIFE_MODE
                if incoming_weapon == MP9 and tick == self.flash_cancel_tick:
                    # The accepted switch clears the pin and publishes holster.
                    # The serialized outgoing branch evaluates the existing charge.
                    return self.clock.advance(tick, strength=0)['payload'], FLASH_MODE
            return super()._outgoing(tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon)

    return OwnedSwitchSequence
