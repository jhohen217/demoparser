import copy
import struct
import unittest
from unittest.mock import patch

from . import component_seam_epoch_proof_v7 as proof


class FullSceneEpochTests(unittest.TestCase):
    def fixture(self):
        header = bytearray(80)
        header[0x10], header[0x12] = 0x20, 0xc9
        return dict(graph_fields=dict(_observed_body_pose_history=dict(scene_transform_history=dict(
            reset_profile=dict(path='profile'), header_hex=header.hex(), selector_raw=0xc9, selector_signed=1,
            selector_from_original_paired_header=True, active_entries_two_pass_equal=True,
            histories=[dict(mode=0), dict(mode=1)]))))

    def test_reset_tag_is_retained_with_both_real_contexts(self):
        with patch.object(proof.io, 'pin', return_value=dict(path='profile')):
            proof.validate_scene_rows([self.fixture()])

    def test_missing_second_context_refuses_entire_observation(self):
        value = self.fixture()
        value['graph_fields']['_observed_body_pose_history']['scene_transform_history']['histories'].pop()
        with patch.object(proof.io, 'pin', return_value=dict(path='profile')):
            with self.assertRaisesRegex(ValueError, 'all real contexts'):
                proof.validate_scene_rows([self.fixture(), value])

    def test_selector_from_a_later_reread_is_refused(self):
        value = self.fixture()
        value['graph_fields']['_observed_body_pose_history']['scene_transform_history']['selector_from_original_paired_header'] = False
        with patch.object(proof.io, 'pin', return_value=dict(path='profile')):
            with self.assertRaisesRegex(ValueError, 'Original paired'):
                proof.validate_scene_rows([value])


if __name__ == '__main__':
    unittest.main()
