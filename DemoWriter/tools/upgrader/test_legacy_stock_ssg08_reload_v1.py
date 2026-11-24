from types import SimpleNamespace
import unittest

from .legacy_stock_ssg08_reload_v1 import CLIENT, VPK, cancel_draw_return, source_reload_stamp, supported
from .ssg08_timing_clock_v1 import StockSSG08TimingClock


class StockSSG08ReloadTests(unittest.TestCase):
    def fields(self, ammo, sequence_time, lock, ratio):
        previous = dict(m_iClip1=ammo, m_iItemDefinitionIndex=40, m_zoomLevel=0, m_bInReload=False,
                        m_fLastShotTime=1778.3103)
        fields = dict(previous, m_bInReload=True, m_hSequence=21, m_flSeqStartTime=sequence_time,
                      m_bReloadVisuallyComplete=False, m_nNextPrimaryAttackTick=lock,
                      m_nNextSecondaryAttackTick=lock, m_flNextPrimaryAttackTickRatio=ratio,
                      m_flNextSecondaryAttackTickRatio=ratio)
        return fields, previous

    def test_older_reload_lock_recovers_whole_tick_and_subtick_sources(self):
        for server, ammo, seq, lock, fraction, expected in (
            (113987, 1, 1781.0469, 114225, .93333435, 1781.046875),
            (117813, 3, 1840.8154, 118051, .12083435, 1840.8154296875),
        ):
            with self.subTest(server=server):
                fields, previous = self.fields(ammo, seq, lock, fraction)
                stamp = source_reload_stamp(fields, previous, server_tick=server, interval=1/64)
                self.assertEqual(stamp, expected)
                self.assertIsNone(source_reload_stamp(dict(fields, m_zoomLevel=1), previous,
                    server_tick=server, interval=1/64))
                self.assertIsNone(source_reload_stamp(dict(fields, m_nNextSecondaryAttackTick=lock+1), previous,
                    server_tick=server, interval=1/64))

    def test_stock_draw_return_keeps_time_and_rejects_unmeasured_age(self):
        clock = StockSSG08TimingClock.__new__(StockSSG08TimingClock)
        clock.weapon, clock.phase, clock.first, clock.current = 'weapon_ssg08', 'draw_return', 100, .2
        clock.next_tick, clock.terminal_error = 163, None
        with self.assertRaisesRegex(ValueError, 'draw transition'):
            cancel_draw_return(clock, 163, 1781.)
        clock.next_tick = 164
        cancel_draw_return(clock, 164, 1781.)
        self.assertEqual((clock.phase, clock.current, clock.next_tick), ('idle', .2, 164))

    def test_requires_current_stock_asset_and_client(self):
        bank = SimpleNamespace(ssg08_stock=True, vpk_ref={'sha256': VPK})
        self.assertTrue(supported(bank, {'sha256': CLIENT}))
        self.assertFalse(supported(bank, {'sha256': 'new client'}))
        bank.ssg08_stock = False
        self.assertFalse(supported(bank, {'sha256': CLIENT}))


if __name__ == '__main__':
    unittest.main()
