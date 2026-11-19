import math
import unittest

from .body_orientation_values_2000947_v1 import angle_difference,moving_yaw


class MovingBodyYaw(unittest.TestCase):
    def evaluate(self,body,aim,**changes):
        args=dict(previous_body_yaw=body,aim_yaw=aim,horizontal_speed=260.,maxspeed=260.,elapsed_seconds=1/64)
        args.update(changes);return moving_yaw(**args)

    def test_wrap_and_native_opposite_angle_direction(self):
        self.assertEqual(angle_difference(179,-179),-2)
        self.assertEqual(angle_difference(-179,179),2)
        self.assertEqual(angle_difference(180,0),-180)
        self.assertEqual(angle_difference(-180,0),180)

    def test_small_remaining_difference_does_not_overshoot(self):
        self.assertEqual(self.evaluate(1,0),0)
        self.assertEqual(self.evaluate(-1,0),0)
        self.assertEqual(self.evaluate(179,-179),-179)

    def test_signed_rates_and_speed_dependence(self):
        self.assertEqual(self.evaluate(30,0),30-135/64)
        self.assertEqual(self.evaluate(-30,0),-30+135/64)
        self.assertEqual(self.evaluate(30,0,horizontal_speed=0),30-55/64)

    def test_clamp_is_not_a_global_step_rate_bound(self):
        result=self.evaluate(100,0)
        self.assertEqual(result,45-135/64)
        self.assertGreater(abs(result-100),135/64)

    def test_zero_elapsed_keeps_only_in_range_body_difference(self):
        self.assertEqual(self.evaluate(30,0,elapsed_seconds=0),30)
        self.assertEqual(self.evaluate(100,0,elapsed_seconds=0),45)

    def test_unbound_or_nonfinite_inputs_refuse(self):
        for changes in (dict(maxspeed=0),dict(horizontal_speed=-1),dict(aim_yaw=True),dict(aim_yaw=math.nan),dict(elapsed_seconds=.1)):
            with self.subTest(changes=changes),self.assertRaises(ValueError):self.evaluate(0,0,**changes)


if __name__=='__main__':unittest.main()
