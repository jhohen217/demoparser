import copy
import unittest
from unittest.mock import patch
from .ground_context_validation_plan_v2 import validate_schedule
from .ground_context_seam_policy_v3 import missing_control_groups


class ExtendedScopeTests(unittest.TestCase):
    def fixture(self):
        source = dict(path='source', bytes=1, sha256='A')
        ground = dict(path='ground', bytes=1, sha256='B')
        old_ref = dict(path='old', bytes=1, sha256='C')
        parent_ref = dict(path='parent', bytes=1, sha256='D')
        def batch(name, starts):
            return dict(name=name, starts=starts, source=source, ground_history=ground)
        old = dict(schema='source-sampled-seam-training-schedule.2000947.v1',
                   batches=[batch('original', list(range(50)))])
        parent = dict(schema='ground-conditioned-native-training-schedule.v1',
                      required_original_windows=50, required_additional_windows=50,
                      original_schedule=old_ref, batches=[batch('landing', list(range(100, 150)))])
        extension = dict(schema='ground-context-supplementary-training-schedule.v1',
                         required_original_windows=100, required_additional_windows=10,
                         preserved_schedule=parent_ref, batches=[batch('supplement', list(range(200, 210)))])
        training = [dict(name=b['name'], starts=b['starts'], reference_kind='genuine',
                         reference_recording=source, ground_history=ground)
                    for b in [*old['batches'], *parent['batches'], *extension['batches']]]
        def document(path):
            return (old_ref, old) if path == 'old' else (parent_ref, parent)
        return extension, training, document

    def test_all110_windows_remain_required(self):
        schedule, training, document = self.fixture()
        with patch('tools.upgrader.ground_context_validation_plan_v2.io.document', side_effect=document):
            validate_schedule(schedule, training)
            for index in range(3):
                changed = copy.deepcopy(training)
                changed[index]['starts'] = changed[index]['starts'][1:]
                with self.assertRaises(ValueError):
                    validate_schedule(schedule, changed)

    def test_complete_pair_pass_cannot_hide_a_missing_context(self):
        rows = [dict(demo_label=n, group='slow', classification='within_observer_time_envelope')
                for n in range(100, 307)]
        self.assertEqual(missing_control_groups(rows, [[100, 306]], ['slow', 'fast']), ['fast'])
        rows.append(dict(demo_label=400, group='fast', classification='within_observer_time_envelope'))
        self.assertEqual(missing_control_groups(rows, [[100, 306]], ['slow', 'fast']), ['fast'])
        rows[0] = dict(demo_label=100, group='fast', classification='within_observer_time_envelope')
        self.assertEqual(missing_control_groups(rows, [[100, 306]], ['slow', 'fast']), [])


if __name__ == '__main__':
    unittest.main()
