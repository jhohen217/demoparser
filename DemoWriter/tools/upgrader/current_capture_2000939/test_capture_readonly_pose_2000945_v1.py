import unittest
from .capture_readonly_pose_2000945_v1 import checked_arguments


class CurrentCaptureAdmission(unittest.TestCase):
    def test_old_abi_modes_refused(self):
        for flag in ('--task-context','--body-lifecycle','--task-pose-cache','--weapon-identity',
                     '--paired-owner-inventory','--control-recording','--task-resources'):
            with self.subTest(flag=flag),self.assertRaises(ValueError):
                checked_arguments(['--skip-owner-inventory',flag])

    def test_option_assignment_cannot_bypass_admission(self):
        with self.assertRaises(ValueError):
            checked_arguments(['--skip-owner-inventory','--task-resource-indices=1'])

    def test_inventory_requires_separate_qualification(self):
        with self.assertRaises(ValueError):checked_arguments(['--ticks','1500'])

    def test_basic_exact_pose_arguments_admitted(self):
        args=['--out','D:/capture','--ticks','1773','3841','--only-pawn','302',
              '--skip-owner-inventory','--exact-seek']
        self.assertEqual(checked_arguments(args),args)


if __name__=='__main__':unittest.main()
