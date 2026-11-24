import unittest

from .audit_compositor_pose_intervals_v1 import correlate, observed_clock_intervals, ordered_frames
from .test_audit_native_pose_publication_v1 import row


def sampled(frame, start, *, repeat=0, hand=0, label=85902):
    return dict(row(frame, repeat=repeat, hand=hand), label=label,
                body_start_ns=start, body_end_ns=start+5)


class CompositorPoseIntervalTests(unittest.TestCase):
    def test_retains_events_outside_the_witness_as_adjacent_only(self):
        observations = [
            sampled(11, 80, label=85901), sampled(12, 100),
            sampled(12, 120, repeat=1, hand=2.5), sampled(13, 135),
            sampled(14, 150), sampled(15, 160),
        ]
        timestamps = [98, 103, 112, 127]
        images = [{'event': t, 'changed_gt8': 10} for t in timestamps]
        independent = [dict(frame=12,tick=0,engine_time=0, lower_ns=96, upper_ns=128, reads=2)]
        result = correlate(observations, timestamps, images, 85902, 85902, independent)
        change, = result['pose_changes']
        self.assertEqual(change['step'], 2.5)
        self.assertEqual([r['event'] for r in change['renders_during_known_frame']], [103, 112])
        self.assertEqual([r['event'] for r in change['renders_during_pose_change']], [112])
        self.assertEqual([r['event'] for r in change['renders_between_adjacent_frame_reads']], timestamps)
        self.assertEqual([r['event'] for r in change['renders_in_independently_witnessed_frame']], timestamps)

    def test_conflicting_duplicate_times_cannot_be_joined(self):
        frames = [dict(present_100ns=t, fingerprint=v)
                  for t, v in ((1, 'A'), (1, 'A'), (2, 'A'), (2, 'B'), (3, 'A'))]
        times, kept, notes = ordered_frames(frames)
        self.assertEqual(times, (100, 300))
        self.assertEqual(len(kept), 2)
        self.assertEqual(notes, {'identical_timestamp_duplicates': 1, 'conflicting_timestamps_ns': [200]})
        with self.assertRaisesRegex(ValueError, 'Ordered positive compositor'):
            ordered_frames(list(reversed(frames)))

    def test_native_clock_time_round_trips_to_the_observed_float32_value(self):
        observed = [dict(frame=12, tick=91605, engine_time=1431.34766, lower_ns=96, upper_ns=128, reads=2)]
        self.assertEqual(observed_clock_intervals(observed)[12]['engine_time'], 1431.34765625)


if __name__ == '__main__':
    unittest.main()
