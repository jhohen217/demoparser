import unittest

from .build_opening_known_prefix_v3 import complete_recorded_prefix


class RecordedPrefixTests(unittest.TestCase):
    def test_real_packet_gaps_are_preserved_but_missing_observations_refuse(self):
        packets={832,833,835,836}
        self.assertEqual(complete_recorded_prefix([832,833,835],packets,832,836),[834])
        with self.assertRaisesRegex(ValueError,'Every recorded packet'):
            complete_recorded_prefix([832,835],packets,832,836)
        with self.assertRaisesRegex(ValueError,'Every recorded packet'):
            complete_recorded_prefix([832,833,834,835],packets,832,836)
