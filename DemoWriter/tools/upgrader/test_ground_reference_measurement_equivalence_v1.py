import ast
from pathlib import Path
import unittest


class ReferenceMeasurementEquivalenceTests(unittest.TestCase):
    def function(self, filename, name):
        root = Path(__file__).parent
        return next(node for node in ast.parse((root/filename).read_text()).body
                    if isinstance(node, ast.FunctionDef) and node.name == name)

    def test_capture_commands_all_audits_and_complete_data_checks_are_identical(self):
        old = self.function('run_ground_context_supplementary_training_v1.py', 'main')
        new = self.function('run_ground_reference_extension_v1.py', 'main')
        def capture_loop(function):
            return next(node for node in ast.walk(function) if isinstance(node, ast.For)
                        and isinstance(node.target, ast.Name) and node.target.id == 'batch')
        self.assertEqual(ast.dump(capture_loop(old), include_attributes=False),
                         ast.dump(capture_loop(new), include_attributes=False))

    def test_all_numerical_calibration_comparison_and_context_checks_are_identical(self):
        for name in ('calibrate_design', 'compare_design', 'classify', 'domain_coverage',
                     'preserve_settled_groups', 'missing_control_groups', 'load_entry'):
            self.assertEqual(ast.dump(self.function('ground_context_seam_policy_v3.py', name), include_attributes=False),
                             ast.dump(self.function('ground_context_seam_policy_v4.py', name), include_attributes=False))


if __name__ == '__main__':
    unittest.main()
