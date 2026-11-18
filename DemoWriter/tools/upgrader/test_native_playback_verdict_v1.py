import copy
import unittest
from .current_capture_2000939.validate_native_playback_2000943_v1 import passed,seek_observation_seconds


class PlaybackVerdictTests(unittest.TestCase):
    def test_late_seek_leaves_room_for_following_backward_seek(self):
        self.assertEqual(seek_observation_seconds(1000,6570),2)
        self.assertLess(seek_observation_seconds(6480,6570),(6570-6480)/64)
        self.assertEqual(seek_observation_seconds(6570,6570),0)
        with self.assertRaises(Exception):seek_observation_seconds(6571,6570)

    def test_no_fatal_messages_does_not_substitute_for_observed_eof_or_owned_cleanup(self):
        report=dict(state='completed_observations',natural_end_observed=True,fatal_lines=[],
                    owned_process_closed=True,process_exit_code=0,source_unchanged=True,
                    runtime_unchanged=True,version_unchanged=True,alias_removed=True,
                    seeks=[dict(target=100,acknowledged=True)])
        self.assertTrue(passed(report,[100]))
        for key,value in [('natural_end_observed',False),('owned_process_closed',False),
                          ('process_exit_code',1),('source_unchanged',False),('runtime_unchanged',False),
                          ('version_unchanged',False),('alias_removed',False),('fatal_lines',['fatal'])]:
            changed=dict(report);changed[key]=value
            with self.subTest(field=key):self.assertFalse(passed(changed,[100]))
        self.assertFalse(passed(report,[100,500]))
