"""Regression checks for composing independently measured repair windows."""

from pathlib import Path
import tempfile
import unittest

from .compose_grounded_fades_v1 import merge, verify_composition


class CompositionTests(unittest.TestCase):
    def test_shared_restore_packet_is_rejected(self):
        part = dict(source='old', parent='base', writer='indexed', event_count=9)
        with self.assertRaisesRegex(ValueError, 'windows overlap'):
            merge([dict(part, window=(1, 2)), dict(part, window=(2, 3))])

    def test_component_and_untouched_packets_are_checked_independently(self):
        header = b'PBDEMS2\0' + b'\0' * 8
        original = bytes((7, 1, 1, 10))
        patched = bytes((7, 1, 1, 11))
        restore = bytes((7, 2, 1, 20))
        tail = bytes((7, 3, 1, 30))
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[3] /
                                         '.scratch/demo-upgrader') as temp:
            parent, output = Path(temp) / 'parent.dem', Path(temp) / 'output.dem'
            parent.write_bytes(header + original + restore + tail)
            expected = {1: (99, patched), 2: (99, restore)}
            output.write_bytes(header + patched + restore + tail)
            result = verify_composition(parent, output, expected)
            self.assertEqual(result['changed_frames_by_pawn'], {99: 1})
            self.assertEqual(result['component_packets'], 2)
            output.write_bytes(header + original + restore + tail)
            with self.assertRaisesRegex(ValueError, 'differs from pawn 99'):
                verify_composition(parent, output, expected)
            output.write_bytes(header + patched + restore + tail[:-1] + b'\0')
            with self.assertRaisesRegex(ValueError, 'outside all components changed'):
                verify_composition(parent, output, expected)
