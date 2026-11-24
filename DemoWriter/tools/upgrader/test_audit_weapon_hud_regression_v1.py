import unittest
from unittest.mock import patch

from ..source2_resource_id import resource_id
from .audit_weapon_hud_regression_v1 import (
    R19_REQUIRED_SEEKS, check_r19_seek_coverage, inventory_coverage, presentation_inventory, score,
)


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

    def test_correct_hud_metadata_does_not_pass_an_invisible_viewmodel(self):
        case, row = self.fixture()
        row['render_probe'].update(toggle_changed_gt8=0, repeat_changed_gt8=0)
        result = score(case, row)
        self.assertTrue(result['checks']['correct_weapon'])
        self.assertTrue(result['checks']['mesh_mask'])
        self.assertFalse(result['checks']['visible_response'])
        self.assertFalse(result['passed'])

    def test_visible_arms_cannot_hide_missing_weapon_mesh(self):
        case, row = self.fixture()
        row['hud']['selected_weapon']['mesh_mask'] = 0
        result = score(case, row)
        self.assertTrue(result['checks']['visible_response'])
        self.assertFalse(result['checks']['mesh_mask'])
        self.assertFalse(result['passed'])

    def test_r19_requires_readback_of_one_hud_weapon_skeleton_binding(self):
        case, row = self.fixture()
        weapon = row['hud']['selected_weapon']
        for count in (None, 0, 2, True, 1):
            with self.subTest(count=count):
                weapon['animation_binding'] = {'master_count': count} if count is not None else None
                result = score(case, row, require_hud_skeleton=True)
                self.assertTrue(result['checks']['visible_response'])
                self.assertEqual(result['passed'], type(count) is int and count == 1)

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

    def test_inventory_requires_every_published_item_and_model(self):
        first, _ = self.fixture()
        second = dict(first, item=first['item'] + 1)
        assets = [('CWeaponFamas', case['item'], resource_id(case['model']), 0, 1)
                  for case in (first, second)]
        choices = [dict(asset=asset, value=[0]) for asset in assets]
        mesh = dict(schema='weapon-bodygroups-upgrade.v1', discovery=True, unmatched=[], excluded_creates=[],
                    physical_creates_checked=2, choices=choices)
        self.assertEqual(inventory_coverage([first, second], mesh),
                         dict(weapon_classes=1, item_models=2, physical_creates=2))
        with self.assertRaisesRegex(ValueError, 'omits inventory'):
            inventory_coverage([first, dict(second, model='wrong.vmdl')], mesh)
        choices[0]['value'] = []
        with self.assertRaisesRegex(ValueError, 'Complete weapon creation inventory'):
            inventory_coverage([first, second], mesh)

    def test_intermediate_demo_cannot_use_final_inventory_receipt(self):
        receipt = dict(schema='weapon-presentation-upgrade.v1', native_weapon_hud_qualified=True,
                       output=dict(sha256='final', bytes=100))
        with patch('tools.upgrader.audit_weapon_hud_regression_v1.document', return_value=({}, receipt)):
            with self.assertRaisesRegex(ValueError, 'exact final demo'):
                presentation_inventory('receipt.json', dict(sha256='intermediate', bytes=100), [])

    def test_r19_requires_backward_seeks_and_accepts_extra_diagnostic_labels(self):
        with_extra = (*R19_REQUIRED_SEEKS[:7], 3130, *R19_REQUIRED_SEEKS[7:])
        check_r19_seek_coverage(dict(opening_tick=1, seek_labels=with_extra))
        with self.assertRaisesRegex(ValueError, 'backward seeks'):
            check_r19_seek_coverage(dict(opening_tick=1, seek_labels=R19_REQUIRED_SEEKS[:-2]))


if __name__ == '__main__':
    unittest.main()
