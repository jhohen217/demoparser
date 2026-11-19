import math
import unittest

from .audit_seam_metric_witnesses_v1 import witnesses


class MetricWitnessTests(unittest.TestCase):
    def test_rotation_and_translation_have_independent_bone_witnesses(self):
        names = ['root', 'hand_R', 'ankle_R', 'eye_target']
        still = [[0., 0., 0., 1., 0., 0., 0., 1.] for _ in names]
        moved = [list(row) for row in still]
        moved[1][0] = 3.
        moved[2][6:] = [math.sin(math.radians(10)), math.cos(math.radians(10))]
        moved[3][0] = 100.
        moved[3][6:] = [math.sin(math.radians(30)), math.cos(math.radians(30))]
        result = witnesses(names, still, moved)
        self.assertEqual(result['root_relative_max_joint_step']['bone'], 'hand_R')
        self.assertEqual(result['root_relative_max_joint_angle_degrees']['bone'], 'ankle_R')
        self.assertAlmostEqual(result['root_relative_max_joint_angle_degrees']['raw_value'], 20.)
        self.assertEqual(result['root_relative_max_bone_step']['bone'], 'eye_target')
        self.assertEqual(result['root_relative_max_angle_degrees']['bone'], 'eye_target')

    def test_ambiguous_bone_order_refuses(self):
        row = [0., 0., 0., 1., 0., 0., 0., 1.]
        with self.assertRaises(ValueError):
            witnesses(['hand_R', 'hand_R'], [row, row], [row, row])


if __name__ == '__main__':
    unittest.main()
