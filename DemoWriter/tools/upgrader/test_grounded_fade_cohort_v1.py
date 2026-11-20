"""Exercise mixed packet kinds and multiple repair windows for one pawn."""

from pathlib import Path
import tempfile
import unittest

from .apply_grounded_fade_cohort_v1 import verify_frames


class GroundedFadeCohortTests(unittest.TestCase):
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
