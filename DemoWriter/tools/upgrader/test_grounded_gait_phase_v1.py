import unittest

from .grounded_gait_phase_v1 import advance_phase, cycle_advance, direction_id, entry_phase


class GroundedGaitPhaseTests(unittest.TestCase):
    def test_current_r19_motion_crosses_into_northeast(self):
        offsets = {"N": 0.30000001192092896, "NE": 0.9300000071525574}
        self.assertEqual(entry_phase(-20.55656784652541, offsets), ("N", offsets["N"], 19661))
        self.assertEqual(entry_phase(-23.20193417699994, offsets), ("NE", offsets["NE"], 60948))
        self.assertEqual(direction_id(23.2), "NW")
        self.assertEqual(direction_id(360 - 23.2), "NE")

    def test_blended_duration_drives_cadence_and_wraps(self):
        weights = {"walk_ne_rifle": .25, "run_ne_rifle": .75}
        periods = {"walk_ne_rifle": 1.0, "run_ne_rifle": .733299970626831}
        expected = (1 / 64) / (.25 + .75 * periods["run_ne_rifle"])
        self.assertAlmostEqual(cycle_advance(weights, periods), expected)
        self.assertAlmostEqual(advance_phase(.99, weights, periods), expected - .01)

    def test_invalid_gait_inputs_fail(self):
        with self.assertRaises(ValueError):
            direction_id(float("inf"))
        with self.assertRaises(ValueError):
            cycle_advance({"run_n_rifle": .5}, {"run_n_rifle": 1})
        with self.assertRaises(ValueError):
            cycle_advance({"run_n_rifle": 1}, {"run_n_rifle": 0})
        with self.assertRaises(ValueError):
            advance_phase(1, {"run_n_rifle": 1}, {"run_n_rifle": 1})


if __name__ == "__main__":
    unittest.main()
