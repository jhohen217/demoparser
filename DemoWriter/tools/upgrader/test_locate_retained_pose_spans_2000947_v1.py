import unittest

from .port.locate_retained_pose_spans_2000947_v1 import complete_mask


class RetainedCodeMaskTests(unittest.TestCase):
    def test_only_branch_and_rip_displacements_are_masked(self):
        raw = bytes.fromhex('e801000000488b05100000004883c120c3')
        mask = complete_mask(raw, 0x180001000)
        self.assertEqual([i for i, bit in enumerate(mask) if bit], [1, 2, 3, 4, 8, 9, 10, 11])
        self.assertFalse(mask[15])

    def test_truncated_instruction_is_refused(self):
        self.assertIsNone(complete_mask(bytes.fromhex('c3488b'), 0x180001000))


if __name__ == '__main__':
    unittest.main()
