import unittest

from .recoil_clock_values_2000947_v1 import nonpredictable_time


class RecoilClockTests(unittest.TestCase):
    def time(self, **kwargs):
        return nonpredictable_time(1400, .25, **dict(world_group=0, total_paused_ticks=100,
            pause_start_tick=1200, game_paused=False, rules_present=True, **kwargs))

    def test_world_zero_subtracts_pauses_then_advances_preserving_fraction(self):
        self.assertEqual(self.time(), dict(tick=1301, fraction=.25))

    def test_pause_clamps_before_subtraction(self):
        self.assertEqual(nonpredictable_time(1400, .25, world_group=0, total_paused_ticks=100,
            pause_start_tick=1200, game_paused=True, rules_present=True), dict(tick=1101, fraction=.25))

    def test_nonzero_world_and_absent_rules_bypass_pause_adjustment(self):
        for world, present in [(1, True), (0, False)]:
            self.assertEqual(nonpredictable_time(1400, 0, world_group=world, total_paused_ticks=100,
                pause_start_tick=1200, game_paused=True, rules_present=present)['tick'], 1401)

    def test_invalid_clock_fields_are_not_defaulted(self):
        for tick, fraction in [(True, 0.), (1400, float('nan')), (1400, 1.), ((1 << 31)-1, 0.)]:
            with self.assertRaises(ValueError):
                nonpredictable_time(tick, fraction, world_group=1, total_paused_ticks=0,
                    pause_start_tick=0, game_paused=False, rules_present=True)


if __name__ == '__main__':
    unittest.main()
