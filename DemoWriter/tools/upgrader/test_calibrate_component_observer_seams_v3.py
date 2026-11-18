import unittest
from .calibrate_component_observer_seams_v3 import calibrate
from .observer_time_seam_metrics_v1 import METRICS


class TimeCalibrationTests(unittest.TestCase):
    def settings(self):
        return dict(minimum_pairs_per_group=30,minimum_total_covered_pairs=80,metric_limits={name+'_per_observer_tick':
            dict(factor=1.1,absolute_allowance=.01 if 'angle'in name else .001)for name in METRICS})

    def rows(self,count):
        return [dict(group='same_native_context',reference_audit={'sha256':'A'*64},demo_label=i+2,previous_demo_label=i+1,
            observer_time=dict(observer_time_metrics={name+'_per_observer_tick':float(i+1)for name in METRICS},
                raw_metrics={name:float(i+1)for name in METRICS},elapsed_global_seconds=1/64,
                elapsed_nominal_ticks=1,raw_maximum_bone='eye_target'))for i in range(count)]

    def test_sparse_group_remains_uncovered_and_every_metric_keeps_its_witness(self):
        self.assertFalse(calibrate(self.rows(29),self.settings())['same_native_context']['covered'])
        group=calibrate(self.rows(30),self.settings())['same_native_context']
        self.assertTrue(group['covered']);self.assertEqual(len(group['metric_limits']),4)
        metric=group['metric_limits']['root_relative_max_bone_step_per_observer_tick']
        self.assertEqual(metric['reference_maximum'],30)
        self.assertEqual(metric['maximum_witness']['maximum_bone'],'eye_target')

    def test_missing_family_or_changed_allowance_cannot_silently_relax_policy(self):
        for change in ('family','factor','coverage'):
            settings=self.settings()
            if change=='family':settings['metric_limits'].pop(next(iter(settings['metric_limits'])))
            elif change=='factor':settings['metric_limits'][next(iter(settings['metric_limits']))]['factor']=2
            else:settings['minimum_pairs_per_group']=29
            with self.subTest(change=change),self.assertRaises(ValueError):calibrate(self.rows(30),settings)


if __name__=='__main__':unittest.main()
