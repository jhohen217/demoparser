import unittest
from .body_selector_values_2000947_v2 import update
from .test_ground_body_values_2000947_v1 import state as ground


def state(**changes):
    v=dict(ground(),current_move_type=1,was_on_ground=1,flag58=0,air_action=0);v.update(changes);return v


class CurrentAirPulseRoles(unittest.TestCase):
    def test_current_pulse_is_independent_of_previous_cleared_state_and_precedes_ladder(self):
        jump=update(state(),scene_body_yaw=0,aim_yaw=50,on_ground=False,network_move_type=2,air_action_pulse=True)
        fall=update(state(),scene_body_yaw=0,aim_yaw=50,on_ground=False,network_move_type=2,air_action_pulse=False)
        self.assertEqual(jump['state']['air_action'],1);self.assertEqual(fall['state']['air_action'],2)
        pulse=update(state(direction=7),scene_body_yaw=0,aim_yaw=50,on_ground=True,network_move_type=9,air_action_pulse=True)
        self.assertEqual(pulse['state']['current_move_type'],2);self.assertEqual(pulse['state']['direction'],7)

    def test_uncleared_previous_phase_is_refused_and_ladder_without_pulse_is_distinct(self):
        with self.assertRaises(ValueError):update(state(flag58=1),scene_body_yaw=0,aim_yaw=50,on_ground=True,network_move_type=2,air_action_pulse=False)
        ladder=update(state(),scene_body_yaw=0,aim_yaw=50,on_ground=False,network_move_type=9,air_action_pulse=False)
        self.assertEqual((ladder['state']['current_move_type'],ladder['state']['air_action']),(3,0))


if __name__=='__main__':unittest.main()
