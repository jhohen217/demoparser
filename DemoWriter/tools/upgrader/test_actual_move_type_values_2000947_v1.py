import unittest
from .actual_move_type_values_2000947_v1 import actual_move_type


def select(**changes):
    args=dict(network_move_type=2,parent_has_owner=False,is_player_pawn=True,
              controller_resolved=True,controller_noclip=False)
    args.update(changes);return actual_move_type(**args)


class ActualTypeBranches(unittest.TestCase):
    def test_parent_forced_none_precedes_noclip_but_fly_and_active_push_continue(self):
        self.assertEqual(select(parent_has_owner=True,controller_noclip=True),0)
        self.assertEqual(select(network_move_type=8,parent_has_owner=True,controller_noclip=True),7)
        for time in(-0.0,0.0,-1.0):
            self.assertEqual(select(network_move_type=6,parent_has_owner=True,move_done_time=time,controller_noclip=True),0)
        for time in(1.0,float('nan')):
            self.assertEqual(select(network_move_type=6,parent_has_owner=True,move_done_time=time,controller_noclip=True),7)

    def test_unknown_private_flag_is_not_false_and_unresolved_handle_does_not_read_it(self):
        with self.assertRaisesRegex(ValueError,'unknown'):select(controller_noclip=None)
        self.assertEqual(select(network_move_type=9,controller_resolved=False,controller_noclip=None),9)
        self.assertEqual(select(network_move_type=9),9)
        self.assertEqual(select(controller_noclip=True),7)


if __name__=='__main__':unittest.main()
