import ast
from pathlib import Path
import unittest


class PitchControlTests(unittest.TestCase):
    def test_only_bounded_pitch_input_and_explicit_plan_policy_are_added(self):
        root = Path(__file__).parent
        old = (root/'planned_weapon_control_2000947_v11.py').read_text()
        new = (root/'planned_weapon_control_2000947_v12.py').read_text()
        new = new.replace("r'(?:yaw|pitch) (", "r'yaw (").replace(
            "plan.get('view_input')in('ordinary_relative_yaw_axis','ordinary_relative_yaw_pitch_axes')",
            "plan.get('view_input')=='ordinary_relative_yaw_axis'")
        self.assertEqual(ast.dump(ast.parse(new)), ast.dump(ast.parse(old)))

    def test_existing_bounds_and_other_command_guards_remain(self):
        from .planned_weapon_control_2000947_v12 import valid_command, RELEASE
        for command in ('yaw 256 1 1', 'pitch 256 1 1', 'pitch -256 1 1', '-jump'):
            self.assertTrue(valid_command(command))
        for command in ('pitch 257 1 1', 'pitch nan 1 1', 'pitch 256 2 1',
                        'setang 0 90 0', 'quit'):
            self.assertFalse(valid_command(command))
        self.assertIn('-jump', RELEASE)


if __name__ == '__main__':
    unittest.main()
