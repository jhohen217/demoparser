import copy
import unittest

from .component_seam_epoch_proof_v5 import validate_combined_rows


class CombinedBracketAdmissionTests(unittest.TestCase):
    def fixture(self):
        return dict(graph_fields=dict(_owned_phase_read_bracket=dict(native_graph_member=False,
            retained_owned_handle=True, reopened_by_pid=False,
            incarnation_and_liveness_checked_before_and_after=True,
            original_recipe_pose_and_clock_checks_unchanged=True), _observed_body_pose_history=dict(
                two_pass_equal=True, body_and_eye_observed_in_same_recipe_pose_bracket=True)))

    def test_one_bad_row_refuses_whole_observation(self):
        valid = self.fixture()
        invalid = copy.deepcopy(valid)
        invalid['graph_fields']['_observed_body_pose_history']['two_pass_equal'] = False
        with self.assertRaisesRegex(ValueError, 'Full same-frame'):
            validate_combined_rows([valid, invalid])

    def test_handle_reopen_is_refused(self):
        invalid = self.fixture()
        invalid['graph_fields']['_owned_phase_read_bracket']['reopened_by_pid'] = True
        with self.assertRaisesRegex(ValueError, 'retained-handle'):
            validate_combined_rows([invalid])

    def test_separate_eye_read_is_refused(self):
        invalid = self.fixture()
        invalid['graph_fields']['_observed_body_pose_history']['body_and_eye_observed_in_same_recipe_pose_bracket'] = False
        with self.assertRaisesRegex(ValueError, 'Full same-frame'):
            validate_combined_rows([invalid])


if __name__ == '__main__':
    unittest.main()
