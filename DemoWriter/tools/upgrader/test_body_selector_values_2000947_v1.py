import unittest
from .body_selector_values_2000947_v1 import update
from .test_ground_body_values_2000947_v1 import state as ground


def state(**changes):
    result=dict(ground(),current_move_type=1,was_on_ground=1,initialization_flag=0,air_action=0)
    result.update(changes);return result


class SelectorInputRoles(unittest.TestCase):
    def test_initialization_precedes_even_grounded_ladder_and_preserves_action_direction(self):
        result=update(state(initialization_flag=1,direction=7),scene_body_yaw=0,aim_yaw=50,on_ground=True,network_move_type=9)
        self.assertEqual(result['state']['current_move_type'],2);self.assertEqual(result['state']['air_action'],1)
        self.assertEqual(result['state']['initialization_flag'],0);self.assertEqual(result['state']['direction'],7)

    def test_takeoff_and_ladder_are_distinct_without_ground_inputs(self):
        air=update(state(),scene_body_yaw=0,aim_yaw=50,on_ground=False,network_move_type=2)
        ladder=update(state(),scene_body_yaw=0,aim_yaw=50,on_ground=False,network_move_type=9)
        self.assertEqual((air['state']['current_move_type'],air['state']['air_action']),(2,2))
        self.assertEqual((ladder['state']['current_move_type'],ladder['state']['air_action']),(3,0))
        with self.assertRaises(ValueError):update(state(),scene_body_yaw=0,aim_yaw=50,on_ground=True,network_move_type=2)


if __name__=='__main__':unittest.main()
