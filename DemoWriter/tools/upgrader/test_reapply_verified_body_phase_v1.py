from pathlib import Path
import tempfile
import unittest

from bitarray import bitarray
from bitarray.util import int2ba

from .external_cs2_upgrader_v1 import wire
from .reapply_verified_body_phase_v1 import packet_complement, verify_frames


class VerifiedBodyPhaseFrames(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.before_frames = [(7, 1, b'old body'), (7, 2, b'old timing'), (13, 2, b'old checkpoint')]
        self.body_frames = [(7, 1, b'body'), self.before_frames[1], (13, 2, b'body checkpoint')]
        self.timing_frames = [self.before_frames[0], (7, 2, b'timing'), self.before_frames[2]]
        self.before = self.write('before', self.before_frames)
        self.body = self.write('body', self.body_frames)
        self.timing = self.write('timing', self.timing_frames)
        self.edited = {(7, 1), (13, 2)}

    def write(self, name, frames):
        path = self.root/(name+'.dem')
        path.write_bytes(b'PBDEMS2\0'+bytes(8)+b''.join(
            bytes((kind, tick, len(payload)))+payload for kind, tick, payload in frames))
        return path

    def test_combines_exact_packets_and_distinguishes_checkpoint_from_delta(self):
        expected = self.write('combined', [self.body_frames[0], self.timing_frames[1], self.body_frames[2]])
        self.assertEqual(verify_frames(self.before, self.body, self.timing, self.edited, expected), 3)

    def test_refuses_overlapping_or_unexpected_packet_edits(self):
        with self.assertRaisesRegex(ValueError, 'overlap'):
            verify_frames(self.before, self.body, self.body, self.edited)
        with self.assertRaisesRegex(ValueError, 'escape'):
            verify_frames(self.before, self.body, self.timing, {(7, 1)})
        with self.assertRaisesRegex(ValueError, 'absent'):
            verify_frames(self.before, self.body, self.timing, self.edited | {(7, 2)})

    def test_refuses_missing_body_checkpoint_in_output(self):
        wrong = self.write('wrong', [self.body_frames[0], self.timing_frames[1], self.before_frames[2]])
        with self.assertRaisesRegex(ValueError, 'Combined packet differs'):
            verify_frames(self.before, self.body, self.timing, self.edited, wrong)

    def test_reports_shared_delta_for_typed_checks_and_refuses_shared_checkpoint(self):
        timing = self.write('overlap', [(7, 1, b'timing'), *self.timing_frames[1:]])
        overlaps = set()
        self.assertEqual(verify_frames(self.before, self.body, timing, self.edited, overlaps=overlaps), 3)
        self.assertEqual(overlaps, {(7, 1)})
        with self.assertRaisesRegex(ValueError, 'overlap'):
            verify_frames(self.before, self.body, self.body, self.edited, overlaps=set())

    def test_shared_packet_preserves_metadata_except_derived_sizes(self):
        def bytes_field(tag, value):
            return wire.encvar((tag << 3) | 2) + wire.encvar(len(value)) + value

        def packet(entity_data, sizes, server_tick=100):
            body = (wire.encvar(2 << 3) + wire.encvar(1) + bytes_field(7, entity_data)
                    + wire.encvar(12 << 3) + wire.encvar(server_tick) + bytes_field(13, sizes))
            stream = bitarray(endian='little')
            # Source 2 ubitvar message type 55 uses the four-bit extension.
            stream.extend(int2ba(23, 6, endian='little'))
            stream.extend(int2ba(3, 4, endian='little'))
            stream.frombytes(wire.encvar(len(body)) + body)
            return (0, 7, 1, bytes_field(3, stream.tobytes()))

        before = packet_complement(packet(b'old', wire.encvar(24)))
        self.assertEqual(before, packet_complement(packet(bytes(16), wire.encvar(128))))
        self.assertNotEqual(before, packet_complement(packet(b'old', wire.encvar(24), 101)))
        self.assertNotEqual(before, packet_complement(packet(b'old', wire.encvar(12) * 2)))


if __name__ == '__main__':
    unittest.main()
