import unittest

from .readonly_procedural_eye_2000946_v1 import sample_mode, eye_geometry


class EyeSampling(unittest.TestCase):
    def test_disabled_and_direct_branches(self):
        self.assertIsNone(sample_mode(-1, 1, 0, False))
        self.assertIsNone(sample_mode(0, 0, 0, True))
        self.assertIsNone(sample_mode(1, 0, 0x20, True))
        self.assertIsNone(sample_mode(2, 1, 0x20, True))

    def test_native_mode_one_falls_back_when_flag_is_clear(self):
        self.assertEqual(sample_mode(1, 1, 0, True), 0)
        self.assertEqual(sample_mode(1, 1, 0x20, True), 1)
        self.assertEqual(sample_mode(0, 0, 0x20, True), 1)
        self.assertEqual(sample_mode(-1, 0, 0x20, True), 0)

    def test_world_target_with_pitch_and_translated_parent(self):
        result = eye_geometry([-90, 0, 0], [10, 20, 30], [10, 20, 1030], 1000)
        self.assertLess(result['position_error'], 1e-10)
        self.assertEqual(result['actual_radius'], 1000)


if __name__ == '__main__':
    unittest.main()
