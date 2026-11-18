import struct
import unittest

from .readonly_body_pose_history_2000946_v1 import layout, records


class PoseHistoryRing(unittest.TestCase):
    def test_wrap_and_slot_indirection_preserve_sixty_four_byte_values(self):
        header = struct.pack('<QIIIIff', 0x1000, 2 | 1<<6 | 2<<13 | 3<<19, 0, 0, 0, 1/64, 0)
        raw = struct.pack('<ihhihhihh', 99, 2, 0, 98, 0, 0, 100, 1, 0)+b'A'*64+b'B'*64+b'C'*64
        values = records(header, raw)
        self.assertEqual([v['tick'] for v in values], [100, 99])
        self.assertEqual([v['physical_index'] for v in values], [2, 0])
        self.assertEqual([v['value_hex'] for v in values], [(b'B'*64).hex(), (b'C'*64).hex()])
        self.assertEqual(layout(header)['delay_seconds'], 1/64)

    def test_out_of_range_value_slot_refused(self):
        header = struct.pack('<QIIIIff', 0x1000, 1<<6 | 1<<13 | 1<<19, 0, 0, 0, 0, 0)
        with self.assertRaises(ValueError):
            records(header, struct.pack('<ihh', 1, 1, 0)+bytes(64))

    def test_non_scalar_ring_refused(self):
        header = struct.pack('<QIIIIff', 0x1000, 2<<6 | 1<<13 | 1<<19, 0, 0, 0, 0, 0)
        with self.assertRaises(ValueError):
            layout(header)


if __name__ == '__main__':
    unittest.main()
