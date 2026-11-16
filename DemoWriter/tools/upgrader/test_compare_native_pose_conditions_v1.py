import copy
import unittest
from .compare_native_pose_conditions_v1 import actor_difference,effect,indexed


class PoseConditionComparisonTests(unittest.TestCase):
    def actor(self):
        def pose(names,points):return dict(bone_order_sha256='same',model_name='model',names=names,
            records=[[*p,1.,0.,0.,0.,1.] for p in points])
        return dict(pawn=pose(['pelvis','hand_L'],[[0,0,0],[0,1,0]]),
                    weapon=pose(['root','muzzle'],[[0,1,0],[0,3,0]]))

    def test_weapon_attachment_shift_is_measured_in_pawn_frame(self):
        a=self.actor();b=copy.deepcopy(a)
        for row in b['weapon']['records']:row[0]+=2
        self.assertEqual(actor_difference(a,b,'weapon')['joint_maximum_position'],2)

    def test_shared_world_translation_is_separate_from_pose_shape(self):
        a=self.actor();b=copy.deepcopy(a)
        for role in b:
            for row in b[role]['records']:row[0]+=5
        result=actor_difference(a,b,'weapon')
        self.assertEqual(result['joint_maximum_position'],0)
        self.assertEqual(result['world_root_distance'],5)

    def test_high_repeat_noise_is_inconclusive_not_a_relaxed_pass(self):
        t=dict(repeat_noise_position_ceiling=.05,repeat_noise_angle_ceiling=.25,
               position_floor_units=.01,rotation_floor_degrees=.05,repeat_noise_multiplier=3)
        noise=dict(joint_maximum_position=.1,joint_maximum_angle=0,world_root_distance=0)
        change=dict(joint_maximum_position=.2,joint_maximum_angle=0)
        self.assertEqual(effect(noise,change,t)['classification'],'inconclusive_repeat_noise')
        noise['joint_maximum_position']=.001
        self.assertEqual(effect(noise,change,t)['classification'],'difference_detected')

    def test_wrong_camera_target_is_rejected_even_with_exact_tick_and_mode(self):
        actor=dict(source_wire_handle=143,pawn_full_handle=287,native_weapon_state=dict(two_pass_equal=True))
        target=dict(mode=3,target_wire_handle=143,target_full_handle=287)
        sample=dict(requested_observer_mode=3,requested_tick=145,console_label_stable=True,
                    actual_paused_console_label=145,demo_player_before=dict(normalized_tick_readonly_candidate=145),
                    demo_player_after=dict(normalized_tick_readonly_candidate=145),actors=[actor],errors=[],
                    observer_target=target,observer_target_after=dict(target),observer_target_bracketed=True)
        self.assertEqual(list(indexed(dict(samples=[sample,sample]))),[(3,145,0),(3,145,1)])
        sample['observer_target_after']['target_wire_handle']=144
        with self.assertRaisesRegex(ValueError,'pawn generation'):indexed(dict(samples=[sample]))
        sample['observer_target_after']=dict(target);sample['demo_player_after']['normalized_tick_readonly_candidate']=146
        with self.assertRaisesRegex(ValueError,'Exact console'):indexed(dict(samples=[sample]))


if __name__=='__main__':unittest.main()
