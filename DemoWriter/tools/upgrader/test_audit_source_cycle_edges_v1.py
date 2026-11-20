import unittest

from .audit_source_cycle_edges_v1 import compare_edge


class SourceCycleEdgeTests(unittest.TestCase):
    def setUp(self):
        self.edge = dict(tick=44, pawn=105, serial=8, banks=['knife', 'rifle'],
                         phase_delta=[-18000] * 3, source_active_weapon=324)

    def measure(self, phases, last_weapon=324):
        states = {
            (tick, 105, 8): dict(phase=phase, m_fFlags=1, m_hActiveWeapon=324, m_lifeState=0, m_iHealth=100)
            for tick, phase in enumerate(phases, 41)
        }
        states[47, 105, 8]['m_hActiveWeapon'] = last_weapon
        return compare_edge(states, self.edge)

    def test_forward_wrap_at_the_edge_is_continuous(self):
        result = self.measure([.95, .97, .99, .01, .03, .05, .07])
        self.assertEqual(result['status'], 'continuous_source_cycle')
        self.assertEqual(result['wraps'], [44])
        self.assertAlmostEqual(result['edge_advance'], .02)

    def test_reset_and_stall_are_not_forward_wraps(self):
        for value in (.2, .49):
            actual = self.measure([.45, .47, .49, value, .51, .53, .55])
            self.assertEqual(actual['status'], 'stalled_or_jumped')

    def test_cycle_evidence_refuses_a_different_held_weapon(self):
        result = self.measure([.4, .42, .44, .46, .48, .50, .52], last_weapon=325)
        self.assertEqual(result['status'], 'source_state_changed')


if __name__ == '__main__':
    unittest.main()
