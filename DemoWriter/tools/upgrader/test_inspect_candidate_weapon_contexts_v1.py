import unittest

from .inspect_candidate_weapon_contexts_v1 import phases


class CandidateContextPhaseTests(unittest.TestCase):
    def test_age_uses_server_ticks_and_equip_resets_even_for_equal_states(self):
        rows = phases({10: 1, 12: 1, 13: 2}, {(10, 1): 11, (12, 1): 50, (13, 2): 50},
                      {10: 100, 12: 105, 13: 107})
        self.assertEqual(rows[1]['equip_age_server_ticks'], 5)
        self.assertEqual(rows[1]['state_age_server_ticks'], 0)
        self.assertEqual(rows[2]['equip_age_server_ticks'], 0)
        self.assertEqual(rows[2]['state_age_server_ticks'], 0)

    def test_missing_state_stays_unknown(self):
        rows = phases({10: 1, 11: 1}, {}, {10: 100, 11: 101})
        self.assertIsNone(rows[0]['gameplay_state'])
        self.assertIsNone(rows[1]['gameplay_state'])


if __name__ == '__main__':
    unittest.main()
