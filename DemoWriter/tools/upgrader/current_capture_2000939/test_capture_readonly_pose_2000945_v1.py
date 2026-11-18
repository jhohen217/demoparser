import unittest
from .capture_readonly_pose_2000945_v1 import checked_arguments
from .capture_readonly_pose_2000943_v1 import retryable_pose_error


class CurrentCaptureAdmission(unittest.TestCase):
    def test_temporal_task_refusals_retry_but_structural_faults_do_not(self):
        for message in ('Task wire-state changed across paired reads','Task pose-cache changed across paired reads',
                        'Task masks belong to another pose tick/time'):
            self.assertTrue(retryable_pose_error(ValueError(message)))
        for message in ('Current loaded module differs','Native/source pawn generation differs',
                        'Finite cached transform components required','Bounded task pose-cache inline vector required',
                        'Loaded task-context code differs'):
            self.assertFalse(retryable_pose_error(ValueError(message)))

    def test_old_abi_modes_refused(self):
        for flag in ('--fixed-frame-time','--weapon-state','--hud-pose-links',
                     '--paired-owner-inventory','--task-factory','--observer-probes'):
            with self.subTest(flag=flag),self.assertRaises(ValueError):
                checked_arguments(['--skip-owner-inventory',flag])

    def test_option_assignment_cannot_bypass_admission(self):
        with self.assertRaises(ValueError):
            checked_arguments(['--skip-owner-inventory','--hud-pose-links=true'])

    def test_inventory_requires_separate_qualification(self):
        with self.assertRaises(ValueError):checked_arguments(['--ticks','1500'])

    def test_basic_exact_pose_arguments_admitted(self):
        args=['--out','D:/capture','--ticks','1773','3841','--only-pawn','302',
              '--skip-owner-inventory','--exact-seek']
        self.assertEqual(checked_arguments(args),args)

    def test_explicitly_ported_task_modes_admitted(self):
        args=['--skip-owner-inventory','--task-context','--task-wire-state','--task-wire-data',
              '--task-resources','--task-mask-bindings','--task-pose-cache','--weapon-identity']
        self.assertEqual(checked_arguments(args),args)

    def test_current_running_pose_and_lifecycle_modes_admitted(self):
        for flags in (['--run-seconds','3','--label-boundaries','--follow-player','ImASS'],
                      ['--body-lifecycle','--run-seconds','4','--only-pawn','213']):
            args=['--skip-owner-inventory','--exact-seek',*flags]
            self.assertEqual(checked_arguments(args),args)


if __name__=='__main__':unittest.main()
