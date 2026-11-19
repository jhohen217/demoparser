import unittest

from .readonly_combined_pose_phase_2000946_v1 import root_relative


class EyeBasis(unittest.TestCase):
    def test_rotated_root_retains_world_and_relative_geometry(self):
        eye = dict(geometry=dict(expected_world_target=[10.,21.,30.]), target_position=[10.,21.,30.])
        # A 180 degree root rotation reverses the horizontal world displacement.
        value = root_relative(eye, [10.,20.,30.,1.,0.,0.,1.,0.])
        self.assertEqual(value['predicted_root_relative_target'], [0.,-1.,0.])
        self.assertEqual(value['observed_root_relative_target'], [0.,-1.,0.])
        self.assertFalse(value['source_pose_accuracy_qualified'])


if __name__ == '__main__':
    unittest.main()
