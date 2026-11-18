import unittest

from .inspect_recorded_aim_motion_v1 import angular_step,direction


class SphericalAimStepTests(unittest.TestCase):
    def test_wrap_and_poles_use_direction_geometry(self):
        self.assertAlmostEqual(angular_step(direction(179,0),direction(-179,0)),2,places=10)
        self.assertAlmostEqual(angular_step(direction(0,90),direction(170,90)),0,places=10)
        self.assertAlmostEqual(angular_step(direction(0,0),direction(90,0)),90,places=10)

    def test_combined_pitch_yaw_change_is_not_the_maximum_axis(self):
        value=angular_step(direction(0,0),direction(1,1))
        self.assertGreater(value,1.4)
        self.assertLess(value,1.42)
