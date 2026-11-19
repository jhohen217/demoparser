import unittest

from .source_sampled_aim_v1 import source_relative, step


class SourceSampledAim(unittest.TestCase):
    def test_stationary_world_eye_and_turning_body_still_change_relative_aim(self):
        a=dict(label=10,observed_time=1.,source_sampled_relative_aim=source_relative([0.,30.,0.],[0.,10.,0.]))
        b=dict(label=11,observed_time=1.+1/64,source_sampled_relative_aim=source_relative([0.,30.,0.],[0.,12.,0.]))
        self.assertAlmostEqual(step(a,b)['direction_step_degrees_per_observer_tick'],2.)

    def test_actual_fractional_interval_sets_units(self):
        a=dict(label=10,observed_time=1.,source_sampled_relative_aim=source_relative([0.,0.,0.],[0.,0.,0.]))
        b=dict(label=11,observed_time=1.+.5/64,source_sampled_relative_aim=source_relative([0.,1.,0.],[0.,0.,0.]))
        self.assertAlmostEqual(step(a,b)['direction_step_degrees_per_observer_tick'],2.)

    def test_missing_label_is_not_shifted_or_filled(self):
        a=dict(label=10,observed_time=1.,source_sampled_relative_aim=source_relative([0.,0.,0.],[0.,0.,0.]))
        b=dict(a,label=12,observed_time=2.)
        with self.assertRaises(ValueError):step(a,b)


if __name__=='__main__':unittest.main()
