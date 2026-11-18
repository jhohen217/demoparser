import unittest

from .readonly_task_pose_transfer_2000946_v1 import compare_mapped


class MappingComparison(unittest.TestCase):
    def test_native_mapping_reorders_task_bones_and_keeps_unmapped_rows(self):
        task = b'A'*32+b'B'*32
        scene = b'B'*32+b'A'*32+b'C'*32
        result = compare_mapped(task, scene, scene, [1, 0, -1], ['head_0', 'eye_target', 'cloth'])
        self.assertEqual(result['mapped_bones'], 2)
        self.assertEqual(result['unmapped_indices'], [2])
        self.assertEqual(result['input_task_difference_indices'], [])
        self.assertEqual(result['selected_bones'][0]['task_hex'], (b'B'*32).hex())

    def test_unmapped_working_changes_are_not_hidden(self):
        task = b'A'*32
        scene = b'A'*32+b'C'*32
        working = b'A'*32+b'D'*32
        result = compare_mapped(task, scene, working, [0, -1], ['head_0', 'cloth'])
        self.assertEqual(result['working_input_difference_indices'], [1])

    def test_one_bit_difference_is_retained(self):
        task = bytes(32)
        scene = b'\x01'+bytes(31)
        result = compare_mapped(task, scene, scene, [0], ['eye_target'])
        self.assertEqual(result['input_task_difference_indices'], [0])

    def test_partial_or_out_of_bounds_mapping_is_refused(self):
        for mapping, scene in (([1], bytes(32)), ([-2], bytes(32)), ([0, 0], bytes(32))):
            with self.assertRaises(ValueError):
                compare_mapped(bytes(32), scene, scene, mapping, ['head_0']*len(mapping))


if __name__ == '__main__':
    unittest.main()
