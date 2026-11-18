import unittest
from .observer_time_seam_metrics_v1 import measure,float32_ulp,METRICS
from .test_paired_clock_sampling_diagnostic_v1 import row

POLICY=dict(seconds_per_nominal_tick=1/64,minimum_elapsed_nominal_ticks=.25,
            maximum_elapsed_nominal_ticks=2,maximum_clock_quantization_fraction=.05)


class ObserverTimeMetricTests(unittest.TestCase):
    def test_equal_velocity_with_unequal_sample_intervals_has_equal_diagnostic_rates(self):
        a=row(10,1,100);short=row(11,1+1/128,104);long=row(11,1+1/64,108)
        for name in METRICS:long['label_boundary'][name]=2*short['label_boundary'][name]
        x=measure(a,short,POLICY);y=measure(a,long,POLICY)
        self.assertTrue(x['eligible']and y['eligible'])
        self.assertEqual(x['observer_time_metrics'],y['observer_time_metrics'])
        self.assertEqual(y['raw_metrics']['root_relative_max_bone_step'],16)
        self.assertEqual(y['raw_maximum_bone'],'eye_target');self.assertEqual(y['metric_count'],4)
        self.assertFalse(y['classification_produced'])

    def test_a_pose_jump_is_retained_and_cannot_be_hidden_by_a_long_sampling_gap(self):
        a=row(10,1,100);b=row(11,1+1/64,108);b['label_boundary']['root_relative_max_bone_step']=100
        result=measure(a,b,POLICY)
        self.assertEqual(result['observer_time_metrics']['root_relative_max_bone_step_per_observer_tick'],100)
        b=row(11,1+3/64,124)
        result=measure(a,b,POLICY)
        self.assertFalse(result['eligible']);self.assertIsNone(result['observer_time_metrics'])
        self.assertIn('outside_observer_interval_bounds',result['refusals'])

    def test_coarse_native_clock_or_zero_delta_refuses_instead_of_amplifying_or_falling_back(self):
        a=row(10,8192,100);b=row(11,8192+1/128,104)
        self.assertIn('coarse_native_clock_quantization',measure(a,b,POLICY)['refusals'])
        a=row(10,1,100);b=row(11,1,104)
        self.assertIsNone(measure(a,b,POLICY)['observer_time_metrics'])

    def test_float32_precision_and_invalid_metric_are_explicit(self):
        self.assertEqual(float32_ulp(2048),1/4096)
        self.assertEqual(float32_ulp(8192),1/1024)
        a=row(10,1,100);b=row(11,1+1/64,108);b['label_boundary']['root_relative_max_bone_step']=float('nan')
        with self.assertRaisesRegex(ValueError,'All four'):measure(a,b,POLICY)

    def test_quantized_wall_timer_is_diagnostic_and_never_the_native_denominator(self):
        a=row(10,1,100);b=row(11,1+1/64,108);b['elapsed_wall_seconds']=a['elapsed_wall_seconds']
        result=measure(a,b,POLICY)
        self.assertTrue(result['eligible'])
        self.assertIn('nonpositive_wall_time_delta',result['wall_clock_diagnostics'])
        self.assertFalse(result['wall_clock_used_as_denominator'])


if __name__=='__main__':unittest.main()
