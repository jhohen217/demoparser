import unittest

from .audit_plant_attachments_v1 import attachment_peaks, compare_peaks


class PlantAttachmentRegressionTests(unittest.TestCase):
    def test_gate_finds_an_excursion_even_when_the_other_repeat_is_stable(self):
        baseline = [{500: {489: 3.4, 490: 0.01}}, {500: {489: 3.4, 490: 0.03}}]
        trial = [{500: {489: 11.22, 490: 0.04}}, {500: {489: 3.4, 490: 0.02}}]
        first, second = compare_peaks(baseline, trial, 0.2)
        self.assertEqual(first['excursions'], 1)
        self.assertFalse(first['passed'])
        self.assertTrue(second['passed'])

    def test_scoring_requires_four_consecutive_phases_at_exact_seek_labels(self):
        window = dict(start=488, edge=500, outgoing=11,
                      entry=dict(destination=488, stable_paused_label=True,
                                 observations=[dict(actual_paused_label=488)] * 2))
        window['rows'] = [dict(label=489 + index // 4, frame=1000 + index,
                               held=11 if index < 44 else 13, anchor_distance=index / 100)
                          for index in range(68)]
        self.assertEqual(attachment_peaks([window])[500][489], 0.03)
        window['rows'].pop(2)
        with self.assertRaisesRegex(ValueError, 'Consecutive quarter-tick'):
            attachment_peaks([window])

    def test_no_passing_result_from_one_repeat_or_missing_labels(self):
        cohort = [{500: {489: 0.05}}, {500: {489: 0.05}}]
        with self.assertRaisesRegex(ValueError, 'Repeat both'):
            compare_peaks(cohort[:1], cohort, 0.2)
        with self.assertRaisesRegex(ValueError, 'same held labels'):
            compare_peaks(cohort, [{500: {488: 0.05}}] * 2, 0.2)


if __name__ == '__main__':
    unittest.main()
