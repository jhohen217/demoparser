import ast
from pathlib import Path
import unittest


class LandingRecorderTests(unittest.TestCase):
    def test_only_the_analog_bound_changes(self):
        root=Path(__file__).parent
        old=(root/'planned_weapon_control_2000947_v10.py').read_text(encoding='utf8')
        new=(root/'planned_weapon_control_2000947_v11.py').read_text(encoding='utf8')
        self.assertEqual(ast.dump(ast.parse(old)),ast.dump(ast.parse(new.replace('abs(float(match[1]))<=256','abs(float(match[1]))<=128'))))

    def test_bound_and_existing_input_guards(self):
        from .planned_weapon_control_2000947_v11 import valid_command,RELEASE
        for command in ('yaw 256 1 1','yaw -256 1 1','+jump','-jump'):self.assertTrue(valid_command(command))
        for command in ('yaw 257 1 1','yaw nan 1 1','quit','setang 0 90 0'):self.assertFalse(valid_command(command))
        self.assertIn('-jump',RELEASE)


if __name__=='__main__':unittest.main()
