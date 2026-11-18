"""The larger numeric reader must not change any pose/recipe audit rule."""
import ast
from pathlib import Path
import unittest


class AuditReaderEquivalence(unittest.TestCase):
    def test_all_audit_logic_is_unchanged(self):
        root = Path(__file__).parent
        for previous, current in (('audit_native_recipe_epochs_v2.py', 'audit_native_recipe_epochs_v3.py'),
                                  ('audit_component_state_epochs_v2.py', 'audit_component_state_epochs_v3.py'),
                                  ('audit_body_pose_history_v2.py', 'audit_body_pose_history_v3.py')):
            before = ast.parse((root/previous).read_text())
            after = ast.parse((root/current).read_text())
            replacements = 0
            for node in ast.walk(after):
                if isinstance(node, ast.ImportFrom) and node.module == 'numeric_report_io_v2':
                    node.module = 'numeric_report_io_v1'
                    replacements += 1
            self.assertEqual(replacements, 1)
            self.assertEqual(ast.dump(before), ast.dump(after), current)


if __name__ == '__main__':
    unittest.main()
