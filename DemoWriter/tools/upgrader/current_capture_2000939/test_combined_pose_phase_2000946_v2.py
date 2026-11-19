import ctypes as C
import unittest
from unittest.mock import Mock, patch

from .readonly_combined_pose_phase_2000946_v2 import CombinedReader, OriginalReader


class Kernel:
    def ReadProcessMemory(self, handle, address, raw, size, got):
        C.memmove(raw, b'A'*size, size)
        C.cast(got, C.POINTER(C.c_size_t)).contents.value = size
        return True


class OwnedBracketReads(unittest.TestCase):
    def reader(self):
        reader = CombinedReader.__new__(CombinedReader)
        reader.handle = 41
        reader.kernel = Kernel()
        reader.read_count = 0
        reader.check_alive = Mock()
        return reader

    def test_same_owned_handle_checked_at_both_ends(self):
        r = self.reader()
        def observed(reader, first):
            self.assertEqual(reader.read_bytes(0x10000, 4), b'AAAA')
            return dict(graph_fields={})
        with patch.object(OriginalReader, '_recipe_bracket', observed):
            result = r._recipe_bracket({})
        self.assertEqual(r.check_alive.call_count, 2)
        self.assertIsNone(r._phase_batch_handle)
        self.assertTrue(result['graph_fields']['_owned_phase_read_bracket']['retained_owned_handle'])

    def test_exit_at_end_refuses_successful_data(self):
        r = self.reader()
        r.check_alive.side_effect = [None, ValueError('Owned process exited')]
        with patch.object(OriginalReader, '_recipe_bracket', return_value=dict(graph_fields={})):
            with self.assertRaisesRegex(ValueError, 'exited'):
                r._recipe_bracket({})
        self.assertIsNone(r._phase_batch_handle)

    def test_short_read_is_not_accepted(self):
        r = self.reader()
        r._phase_batch_handle = r.handle
        r.kernel.ReadProcessMemory = Mock(return_value=True)
        with self.assertRaisesRegex(ValueError, 'Incomplete'):
            r.read_bytes(0x10000, 4)

    def test_changed_handle_and_invalid_address_are_refused(self):
        r = self.reader()
        r._phase_batch_handle = 42
        with self.assertRaises(ValueError):
            r.read_bytes(0x10000, 4)
        r._phase_batch_handle = r.handle
        with self.assertRaises(ValueError):
            r.read_bytes(0x10, 4)


if __name__ == '__main__':
    unittest.main()
