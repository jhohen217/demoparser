import ast
from pathlib import Path
import unittest

from .capture_readonly_pose_2000947_v2 import checked_arguments
from . import procedural_eye_inputs_2000947_v1 as eye
from . import qangle_history_records_2000947_v1 as ring


class CombinedHistoryPortTests(unittest.TestCase):
    def arguments(self):
        return ['--out','D:/fresh','--observer-preroll-ticks','2','--seek-timescale','.125','--demo-predict','0',
                '--skip-owner-inventory','--fast','--exact-seek','--label-boundaries']

    def test_full_pairing_controls_are_required(self):
        for flag in ('--fast','--exact-seek','--label-boundaries'):
            args = self.arguments()
            args.remove(flag)
            with self.assertRaises(ValueError):
                checked_arguments(args)

    def test_unported_task_and_hud_modes_are_refused(self):
        for flag in ('--task-context','--hud-pose-links'):
            with self.assertRaises(ValueError):
                checked_arguments(self.arguments()+[flag])

    def test_exact_native_controls_parse(self):
        self.assertEqual(checked_arguments(self.arguments()).demo_predict, 0)

    def test_pure_eye_and_ring_helpers_keep_original_bodies(self):
        root = Path(eye.__file__).parent
        for module, old_name, functions in (
            (eye,'readonly_procedural_eye_2000946_v1.py', {'sample_mode','eye_geometry','_procedural_eye'}),
            (ring,'readonly_qangle_history_2000946_v1.py', {'layout','entries'}),
        ):
            old = ast.parse((root/old_name).read_text(encoding='utf8'))
            new = ast.parse(Path(module.__file__).read_text(encoding='utf8'))
            for name in functions:
                a = next(node for node in ast.walk(old) if isinstance(node,ast.FunctionDef) and node.name==name)
                b = next(node for node in ast.walk(new) if isinstance(node,ast.FunctionDef) and node.name==name)
                self.assertEqual(ast.dump(a),ast.dump(b))
            self.assertFalse(any(isinstance(node,ast.ImportFrom) and node.module and
                ('runtime_aim_tasks' in node.module or 'task_pose_transfer' in node.module) for node in ast.walk(new)))


if __name__ == '__main__':
    unittest.main()
