import collections
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from .planned_command_phase_2000946_v1 import run_phase


class DelayedDiagnosticTests(unittest.TestCase):
    def run_delayed(self, delay):
        clock = [0.]
        sent = []
        window = dict(commands=[], rows=[])

        def snapshot(*_):
            clock[0] += delay
            raise OSError('temporary observation failure')

        def read(seconds):
            clock[0] += seconds

        observer = SimpleNamespace(clock=lambda: dict(tick_candidate=42))
        with patch('time.monotonic', side_effect=lambda: clock[0]):
            try:
                run_phase(observer, lambda *c: sent.append(c), read, snapshot,
                          {}, window, collections.Counter(), 'warmup', .8,
                          [dict(at_seconds=0., commands=['+back']),
                           dict(at_seconds=.78125, commands=['yaw -32 1 1'])], None)
            except ValueError:
                return sent, window, True
        return sent, window, False

    def test_read_crossing_boundary_keeps_final_input_and_actual_lateness(self):
        sent, window, refused = self.run_delayed(.81)
        self.assertFalse(refused)
        self.assertEqual(sent, [('+back',), ('yaw -32 1 1',)])
        last = window['commands'][-1]
        self.assertTrue(last['sent_after_phase_boundary'])
        self.assertGreater(last['lateness_seconds'], .03)
        self.assertTrue(window['phase_timing'][0]['completed'])

    def test_large_stall_refuses_without_replaying_overdue_inputs(self):
        sent, window, refused = self.run_delayed(1.1)
        self.assertTrue(refused)
        self.assertEqual(sent, [('+back',)])
        self.assertFalse(window['phase_timing'][0]['completed'])
        self.assertEqual(window['phase_timing'][0]['sent_commands'], 1)
