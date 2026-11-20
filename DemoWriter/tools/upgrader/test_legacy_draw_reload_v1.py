import math
import unittest

from .build_viewmodel_draw_timing_v1 import f32
from .legacy_draw_reload_v1 import admit_legacy_reload, cancel_draw_return
from .test_gun_timing_clock_v1 import cursor


def reload_edge(item, ammo, seconds):
    server_tick = 44245
    stamp = f32((server_tick - 0.25) / 64)
    end = (stamp + f32(seconds)) * 64
    tick = math.floor(end)
    ratio = f32(end - tick)
    previous = dict(m_iItemDefinitionIndex=item, m_iClip1=ammo,
                    m_bInReload=False, m_fLastShotTime=stamp - 2)
    current = dict(previous, m_bInReload=True, m_flSeqStartTime=stamp,
                   m_nNextPrimaryAttackTick=tick, m_nNextSecondaryAttackTick=tick,
                   m_flNextPrimaryAttackTickRatio=ratio, m_flNextSecondaryAttackTickRatio=ratio)
    return previous, current, server_tick, stamp


class LegacyDrawReloadTests(unittest.TestCase):
    def test_measured_weapons_use_the_source_and_installed_duration(self):
        cases = (
            ('weapon_ak47', 7, 15, 64, 2.466667, False),
            ('weapon_m4a1_silencer', 60, 0, 73, 3.066667, False),
            ('weapon_mp9', 34, 0, 79, 2.1666666666666665, True),
            ('weapon_awp', 9, 2, 82, 3.7, True),
        )
        for weapon, item, ammo, age, seconds, legacy in cases:
            with self.subTest(weapon=weapon):
                clock = cursor()
                clock.weapon, clock.phase, clock.current = weapon, 'draw_return', 0.375
                clock.next_tick = clock.first + age
                previous, fields, server_tick, stamp = reload_edge(item, ammo, seconds)
                rule = dict(item=item, reload_lock_seconds=seconds) if legacy else None
                installed = dict(m_flDisallowAttackAfterReloadStartDuration=seconds - 0.04 if legacy else seconds)
                self.assertEqual(admit_legacy_reload(clock, clock.next_tick, fields, previous,
                    server_tick=server_tick, rule=rule, action_data=installed), stamp)
                self.assertEqual((clock.phase, clock.current), ('idle', 0.375))

    def test_unchanged_reload_ammo_and_both_locks_are_required(self):
        clock = cursor()
        clock.weapon, clock.phase = 'weapon_ak47', 'draw_return'
        clock.next_tick = clock.first + 64
        previous, fields, server_tick, _ = reload_edge(7, 15, 2.466667)
        for change in (dict(m_iClip1=14), dict(m_iItemDefinitionIndex=16),
                       dict(m_bIsInStealthReload=True), dict(m_nNextSecondaryAttackTick=0),
                       dict(m_bInReload=False), dict(m_fLastShotTime=0)):
            with self.subTest(change=change):
                with self.assertRaisesRegex(ValueError, 'Reload interrupts draw'):
                    admit_legacy_reload(clock, clock.next_tick, dict(fields, **change), previous,
                        server_tick=server_tick, rule=None,
                        action_data=dict(m_flDisallowAttackAfterReloadStartDuration=2.466667))
                self.assertEqual(clock.phase, 'draw_return')

    def test_clock_keeps_the_unqualified_draw_phase(self):
        clock = cursor()
        clock.phase = 'draw_return'
        clock.next_tick = clock.first + 63
        for weapon in ('weapon_fiveseven', 'weapon_ak47'):
            clock.weapon = weapon
            with self.assertRaisesRegex(ValueError, 'Reload interrupts'):
                cancel_draw_return(clock, clock.next_tick)
            self.assertEqual(clock.phase, 'draw_return')


if __name__ == '__main__':
    unittest.main()
