import unittest
from unittest.mock import patch

from .normal_step_preroll_2000946_v2 import PrerollTargetMismatch, advance_followed


class NormalStepRetryEvidenceTests(unittest.TestCase):
    def run_step(self, labels, ending_mark):
        sent = []
        marks = [0]
        clock_values = iter(labels)
        def send(*commands):
            sent.extend(commands)
            marks[0] += commands.count('demo_marktick')
        def read(seconds):
            return 'Marked tick '+str(10 if marks[0] == 1 else ending_mark)+' in demo'
        observe = lambda: dict(mode=3, target_wire_handle=123, target_full_handle=456)
        clock = lambda: dict(normalized_tick_readonly_candidate=next(clock_values))
        with patch('tools.upgrader.current_capture_2000939.normal_step_preroll_2000946_v2.io.pin',
                   return_value={'sha256': 'A'*64}):
            try:
                return advance_followed(send, read, observe, clock,
                    start=10, target=12, mode=3, wire=123, rate=.125)
            finally:
                self.assertFalse(any(c.startswith(('demo_goto', 'demo_pause')) for c in sent))

    def test_late_automatic_pause_is_a_typed_refusal_not_a_relabelled_sample(self):
        with self.assertRaises(PrerollTargetMismatch) as caught:
            self.run_step([10, 10, 11, 12, 13, 13], 13)
        self.assertEqual(caught.exception.witness['target'], 12)
        self.assertEqual(caught.exception.witness['console_labels'], ['13'])
        self.assertEqual(caught.exception.witness['stage'], 'normal_step_ending')

    def test_exact_automatic_pause_retains_every_intermediate_tick(self):
        result = self.run_step([10, 10, 11, 12, 12, 12], 12)
        self.assertEqual(result['observed_labels'], [10, 11, 12])
        self.assertEqual(result['target_label'], 12)


if __name__ == '__main__':
    unittest.main()
