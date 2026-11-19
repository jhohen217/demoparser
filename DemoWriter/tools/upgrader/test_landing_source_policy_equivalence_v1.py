"""Prove new source acquisition retains original eligibility computations."""
import ast
from pathlib import Path
import unittest


class NormalizeForecast(ast.NodeTransformer):
    def visit_Call(self, node):
        if (isinstance(node.func, ast.Attribute) and node.func.attr == 'add_argument'
                and node.args and isinstance(node.args[0], ast.Constant)
                and node.args[0].value == '--start-draw-age'):
            return ast.Pass()
        return self.generic_visit(node)

    def visit_Attribute(self, node):
        if isinstance(node.value, ast.Name) and node.value.id == 'args' and node.attr == 'start_draw_age':
            return ast.Constant(value=19)
        return self.generic_visit(node)

    def visit_Constant(self, node):
        replacements = {
            'Complete declared32label draw-age window required': 'Complete recorded age19 through50 draw window required',
            'recorded-draw-control-source-coverage.v3': 'recorded-draw-control-source-coverage.v2'}
        if isinstance(node.value, str) and node.value in replacements:
            node.value = replacements[node.value]
        return node

    def visit_keyword(self, node):
        if node.arg == 'start_policy':
            node.value = ast.Constant(value='Every prescribed repetition: actual recorded equip label plus19;32labels.')
        return self.generic_visit(node)


class LandingSourceEquivalenceTests(unittest.TestCase):
    def test_forecast_changes_only_declared_draw_age_and_report_metadata(self):
        root = Path(__file__).parent
        original = ast.parse((root/'inspect_draw_control_coverage_v2.py').read_text())
        current = NormalizeForecast().visit(ast.parse((root/'inspect_draw_control_coverage_v3.py').read_text()))
        for node in ast.walk(current):
            for field in ('body', 'orelse', 'finalbody'):
                if isinstance(getattr(node, field, None), list):
                    setattr(node, field, [n for n in getattr(node, field)
                                         if not isinstance(n, ast.Expr) or not isinstance(n.value, ast.Pass)])
        self.assertEqual(ast.dump(current, include_attributes=False),
                         ast.dump(original, include_attributes=False))

    def test_supplementary_pools_keep_exact_source_selection_and_rejection_math(self):
        root = Path(__file__).parent
        for name in ('assess', 'first_per_case'):
            def function(version):
                return next(n for n in ast.parse((root/f'select_landing_training_sources_v{version}.py').read_text()).body
                            if isinstance(n, ast.FunctionDef) and n.name == name)
            self.assertEqual(ast.dump(function(1), include_attributes=False),
                             ast.dump(function(2), include_attributes=False))


if __name__ == '__main__':
    unittest.main()
