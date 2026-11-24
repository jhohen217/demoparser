import unittest

from .audit_native_in_eye_camera_v1 import in_camera


class SpectatorCameraTests(unittest.TestCase):
    def test_applies_source_pitch_yaw_and_position(self):
        self.assertEqual(in_camera((14, 17, 32), (10, 20, 30, 0, 0)), (4, 3, 2))
        for point, camera, expected in (
            ((15, 24, 30), (10, 20, 30, 0, 90), (4, 5, 0)),
            ((10, 20, 22), (10, 20, 30, 90, 0), (8, 0, 0)),
        ):
            for actual, value in zip(in_camera(point, camera), expected, strict=True):
                self.assertAlmostEqual(actual, value)

    def test_refuses_missing_camera_angles(self):
        with self.assertRaisesRegex(ValueError, 'spectator'):
            in_camera((14, 17, 32), (10, 20, 30))


if __name__ == '__main__':
    unittest.main()
