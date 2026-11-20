"""Keep a source weapon transition from silently passing a shortened pose screen."""

import unittest

from .score_relaxed_phase_batch_v1 import score_window


class RelaxedPhaseBatchScoreTests(unittest.TestCase):
    def test_first_restored_sample_does_not_qualify_short_held_tail(self):
        def rows(switch):
            return {t:dict(pawn_model='pawn',weapon_model='rifle',bone_order_sha256='model',
                           pawn_root=[0,0,0],weapon_root_to_pawn_wpn_distance=0,
                           weapon_root_to_pawn_wpn_angle_degrees=0,
                           label_boundary=dict(root_relative_max_joint_step=switch if t in (100,101) else 1,
                                               root_relative_max_bone_step=1))
                    for t in range(91,112)}

        observed = score_window(dict(first=100,stop=110),rows(20),rows(2))
        self.assertTrue(observed['checks']['switch'])
        self.assertEqual(observed['phases']['release']['last'],111)
        self.assertFalse(observed['full_held_release_observed'])
        self.assertFalse(observed['checks']['rejoin_peak'])
        self.assertFalse(observed['checks']['after_rejoin'])
        self.assertFalse(observed['passes_paired_screen'])
