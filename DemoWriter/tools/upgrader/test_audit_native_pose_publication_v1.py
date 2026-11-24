import unittest

from .audit_native_pose_publication_v1 import FRAME_FIELDS, JOINTS, RECIPE_FIELDS, audit


def row(frame, *, repeat=0, hand=0, payload='01020304'):
    source = dict.fromkeys(FRAME_FIELDS, 0)
    source.update(label=85902, frame=frame)
    resident = dict.fromkeys(RECIPE_FIELDS, 0)
    resident['payload'] = payload
    resident['joints'] = {
        name: {'root_relative': [hand if name == 'hand_R' else 0, 0, 0]} for name in JOINTS
    }
    return dict(**source, resident=resident, pose={'pawn_root': [0, 0, 0]},
                repeated_in_frame=repeat, sampled_ns_since_frame_seen=0)


class NativePosePublicationTests(unittest.TestCase):
    def test_motion_between_same_frame_reads_with_coarse_clock_is_retained(self):
        rows = [row(12), row(12, repeat=1, hand=2.5), row(13), row(14), row(15)]
        score = audit(rows, 85902, 85902)
        self.assertTrue(score['same_frame_pose_motion_observed'])
        self.assertFalse(score['rendered_frame_qualified'])
        self.assertEqual(score['max_same_input_step'], 2.5)
        self.assertEqual(score['repeated_frames'], 1)

    def test_recipe_change_cannot_prove_same_input_motion(self):
        rows = [row(12), row(12, repeat=1, hand=2.5, payload='05'), row(13), row(14), row(15)]
        score = audit(rows, 85902, 85902)
        self.assertFalse(score['same_frame_pose_motion_observed'])
        self.assertFalse(score['frames'][0]['inputs_equal'])
        self.assertEqual(score['frames'][0]['peak_step'], 2.5)

    def test_refuses_missing_phase_or_reordered_repeat(self):
        with self.assertRaisesRegex(ValueError, 'four measured phases'):
            audit([row(12), row(13), row(14)], 85902, 85902)
        with self.assertRaisesRegex(ValueError, 'acquisition order'):
            audit([row(12), row(12, repeat=2), row(13), row(14), row(15)], 85902, 85902)
        with self.assertRaisesRegex(ValueError, 'moved backwards'):
            audit([row(12), row(13), row(12, repeat=1), row(14), row(15)], 85902, 85902)


if __name__ == '__main__':
    unittest.main()
