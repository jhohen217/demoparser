import unittest

from .audit_chase_grip_variants_v1 import ENABLED_WORLD_FLAGS, sample_grip


def phase(label, *, handle, frame=1, stamp=0, time=0, enabled=(1, 1)):
    def component(value):
        return dict(present=True, flags=dict(ENABLED_WORLD_FLAGS, m_bEnableRendering=value))
    return dict(held=handle, item=7 if handle==12 else 59, label=label, frame=frame,
                state=11, clock_time=time, stamp=stamp, predictable=False,
                pose=dict(pawn_root=[0,0,0], world_grip_distance=1., world_grip_angle=2.),
                resident=dict(pawn_predictable=False, pawn_render=component(enabled[0]),
                              weapon_render=component(enabled[1])))


class ChaseGripComparisonTests(unittest.TestCase):
    def test_preview_label_keeps_negative_weapon_age(self):
        rows = [phase(8, handle=6), phase(9, handle=12, frame=2, stamp=1, time=63/64),
                phase(10, handle=12, frame=3, stamp=1, time=1),
                phase(19, handle=6, frame=4, stamp=73/64, time=73/64)]
        timeline, groups = sample_grip(rows, forward=10, knife=6, rifle=12)
        self.assertEqual(timeline['first_rifle_offset'], -1)
        self.assertEqual(groups['ak_draw', -4]['samples'], 1)
        self.assertEqual(groups['ak_draw', 0]['samples'], 1)
        self.assertEqual(groups['knife_return', 0]['samples'], 1)

    def test_disabled_component_stays_visible_in_evidence_for_its_role(self):
        rows = [phase(9, handle=6), phase(10, handle=12, frame=2, enabled=(0, 1)),
                phase(19, handle=6, frame=3)]
        _, groups = sample_grip(rows, forward=10, knife=6, rifle=12)
        self.assertEqual(groups['ak_draw', 0]['render_components_ready'], {'pawn': False, 'weapon': True})

    def test_nonquarter_age_cannot_enter_the_phase_comparison(self):
        rows = [phase(9, handle=6), phase(10, handle=12, time=.004), phase(19, handle=6)]
        with self.assertRaisesRegex(ValueError, 'Exact quarter-tick'):
            sample_grip(rows, forward=10, knife=6, rifle=12)


if __name__ == '__main__':
    unittest.main()
