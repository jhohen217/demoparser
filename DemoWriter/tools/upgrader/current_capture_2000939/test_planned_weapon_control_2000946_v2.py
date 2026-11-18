from pathlib import Path
import unittest


class SinglePrimaryControlTests(unittest.TestCase):
    def test_only_repeat_primary_creation_is_removed_from_frozen_runner(self):
        root=Path(__file__).parent
        source=(root/'planned_weapon_control_2000946_v1.py').read_bytes()
        old=b"send('give weapon_'+plan['weapon'],'slot1');read(.3)"
        self.assertEqual(source.count(old),1)
        expected=source.replace(old,b"send('slot1');read(.3)")
        self.assertEqual((root/'planned_weapon_control_2000946_v2.py').read_bytes(),expected)


if __name__=='__main__':unittest.main()
