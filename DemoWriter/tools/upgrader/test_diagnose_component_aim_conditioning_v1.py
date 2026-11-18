import unittest

from .diagnose_component_aim_conditioning_v1 import aim_step


def row(eye_yaw, body_yaw):
    return dict(source_motion=dict(m_angEyeAngles=[0., eye_yaw, 0.],
                                   m_angRotation=[0., body_yaw, 0.]))


class RelativeAimConditioningTests(unittest.TestCase):
    def test_common_eye_and_body_turn_keeps_relative_aim_fixed(self):
        self.assertAlmostEqual(aim_step(row(40., 10.), row(41., 11.)), 0., places=8)

    def test_fixed_eye_with_turning_body_still_changes_relative_aim(self):
        self.assertAlmostEqual(aim_step(row(40., 0.), row(40., 4.)), 4., places=6)
