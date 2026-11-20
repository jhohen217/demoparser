import unittest

from .build_r22_crouched_direction_demo_v1 import RELEASE, release_curve


class CrouchReleaseTests(unittest.TestCase):
    def test_release_preserves_stock_timing_when_there_is_room(self):
        self.assertEqual(release_curve(len(RELEASE)), RELEASE)

    def test_release_reaches_zero_at_an_earlier_source_landing(self):
        curve = release_curve(10)
        self.assertEqual(curve, (229, 203, 177, 151, 126, 100, 74, 48, 22, 0))
        self.assertTrue(all(before > after for before, after in zip((255, *curve), curve)))
