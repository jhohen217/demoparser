import unittest

from .body_aim_context_sequence_v1 import BodyAimContextSequence
from .test_aim_weapon_context_2000943_v1 import load


class BodyAimContextSequenceTests(unittest.TestCase):
    def test_checkpoint_snapshots_do_not_clear_inherited_subtype(self):
        c=load();s=BodyAimContextSequence(c,pawn_wire=344366,initial_context=c.cold_context())
        self.assertEqual(s.advance(1760,pawn_wire=344366,weapon='weapon_c4'),dict(category=5,type=9))
        checkpoint=s.snapshot();checkpoint['context']['type']=0
        self.assertEqual(s.advance(1773,pawn_wire=344366,weapon='weapon_ak47'),dict(category=3,type=15))
        self.assertEqual(s.advance(3841,pawn_wire=344366,weapon='weapon_knife_t'),dict(category=1,type=15))
        self.assertEqual(s.snapshot()['context'],dict(category=1,type=15))

    def test_explicit_new_graph_resets_but_no_weapon_does_not(self):
        c=load();s=BodyAimContextSequence(c,pawn_wire=344366,initial_context=dict(category=3,type=15))
        self.assertEqual(s.advance(1,pawn_wire=344366,weapon=None),dict(category=3,type=15))
        self.assertEqual(s.advance(2,pawn_wire=344366,weapon='weapon_knife',reset_aim_node=True),dict(category=1,type=0))

    def test_generation_or_tick_failure_does_not_partially_mutate_history(self):
        c=load();s=BodyAimContextSequence(c,pawn_wire=344366,initial_context=c.cold_context())
        s.advance(20,pawn_wire=344366,weapon='weapon_c4');before=s.snapshot()
        for tick,pawn,weapon in((20,344366,'weapon_ak47'),(19,344366,'weapon_ak47'),
                                (21,344367,'weapon_ak47'),(21,344366,'weapon_missing')):
            with self.subTest(tick=tick,pawn=pawn),self.assertRaises(ValueError):s.advance(tick,pawn_wire=pawn,weapon=weapon)
            self.assertEqual(s.snapshot(),before)
        other=BodyAimContextSequence(c,pawn_wire=344367,initial_context=c.cold_context())
        self.assertEqual(other.advance(21,pawn_wire=344367,weapon='weapon_knife'),dict(category=1,type=0))
        self.assertEqual(s.advance(21,pawn_wire=344366,weapon='weapon_knife'),dict(category=1,type=9))


if __name__=='__main__':unittest.main()
