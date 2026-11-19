import struct
import unittest

from .current_capture_2000939.readonly_combined_pose_phase_2000946_v4 import entries


class SceneHistoryTests(unittest.TestCase):
    def ring(self):
        header = bytearray(32)
        # Two entries, starting at the final physical record: wrap once.
        struct.pack_into('<QI', header, 0, 0x10000, 2 | (1 << 6) | (2 << 13) | (3 << 19))
        struct.pack_into('<f', header, 24, 1/64)
        raw = bytearray(3*104)
        struct.pack_into('<ihH', raw, 16, 501, 1, 5)
        struct.pack_into('<ihH', raw, 0, 500, 2, 6)
        raw[24+96:24+192] = bytes([37])*96
        raw[24+192:24+288] = bytes([83])*96
        return header, raw

    def test_separate_time_and_value_slots_survive_wrap(self):
        header, raw = self.ring()
        rows = entries(header, raw)
        self.assertEqual([r['physical_index'] for r in rows], [2, 0])
        self.assertEqual([r['tick'] for r in rows], [501, 500])
        self.assertEqual([r['value_hex'] for r in rows], [(bytes([37])*96).hex(), (bytes([83])*96).hex()])
        self.assertEqual([r['flags'] for r in rows], [5, 6])

    def test_angle_ring_stride_is_not_accepted(self):
        header, raw = self.ring()
        with self.assertRaisesRegex(ValueError, 'Whole bounded'):
            entries(header, raw[:3*20])

    def test_invalid_slot_is_refused(self):
        header, raw = self.ring()
        struct.pack_into('<h', raw, 20, 3)
        with self.assertRaisesRegex(ValueError, 'slot outside'):
            entries(header, raw)

    def test_second_wrap_is_not_silently_normalized(self):
        header, raw = self.ring()
        packed = struct.unpack_from('<I', header, 8)[0]
        struct.pack_into('<I', header, 8, (packed & ~63) | 5)
        with self.assertRaisesRegex(ValueError, 'index outside'):
            entries(header, raw)


if __name__ == '__main__':
    unittest.main()
