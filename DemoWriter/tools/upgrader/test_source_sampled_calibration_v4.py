import ast
from pathlib import Path
import unittest


class FrozenNumericalPolicyTests(unittest.TestCase):
    def function(self, file, name):
        tree = ast.parse((Path(__file__).parent/file).read_text(encoding='utf8'))
        return next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)

    def test_calibration_does_not_change_coverage_floors_or_limits(self):
        self.assertEqual(ast.dump(self.function('calibrate_component_observer_seams_v3.py', 'calibrate')),
                         ast.dump(self.function('calibrate_component_observer_seams_v4.py', 'calibrate')))

    def test_comparison_keeps_all_metrics_and_focus_accounting(self):
        for name in ('classify', 'focus_gate'):
            self.assertEqual(ast.dump(self.function('compare_component_observer_seams_v3.py', name)),
                             ast.dump(self.function('compare_component_observer_seams_v4.py', name)))


if __name__ == '__main__':
    unittest.main()
