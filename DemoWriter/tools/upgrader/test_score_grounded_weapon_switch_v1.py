"""Keep loss of the weapon-switch label visible in the paired verdict."""

import unittest

from .score_grounded_weapon_switch_v1 import score


def sample(tick, entry_peak):
    model = 'ak' if tick < 25 else 'awp'
    return dict(
        pawn_root=[tick, 0, 0], pawn_model='pawn', weapon_model=model, bone_order_sha256='rig',
        gait_joint_positions={}, weapon_root_to_pawn_wpn_distance=.5,
        weapon_root_to_pawn_wpn_angle_degrees=0, graph_fields={},
        label_boundary={'root_relative_max_joint_step': entry_peak if tick == 15 else 1},
    )


class GroundedWeaponSwitchScreen(unittest.TestCase):
    def setUp(self):
        self.plan = {'first': 15, 'stop': 35, 'weapon_switch': {'tick': 25}, 'point': {'start': 9, 'end': 42}}
        self.before = {tick: sample(tick, 8) for tick in range(11, 43)}
        self.after = {tick: sample(tick, 2) for tick in range(11, 43)}

    def test_accepts_same_weapon_transition_with_full_coverage(self):
        observed = score(self.plan, self.before, self.after)
        self.assertTrue(observed['passes_paired_screen'])
        self.assertEqual(observed['stages']['weapon_switch']['observed'], [24, 25, 26, 27])

    def test_shared_missing_switch_label_still_fails_coverage(self):
        self.before.pop(25)
        self.after.pop(25)
        observed = score(self.plan, self.before, self.after)
        self.assertFalse(observed['checks']['full_coverage'])
        self.assertFalse(observed['passes_paired_screen'])
        self.assertEqual(observed['stages']['weapon_switch']['missing'], [25])

    def test_changed_weapon_model_is_rejected(self):
        self.after[25]['weapon_model'] = 'knife'
        with self.assertRaisesRegex(ValueError, 'weapon model or rig changed'):
            score(self.plan, self.before, self.after)
