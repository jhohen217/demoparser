import unittest

from .standing_idle_gait_clock_v1 import StandingIdleGaitClock, blend_duration_interval


class StandingIdleGaitClockTests(unittest.TestCase):
    def test_idle_center_uses_unscaled_duration_once(self):
        clock = StandingIdleGaitClock("idle", .73, .167, 1)
        durations = {"walk": 1}
        self.assertAlmostEqual(clock.advance(.1, {"walk": 1}, durations), .1 + 1/64)
        self.assertFalse(clock.initialized)

        weights = {"walk": .94, "idle": .06}
        first = clock.advance(.1, weights, durations)
        self.assertAlmostEqual(first, .1 + (1/64)/(.94 + .06*(.73/.167)))
        self.assertAlmostEqual(clock.advance(first, weights, durations), first + 1/64)
        clock.advance(first, {"walk": 1}, durations)
        self.assertAlmostEqual(clock.advance(first, weights, durations), first + 1/64)

    def test_already_evaluated_idle_vertex_is_scaled(self):
        clock = StandingIdleGaitClock("idle", .73, .167, 1, initialized=True)
        self.assertAlmostEqual(clock.advance(.99, {"idle": 1}, {}), .005625)

    def test_quantization_interval_caps_weight_and_respects_duration_order(self):
        increasing = blend_duration_interval((1, 1), (4, 4), 0)
        decreasing = blend_duration_interval((4, 4), (1, 1), 255)
        self.assertAlmostEqual(increasing[0], 1)
        self.assertAlmostEqual(increasing[1], 1 + 1.5/255)
        self.assertAlmostEqual(decreasing[0], increasing[0])
        self.assertAlmostEqual(decreasing[1], increasing[1])
        with self.assertRaises(ValueError):
            blend_duration_interval((1, 1), (4, 4), 256)


if __name__ == "__main__":
    unittest.main()
