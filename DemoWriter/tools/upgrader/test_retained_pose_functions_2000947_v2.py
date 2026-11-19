import unittest

from .port.port_retained_pose_functions_2000947_v2 import constrain


class AnchoredCandidateTests(unittest.TestCase):
    def test_table_identity_selects_its_template(self):
        self.assertEqual(constrain([10, 20], {20}), [20])

    def test_stale_anchor_does_not_fall_back_to_nearby_hit(self):
        self.assertEqual(constrain([10, 20], {30}), [])

    def test_disagreeing_anchors_fail(self):
        with self.assertRaises(ValueError):
            constrain([10, 20], {10, 20})


if __name__ == '__main__':
    unittest.main()
