import unittest
from .capture_readonly_pose_2000946_v1 import checked_arguments


class CurrentCaptureAdmission(unittest.TestCase):
    def test_basic_modes_admitted(self):
        argv=['--skip-owner-inventory','--ticks','634','635','--exact-seek','--fast','--fps-limit','30']
        self.assertEqual(checked_arguments(argv),argv)

    def test_unported_readers_cannot_be_selected(self):
        for option in ('--task-context','--task-factory','--task-wire-state','--task-resources',
                       '--weapon-identity','--hud-pose-links','--body-lifecycle','--paired-owner-inventory',
                       '--task-pose-cache=true'):
            with self.subTest(option=option),self.assertRaises(ValueError):
                checked_arguments(['--skip-owner-inventory',option])

    def test_owner_inventory_requires_explicit_port(self):
        with self.assertRaises(ValueError):checked_arguments(['--ticks','635'])


if __name__=='__main__':unittest.main()
