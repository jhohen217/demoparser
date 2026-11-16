import copy
import unittest
from unittest.mock import patch
from . import audit_native_weapon_schedule_2000943_v1 as target


class NativeWeaponScheduleAuditTests(unittest.TestCase):
    def setUp(self):
        point=dict(pawn=95,pawn_wire_handle=100,tick=80,handle=200,player='p',weapon_class='CAK47',
                   subclass=300,source_snapshot=dict(m_iHealth=64))
        actor=dict(index=95,source_wire_handle=100,active_weapon_wire_handle=200,active_weapon_full_handle=400,
                   pawn_full_handle=500,health=64,native_weapon_identity=dict(two_pass_equal=True,weapon_full_handle=400,
                   values=dict(m_nSubclassID=300,m_iItemDefinitionIndex=7,item_initialized=True,attributes_initialized=True)),
                   pawn=dict(model_name='agents/models/sas.vmdl'),weapon=dict(model_name='weapons/models/ak.vmdl'))
        poses=dict(pawn=dict(model_name='agents/models/sas.vmdl',bone_count=86),
                   hud_arms=dict(model_name='agents/models/sas.vmdl'),hud_weapon=dict(model_name='weapons/models/ak.vmdl',bone_count=7))
        clock=dict(pointer=1,frame_candidate=2,tick_candidate=3)
        value=dict(poses=poses,two_pass_equal=True,before_clock=clock,after_clock=clock,hud_weapon_parent_role='weapon',
                   selection={},hud_handle_links=dict(raw_handles=[],errors=[]),hud_weapon_candidates=1)
        sample=dict(source_weapon_probe=point,requested_observer_mode=2,requested_tick=80,actual_paused_console_label=80,
                    console_label_stable=True,owner_inventory_two_pass_equal=True,observer_target_bracketed=True,
                    actors=[actor],errors=[],observer_target=dict(mode=2,target_full_handle=500),
                    observer_target_after=dict(mode=2,target_full_handle=500),hud_pose_links=value)
        second=copy.deepcopy(sample);second['requested_observer_mode']=3
        second['observer_target']['mode']=second['observer_target_after']['mode']=3
        self.report=dict(state='observations_collected',failures=[],owned_process_closed=True,process_exit_code=0,
            alias_removed=True,source_unchanged=True,runtime_unchanged=True,scheduled_weapon_probes=[point],
            requested_observer_modes=[2,3],exact_seek=True,paired_owner_inventory=True,hud_pose_links=True,samples=[sample,second])
        p=patch.object(target,'item_models',return_value=dict(items=[dict(item_def_index=7,model='weapons/models/ak.vmdl')]))
        p.start();self.addCleanup(p.stop)

    def test_world_proxy_resource_match_remains_a_presentation_gap(self):
        r=target.audit(self.report)
        self.assertEqual(r['item_subclass_and_model_mismatches'],0)
        self.assertEqual(len(r['in_eye_proxy_outside_arm_tree']),1)
        self.assertFalse(r['conversion_qualified'])

    def test_missing_camera_sample_and_wrong_hud_resource_refuse(self):
        report=copy.deepcopy(self.report);report['samples'].pop()
        with self.assertRaisesRegex(ValueError,'coverage is incomplete'):target.audit(report)
        self.report['samples'][0]['hud_pose_links']['poses']['hud_weapon']['model_name']='weapons/models/wrong.vmdl'
        with self.assertRaisesRegex(ValueError,'installed weapon resources differ'):target.audit(self.report)


if __name__=='__main__':unittest.main()
