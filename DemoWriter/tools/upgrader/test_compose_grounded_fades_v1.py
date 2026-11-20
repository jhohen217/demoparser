"""Regression checks for composing independently measured repair windows."""

from pathlib import Path
import tempfile
import unittest

from .compose_grounded_fades_v1 import merge, verify_composition
from .extend_grounded_phase_cohort_v1 import combine_schedule


class CompositionTests(unittest.TestCase):
    def test_relaxed_window_inserts_before_later_repairs_and_checks_restoration(self):
        cohort = dict(components=[dict(first=4,stop=6,checkpoints=[]),dict(first=12,stop=16,checkpoints=[13])])
        part = dict(first=7,restored_publication=11,pawn=439,serial=716)
        base = [dict(tick=5),dict(tick=13)]
        write = dict(tick=11,entity_index=439,serial=716,field_path=[9,33,7],value=dict(type='u32',value=42))
        self.assertEqual(combine_schedule(cohort,base,part,[write]),[base[0],write,base[1]])
        with self.assertRaisesRegex(ValueError,'overlap'):
            combine_schedule(cohort,base,dict(part,restored_publication=12),[write])
        with self.assertRaisesRegex(ValueError,'invalid recipe write'):
            combine_schedule(cohort,base,part,[dict(write,serial=717)])
        with self.assertRaisesRegex(ValueError,'unique'):
            combine_schedule(cohort,base,part,[write,write])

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
