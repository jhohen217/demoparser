import unittest

from .build_legacy_stock_selector_returns_v1 import source_pairs, within_preview


def hold(first, last, handle, weapon, *, begin='active_change'):
    return dict(pawn_wire=7,start=first,end=last,handle=handle,begin_kind=begin,
                weapon_generation=dict(class_name=weapon))


class StockSelectorReturnsTest(unittest.TestCase):
    def setUp(self):
        self.edits = [dict(pawn_wire=7,label=22,incoming=53)]
        self.holds = [hold(11,21,18,'CKnife'),hold(22,30,53,'CAK47'),hold(31,80,18,'CKnife')]

    def test_exact_return_includes_the_display_lead_boundary(self):
        [pair] = source_pairs(self.edits,self.holds,())
        self.assertEqual(pair,dict(pawn=7,ak_tick=22,knife_tick=31,knife=18,ak=53))
        self.assertTrue(within_preview(pair,3))
        self.assertFalse(within_preview(pair,2))

    def test_generation_or_checkpoint_change_refuses_the_pair(self):
        self.assertEqual(list(source_pairs(self.edits,self.holds,(27,))),[])
        self.holds[-1]['handle'] += 1 << 14
        self.assertEqual(list(source_pairs(self.edits,self.holds,())),[])

    def test_claimed_forward_generation_must_match_source(self):
        self.edits[0]['incoming'] += 1 << 14
        with self.assertRaisesRegex(ValueError,'exact incoming generation'):
            list(source_pairs(self.edits,self.holds,()))


if __name__=='__main__':
    unittest.main()
