import unittest

from tools.restore_probe import encvar, frames

from .build_awp_subclass_trial_2000947_v1 import SUBCLASS, field_writes, replace_birth, replacement_offset
from .test_build_metadata_ablation_v1 import field, stream


class SubclassTrialTests(unittest.TestCase):
    old = 2473296462
    new = 1995180608

    def payload(self, token, offset):
        prefix = (1 << offset)-1
        bits = int.from_bytes(encvar(token), 'little') << offset
        return (prefix | bits | 1 << (offset+41)).to_bytes(8, 'little')

    def test_bit_diff_at_non_byte_aligned_position(self):
        for offset in (0, 1, 7, 13):
            with self.subTest(offset=offset):
                self.assertEqual(replacement_offset(self.payload(self.old, offset), self.payload(self.new, offset),
                                                    self.old, self.new), offset)

    def test_extra_bit_change_is_rejected(self):
        after = bytearray(self.payload(self.new, 7))
        after[-1] ^= 0x80
        with self.assertRaisesRegex(ValueError, 'outside the exact scalar'):
            replacement_offset(self.payload(self.old, 7), after, self.old, self.new)

    def test_parse_only_exact_named_u32_writes(self):
        text = (f'  tick 34560\n    {SUBCLASS}   U32({self.old})  path [9] bits 40:ce84ae9b09\n'
                '  tick 162645\n    CAK47.m_nSubclassID U32(2242710103) path [9] bits 40:d794b4ad08')
        self.assertEqual(list(field_writes(text, SUBCLASS)),
                         [dict(tick=34560, value=self.old, path=[9], width=40, raw='ce84ae9b09')])

    def test_birth_packet_keeps_other_messages_lengths_and_metadata(self):
        def packet(token):
            entities = field(2, 1) + field(7, self.payload(token, 7)) + field(13, b'lengths')
            return field(3, stream([(4, field(1, 64)), (55, entities), (15, b'event payload')]))

        before, expected = (encvar(7)+encvar(100)+encvar(len(data))+data
                            for data in (packet(self.old), packet(self.new)))
        frame, = frames(b'PBDEMS2\0'+bytes(8)+before)
        self.assertEqual(replace_birth(frame, self.old, self.new), expected)

    def test_birth_packet_with_second_matching_bits_is_rejected(self):
        repeated = self.payload(self.old, 7)*2
        packet = field(3, stream([(55, field(7, repeated))]))
        frame = (16, 7, 100, packet, b'')
        with self.assertRaises(ValueError):
            replace_birth(frame, self.old, self.new)
