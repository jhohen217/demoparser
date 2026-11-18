import copy
import unittest
from unittest.mock import patch

from .component_seam_dataset_v3 import relative_aim_step, measured_rows, AIM_BINS


def row(label, eye, body, elapsed=1):
    return dict(demo_label=label, source_body_snapshot_label=label,
                source_motion=dict(m_angEyeAngles=[0., eye, 0.], m_angRotation=[0., body, 0.]),
                source_kinematics=dict(elapsed_server_ticks=elapsed, eye_angle_max_step_per_server_tick=0.))


class SourceAimContextTests(unittest.TestCase):
    def test_body_motion_and_counterturn_are_not_misclassified_as_static_aim(self):
        a = row(10, 40., 0.)
        self.assertAlmostEqual(relative_aim_step(a, row(11, 40., 4.))['direction_step_degrees_per_server_tick'], 4.)
        self.assertAlmostEqual(relative_aim_step(a, row(11, 41., 1.))['direction_step_degrees_per_server_tick'], 0.)
        self.assertAlmostEqual(relative_aim_step(a, row(11, 38., 2.))['direction_step_degrees_per_server_tick'], 4.)

    def test_source_interval_is_used_and_packet_gaps_refuse(self):
        a = row(10, 40., 0.)
        self.assertAlmostEqual(relative_aim_step(a, row(11, 40., 4., elapsed=2))['direction_step_degrees_per_server_tick'], 2.)
        with self.assertRaises(ValueError):
            relative_aim_step(a, row(12, 40., 4.))
        with self.assertRaises(ValueError):
            relative_aim_step(a, row(11, 40., 4., elapsed=0))

    def test_all_original_metrics_and_exclusions_remain_unchanged(self):
        a, b = row(10, 40., 0.), row(11, 40., 4.)
        audit = dict(rows=[a, b])
        original = [dict(previous_demo_label=10, demo_label=11, group='rig|direction:backward',
                         source_kinematics=b['source_kinematics'], observer_time={'all_four': [1, 2, 3, 4]},
                         metrics={'raw': [5, 6, 7, 8]}, exclusion=None),
                    dict(previous_demo_label=9, demo_label=10, group=None, exclusion='post_seek_settling')]
        saved = copy.deepcopy(original)
        rules = dict(relative_aim_step_bins=AIM_BINS, aim_step_clock='source_packet_origins')
        with patch('tools.upgrader.component_seam_dataset_v3.previous.measured_rows', return_value=original):
            result = measured_rows(audit, rules, [], {})
        self.assertEqual(original, saved)
        self.assertEqual(len(result), 2)
        self.assertEqual(result[1], saved[1])
        self.assertEqual(result[0]['observer_time'], saved[0]['observer_time'])
        self.assertEqual(result[0]['metrics'], saved[0]['metrics'])
        self.assertTrue(result[0]['group'].endswith('|relative_aim_step:5'))
