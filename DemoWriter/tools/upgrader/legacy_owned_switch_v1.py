"""Continue outgoing clocks for measured legacy owned-weapon departures."""

from .build_viewmodel_draw_timing_v1 import f32
from .grenade_timing_clock_v1 import GrenadeTimingClock
from .knife_attack_timing_v1 import KnifeAttackClock
from .knife_idle_timing_v1 import KnifeIdleClock
from .legacy_knife_idle_switch_v1 import MODE as KNIFE_MODE


FLASH = 'weapon_flashbang'
MP9 = 'weapon_mp9'
FLASH_MODE = 'continue_owned_flash_charge_on_cancel'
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


def owned_switch_sequence_type(base):
    class OwnedSwitchSequence(base):
        flash_cancel_tick = None

        def admit_flash_cancel(self, previous, departure, *, wire, tick, server_tick):
            if (self.weapon == FLASH and self.last['phase'] == 'charge'
                    and isinstance(self.clock, GrenadeTimingClock)
                    and tick - self.clock.clock.first in (2, 3, 5, 7)
                    and flash_pin_cancel(previous, departure, wire=wire, tick=tick, server_tick=server_tick)):
                self.flash_cancel_tick = tick

        def _outgoing(self, tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon):
            if disposition == 'owned':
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
