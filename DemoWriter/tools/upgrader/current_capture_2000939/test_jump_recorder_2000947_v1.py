import ast
from pathlib import Path
import unittest
from .prepare_jump_recorder_2000947_v1 import RemoveJumpRelease


class JumpRecorderTests(unittest.TestCase):
    def test_only_normal_jump_commands_are_added(self):
        from . import planned_weapon_control_2000947_v10 as new
        from . import planned_weapon_control_2000947_v9 as old
        self.assertTrue(new.valid_command('+jump'))
        self.assertTrue(new.valid_command('-jump'))
        self.assertFalse(old.valid_command('+jump'))
        self.assertFalse(new.valid_command('sv_jump_impulse 999'))
        self.assertFalse(new.valid_command('quit'))

    def test_existing_guards_and_finally_cleanup_are_preserved(self):
        root=Path(__file__).parent
        old=(root/'planned_weapon_control_2000947_v9.py').read_text(encoding='utf8')
        new=(root/'planned_weapon_control_2000947_v10.py').read_text(encoding='utf8')
        self.assertEqual(ast.dump(ast.parse(old)),ast.dump(RemoveJumpRelease().visit(ast.parse(new))))

    def test_jump_is_in_unconditional_release(self):
        from .planned_weapon_control_2000947_v10 import RELEASE
        self.assertIn('-jump',RELEASE)


if __name__=='__main__':unittest.main()
