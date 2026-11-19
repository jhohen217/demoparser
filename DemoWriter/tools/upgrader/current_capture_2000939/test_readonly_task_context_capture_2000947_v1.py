import unittest

from .capture_readonly_task_context_2000947_v1 import checked_arguments


class PausedTaskCaptureTests(unittest.TestCase):
    def args(self):
        return ['--ticks', '427', '428', '429', '--fps-limit', '30',
                '--skip-owner-inventory', '--fast', '--exact-seek', '--task-context',
                '--task-resources', '--task-mask-bindings', '--task-pose-cache']

    def test_complete_paused_family_admitted(self):
        args = self.args()
        self.assertEqual(checked_arguments(args), args)

    def test_running_or_unported_native_options_refused(self):
        for option in ('--run-seconds', '--task-resource-indices', '--weapon-identity', '--demo-predict'):
            with self.subTest(option=option), self.assertRaises(ValueError):
                checked_arguments(self.args()+[option, '1'])

    def test_duplicate_labels_and_missing_required_reader_refused(self):
        with self.assertRaises(ValueError):
            checked_arguments(self.args()+['--ticks', '428', '428'])
        with self.assertRaises(SystemExit):
            checked_arguments([a for a in self.args() if a!='--task-pose-cache'])


if __name__ == '__main__':
    unittest.main()
