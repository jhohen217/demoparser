import unittest

from .readonly_hud_pose_2000947_v1 import LINKS, select_hud_model


class HudModelSelectionTests(unittest.TestCase):
    def model(self, handle, model, role='hud_weapon'):
        return dict(model_name=model, owner_identity=dict(full_handle=handle,
                    rtti=dict(type_name=LINKS[role][3])))

    def test_explicit_handle_disambiguates_duplicate_weapon_models(self):
        first, second = self.model(100, 'awp'), self.model(101, 'awp')
        selected, evidence = select_hud_model([first, second], 'hud_weapon', 101, 'awp')
        self.assertEqual(selected, second)
        self.assertEqual(evidence['selection'], 'explicit')

    def test_unset_handle_retains_an_unambiguous_typed_scene(self):
        arms = self.model(100, 'arms', 'hud_arms')
        gun = self.model(101, 'awp')
        selected, evidence = select_hud_model([gun, arms], 'hud_arms', 0xffffffff, None)
        self.assertEqual(selected, arms)
        self.assertEqual(evidence['status'], 'unset')
        self.assertEqual(evidence['selection'], 'unique_typed_scene')

    def test_different_weapon_retains_conflict_even_with_expected_model(self):
        wrong, expected = self.model(100, 'ak47'), self.model(101, 'awp')
        selected, evidence = select_hud_model([wrong, expected], 'hud_weapon', 100, 'awp')
        self.assertEqual(selected, expected)
        self.assertEqual(evidence['status'], 'different_model')
        self.assertEqual(evidence['full_handle'], 100)

    def test_other_generation_with_two_matching_models_leaves_pose_unselected(self):
        models = [self.model(100, 'awp'), self.model(101, 'awp')]
        selected, evidence = select_hud_model(models, 'hud_weapon', 0x8000+100, 'awp')
        self.assertIsNone(selected)
        self.assertEqual(evidence['status'], 'outside_selected_scene_tree')
        self.assertEqual(evidence['matching_scene_count'], 2)
