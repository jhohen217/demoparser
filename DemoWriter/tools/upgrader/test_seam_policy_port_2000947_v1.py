import ast
from pathlib import Path
import unittest


class SeamPolicyPortTests(unittest.TestCase):
    def test_numeric_envelope_and_complete_focus_math_are_unchanged(self):
        root=Path(__file__).parent
        for before,after,names in (
            ('calibrate_component_observer_seams_v4.py','calibrate_component_observer_seams_v5.py',{'calibrate'}),
            ('compare_component_observer_seams_v4.py','compare_component_observer_seams_v5.py',{'classify','focus_gate'}),
            ('source_sampled_validation_plan_v1.py','source_sampled_validation_plan_v2.py',{'validate_focus','validate_window_labels'}),
        ):
            old,new=[ast.parse((root/name).read_text(encoding='utf8')) for name in (before,after)]
            for name in names:
                a=next(node for node in old.body if isinstance(node,ast.FunctionDef) and node.name==name)
                b=next(node for node in new.body if isinstance(node,ast.FunctionDef) and node.name==name)
                self.assertEqual(ast.dump(a),ast.dump(b))


if __name__=='__main__':
    unittest.main()
