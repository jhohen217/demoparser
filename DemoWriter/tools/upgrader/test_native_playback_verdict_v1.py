import copy
import unittest
from .current_capture_2000939.validate_native_playback_2000943_v1 import passed


class PlaybackVerdictTests(unittest.TestCase):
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
