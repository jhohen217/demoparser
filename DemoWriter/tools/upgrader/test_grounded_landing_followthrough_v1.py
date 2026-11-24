import unittest

from .grounded_landing_followthrough_v1 import grounded_landing


class GroundedLandingTests(unittest.TestCase):
    def layers(self, flight_ticks, contact_age):
        return grounded_landing(contact_age, flight_ticks - 1 + contact_age,
                                plant_duration=0.53329998254776,
                                knife_duration=0.633316218852997,
                                rifle_duration=0.633316218852997)

    def test_plant_exit_uses_contact_age(self):
        for flight_ticks in (39, 47, 59):
            self.assertEqual(self.layers(flight_ticks, 6).gait_weight, 0)
            self.assertEqual(self.layers(flight_ticks, 7).gait_weight, 38)
            self.assertEqual(self.layers(flight_ticks, 8).gait_weight, 73)
        self.assertEqual(self.layers(47, 7).plant_clock, 15361)
        self.assertIsNone(self.layers(39, 19).plant)

    def test_rifle_fades_at_the_same_draw_age_across_flight_lengths(self):
        for flight_ticks, first_age in ((39, 20), (47, 12)):
            before = self.layers(flight_ticks, first_age - 1)
            first = self.layers(flight_ticks, first_age)
            last = self.layers(flight_ticks, first_age + 11)
            complete = self.layers(flight_ticks, first_age + 12)
            self.assertIsNone(before.rifle_additive_clock)
            self.assertEqual((first.rifle_additive_clock, first.rifle_additive_weight), (1617, 20))
            self.assertEqual((last.rifle_additive_clock, last.rifle_additive_weight), (19402, 239))
            self.assertEqual(complete.rifle_additive_clock, 21019)
            self.assertIsNone(complete.knife_additive_clock)
            self.assertIsNone(complete.rifle_additive_weight)
            self.assertEqual(last.draw_clock, 65535)
            self.assertIsNone(complete.draw_clock)

    def test_rifle_category_at_contact_uses_direct_landing(self):
        first = self.layers(59, 0)
        self.assertEqual(first.plant, "planted_start_n_rifle")
        self.assertEqual(first.rifle_additive_clock, 0)
        self.assertIsNone(first.knife_additive_clock)
        self.assertIsNone(first.rifle_additive_weight)

    def test_expired_rifle_layer_is_removed_instead_of_holding_its_last_pose(self):
        for flight_ticks, last in ((59, 40), (47, 51), (39, 59)):
            self.assertEqual(self.layers(flight_ticks, last).rifle_additive_clock, 64674)
            self.assertIsNone(self.layers(flight_ticks, last + 1).rifle_additive_clock)

    def test_refuses_nonphysical_inputs(self):
        for age, draw_age, duration in ((-1, 46, 1), (5, 5, 1), (0, 46, float("nan"))):
            with self.assertRaises(ValueError):
                grounded_landing(age, draw_age, plant_duration=duration, knife_duration=1, rifle_duration=1)


if __name__ == "__main__":
    unittest.main()
