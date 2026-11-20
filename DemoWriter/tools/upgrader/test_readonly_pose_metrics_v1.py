import copy
import math
import unittest
from .readonly_pose_metrics_v1 import (
    GAIT_JOINTS, LabelPoseTracker, compact_pose, gait_joint_positions, multiply, rotate,
)


def actor():
    pose=dict(model_name='test.vmdl',bone_order_sha256='a',names=['root','wpn','hand'],
              records=[[0,0,0,1,0,0,0,1],[1,0,0,1,0,0,0,1],[0,2,0,1,0,0,0,1]])
    return dict(index=95,source_wire_handle=95,pawn_full_handle=95,
                active_weapon_wire_handle=123,active_weapon_full_handle=123,graph_fields={},
                pawn=pose,weapon=dict(pose,records=[list(pose['records'][1])]))


class PoseMetricTests(unittest.TestCase):
    def test_gait_joints_preserve_world_positions_and_remove_root_rotation(self):
        q = [0, 0, math.sqrt(.5), math.sqrt(.5)]
        root = [10, 20, 30]
        relative = [0, 2, 3]
        joint = [v + t for v, t in zip(rotate(q, relative), root)]
        pose = {
            'names': ['root', *GAIT_JOINTS],
            'records': [[*root, 1, *q], *[[*joint, 1, *q] for _ in GAIT_JOINTS]],
        }
        positions = gait_joint_positions(pose)
        self.assertEqual(tuple(positions), GAIT_JOINTS)
        for position in positions.values():
            self.assertEqual(position['world'], joint)
            for actual, expected in zip(position['root_relative'], relative):
                self.assertAlmostEqual(actual, expected)
        pose['names'].pop()
        with self.assertRaisesRegex(ValueError, 'ankle_R'):
            gait_joint_positions(pose)

    def test_world_translation_and_turn_do_not_create_body_seam(self):
        before=actor();after=copy.deepcopy(before);q=[0,0,math.sqrt(.5),math.sqrt(.5)]
        for role in ('pawn','weapon'):
            for row in after[role]['records']:
                row[:3]=[v+t for v,t in zip(rotate(q,row[:3]),[10,20,0])]
                row[4:8]=multiply(q,row[4:8])
        result=compact_pose(after,before)
        self.assertAlmostEqual(result['world_root_step'],math.sqrt(500))
        self.assertLess(result['root_relative_max_bone_step'],1e-12)
        self.assertLess(result['weapon_root_to_pawn_wpn_distance'],1e-12)

    def test_changed_hand_and_weapon_lifetime_are_reported(self):
        before=actor();after=copy.deepcopy(before);after['pawn']['records'][2][2]=3
        result=compact_pose(after,before)
        self.assertEqual(result['root_relative_max_bone'],'hand')
        self.assertEqual(result['root_relative_max_bone_step'],3)
        after['active_weapon_full_handle']=456
        result=compact_pose(after,before)
        self.assertFalse(result['previous_lifetime_and_models_match'])
        self.assertTrue(result['previous_pawn_lifetime_and_model_match'])
        self.assertEqual(result['root_relative_max_bone_step'],3)
        after['pawn_full_handle']=96
        self.assertNotIn('root_relative_max_bone_step',compact_pose(after,before))

    def test_helper_and_named_joint_diagnostics_remain_separate(self):
        before=actor();before['pawn']['names']=['pelvis','wpn','hand_R','eye_target']
        before['pawn']['records'].append([0,0,0,1,0,0,0,1])
        after=copy.deepcopy(before);after['pawn']['records'][3][2]=100
        after['pawn']['records'][2][2]=2
        result=compact_pose(after,before)
        self.assertEqual(result['root_relative_max_bone_step'],100)
        self.assertEqual(result['root_relative_max_joint_step'],2)
        self.assertEqual(result['root_relative_max_joint'],'hand_R')

    def test_label_boundary_uses_first_pose_not_the_last_subframe(self):
        tracker=LabelPoseTracker();a=actor();b=copy.deepcopy(a);c=copy.deepcopy(a)
        b['pawn']['records'][2][2]=1;c['pawn']['records'][2][2]=3
        self.assertIsNone(tracker.observe(a,10));self.assertIsNone(tracker.observe(b,10))
        step=tracker.observe(c,11)
        self.assertEqual(step['root_relative_max_bone_step'],3)
        self.assertEqual(step['label_delta'],1)
        self.assertEqual(tracker.observe(c,13)['label_delta'],2)
        with self.assertRaisesRegex(ValueError,'backward'):tracker.observe(c,12)
