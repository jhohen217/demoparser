"""Exercise mixed packet kinds and multiple repair windows for one pawn."""

from pathlib import Path
import tempfile
import unittest

from .apply_grounded_fade_cohort_v1 import early_rejoin, source_stop, verify_frames


class GroundedFadeCohortTests(unittest.TestCase):
    def test_source_trajectories_distinguish_axis_and_planted_stops(self):
        def samples(deltas):
            return {'samples':[dict(tick=t,position_delta=xy,flags=1,weapon=7)
                               for t,xy in enumerate(deltas,11)]}

        self.assertEqual(source_stop(samples([[1.9,-2.7],[1.4,-2.7],[0,-2.7],[0,-2.7],[0,-2.7]]),15),
                         (13,'axial_stop'))
        self.assertEqual(source_stop(samples([[.25,1.2],[.2,.8],[.14,.44],[.08,.06],[.01,0]]),13),
                         (13,'planted_stop'))
        with self.assertRaisesRegex(ValueError,'does not support'):
            source_stop(samples([[1.1,1.1]]*5),13)

    def test_early_rejoin_uses_the_slowest_bound_that_meets_the_source_deadline(self):
        phase = [(tick*1200)%65536 for tick in range(120)]
        offsets, stop, policy = early_rejoin(phase,20000,100,190)
        self.assertEqual(policy['cadence_denominator'],3)
        self.assertEqual(stop,100+offsets.index(0))
        self.assertLessEqual(stop,186)
        with self.assertRaisesRegex(ValueError,'before the source stop'):
            early_rejoin(phase,20000,100,150)

    def test_retained_checkpoint_and_fresh_window_keep_separate_counts(self):
        header = b'PBDEMS2\0' + b'\0' * 8

        def packet(kind, tick, byte):
            return bytes((kind, tick, 1, byte))

        base = [packet(kind,tick,0) for kind,tick in [(7,8),(13,8),(7,9),(7,10),(7,11),(7,12)]]
        edited = [packet(7,8,1),packet(13,8,1),base[2],base[3],packet(7,11,2),base[5]]
        parts = [
            dict(pawn=99,first=8,stop=9,checkpoints=[8],changed_kinds={'7':1,'13':1},
                 frames={(7,8):edited[0],(13,8):edited[1],(7,9):edited[2]}),
            dict(pawn=99,first=11,stop=12,checkpoints=[]),
        ]
        with tempfile.TemporaryDirectory() as temp:
            parent, candidate = Path(temp)/'parent.dem',Path(temp)/'candidate.dem'
            parent.write_bytes(header+b''.join(base))
            candidate.write_bytes(header+b''.join(edited))
            self.assertEqual(verify_frames(parent,candidate,parts),{(99,8):{'7':1,'13':1},(99,11):{'7':1}})
            edited[1] = base[1]
            candidate.write_bytes(header+b''.join(edited))
            with self.assertRaisesRegex(ValueError,'Retained packet differs'):
                verify_frames(parent,candidate,parts)
