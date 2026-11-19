import ast
import unittest
from pathlib import Path
from . import planned_weapon_control_2000947_v13 as old
from . import planned_weapon_control_2000947_v14 as new


class RapidSourceAxisTests(unittest.TestCase):
    def test_explicit_yaw_bound_keeps_other_admission_rules(self):
        for value in (384,1536,-1536):
            self.assertTrue(new.valid_command(f'yaw {value} 1 1'))
            self.assertFalse(old.valid_command(f'yaw {value} 1 1'))
            self.assertFalse(new.valid_command(f'pitch {value} 1 1'))
        for command in ('yaw 1537 1 1','yaw nan 1 1','yaw 500 1 1; quit','setang 0 0 0'):
            self.assertFalse(new.valid_command(command))

    def test_only_axis_admission_changes(self):
        def normalized(module):
            tree=ast.parse(Path(module.__file__).read_text(encoding='utf8'))
            tree.body=[node for node in tree.body if not isinstance(node,ast.FunctionDef)or node.name!='valid_command']
            return ast.dump(tree,include_attributes=False)
        self.assertEqual(normalized(old),normalized(new))


if __name__=='__main__':unittest.main()
