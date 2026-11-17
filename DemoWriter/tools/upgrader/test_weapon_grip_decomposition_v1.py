import copy
import math
import unittest

from .weapon_grip_decomposition_v1 import transforms, compare
from .readonly_pose_metrics_v1 import rotate, multiply, angle


def fixtures():
    q=[0,0,math.sqrt(.5),math.sqrt(.5)]
    pawn=dict(model_name='body',bone_count=3,names=['root','hand_R','wpn'],parents=[-1,0,1],bone_order_sha256='body-order',
              records=[[0,0,0,1,0,0,0,1],[1,0,0,1,*q],[2,0,0,1,*q]])
    weapon=dict(model_name='weapon',bone_count=1,names=['root'],parents=[-1],bone_order_sha256='weapon-order',records=[[3,2,0,1,*q]])
    return pawn,weapon


class GripDecompositionTests(unittest.TestCase):
    def test_analytical_rotated_hand_frame(self):
        body,weapon=fixtures();t=transforms(body,weapon)
        for name,expected in [('hand_to_attachment',[0,-1,0]),('attachment_to_weapon',[2,-1,0]),('hand_to_weapon',[2,-2,0])]:
            for actual,want in zip(t[name]['position'],expected):self.assertAlmostEqual(actual,want)
            self.assertAlmostEqual(angle(t[name]['quaternion'],[0,0,0,1]),0)

    def test_common_world_rotation_and_translation_do_not_change_grip(self):
        body,weapon=fixtures();b,w=copy.deepcopy((body,weapon));q=[0,0,math.sin(.37),math.cos(.37)]
        for pose in (b,w):
            for r in pose['records']:
                r[:3]=[x+y for x,y in zip(rotate(q,r[:3]),[100,-200,30])]
                r[4:8]=multiply(q,r[4:8])
        for row in compare(body,weapon,b,w).values():
            self.assertLess(row['position_error'],1e-12)
            self.assertLess(row['angle_error_degrees'],.00001)

    def test_weapon_only_error_is_not_attributed_to_hand_attachment(self):
        body,weapon=fixtures();changed=copy.deepcopy(weapon);changed['records'][0][0]+=1
        rows=compare(body,weapon,body,changed)
        self.assertEqual(rows['hand_to_attachment']['position_error'],0)
        self.assertAlmostEqual(rows['attachment_to_weapon']['position_error'],1)
        self.assertAlmostEqual(rows['hand_to_weapon']['position_error'],1)

    def test_rejects_missing_physical_bone_invalid_transform_and_different_rig(self):
        for failure in ('missing','duplicate','nonfinite','zero_quaternion','rig'):
            b,w=fixtures();changed=copy.deepcopy(b)
            if failure=='missing':changed['names'][1]='ag1_hand_r'
            elif failure=='duplicate':changed['names'][0]='hand_R'
            elif failure=='nonfinite':changed['records'][1][0]=math.nan
            elif failure=='zero_quaternion':changed['records'][1][4:8]=[0,0,0,0]
            else:changed['bone_order_sha256']='different'
            with self.subTest(failure=failure),self.assertRaises(ValueError):compare(b,w,changed,w)


if __name__=='__main__':unittest.main()
