import unittest

import numpy as np

from .raycast_nuke_surface_v1 import bounds_distance, intersect_triangles, source_ray


class NukeSurfaceRayTests(unittest.TestCase):
    def test_center_pixel_uses_source_pitch_and_yaw(self):
        result = source_ray([0, 0, 0, 30, 90], (567.5, 319.5))
        np.testing.assert_allclose(result, [0, np.sqrt(.75), -.5], atol=1e-12)

    def test_nearby_pixels_have_screen_right_and_down_components(self):
        result = source_ray([0, 0, 0, 0, 0], (800, 500))
        self.assertGreater(result[0], 0)
        self.assertLess(result[1], 0)
        self.assertLess(result[2], 0)

    def test_intersection_requires_a_forward_triangle_hit(self):
        vertices = np.array([
            [[2, -1, -1], [2, 1, -1], [2, 0, 1]],
            [[-2, -1, -1], [-2, 1, -1], [-2, 0, 1]],
            [[4, 1, 1], [4, 3, 1], [4, 2, 3]],
        ], dtype=float)
        result = intersect_triangles(np.zeros(3), np.array([1,0,0]), vertices)
        np.testing.assert_equal(result, [2, np.inf, np.inf])

    def test_rejects_parallel_rays_outside_a_mesh_bounds(self):
        result = bounds_distance(np.zeros(3), np.array([[1,0,0], [0,1,0]], dtype=float),
                                 np.array([2,-1,-1]), np.array([3,1,1]))
        np.testing.assert_equal(result, [2, np.inf])
