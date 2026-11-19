import unittest

from .port.port_retained_pose_functions_2000947_v1 import decode_retained, normalized, prefix_signature


class RetainedCFGTests(unittest.TestCase):
    def test_relative_call_displacement_is_not_an_opcode_change(self):
        a, b = [decode_retained([dict(rva='0x1000', bytes=raw)], 0x180000000)[0]
                for raw in ('e801000000', 'e802000000')]
        self.assertEqual(normalized(a), normalized(b))

    def test_memory_member_change_remains_a_change(self):
        a, b = [decode_retained([dict(rva='0x1000', bytes=raw)], 0x180000000)[0]
                for raw in ('488b4120', '488b4128')]
        self.assertNotEqual(normalized(a), normalized(b))

    def test_prefix_stops_at_cfg_gap(self):
        ins = decode_retained([dict(rva='0x1000', bytes='90'), dict(rva='0x1010', bytes='c3')], 0x180000000)
        self.assertEqual(prefix_signature(ins), (b'\x90', [False]))

    def test_truncated_retained_instruction_is_refused(self):
        with self.assertRaises(ValueError):
            decode_retained([dict(rva='0x1000', bytes='488b')], 0x180000000)


if __name__ == '__main__':
    unittest.main()
