import unittest

from .restore_weapon_bodygroups_v1 import ABSENT, choices_at, plan_repairs


class WeaponBodygroupPublicationTests(unittest.TestCase):
    def test_repeat_create_uses_one_schedule_for_two_physical_frames(self):
        actor = (370, 0, 13)
        ordinary = (100, 7, 900, actor)
        checkpoint = (101, 13, 900, actor)
        asset = ('CAK47', 7, 1234, 0, 1)
        preserved = (102, 7, 901, (410, 2, 29))
        other_asset = ('CWeaponAWP', 9, 5678, 321, 1)
        expected, changed, writes = plan_repairs(
            {ordinary: (asset, None), checkpoint: (asset, ()), preserved: (other_asset, (1,))},
            {asset: (0,)}, {'CAK47': (4, 49), 'CWeaponAWP': (4, 24)})
        self.assertEqual(changed, {100: (7, 900), 101: (13, 900)})
        self.assertEqual(expected, {ordinary: (asset, (0,)), checkpoint: (asset, (0,)), preserved: (other_asset, (1,))})
        self.assertEqual([(row['field_path'], row['value']) for row in writes],
                         [((4, 49), {'type': 'u32', 'value': 1}), ((4, 49, 0), {'type': 'i32', 'value': 0})])

    def test_missing_paint_match_refuses_publication(self):
        cell = (100, 7, 900, (370, 0, 13))
        with self.assertRaisesRegex(ValueError, 'No matched control'):
            plan_repairs({cell: (('CAK47', 7, 1234, 5, 1), None)},
                         {('CAK47', 7, 1234, 0, 1): (0,)}, {'CAK47': (4, 49)})

    def test_distinguishes_absence_empty_and_authored_zero(self):
        path = (4, 24)
        self.assertIsNone(choices_at({path: ABSENT, (*path, 0): ABSENT}, path))
        self.assertEqual(choices_at({path: 'U32(0)', (*path, 0): ABSENT}, path), ())
        self.assertEqual(choices_at({path: 'U32(1)', (*path, 0): 'I32(0)', (*path, 1): ABSENT}, path), (0,))


if __name__ == '__main__':
    unittest.main()
