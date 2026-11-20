import unittest

from .capture_placed_light_probes_2000948_v1 import distance_to_volume, local_point, volume_signatures


class ProbePlacementTests(unittest.TestCase):
    def test_translates_rotates_and_scales_to_probe_coordinates(self):
        pose = dict(origin=[10, 20, 30], angles=[0, 90, 0], scale=2)
        actual = local_point([10, 24, 30], pose)
        for coordinate, expected in zip(actual, (2, 0, 0), strict=True):
            self.assertAlmostEqual(coordinate, expected)

    def test_distance_uses_asymmetric_bounds_and_world_units(self):
        volume = dict(placement=dict(origin=[10, 20, 30], angles=[0, 90, 0], scale=2),
                      geometry=dict(m_Entity_vBoxMins=[-3, -1, -1],
                                    m_Entity_vBoxMaxs=[1, 1, 1]))
        self.assertAlmostEqual(distance_to_volume(volume, [10, 18, 30]), 0)
        self.assertAlmostEqual(distance_to_volume(volume, [10, 26, 30]), 4)

    def test_probe_matching_uses_multiplicity_and_ignores_native_index(self):
        first = dict(index=1, placement={'origin': [0, 1, 2]}, selection={'priority': 1})
        second = dict(first, index=2)
        one = volume_signatures({'volumes': [first]})
        self.assertEqual(one, volume_signatures({'volumes': [second]}))
        self.assertNotEqual(one, volume_signatures({'volumes': [first, second]}))
