import unittest

from .audit_trueview_transcript_v1 import playback_sections, warning_summary


WARNING = ('TrueView found no newly executed command for slot 7 in 8 consecutive snapshots.  '
           'Snapshot tick 1400, last executed command 0, last created command 1350.\n')


class TrueViewTranscriptTests(unittest.TestCase):
    def test_opening_warning_is_not_charged_to_normal_playback(self):
        runs = ('SENT: playdemo check\nTrueView active for slot 7\n'+WARNING+
                'SENT: demo_timescale 1\nSENT: demo_resume\n'
                'Demo playback finished (32 frames)\nSENT: playdemo check\n'+WARNING)
        phases = {name: warning_summary(log) for name, log in playback_sections(runs, 'check.dem', 1).items()}
        self.assertEqual(phases['natural_opening']['active_slots'], [7])
        self.assertEqual(phases['natural_opening']['missing_execution'], 1)
        self.assertEqual(phases['natural_playback']['missing_execution'], 0)
        self.assertEqual(phases['seek_replay']['missing_execution'], 1)

    def test_repeated_warning_at_same_snapshot_is_counted_separately(self):
        result = warning_summary(WARNING * 3 + WARNING.replace('1400', '1401'))
        self.assertEqual(result['missing_execution'], 4)
        self.assertEqual(result['distinct_missing_snapshots'], 2)
        self.assertEqual(result['repeated_missing_snapshot'], 3)
        self.assertEqual(result['first_missing_snapshot'], [7, 1400, 0, 1350])
        self.assertEqual(result['last_missing_snapshot'], [7, 1401, 0, 1350])


if __name__ == '__main__':
    unittest.main()
