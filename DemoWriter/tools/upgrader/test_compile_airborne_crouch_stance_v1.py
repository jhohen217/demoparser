from fractions import Fraction
import unittest

from .compile_airborne_crouch_stance_v1 import inair_phases, stance_fraction


class AirborneCrouchClockTests(unittest.TestCase):
    def test_early_release_fades_from_the_current_stance(self):
        expected = [0, 5, 10, 15, 10, 5, 0, 0]
        actual = [64 * stance_fraction(tick, crouch=1, release=4) for tick in range(8)]
        self.assertEqual(actual, expected)

    def test_stock_inair_phase_uses_the_previous_stance(self):
        expected = [1280, 2560, 3840, 5120, 6417, 7731, 9063, 10413, 11782, 13171, 14579]
        phases = inair_phases(1917, 1927, 1897, 1920,
                             standing_duration=Fraction(2, 3), crouched_duration=Fraction(4, 5))
        self.assertEqual(list(phases.values()), expected)


if __name__ == '__main__':
    unittest.main()
