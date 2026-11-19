import ast
from pathlib import Path
import unittest
from .select_ground_context_controls_v2 import choose


class ControlPoolTests(unittest.TestCase):
    def test_all_source_context_math_is_unchanged(self):
        root = Path(__file__).parent
        def function(version):
            return next(n for n in ast.parse((root/f'select_ground_context_controls_v{version}.py').read_text()).body
                        if isinstance(n, ast.FunctionDef) and n.name == 'assess')
        self.assertEqual(ast.dump(function(1), include_attributes=False),
                         ast.dump(function(2), include_attributes=False))

    def test_seven_repeats_keep_first_three_source_eligible(self):
        rows = [dict(case='case', repeat=i, source_ineligibility=['rejected'] if i in (0, 2, 3) else [])
                for i in range(7)]
        self.assertEqual([r['repeat'] for r in choose(['case'], rows, 3)], [1, 4, 5])

    def test_insufficient_repeats_refuse_instead_of_shrinking_scope(self):
        rows = [dict(case='case', repeat=i, source_ineligibility=[] if i in (1, 4) else ['rejected'])
                for i in range(7)]
        with self.assertRaises(ValueError):
            choose(['case'], rows, 3)


if __name__ == '__main__':
    unittest.main()
