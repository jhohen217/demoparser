import struct
import unittest

from .readonly_qangle_history_2000946_v1 import entries, layout


class HistoryRing(unittest.TestCase):
    def fixture(self, head=2):
        capacity = 3
        header = bytearray(32)
        struct.pack_into('<QI', header, 0, 0x10000, head | 1 << 6 | 3 << 13 | capacity << 19)
        data = bytearray(capacity*20)
        for physical, tick in enumerate((101, 100, 102)):
            struct.pack_into('<ihH', data, physical*8, tick, physical, 0)
            struct.pack_into('<3f', data, capacity*8+physical*12, 0., float(tick), 0.)
        return bytes(header), bytes(data)

    def test_active_order_wraps_and_keeps_original_time_ticks(self):
        header, raw = self.fixture()
        result = entries(header, raw)
        self.assertEqual([r['tick'] for r in result], [102, 101, 100])
        self.assertEqual([r['angles'][1] for r in result], [102., 101., 100.])

    def test_out_of_bounds_value_slot_is_refused(self):
        header, raw = self.fixture()
        data = bytearray(raw)
        struct.pack_into('<h', data, 2*8+4, 3)
        with self.assertRaises(ValueError):
            entries(header, bytes(data))

    def test_unsupported_head_is_not_silently_modulo_normalized(self):
        header, raw = self.fixture(6)
        with self.assertRaises(ValueError):
            layout(header)

    def test_truncated_storage_is_refused(self):
        header, raw = self.fixture()
        with self.assertRaises(ValueError):
            entries(header, raw[:-1])


if __name__ == '__main__':
    unittest.main()
