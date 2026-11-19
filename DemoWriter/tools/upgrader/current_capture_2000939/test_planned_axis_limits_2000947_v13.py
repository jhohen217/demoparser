import ast
import unittest
from pathlib import Path

from . import planned_weapon_control_2000947_v12 as old
from . import planned_weapon_control_2000947_v13 as new


class AxisAdmissionTests(unittest.TestCase):
    def test_yaw_extension_keeps_pitch_and_command_admission(self):
        for value in (257, 320, -320):
            self.assertFalse(old.valid_command(f'yaw {value} 1 1'))
            self.assertTrue(new.valid_command(f'yaw {value} 1 1'))
            self.assertFalse(new.valid_command(f'pitch {value} 1 1'))
        for command in ('yaw 320.01 1 1', 'yaw -321 1 1', 'yaw nan 1 1',
                        'yaw 10 1 1; quit', 'setang 0 0 0', 'yaw 10 0 1'):
            self.assertFalse(new.valid_command(command))
        for command in ('yaw 256 1 1', 'pitch -256 1 1', '+back', '-jump', 'slot1'):
            self.assertTrue(new.valid_command(command))

    def test_frozen_recorder_changes_only_explicit_axis_admission(self):
        def normalized(module):
            tree=ast.parse(Path(module.__file__).read_text(encoding='utf8'))
            tree.body=[node for node in tree.body
                       if not isinstance(node,ast.FunctionDef) or node.name!='valid_command']
            return ast.dump(tree,include_attributes=False)
        self.assertEqual(normalized(old),normalized(new))


if __name__=='__main__':
    unittest.main()
