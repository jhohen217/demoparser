import unittest

from .readonly_task_pose_transfer_2000946_v2 import compare_ordered_groups


def group(mapping, *transforms, initialized=True):
    return dict(initialized=initialized, mapping=mapping, task_local_hex=b''.join(transforms).hex())


class OrderedPublication(unittest.TestCase):
    def test_secondary_output_replaces_primary_for_shared_model_bone(self):
        result = compare_ordered_groups([group([0, 1], b'A'*32, b'B'*32),
                                         group([-1, 0], b'C'*32)], b'A'*32+b'C'*32)
        self.assertEqual(result['input_task_difference_indices'], [])
        self.assertEqual(result['final_owners'], {'0': 0, '1': 1})
        self.assertEqual(result['overwrites'], [dict(bone=1, previous_group=0, next_group=1)])

    def test_unmapped_and_uninitialized_outputs_do_not_overwrite(self):
        result = compare_ordered_groups([group([0], b'A'*32), group(None, b'B'*32),
                                         group([0], b'C'*32, initialized=False)], b'A'*32)
        self.assertEqual(result['final_owners'], {'0': 0})
        self.assertEqual(result['input_task_difference_indices'], [])

    def test_unexplained_difference_is_preserved(self):
        result = compare_ordered_groups([group([0], b'A'*32)], b'B'*32)
        self.assertEqual(result['input_task_difference_indices'], [0])


if __name__ == '__main__':
    unittest.main()
