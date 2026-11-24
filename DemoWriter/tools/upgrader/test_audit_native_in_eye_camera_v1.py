import unittest

from .audit_native_in_eye_camera_v1 import in_camera, natural_route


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

    def test_natural_route_requires_contiguous_live_advances(self):
        opening = dict(last_seek=dict(destination=10, stable_paused_label=True),
                       at_creation=dict(label=11), route=[dict(start=10, target=11, reached=11, paused=11)],
                       rows=[dict(barrier=dict(start=11, target=20, reached=20, paused=20))])
        self.assertEqual(natural_route(opening), dict(last_seek=10, creation=11, final_sample=20))
        opening['rows'][0]['barrier']['start'] = 18
        with self.assertRaisesRegex(ValueError, 'previous pause'):
            natural_route(opening)


if __name__ == '__main__':
    unittest.main()
