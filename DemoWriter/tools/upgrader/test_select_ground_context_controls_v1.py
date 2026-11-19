import copy
import unittest
from .select_ground_context_controls_v1 import assess


class GroundModel:
    def __init__(self, context, unknown=None):
        self.context, self.unknown = context, unknown

    def at_packet(self, label):
        return dict(context='unqualified_history' if label == self.unknown else self.context,
                    landing_age_server_ticks=5)


class ControlSelectionTests(unittest.TestCase):
    def fixture(self):
        window = dict(case='case', repeat=0, start=100, focus_source_exclusions=[])
        motion = dict(case='case', repeat=0, rows=[dict(tick=t,
                      source_motion=dict(m_iHealth=100, m_flDuckAmount=0),
                      recorded_weapon=dict(class_name='CAK47', gameplay_state=11, active_wire_handle=123))
                      for t in range(99, 132)])
        return window, motion

    def test_correct_domain_keeps_full_scope_and_inputs(self):
        window, motion = self.fixture()
        before = copy.deepcopy((window, motion))
        row = assess(window, motion, GroundModel('landing_recovery'), 'landing_recovery')
        self.assertEqual(row['source_ineligibility'], [])
        self.assertEqual(row['focus_span'], [105, 127])
        self.assertEqual((window, motion), before)

    def test_unknown_endpoint_and_other_domain_refuse(self):
        window, motion = self.fixture()
        self.assertTrue(assess(window, motion, GroundModel('landing_recovery', 110),
                               'landing_recovery')['source_ineligibility'])
        self.assertTrue(assess(window, motion, GroundModel('settled_grounded'),
                               'landing_recovery')['source_ineligibility'])

    def test_held_handle_changes_cannot_hide_behind_same_class(self):
        window, motion = self.fixture()
        motion['rows'][11]['recorded_weapon']['active_wire_handle'] = 124
        reasons = assess(window, motion, GroundModel('settled_grounded'),
                         'settled_grounded')['source_ineligibility']
        self.assertIn('weapon_switch', [r['reason'] for r in reasons])

    def test_landing_context_alone_does_not_override_predeclared_minimum_age(self):
        window, motion = self.fixture()
        class TooEarly(GroundModel):
            def at_packet(self, label):
                return dict(context='landing_recovery', landing_age_server_ticks=3)
        reasons = assess(window, motion, TooEarly('landing_recovery'),
                         'landing_recovery')['source_ineligibility']
        self.assertIn('outside_declared_first_focus_landing_age', [r['reason'] for r in reasons])


if __name__ == '__main__':
    unittest.main()
