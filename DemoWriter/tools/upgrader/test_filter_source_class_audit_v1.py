import unittest
from .filter_source_class_audit_v1 import select_source_class


class SourceClassDomainTests(unittest.TestCase):
    def fixture(self):
        return dict(observed_weapon_classes=[dict(wire_handle=1,class_name='CKnife'),dict(wire_handle=2,class_name='CWeaponGlock')],
            rows=[dict(source_active_weapon_wire_handle=1,source_active_weapon_matches=True,pose_error=999),
                  dict(source_active_weapon_wire_handle=2,source_active_weapon_matches=False,pose_error=0)])

    def test_class_domain_is_independent_of_pose_error_and_retains_all_target_rows(self):
        audit=self.fixture();selected,excluded=select_source_class(audit,'CKnife')
        self.assertEqual(selected,[audit['rows'][0]])
        self.assertEqual(selected[0]['pose_error'],999);self.assertEqual(excluded,{'CWeaponGlock':1})

    def test_a_target_class_identity_mismatch_is_not_filtered_away(self):
        audit=self.fixture();audit['rows'][0]['source_active_weapon_matches']=False
        with self.assertRaisesRegex(ValueError,'Every retained'):select_source_class(audit,'CKnife')

    def test_unknown_source_class_binding_cannot_be_silently_excluded(self):
        audit=self.fixture();audit['rows'][1]['source_active_weapon_wire_handle']=3
        with self.assertRaisesRegex(ValueError,'no exact class'):select_source_class(audit,'CKnife')


if __name__=='__main__':unittest.main()
