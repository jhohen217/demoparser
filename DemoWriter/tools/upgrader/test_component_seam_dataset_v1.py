import unittest
from unittest.mock import patch

from .component_seam_dataset_v1 import complete_partitions, direction


class ComponentSeamDatasetTests(unittest.TestCase):
    def test_opposite_strafes_and_backward_motion_remain_distinct(self):
        for angle, expected in [(64.64, 'left'), (-71.5, 'right'),
                                (-153.5, 'backward'), (179.9, 'backward'), (0, 'forward')]:
            row = dict(source_kinematics=dict(planar_step_per_server_tick=2,
                                             movement_relative_body_degrees=angle))
            with self.subTest(angle=angle):
                self.assertEqual(direction(row), expected)
        self.assertEqual(direction(dict(source_kinematics=dict(
            planar_step_per_server_tick=0, movement_relative_body_degrees=None))), 'stationary')

    def test_calibration_cannot_drop_or_repeat_a_partition(self):
        def native(indices):
            return dict(observation_projection=dict(manifest_path='manifest', indices=indices))
        with patch('tools.upgrader.component_seam_dataset_v1.io.document',
                   return_value=({}, dict(windows=[{}, {}, {}]))):
            complete_partitions([native([0, 1]), native([2])])
            for values in ([native([0, 1])], [native([0, 1]), native([1, 2])]):
                with self.subTest(values=values), self.assertRaisesRegex(ValueError, 'exactly once'):
                    complete_partitions(values)


if __name__ == '__main__':
    unittest.main()
