import unittest

from .audit_runtime_aim_inputs_v1 import compare, recover_raw16


class RuntimeInputAudit(unittest.TestCase):
    def fixture(self):
        aim = dict(yaw_degrees=90., pitch_degrees=90., finite=True, raw_hex='00')
        row = dict(demo_label=100, client_tick=254, graph_fields=dict(_observed_runtime_tasks=dict(
            two_pass_equal=True, runtime_task_execution_proved=False, bone_completion_timestamp_qualified=False,
            count=1, masks_raw_hex='00', mutex_raw_hex='00', tasks=[dict(index=0, address=0x10000,
            vtable=0x20000, aim=aim)])))
        epoch = dict(demo_label=100, client_tick=254, resident_identity_binding_unambiguous=True,
                     matched_packet_labels=[100], native_data_sha256='A'*64)
        recorded = [dict(packet_label=t, member74_raw16=65535, member78_raw16=65535) for t in (99, 100)]
        return row, epoch, recorded

    def test_ambiguous_matches_are_preserved(self):
        row, epoch, recorded = self.fixture()
        task, = compare(row, epoch, recorded)['tasks']
        self.assertEqual(task['matching_packet_labels'], [99, 100])
        self.assertTrue(task['matches_resident_packet'])
        self.assertTrue(task['matches_preceding_packet'])

    def test_no_matching_input_is_not_dropped(self):
        row, epoch, recorded = self.fixture()
        for r in recorded:
            r['member74_raw16'] = 1000
        result = compare(row, epoch, recorded)
        self.assertEqual(result['aim_count'], 1)
        self.assertEqual(result['tasks'][0]['matching_packet_labels'], [])

    def test_empty_task_set_is_not_dropped(self):
        row, epoch, recorded = self.fixture()
        row['graph_fields']['_observed_runtime_tasks']['tasks'] = []
        row['graph_fields']['_observed_runtime_tasks']['count'] = 0
        self.assertEqual(compare(row, epoch, recorded)['aim_count'], 0)

    def test_ambiguous_resident_recipe_refused(self):
        row, epoch, recorded = self.fixture()
        epoch['matched_packet_labels'].append(99)
        with self.assertRaises(ValueError):
            compare(row, epoch, recorded)

    def test_inverse_rejects_off_grid_and_nonfinite_values(self):
        for value in (float('nan'), float('inf'), 91, 0.001):
            with self.assertRaises(ValueError):
                recover_raw16(value)


if __name__ == '__main__':
    unittest.main()
