import unittest

from tools import replace_instancebaseline as wire
from tools.test_replace_instancebaseline import create_packet_stream, pbytes, snapshot

from .build_static_weapon_baseline_model_trial_v1 import baseline_frame, changed_baseline


class StaticWeaponBaselineTrialTests(unittest.TestCase):
    def test_model_splice_preserves_other_bits(self):
        self.assertEqual(changed_baseline(b'\x00old\xff', b'old', b'new'), b'\x00new\xff')
        with self.assertRaisesRegex(ValueError, 'unique'):
            changed_baseline(b'old-old', b'old', b'new')

    def test_checkpoint_changes_model_baseline_and_keeps_unrelated_network_messages(self):
        old, new = b'old-model', b'new-model'
        input_stream, _, _ = create_packet_stream(b'77', old, update=True)
        raw = pbytes(1, snapshot(b'77', old)) + pbytes(2, pbytes(3, input_stream))
        edited, snapshots, creates = baseline_frame(raw, 13, b'77', old, new)
        self.assertEqual((snapshots, creates), (1, 1))
        self.assertEqual(wire._snapshot_target_values(wire._one(edited, 1, 2), b'77'), [new])
        output_stream = wire._one(wire._one(edited, 2, 2), 3, 2)
        before = list(wire.messages(input_stream))
        after = list(wire.messages(output_stream))
        self.assertEqual([r[2] for r in before if r[0] != 44], [r[2] for r in after if r[0] != 44])
        def entries(messages):
            body, = [r[1] for r in messages if r[0] == 44]
            fmt, count, data, *_ = wire._format(body)
            return wire.decode_entries(fmt, data, count)
        original_entries, rows = entries(before), entries(after)
        self.assertEqual([r for r in rows if r.key != b'77'], [r for r in original_entries if r.key != b'77'])
        self.assertEqual([r.value for r in rows if r.key == b'77'], [new])

    def test_unexpected_snapshot_value_is_refused(self):
        with self.assertRaisesRegex(ValueError, 'old snapshot'):
            baseline_frame(snapshot(b'77', b'other'), 6, b'77', b'old', b'new')
