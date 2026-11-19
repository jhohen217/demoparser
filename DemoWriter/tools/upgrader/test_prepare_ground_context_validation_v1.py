"""Incomplete native cohorts must not create a calibration or control design."""
from pathlib import Path
import unittest
from unittest.mock import patch

from . import prepare_ground_context_validation_v1 as prepare


class DesignCompletenessTests(unittest.TestCase):
    def test_partial_counts_states_and_missing_batches_refuse_before_writing(self):
        ref = dict(path='schedule', bytes=1, sha256='A')
        schedule = dict(batches=[{}, {}])
        for state, count, batches in [('collecting', 50, [{}, {}]),
                                      ('all_additional50_windows_cold_checked', 49, [{}, {}]),
                                      ('all_additional50_windows_cold_checked', 50, [{}])]:
            cohort = dict(schedule=ref, state=state, completed_windows=count, batches=batches)
            with self.subTest(state=state, count=count, batches=len(batches)):
                with patch.object(prepare.io, 'document', side_effect=[(ref, schedule), ({}, cohort)]), \
                     patch.object(prepare, 'frozen'), patch.object(prepare, 'write') as write, \
                     patch.object(prepare, 'resolve') as resolve:
                    with self.assertRaisesRegex(ValueError, 'Complete fifty-window'):
                        prepare.main(['--schedule', 'schedule', '--training-cohort', 'cohort',
                                      '--settled-selection', 'settled', '--landing-selection', 'landing',
                                      '--out-prefix', str(Path('D:/demoparser/.scratch/demo-upgrader/future-design'))])
                    write.assert_not_called()
                    resolve.assert_not_called()


if __name__ == '__main__':
    unittest.main()
