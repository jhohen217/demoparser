import csv
import unittest
from unittest.mock import patch

from .build_continuous_aim_candidate_v1 import following_publications, pose_metadata, pose_payload
from .current_capture_2000939 import capture_readonly_aim_through_checkpoint_2000947_v1 as checkpoint


class ContinuousAimCandidateTests(unittest.TestCase):
    def test_restore_follows_physical_label_and_skips_adjacent_span(self):
        spans = [{'first': 7, 'last': 8}, {'first': 14, 'last': 15}, {'first': 16, 'last': 17}]
        active, following, restores = following_publications(spans, [7, 8, 11, 12, 14, 15, 16, 17])
        self.assertEqual(active, {7, 8, 14, 15, 16, 17})
        self.assertEqual(following, {8: 11, 15: 16, 17: None})
        self.assertEqual(restores, {11})

    def test_export_header_width_is_separate_from_row_payload(self):
        left, = csv.DictReader(['tick,body_z,payload_len,b0,b1', '75,8,2,11,12'])
        right, = csv.DictReader(['tick,body_z,payload_len,b0,b1,b2', '75,8,2,11,12,'])
        self.assertEqual(pose_metadata(left), pose_metadata(right))
        self.assertEqual(pose_payload(left), bytes([11, 12]))
        self.assertEqual(pose_payload(left), pose_payload(right))
        right['b1'] = '13'
        self.assertNotEqual(pose_payload(left), pose_payload(right))

    def test_checkpoint_steps_keep_one_contiguous_history(self):
        def step(*args, start, target, **kwargs):
            return {'start_label': start, 'target_label': target}

        with patch.object(checkpoint.previous, 'advance_followed', side_effect=step) as runner:
            witness = checkpoint.advance_blocks(None, None, None, None, start=3836, target=3876,
                                                mode=3, wire=41, rate=.125)
        self.assertEqual(runner.call_count, 5)
        self.assertEqual([(r['start_label'], r['target_label']) for r in witness['blocks']],
                         [(3836, 3844), (3844, 3852), (3852, 3860), (3860, 3868), (3868, 3876)])


if __name__ == '__main__':
    unittest.main()
