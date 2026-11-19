import ast
from pathlib import Path
import unittest

from . import test_audit_scene_rotation_history_v1 as fixtures
from .audit_scene_rotation_history_v3 import reparse


class SceneHistoryAuditFormatTests(unittest.TestCase):
    def test_single_context_parser_accepts_the_actual_format(self):
        reparse(fixtures.ColdSceneHistoryTests().fixture())

    def test_parser_still_refuses_forged_active_record(self):
        value = fixtures.ColdSceneHistoryTests().fixture()
        value['entries'][0]['tick'] += 1
        with self.assertRaisesRegex(ValueError, 'reparse exactly'):
            reparse(value)

    def test_only_the_format_helper_changes_not_numerical_admission(self):
        root = Path(__file__).parent
        def function(version, name):
            tree = ast.parse((root/f'audit_scene_rotation_history_v{version}.py').read_text(encoding='utf8'))
            return next(f for f in tree.body if isinstance(f, ast.FunctionDef) and f.name == name)
        self.assertEqual(ast.dump(function(3, 'reparse')), ast.dump(function(1, 'reparse')))
        before, after = function(2, 'main'), function(3, 'main')
        for node in ast.walk(after):
            if isinstance(node, ast.Constant) and node.value == 'native-scene-rotation-history-audit.2000946.v3':
                node.value = 'native-scene-rotation-history-audit.2000946.v2'
        self.assertEqual(ast.dump(before), ast.dump(after))


if __name__ == '__main__':
    unittest.main()
