import unittest
from .capture_mp9_native_control_2000943_v1 import selected_weapons


class WeaponControlSelection(unittest.TestCase):
    def test_keeps_existing_default_and_accepts_source_weapon_names(self):
        self.assertEqual(selected_weapons(None), ['mp9', 'ak47'])
        self.assertEqual(selected_weapons(['awp', 'tec9', 'm4a1_silencer']),
                         ['awp', 'tec9', 'm4a1_silencer'])

    def test_rejects_commands_duplicates_and_unbounded_capture_sets(self):
        for values in [[], ['awp','awp'], ['awp;quit'], ['awp\nquit'], ['AWP'],
                       ['../awp'], ['a'*33], ['w'+str(i) for i in range(17)]]:
            with self.subTest(values=values):
                with self.assertRaisesRegex(ValueError, 'unique console weapon names'):
                    selected_weapons(values)


if __name__=='__main__':
    unittest.main()
