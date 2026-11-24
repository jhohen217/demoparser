import unittest

from .landing_height_blend_v1 import StandingLandingBlend


class StandingLandingBlendTests(unittest.TestCase):
    def test_stock_landing_retimes_playing_clip_as_height_pose_takes_over(self):
        model = StandingLandingBlend(0.33331817388534546)
        for _ in range(11):
            sample = model.advance(50)
            self.assertFalse(sample["weighted"])
        self.assertEqual(sample["playing_phase"], 16897)

        observations = [
            (39.09375, 16175, 18439, 254),
            (36.4375, 20115, 20009, 249),
            (33.59375, 24333, 21636, 241),
            (30.546875, 28851, 23358, 227),
            (27.296875, 33672, 25225, 210),
            (23.859375, 38770, 27307, 188),
            (20.234375, 44146, 29711, 163),
            (16.40625, 49824, 32626, 134),
            (12.390625, 55779, 36436, 103),
            (8.171875, 62036, 41989, 71),
            (3.765625, 65535, 51434, 41),
            (0.03125, 65535, 65535, 17),
        ]
        for height, pose, playing, weight in observations:
            with self.subTest(height=height):
                self.assertEqual(model.advance(height), dict(
                    height_pose=pose, playing_phase=playing, playing_weight=weight, weighted=True,
                ))

    def test_invalid_height_leaves_state_intact(self):
        model = StandingLandingBlend(0.33331817388534546)
        with self.assertRaises(ValueError):
            model.advance(-1)
        self.assertEqual(model.advance(55)["playing_phase"], 1536)
