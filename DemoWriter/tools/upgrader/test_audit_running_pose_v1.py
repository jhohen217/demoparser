import unittest
from .audit_running_pose_v1 import resident_path, observed_weapon_classes, state_phases,motion_value,snapshot_label


class RunningPoseAuditTests(unittest.TestCase):
    def test_resident_paths_keep_actual_schema_indices_and_reject_ambiguity(self):
        rows=[dict(field_name='CCSPlayerPawn.WeaponServices.m_hActiveWeapon',field_path=[11,4])]
        self.assertEqual(resident_path(rows,'m_hActiveWeapon'),[11,4])
        self.assertIsNone(resident_path(rows,'m_iWeaponGameplayAnimState',optional=True))
        with self.assertRaisesRegex(ValueError,'Unique resident'):
            resident_path(rows+[dict(field_name='Other.m_hActiveWeapon',field_path=[9])],'m_hActiveWeapon')

    def test_weapon_class_is_serial_qualified_without_weapon_name_table(self):
        events=[dict(entity=7,serial=3,class_id=10,class_name='CWeaponAWP',kind='create'),
                dict(entity=7,serial=4,class_id=11,class_name='CKnife',kind='create')]
        self.assertEqual(observed_weapon_classes(events,{7|(3<<14),7|(4<<14)}),
                         {7|(3<<14):(10,'CWeaponAWP'),7|(4<<14):(11,'CKnife')})
        with self.assertRaisesRegex(ValueError,'Unique exact-generation'):
            observed_weapon_classes(events+[dict(events[0],class_id=12)],{7|(3<<14)})

    def test_state_age_resets_on_action_or_weapon_and_preserves_explicit_zero(self):
        a,b=7|(3<<14),8|(4<<14)
        active={10:a,11:a,12:a,13:b,14:b,15:a}
        states={(10,7,3):50,(11,7,3):50,(12,7,3):100,(13,8,4):0,(14,8,4):0,(15,7,3):100}
        self.assertEqual(state_phases(active,states),{10:(50,10),11:(50,10),12:(100,12),
                         13:(0,13),14:(0,13),15:(100,15)})

    def test_motion_fields_keep_types_and_reject_nonfinite_or_wrong_vectors(self):
        self.assertEqual(motion_value('m_angEyeAngles','VecXYZ([3.5, -179, 0])'),[3.5,-179,0])
        self.assertEqual(motion_value('m_fFlags','U32(65665)'),65665)
        self.assertEqual(motion_value('m_flDuckAmount','F32(0.5)'),.5)
        for name,value in [('m_angEyeAngles','VecXYZ([1,2])'),('m_angEyeAngles','VecXYZ([NaN,0,0])'),
                           ('m_flDuckAmount','F32(inf)'),('m_flDuckAmount','F32(2)'),('m_fFlags','I32(1)')]:
            with self.subTest(name=name,value=value):
                with self.assertRaises(ValueError):motion_value(name,value)

    def test_packet_gaps_carry_only_prior_state_without_relabeling_observations(self):
        packets=[2,4,6];observed=[4,5,6]
        self.assertEqual([snapshot_label(packets,t) for t in observed],[4,4,6])
        self.assertEqual(observed,[4,5,6]);self.assertIsNone(snapshot_label(packets,1))


if __name__=='__main__':unittest.main()
