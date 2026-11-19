import copy
import unittest
from unittest.mock import patch

from . import component_seam_dataset_v4 as data


class SampledAimConditioningTests(unittest.TestCase):
    def inputs(self):
        audit = dict(source_phase_rows=[
            dict(label=10, observed_time=1., source_sampled_relative_aim=dict(pitch=0, yaw=0)),
            dict(label=11, observed_time=1.+1/64, source_sampled_relative_aim=dict(pitch=0, yaw=4))])
        rows = [dict(previous_demo_label=10, demo_label=11, group='original',
                     observer_time=dict(elapsed_global_seconds=1/64), raw_metrics=dict(bone_step=42))]
        eligibility = dict(relative_aim_step_bins=data.AIM_BINS, aim_step_clock='observed_source_samplers')
        return audit, rows, eligibility

    def test_actual_sampler_feature_selects_bin_without_bone_error(self):
        audit, rows, eligibility = self.inputs()
        with patch.object(data.previous, 'measured_rows', return_value=rows):
            value, = data.measured_rows(audit, eligibility, [], {})
        self.assertEqual(value['group'], 'original|sampled_relative_aim_step:5')
        self.assertEqual(value['raw_metrics'], rows[0]['raw_metrics'])
        self.assertFalse(value['source_sampled_relative_aim_step']['measured_bone_metrics_used'])

    def test_bone_error_does_not_choose_the_conditioning_group(self):
        audit, rows, eligibility = self.inputs()
        with patch.object(data.previous, 'measured_rows', return_value=rows):
            first, = data.measured_rows(audit, eligibility, [], {})
        rows[0]['raw_metrics']['bone_step'] = 1e9
        with patch.object(data.previous, 'measured_rows', return_value=rows):
            second, = data.measured_rows(audit, eligibility, [], {})
        self.assertEqual(first['group'], second['group'])

    def test_previous_source_jump_exclusion_stays_excluded(self):
        audit, rows, eligibility = self.inputs()
        rows[0].update(group=None, exclusion='recent_source_eye_jump')
        with patch.object(data.previous, 'measured_rows', return_value=rows):
            value, = data.measured_rows(audit, eligibility, [], {})
        self.assertIsNone(value['group'])
        self.assertEqual(value['exclusion'], 'recent_source_eye_jump')

    def test_different_metric_interval_is_refused(self):
        audit, rows, eligibility = self.inputs()
        rows[0]['observer_time']['elapsed_global_seconds'] = 2/64
        with patch.object(data.previous, 'measured_rows', return_value=rows):
            with self.assertRaisesRegex(ValueError, 'same observed interval'):
                data.measured_rows(audit, eligibility, [], {})


if __name__ == '__main__':
    unittest.main()
