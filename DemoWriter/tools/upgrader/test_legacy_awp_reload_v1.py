import unittest

from .legacy_awp_reload_v1 import admit_legacy_reload, cancel_draw_return
from .source_gameplay_timestamp_v1 import f32
from .test_gun_timing_clock_v1 import cursor


class LegacyAwpReloadTests(unittest.TestCase):
    def setUp(self):
        self.clock = cursor()
        self.clock.weapon = 'weapon_awp'
        self.clock.phase = 'draw_return'
        self.clock.next_tick = self.tick = self.clock.first + 82
        self.clock.current = 0.375
        self.old = dict(m_iItemDefinitionIndex=9, m_iClip1=1, m_bInReload=False,
                        m_fLastShotTime=689.81055)
        self.fields = dict(self.old, m_bInReload=True, m_flSeqStartTime=691.31354,
                           m_nNextPrimaryAttackTick=44480, m_nNextSecondaryAttackTick=44480,
                           m_flNextPrimaryAttackTickRatio=.8666687,
                           m_flNextSecondaryAttackTickRatio=.8666687)
        self.rule = dict(item=9, reload_lock_seconds=3.7)

    def test_source_edge_cancels_draw_return_and_keeps_the_previous_time(self):
        stamp = admit_legacy_reload(self.clock, self.tick, self.fields, self.old,
                                   server_tick=44245, rule=self.rule)
        self.assertEqual(stamp, f32(self.fields['m_flSeqStartTime']))
        self.assertEqual(self.clock.phase, 'idle')
        self.assertEqual(self.clock.current, 0.375)
        self.assertEqual(self.clock.next_tick, self.tick)

    def test_conflicting_source_edge_preserves_the_original_phase(self):
        for change in (dict(m_iClip1=2), dict(m_fLastShotTime=691.31354),
                       dict(m_bIsInStealthReload=True), dict(m_nNextSecondaryAttackTick=44481),
                       dict(m_bInReload=False)):
            with self.subTest(change=change):
                with self.assertRaisesRegex(ValueError, 'Reload interrupts draw'):
                    admit_legacy_reload(self.clock, self.tick, dict(self.fields, **change), self.old,
                                        server_tick=44245, rule=self.rule)
                self.assertEqual(self.clock.phase, 'draw_return')

    def test_other_weapons_and_unmeasured_draw_ages_still_require_qualification(self):
        self.clock.weapon = 'weapon_ak47'
        with self.assertRaisesRegex(ValueError, 'unqualified AWP draw'):
            cancel_draw_return(self.clock, self.tick)
        self.clock.weapon = 'weapon_awp'
        self.clock.first -= 3
        with self.assertRaisesRegex(ValueError, 'unqualified AWP draw'):
            cancel_draw_return(self.clock, self.tick)
        self.assertEqual(self.clock.phase, 'draw_return')


if __name__ == '__main__':
    unittest.main()
