import unittest

from tools import replace_instancebaseline as wire
from tools.test_replace_instancebaseline import create_packet_stream, pbytes, snapshot

from .repair_nuke_class_model_baselines_v1 import model_at, rewrite_frame, rewrite_snapshot


class ClassModelBaselineRepairTests(unittest.TestCase):
    def test_multiple_snapshot_records_are_rewritten_without_other_tables(self):
        untouched = pbytes(1, pbytes(1, b'userinfo') + pbytes(2, b'opaque'))
        original = snapshot(b'77', b'old1') + untouched + snapshot(b'88', b'old2')
        new = {b'77': b'new1', b'88': b'new-value-2'}
        self.assertEqual(rewrite_snapshot(original, lambda key, value: new.get(key, value)),
                         snapshot(b'77', new[b'77']) + untouched + snapshot(b'88', new[b'88']))

    def test_checkpoint_keeps_other_network_messages(self):
        stream, _, _ = create_packet_stream(b'77', b'old-model', update=True)
        original = pbytes(1, snapshot(b'77', b'old-model')) + pbytes(2, pbytes(3, stream))
        calls = []

        def patch(location, key, value):
            if key != b'77':
                return value
            calls.append(location)
            return b'new-model-with-a-longer-value'

        result = rewrite_frame(original, 13, patch)
        self.assertEqual(calls, ['snapshot', 'create'])
        after = wire._one(wire._one(result, 2, 2), 3, 2)
        self.assertEqual([r[2] for r in wire.messages(after) if r[0] != 44],
                         [r[2] for r in wire.messages(stream) if r[0] != 44])
        self.assertEqual(wire._snapshot_target_values(wire._one(result, 1, 2), b'77'),
                         [b'new-model-with-a-longer-value'])

    def test_same_index_with_another_field_name_is_refused(self):
        rows = [dict(path=[4, 16], name='CWeaponAWP.CBodyComponentBaseAnimGraph.m_hModel', value='U64(3)')]
        self.assertIs(model_at(rows, [4, 16], 'CWeaponAWP'), rows[0])
        with self.assertRaisesRegex(ValueError, 'typed class model'):
            model_at(rows, [4, 16], 'CAK47')
