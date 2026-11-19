import unittest
from .ground_body_values_2000947_v1 import update,input_vector,compass


def state(**changes):
    v=dict(ground_state=3,direction=0,action_start_tick=100,static_timer_start_tick=0,plant_start_tick=100,
        turn_angle=0.,previous_aim_yaw=0.,was_stationary=0,rotation_rate=0.);v.update(changes);return v


def run(old,tick,intent,**changes):
    v=dict(scene_body_yaw=0.,aim_yaw=0.,horizontal_speed=200.,maxspeed=215.,body_tick=tick,
        weapon_gameplay_state=50,intent=intent,velocity_direction=[1.,0.,0.],duck_amount=0.);v.update(changes)
    return update(old,**v)


class GroundBoundaryInputs(unittest.TestCase):
    def test_actual_compass_table_and_independent_input_normalization(self):
        self.assertEqual(input_vector(3,4),[.6000000238418579,.800000011920929,0.])
        self.assertEqual([compass(v)for v in([1,0,0],[0,1,0],[-1,0,0],[0,-1,0])],[1,7,5,3])

    def test_plant_retrigger_has_ten_tick_suppression_and_twelve_tick_hold(self):
        old=state(ground_state=6,direction=5)
        self.assertIn('hold6',run(old,109,[-1,0,0])['trace'])
        self.assertIn('restart6',run(old,110,[-1,0,0])['trace'])
        self.assertEqual(run(old,112,[1,0,0])['state']['ground_state'],6)
        self.assertEqual(run(old,113,[1,0,0])['state']['ground_state'],3)

    def test_start_keeps_six_ticks_then_moves_and_fully_ducked_reversal_skips_plant(self):
        old=state(ground_state=2,direction=1)
        self.assertEqual(run(old,106,[1,0,0])['state']['ground_state'],2)
        self.assertEqual(run(old,107,[1,0,0])['state']['ground_state'],3)
        self.assertEqual(run(state(),101,[-1,0,0],duck_amount=1.)['state']['ground_state'],3)


if __name__=='__main__':unittest.main()
