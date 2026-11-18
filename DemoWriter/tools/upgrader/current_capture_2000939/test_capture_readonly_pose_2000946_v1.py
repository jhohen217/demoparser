import unittest
from .capture_readonly_pose_2000946_v1 import checked_arguments


class CurrentCaptureAdmission(unittest.TestCase):
    def test_basic_modes_admitted(self):
        argv=['--skip-owner-inventory','--ticks','634','635','--exact-seek','--fast','--fps-limit','30']
        self.assertEqual(checked_arguments(argv),argv)

    def test_unported_readers_cannot_be_selected(self):
        for option in ('--task-factory','--hud-pose-links','--body-lifecycle','--paired-owner-inventory',
                       '--weapon-state','--task-factory=true'):
            with self.subTest(option=option),self.assertRaises(ValueError):
                checked_arguments(['--skip-owner-inventory',option])

    def test_owner_inventory_requires_explicit_port(self):
        with self.assertRaises(ValueError):checked_arguments(['--ticks','635'])

    def test_independently_ported_readers_and_running_observation_admitted(self):
        argv=['--skip-owner-inventory','--task-context','--task-wire-state','--task-resources',
            '--task-mask-bindings','--task-pose-cache','--weapon-identity','--run-seconds','6',
            '--label-boundaries','--control-recording','D:/reference/result.json']
        self.assertEqual(checked_arguments(argv),argv)


if __name__=='__main__':unittest.main()
