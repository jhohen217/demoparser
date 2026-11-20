from pathlib import Path
import tempfile
import unittest

from .animtask_context_codec_2000943_v1 import decode
from .build_phase_carry_window_v1 import ordered_repair_checkpoints, shifted
from .test_animtask_context_codec_2000943_v1 import CONVERTED, OLD


class PhaseCarryWindowTests(unittest.TestCase):
    def test_checkpoint_requires_one_adjacent_ordinary_packet_before_the_snapshot(self):
        header = b'PBDEMS2\0' + b'\0' * 8
        ordinary, snapshot = bytes((7, 8, 0)), bytes((13, 8, 0))
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'checkpoints.dem'
            path.write_bytes(header + ordinary + snapshot)
            self.assertEqual(ordered_repair_checkpoints(path, 7, 9), [8])
            self.assertEqual(ordered_repair_checkpoints(path, 9, 10), [])
            for frames in (snapshot + ordinary, ordinary + ordinary + snapshot,
                           ordinary + bytes((3, 8, 0)) + snapshot):
                path.write_bytes(header + frames)
                with self.assertRaisesRegex(ValueError, 'followed by one checkpoint at 8'):
                    ordered_repair_checkpoints(path, 7, 9)

    def test_wrap_preserves_every_other_field_and_tail(self):
        topology, payload = (bytes.fromhex(value) for value in CONVERTED)
        decoded = decode(topology, payload, OLD)
        stream = decoded['payload']
        fields = {field['name']: field for field in stream['fields']}
        samples = [field for field in fields.values() if field['name'].endswith('.normalized_time_raw16')]
        targets = samples[-3:]
        before = {name: field['raw'] for name, field in fields.items()}
        offset = (256-targets[0]['raw']) % 65536
        edited, edits = shifted((topology, payload, stream, fields), targets, offset, OLD)
        actual = decode(topology, edited, OLD)['payload']
        expected = dict(before)
        expected.update({row['name']: (before[row['name']]+offset) % 65536 for row in edits})
        self.assertEqual(len(edits), 3)
        self.assertTrue(any(row['raw']+offset >= 65536 for row in edits))
        self.assertEqual(edits[0]['after'], 256)
        self.assertEqual({field['name']: field['raw'] for field in actual['fields']}, expected)
        self.assertEqual(actual['opaque_tail_raw'], stream['opaque_tail_raw'])


if __name__ == '__main__':
    unittest.main()
