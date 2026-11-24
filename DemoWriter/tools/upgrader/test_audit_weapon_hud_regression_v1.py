import unittest

from .audit_weapon_hud_regression_v1 import score


class WeaponHudRegressionTests(unittest.TestCase):
    def fixture(self):
        case = dict(label=33336, pawn_wire=8602551, weapon_wire=16630474, item=10, mesh_mask=1,
                    model='weapons/models/famas/weapon_rif_famas.vmdl')
        weapon = dict(ready=True, parent_role='hud_arms', model=case['model'], mesh_mask=1)
        row = dict(item=case['item'], barrier=dict(destination=case['label'], stable_paused_label=True),
                   followed=dict(witness=dict(mode=2, target_wire_handle=case['pawn_wire'])),
                   hud=dict(pawn_wire=case['pawn_wire'], active_weapon=case['weapon_wire'],
                            world_weapon=case['model'], arms=dict(ready=True),
                            selected_weapon=weapon, weapons=[weapon]),
                   render_probe=dict(tick=case['label'], frames_saved=0, measured_in_memory=3,
                                     viewmodel_control_restored=True, toggle_changed_gt8=18000,
                                     repeat_changed_gt8=5))
        return case, row

    def test_nonzero_exact_mesh_and_generation_pass(self):
        self.assertTrue(score(*self.fixture())['passed'])

    def test_visible_arms_cannot_hide_missing_weapon_mesh(self):
        case, row = self.fixture()
        row['hud']['selected_weapon']['mesh_mask'] = 0
        result = score(case, row)
        self.assertTrue(result['checks']['visible_response'])
        self.assertFalse(result['checks']['mesh_mask'])
        self.assertFalse(result['passed'])

    def test_fixed_viewport_threshold_catches_an_arms_only_response(self):
        case, row = self.fixture()
        case['min_toggle_pixels'] = 45000
        result = score(case, row)
        self.assertTrue(result['checks']['mesh_mask'])
        self.assertFalse(result['checks']['visible_response'])
        row['render_probe']['toggle_changed_gt8'] = 45000
        self.assertTrue(score(case, row)['passed'])

    def test_wrong_nonzero_variant_or_held_generation_fails(self):
        case, row = self.fixture()
        row['hud']['selected_weapon']['mesh_mask'] = 2
        row['hud']['active_weapon'] += 1
        checks = score(case, row)['checks']
        self.assertFalse(checks['mesh_mask'])
        self.assertFalse(checks['held_generation'])

    def test_second_ready_weapon_scene_fails_even_with_correct_selected_mesh(self):
        case, row = self.fixture()
        row['hud']['weapons'].append(dict(row['hud']['selected_weapon'], model='unexpected.vmdl'))
        result = score(case, row)
        self.assertTrue(result['checks']['mesh_mask'])
        self.assertFalse(result['checks']['correct_weapon'])
        self.assertFalse(result['passed'])

    def test_expected_subclass_must_match_even_when_model_and_item_match(self):
        case, row = self.fixture()
        case['subclass'] = 4269888884
        self.assertFalse(score(case, row)['checks']['subclass'])
        row['weapon_fields'] = {'m_nSubclassID': 4269888884}
        self.assertTrue(score(case, row)['passed'])


if __name__ == '__main__':
    unittest.main()
