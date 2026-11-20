import unittest

from .audit_independent_weapon_pose_2000947_v1 import ARMS, HUD_WEAPON, hud_scene_evidence


def child(kind, model, scene, parent):
    return dict(owner_identity={'rtti': {'type_name': kind}}, model_name=model, scene=scene,
                parent_scene=parent, dormant=False, render_with_viewmodels=True)


class HudSceneEvidenceTests(unittest.TestCase):
    def test_accepts_either_arm_or_held_weapon_parent(self):
        for parent, expected in ((30, 'arms'), (20, 'held_weapon')):
            with self.subTest(parent=parent):
                scene = dict(two_pass_equal=True, active_weapon_full_handle=5,
                             pawn_children=[child(ARMS, 'agent', 30, 10),
                                            child(HUD_WEAPON, 'awp', 31, parent),
                                            child(HUD_WEAPON, 'knife', 41, 30)])
                actor = dict(active_weapon_full_handle=5, pawn={'scene': 10},
                             weapon={'scene': 20, 'model_name': 'awp'})
                evidence = hud_scene_evidence(dict(scene_metadata=[scene], scene_errors=[]), actor)
                self.assertEqual(evidence['arm_scenes'], 1)
                self.assertEqual(evidence['matching_proxies'],
                                 [dict(parent=expected, dormant=False, render_with_viewmodels=True)])

    def test_refuses_scene_for_another_active_weapon(self):
        scene = dict(two_pass_equal=True, active_weapon_full_handle=6, pawn_children=[])
        with self.assertRaisesRegex(ValueError, 'Paired body and held-weapon scene'):
            hud_scene_evidence(dict(scene_metadata=[scene], scene_errors=[]),
                               {'active_weapon_full_handle': 5})
