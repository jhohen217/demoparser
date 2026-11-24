import unittest

from .compose_r19_ssg08_plant_fire_v1 import checked_overlay, gait_phase, shot_phase


class PlantFireTests(unittest.TestCase):
    def test_first_shot_tick_and_west_return_clocks(self):
        installed_duration = 1.666700005531311
        self.assertEqual([shot_phase(age, installed_duration) for age in range(5)],
                         [614, 1229, 1843, 2458, 3072])
        self.assertEqual(gait_phase(0.8999999761581421), 58982)

    def test_shot_must_overlay_the_weapon_idle_through_the_named_mask(self):
        fields = {
            f"task{index}.{key}": value
            for index in (2, 4)
            for key, value in (("blend.has_mask", 1), ("mask.count", 1),
                               ("mask.op0.kind", 0), ("mask.op0.named_index", 0))
        }
        row = dict(played=[[0, "planted_e2w_rifle", 23041], [1, "idle_ssg08", 0], [3, "shoot_ssg08", 614]],
                   blends=[[2, 8, [0, 1], 255], [4, 8, [2, 3], 255]], fields=fields)
        checked_overlay(row, 614)
        fields["task4.mask.op0.named_index"] = 1
        with self.assertRaisesRegex(ValueError, "single named mask"):
            checked_overlay(row, 614)
        fields["task4.mask.op0.named_index"] = 0
        row["blends"][1][2] = [0, 3]
        with self.assertRaises(ValueError):
            checked_overlay(row, 614)


if __name__ == "__main__":
    unittest.main()
