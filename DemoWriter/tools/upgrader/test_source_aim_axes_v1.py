import unittest

from .audit_source_aim_axes_v1 import axes


class SourceAimAxesTests(unittest.TestCase):
    def row(self,time,yaw,pitch):
        return dict(observed_time=time,source_sampled_relative_aim=dict(yaw=yaw,pitch=pitch))

    def test_equal_magnitude_yaw_and_pitch_remain_distinct(self):
        start=self.row(1.,0.,0.)
        yaw=axes(start,self.row(1.+1/64,4.,0.))
        pitch=axes(start,self.row(1.+1/64,0.,4.))
        self.assertEqual(yaw['yaw_step_per_observer_tick'],4.)
        self.assertEqual(yaw['pitch_step_per_observer_tick'],0.)
        self.assertEqual(pitch['yaw_step_per_observer_tick'],0.)
        self.assertEqual(pitch['pitch_step_per_observer_tick'],4.)

    def test_wrap_and_real_sample_span_are_preserved(self):
        result=axes(self.row(1.,179.,0.),self.row(1.+2/64,-179.,0.))
        self.assertEqual(result['yaw_step_per_observer_tick'],1.)
        self.assertEqual(result['elapsed_nominal_ticks'],2.)
        with self.assertRaises(ValueError):axes(self.row(1.,0.,0.),self.row(1.,0.,0.))


if __name__=='__main__':unittest.main()
