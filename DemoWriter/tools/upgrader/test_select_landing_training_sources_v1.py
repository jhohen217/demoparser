import copy
import unittest

from .select_landing_training_sources_v1 import assess, first_per_case


class LandingSelectionTests(unittest.TestCase):
    def fixture(self):
        policy = dict(focus_offsets=[5, 27], source_first_focus_landing_age_range=[4, 32])
        window = dict(case='turn', repeat=1, start=100, focus_source_exclusions=[])
        ground = dict(points=[[n, n, 1, 0, 100, 0] for n in range(99, 132)],
                      events=[dict(kind='observed_landing', label=101)])
        actual = dict(case='turn', repeat=1, rows=[dict(tick=n,
                      source_motion=dict(m_fFlags=1, m_iHealth=100, m_flDuckAmount=0),
                      recorded_weapon=dict(class_name='CAK47', gameplay_state=11))
                      for n in range(99, 132)])
        return window, actual, ground, policy

    def test_first_focus_boundary_and_input_immutability(self):
        values = self.fixture()
        saved = copy.deepcopy(values)
        self.assertEqual(assess(*values)['source_ineligibility'], [])
        self.assertEqual(values, saved)
        values[2]['events'][0]['label'] = 102
        self.assertIn('outside_declared_first_focus_landing_age',
                      [r['reason'] for r in assess(*values)['source_ineligibility']])

    def test_health_stance_weapon_and_eye_exclusions_are_preserved(self):
        window, actual, ground, policy = self.fixture()
        window['focus_source_exclusions'] = [dict(reason='recent_eye_angle_jump')]
        actual['rows'][5]['source_motion']['m_flDuckAmount'] = .02
        actual['rows'][5]['recorded_weapon']['gameplay_state'] = 50
        ground['points'][6][4] = 90
        actual['rows'][6]['source_motion']['m_iHealth'] = 90
        reasons = {r['reason'] for r in assess(window, actual, ground, policy)['source_ineligibility']}
        self.assertTrue({'recent_eye_angle_jump', 'other_stance', 'other_weapon_action',
                         'health_or_life_change'}.issubset(reasons))

    def test_ground_readers_must_agree(self):
        values = self.fixture()
        values[1]['rows'][5]['source_motion']['m_fFlags'] = 0
        with self.assertRaises(Exception):
            assess(*values)

    def test_first_five_order_and_shortfall_refusal(self):
        rows = [dict(matrix='a', case='turn', pool=i//4, repeat=i%4+1,
                     start=i, source_ineligibility=[dict(reason='bad')] if i == 1 else [])
                for i in range(8)]
        selected, complete = first_per_case(rows, [('a', 'turn')])
        self.assertTrue(complete)
        self.assertEqual([r['start'] for r in selected], [0, 2, 3, 4, 5])
        self.assertFalse(first_per_case(rows, [('a', 'turn'), ('b', 'missing')])[1])


if __name__ == '__main__':
    unittest.main()
