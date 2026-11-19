import unittest
from .body_frame_draft_policy_v1 import step,target_aim
from .body_orientation_values_2000947_v1 import moving_yaw

class DraftPolicy(unittest.TestCase):
    def test_speed_independent_finish_does_not_require_a_weapon_guess(self):
        result=step(source_body=[0.,4.,0.],previous_source_body=[0.,3.,0.],previous_converted_yaw=19.5,aim_yaw=20.,displacement_xy=[1.,0.],maxspeed=None,on_ground=True,move_type=2)
        self.assertEqual(result['yaw'],20.);self.assertEqual(result['branch'],'moving_speed_independent_finish')
        for speed,maximum in[(0.,1.),(80.,215.),(250.,250.)]:self.assertEqual(moving_yaw(previous_body_yaw=19.5,aim_yaw=20.,horizontal_speed=speed,maxspeed=maximum,elapsed_seconds=1/64),20.)
    def test_stationary_turn_preserves_delta_without_claiming_idle_equivalence(self):
        r=step(source_body=[0.,179.,0.],previous_source_body=[0.,-179.,0.],previous_converted_yaw=20.,aim_yaw=60.,displacement_xy=[0.,0.],maxspeed=250.,on_ground=True,move_type=2)
        self.assertEqual(r['yaw'],18.);self.assertFalse(r['native_branch_qualified'])
    def test_airborne_and_missing_history_roles_are_explicit(self):
        r=step(source_body=[0.,10.,0.],previous_source_body=[0.,10.,0.],previous_converted_yaw=10.,aim_yaw=150.,displacement_xy=[1.,0.],maxspeed=None,on_ground=False,move_type=2)
        self.assertEqual(r['yaw'],150.)
        with self.assertRaises(ValueError):target_aim({},None,100)

if __name__=='__main__':unittest.main()
