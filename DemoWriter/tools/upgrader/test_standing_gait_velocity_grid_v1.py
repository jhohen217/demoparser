import unittest

from .standing_gait_velocity_grid_v1 import StandingVelocityGrid


class StandingGaitVelocityGridTests(unittest.TestCase):
    def setUp(self):
        self.grid = StandingVelocityGrid(((0, 0), (100, 0), (0, 100)),
                                         ("idle", "north", "west"), ((0, 1, 2),), (0, 1, 2, 0))

    def test_interior_and_vertices_have_normalized_weights(self):
        self.assertEqual(self.grid.weights((0, 0)), {"idle": 1})
        self.assertEqual(self.grid.weights((50, 25)), {"idle": .25, "north": .5, "west": .25})
        self.assertEqual(self.grid.weights((50, 50)), {"north": .5, "west": .5})

    def test_outside_velocity_projects_to_closest_outer_edge(self):
        self.assertEqual(self.grid.point(self.grid.weights((90, 90))), (50, 50))
        self.assertEqual(self.grid.point(self.grid.weights((1000, -25))), (100, 0))

    def test_invalid_velocity_fails(self):
        with self.assertRaises(ValueError):
            self.grid.weights((float("inf"), 0))


if __name__ == "__main__":
    unittest.main()
