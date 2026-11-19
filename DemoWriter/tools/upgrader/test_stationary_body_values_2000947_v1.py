import unittest
from .stationary_body_values_2000947_v1 import normalize,update


def initial(**changes):
    value=dict(ground_state=1,direction=0,action_start_tick=0,static_timer_start_tick=0,
        turn_angle=0.,previous_aim_yaw=0.,was_stationary=1,rotation_rate=0.)
    value.update(changes);return value


class StationaryInputs(unittest.TestCase):
    def test_native_normalization_preserves_both_inclusive_endpoints(self):
        self.assertEqual(normalize(180.),180.)
        self.assertEqual(normalize(-180.),-180.)
        self.assertEqual(normalize(540.),-180.)
        self.assertEqual(normalize(-540.),-180.)

    def test_missing_branch_and_movement_are_explicitly_refused(self):
        with self.assertRaises(ValueError):update(initial(ground_state=3),scene_body_yaw=0,aim_yaw=0,horizontal_speed=0,body_tick=100,weapon_gameplay_state=50)
        with self.assertRaises(ValueError):update(initial(),scene_body_yaw=0,aim_yaw=0,horizontal_speed=10.001,body_tick=100,weapon_gameplay_state=50)

    def test_gameplay_state300_selects_turn_instead_of_plant_after_idle_timer(self):
        before=initial(previous_aim_yaw=20.,static_timer_start_tick=1)
        args=dict(scene_body_yaw=0.,aim_yaw=20.,horizontal_speed=0.,body_tick=100)
        plant=update(before,weapon_gameplay_state=50,**args)
        state300=update(before,weapon_gameplay_state=300,**args)
        self.assertIn('plant4',plant['trace']);self.assertNotIn('turn5',plant['trace'])
        self.assertIn('turn5',state300['trace']);self.assertEqual(before['action_start_tick'],0)


if __name__=='__main__':unittest.main()
