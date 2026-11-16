import copy
import math
import unittest
from .readonly_pose_metrics_v1 import compact_pose, multiply, rotate


def actor():
    pose=dict(model_name='test.vmdl',bone_order_sha256='a',names=['root','wpn','hand'],
              records=[[0,0,0,1,0,0,0,1],[1,0,0,1,0,0,0,1],[0,2,0,1,0,0,0,1]])
    return dict(index=95,source_wire_handle=95,pawn_full_handle=95,
                active_weapon_wire_handle=123,active_weapon_full_handle=123,graph_fields={},
                pawn=pose,weapon=dict(pose,records=[list(pose['records'][1])]))


class PoseMetricTests(unittest.TestCase):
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
        self.assertNotIn('root_relative_max_bone_step',result)

    def test_helper_and_named_joint_diagnostics_remain_separate(self):
        before=actor();before['pawn']['names']=['pelvis','wpn','hand_R','eye_target']
        before['pawn']['records'].append([0,0,0,1,0,0,0,1])
        after=copy.deepcopy(before);after['pawn']['records'][3][2]=100
        after['pawn']['records'][2][2]=2
        result=compact_pose(after,before)
        self.assertEqual(result['root_relative_max_bone_step'],100)
        self.assertEqual(result['root_relative_max_joint_step'],2)
        self.assertEqual(result['root_relative_max_joint'],'hand_R')
