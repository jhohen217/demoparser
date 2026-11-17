import unittest

from .body_aim_lifetime_sequence_v1 import BodyAimLifetimeSequence
from .test_aim_weapon_context_2000943_v1 import load


class AimLifetimeTests(unittest.TestCase):
    def test_native_awp_knife_life_sequence_retains_subtype(self):
        c=load();s=BodyAimLifetimeSequence(c,pawn_wire=344366,initial_context=c.cold_context())
        for tick,weapon,alive,want in((1,'weapon_awp',True,(3,13)),(2,'weapon_knife',True,(1,13)),
                                     (3,None,False,(1,13)),(4,'weapon_usp_silencer',True,(2,13)),
                                     (5,'weapon_knife',True,(1,13))):
            self.assertEqual(s.advance(tick,pawn_wire=344366,weapon=weapon,graph_iteration=1,alive=alive),
                             dict(category=want[0],type=want[1]))

    def test_checkpoint_is_not_a_lifetime_reset_but_new_graph_is(self):
        c=load();s=BodyAimLifetimeSequence(c,pawn_wire=344366,initial_context=c.cold_context())
        s.advance(1,pawn_wire=344366,weapon='weapon_ak47',graph_iteration=1,alive=True)
        checkpoint=s.snapshot();checkpoint['context']['type']=0
        self.assertEqual(s.advance(3841,pawn_wire=344366,weapon='weapon_glock',graph_iteration=1,alive=True),dict(category=2,type=15))
        self.assertEqual(s.advance(3842,pawn_wire=344366,weapon='weapon_glock',graph_iteration=2,alive=True),dict(category=2,type=0))

    def test_invalid_or_changed_actor_does_not_partially_mutate_epoch(self):
        c=load();s=BodyAimLifetimeSequence(c,pawn_wire=344366,initial_context=c.cold_context())
        s.advance(1,pawn_wire=344366,weapon='weapon_c4',graph_iteration=1,alive=True);before=s.snapshot()
        for args in(dict(pawn_wire=344367,weapon='weapon_glock',graph_iteration=2,alive=True),
                    dict(pawn_wire=344366,weapon='weapon_glock',graph_iteration=0,alive=True),
                    dict(pawn_wire=344366,weapon='weapon_glock',graph_iteration=2,alive=1)):
            with self.assertRaises(ValueError):s.advance(2,**args)
            self.assertEqual(s.snapshot(),before)

    def test_published_body_category_brackets_restart_inventory_phase(self):
        c=load();s=BodyAimLifetimeSequence(c,pawn_wire=344366,initial_context=dict(category=1,type=13))
        self.assertEqual(s.advance(1234,pawn_wire=344366,weapon='weapon_usp_silencer',graph_iteration=1,
                                  alive=True,published_category=1),dict(category=1,type=13))
        self.assertEqual(s.advance(1235,pawn_wire=344366,weapon='weapon_usp_silencer',graph_iteration=1,
                                  alive=True,published_category=2),dict(category=2,type=13))
        before=s.snapshot()
        with self.assertRaisesRegex(ValueError,'cannot bind'):
            s.advance(1236,pawn_wire=344366,weapon='weapon_awp',graph_iteration=1,alive=True,published_category=4)
        self.assertEqual(s.snapshot(),before)
        self.assertEqual(s.advance(1236,pawn_wire=344366,weapon='weapon_awp',graph_iteration=1,
                                  alive=True,published_category=3),dict(category=3,type=13))


if __name__=='__main__':unittest.main()
