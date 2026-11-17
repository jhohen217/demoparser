import copy
import math
import unittest
from .native_pose_repeatability_v1 import compare
from .readonly_pose_metrics_v1 import rotate,multiply


def report():
    def pose(model):
        return dict(model_name=model,names=['root','hand_R'],parents=[-1,0],bone_order_sha256=model,bone_count=2,
                    records=[[0,0,0,1,0,0,0,1],[1,0,0,1,0,0,0,1]])
    samples=[]
    for mode in(2,3):
        actor=dict(index=42,source_wire_handle=42,pawn_full_handle=42,active_weapon_wire_handle=77,active_weapon_full_handle=77,health=100,
            two_pass_equal=True,native_weapon_state=dict(two_pass_equal=True,weapon_full_handle=77,values=dict(state=50)),
            native_weapon_identity=dict(two_pass_equal=True,weapon_full_handle=77,values=dict(item=7)),pawn=pose('pawn'),weapon=pose('weapon'),
            raw_clock=dict(tick_candidate=10,time_candidate=.15,frame_candidate=123))
        witness=dict(mode=mode,target_wire_handle=42,target_full_handle=42)
        samples.append(dict(requested_tick=10,actual_paused_console_label=10,requested_observer_mode=mode,console_label_stable=True,
            observer_target_bracketed=True,errors=[],scene_errors=[],actors=[actor],observer_target=witness,observer_target_after=dict(witness),
            owner_inventory_two_pass_equal=True,hud_pose_links=dict(two_pass_equal=True,poses=dict(hud_arms=pose('arms'),hud_weapon=pose('weapon')))))
    return dict(state='observations_collected',failures=[],owned_process_closed=True,process_exit_code=0,source_unchanged=True,runtime_unchanged=True,
        alias_removed=True,demo='candidate',producer='capture',reader='reader',runtime='runtime',fast_mode=True,exact_seek=True,
        requested_observer_modes=[2,3],paused_settle_seconds=0,seek_timescale=1,samples=samples)


class PoseRepeatabilityTests(unittest.TestCase):
    def test_same_pose_and_common_world_motion_do_not_create_a_grip_error(self):
        a=report();b=copy.deepcopy(a);q=[0,0,math.sqrt(.5),math.sqrt(.5)]
        for sample in b['samples']:
            poses=[sample['actors'][0][k]for k in('pawn','weapon')]+list(sample['hud_pose_links']['poses'].values())
            for pose in poses:
                for r in pose['records']:
                    r[:3]=[x+t for x,t in zip(rotate(q,r[:3]),[50,100,10])];r[4:8]=multiply(q,r[4:8])
        result=compare(a,b)
        self.assertTrue(result['repeatable_within_limits']);self.assertFalse(result['native_pose_qualified'])

    def test_a_rotated_world_weapon_fails_the_chase_grip_repeat(self):
        a=report();b=copy.deepcopy(a);q=[0,0,math.sqrt(.5),math.sqrt(.5)]
        for r in b['samples'][1]['actors'][0]['weapon']['records']:
            r[:3]=rotate(q,r[:3]);r[4:8]=multiply(q,r[4:8])
        result=compare(a,b)
        self.assertFalse(result['repeatable_within_limits'])
        self.assertAlmostEqual(result['maximum_world_weapon_angle'],90)

    def test_hidden_chase_hud_cache_is_diagnostic_and_in_eye_hands_are_required(self):
        a=report();b=copy.deepcopy(a)
        b['samples'][1]['hud_pose_links']['poses']['hud_arms']['records'][1][2]=1000
        result=compare(a,b);self.assertTrue(result['repeatable_within_limits'])
        self.assertEqual(len(result['rows']),8)
        b['samples'][0]['hud_pose_links']['poses']['hud_arms']['records'][1][2]=1
        self.assertFalse(compare(a,b)['repeatable_within_limits'])

    def test_different_inputs_settings_or_rigs_cannot_count_as_repeatability(self):
        for key,value in(('demo','other'),('observer_preroll_ticks',8),('fixed_frame_time',1/64)):
            a=report();b=copy.deepcopy(a);b[key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):compare(a,b)
        a=report();b=copy.deepcopy(a);b['samples'][0]['actors'][0]['weapon']['bone_order_sha256']='other'
        with self.assertRaisesRegex(ValueError,'rig/model'):compare(a,b)

    def test_wrong_camera_generation_or_missing_point_is_rejected(self):
        for change in('camera','generation','schedule'):
            a=report();b=copy.deepcopy(a)
            if change=='camera':b['samples'][0]['observer_target_after']['mode']=3
            elif change=='generation':b['samples'][0]['actors'][0]['native_weapon_identity']['weapon_full_handle']=88
            else:b['samples'].pop()
            with self.subTest(change=change),self.assertRaises(ValueError):compare(a,b)

    def test_nonfinite_pose_and_unrestored_control_are_not_accepted(self):
        a=report();b=copy.deepcopy(a);b['samples'][0]['actors'][0]['weapon']['records'][0][0]=float('nan')
        with self.assertRaisesRegex(ValueError,'Finite'):compare(a,b)
        a=report();b=copy.deepcopy(a)
        for d in(a,b):d.update(fixed_frame_time=1/64,frame_time_controls_restored=False)
        with self.assertRaisesRegex(ValueError,'restored'):compare(a,b)


if __name__=='__main__':unittest.main()
