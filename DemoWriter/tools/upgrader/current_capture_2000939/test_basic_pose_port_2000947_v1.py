import ast
from pathlib import Path
import unittest

from .capture_readonly_pose_2000947_v1 import checked_arguments
from . import readonly_pose_2000947_v1 as reader


class BasicPosePortTests(unittest.TestCase):
    def arguments(self):
        return ['--out', 'D:/fresh', '--control-recording', 'D:/source.json', '--follow-player', 'NotJimmy',
                '--ticks', '1967', '1998', '--skip-owner-inventory', '--fast', '--exact-seek', '--fps-limit', '30']

    def test_small_explicit_control_is_admitted(self):
        self.assertEqual(checked_arguments(self.arguments()), self.arguments())

    def test_unported_task_or_running_capture_is_refused(self):
        for flag in ('--task-context', '--run-seconds', '--demo-predict'):
            with self.assertRaises(ValueError):
                checked_arguments(self.arguments()+[flag, '1'])

    def test_equal_paused_labels_are_not_two_controls(self):
        args = self.arguments()
        args[args.index('1998')] = '1967'
        with self.assertRaises(ValueError):
            checked_arguments(args)

    def test_core_reader_changes_only_pinned_identity_and_rederived_witness(self):
        path = Path(reader.__file__)
        previous = path.with_name('readonly_pose_2000946_v1.py').read_text(encoding='utf8')
        current = path.read_text(encoding='utf8')
        replacements = [
            ('2000946', '2000947'),
            ('39DE4A6D1881EBF9726A43FFCB1E05CE12D007750053AFC52EED5A97B7D21C7D', reader.CLIENT_SHA),
            ('D3DC78AC3E8D5553E85A43C152BF15866A581B360C4222B1176DF0850828846D', reader.REPORT_SHA),
            ('3D35D53A2BF6EA11C9822C611714A48CEA2AF8D354D343DA74A4C22807BCBBF7', reader.RUNTIME_REPORT_SHA),
            ('0x15b4bff', '0x15b4c5f'),
        ]
        for old, new in replacements:
            previous = previous.replace(old, new)
        self.assertEqual(ast.dump(ast.parse(previous)), ast.dump(ast.parse(current)))


if __name__ == '__main__':
    unittest.main()
