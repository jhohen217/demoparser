import unittest

from .derive_nuke_class_model_baseline_routes_v1 import route_models


class NukeClassModelRouteTests(unittest.TestCase):
    def test_routes_by_typed_class_field_even_when_schema_ids_and_paths_shift(self):
        source = dict(key='189', class_name='CWeaponAWP', field='CWeaponAWP.CBodyComponentBaseAnimGraph.m_hModel',
                      id=102, path=[4, 16])
        candidate = dict(source, key='178', id=101, path=[4, 19])
        unused = dict(candidate, class_name='CKnife', id=0)
        existing = dict(candidate, id=103)
        installed = {102: {'weapons/awp.vmdl_c'}, 103: {'weapons/other_variant.vmdl_c'}}
        self.assertEqual(route_models([source], [candidate, unused, existing], installed),
                         [dict(class_name='CWeaponAWP', old=101, source=102, installed_model='weapons/awp.vmdl_c',
                               converted_baseline_key='178', source_baseline_key='189',
                               before_path=[4, 19], source_path=[4, 16])])

    def test_missing_original_resource_does_not_invent_model(self):
        source = dict(key='189', class_name='CWeaponAWP', field='CWeaponAWP.Model.m_hModel', id=102, path=[4, 16])
        with self.assertRaisesRegex(ValueError, 'absent or ambiguous'):
            route_models([source], [dict(source, id=101)], {})
