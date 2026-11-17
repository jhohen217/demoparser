import hashlib
import unittest

from .timing_signal_deltas_v1 import SignalDeltas,canonical_sample,expand_signals


class TimingSignalDeltasTests(unittest.TestCase):
    def test_weapon_changes_reset_properties_and_null_does_not_keep_a_prior_item(self):
        source=[(1,100,{'alive':True},{'pin':True,'ammo':1}),
            (2,100,{'alive':True},{'pin':True,'ammo':1}),
            (5,200,{'alive':True},{'ammo':30}),
            (6,0xffffff,{'alive':False},None)]
        encoder=SignalDeltas()
        for row in source:encoder.observe(*row)
        expanded=list(expand_signals(encoder.records,[r[0] for r in source]))
        self.assertEqual(expanded,[dict(tick=t,handle=h,pawn=p,weapon=w) for t,h,p,w in source])
        self.assertEqual(len(encoder.records),3)
        self.assertNotIn('pin',expanded[2]['weapon'])
        self.assertIsNone(expanded[3]['weapon'])

    def test_scalar_type_signed_zero_and_removed_fields_survive_roundtrip(self):
        source=[(1,100,{'x':False},{'ratio':-0.0,'removed':1}),
                (2,100,{'x':0},{'ratio':0.0})]
        encoder=SignalDeltas()
        for row in source:encoder.observe(*row)
        digest=hashlib.sha256()
        for row in expand_signals(encoder.records,[1,2]):
            digest.update(canonical_sample(row['tick'],row['handle'],row['pawn'],row['weapon']))
        self.assertEqual(digest.digest(),encoder.digest.digest())

    def test_unobserved_delta_or_repeated_packet_label_is_rejected(self):
        encoder=SignalDeltas();encoder.observe(1,100,{},{});encoder.observe(3,100,{},dict(ammo=1))
        with self.assertRaises(ValueError):list(expand_signals(encoder.records,[1,2,4]))
        with self.assertRaises(ValueError):encoder.observe(3,100,{},{})
        with self.assertRaises(ValueError):list(expand_signals(encoder.records,[1,1,3]))


if __name__=='__main__':unittest.main()
