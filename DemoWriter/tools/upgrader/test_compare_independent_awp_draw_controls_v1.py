import unittest

from .compare_independent_awp_draw_controls_v1 import summarize


class DrawClockComparisonTests(unittest.TestCase):
    def test_initial_display_lead_does_not_shorten_measured_draw(self):
        source = dict(source={'switch': 110, 'incoming': 42}, frames_in_focus=30, unsampled_labels=[],
                      first_incoming_observed=109, first_subsequent_label_with_only_close_samples=120,
                      at_first_incoming_distance=[19, 20], incoming_distance=[0, 24],
                      samples_by_client_packet_label=[dict(label=110, handles=[dict(wire=42)])])
        summary = summarize(source)
        self.assertEqual(summary['first_awp_tick'], -1)
        self.assertEqual(summary['first_awp_packet_tick'], 0)
        self.assertEqual(summary['observed_settle_tick'], 10)
        self.assertEqual(summary['observed_settle_after_first_awp'], 11)
