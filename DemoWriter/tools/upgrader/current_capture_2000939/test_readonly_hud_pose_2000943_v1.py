import unittest
from unittest.mock import patch
from . import readonly_hud_pose_2000943_v1 as target
from .readonly_hud_pose_2000943_v1 import pose_difference,hud_pose_links


class HudPoseTests(unittest.TestCase):
    def pose(self,names,records,array=1):
        return dict(names=names,records=records,array=array,model_object=2,bone_order_sha256=','.join(names))

    def test_bone_names_not_instance_indices_define_correspondence(self):
        root=[0,0,0,1,0,0,0,1];hand=[1,2,3,1,0,0,0,1]
        a=self.pose(['root','hand_R'],[root,hand]);b=self.pose(['hand_R','root'],[hand,root],3)
        result=pose_difference(a,b)
        self.assertEqual(result['max_distance'],0);self.assertFalse(result['same_array'])
        self.assertFalse(result['same_bone_order']);self.assertEqual(len(result['arm_joints']),1)

    def test_shared_buffer_flag_does_not_hide_different_values(self):
        a=self.pose(['root'],[[0,0,0,1,0,0,0,1]])
        b=self.pose(['root'],[[0,0,5,1,0,0,0,-1]])
        result=pose_difference(a,b)
        self.assertTrue(result['same_array']);self.assertFalse(result['records_equal'])
        self.assertEqual(result['max_distance'],5);self.assertEqual(result['max_angle_degrees'],0)

    def test_failed_explicit_handle_does_not_fall_back_to_a_similar_inventory_model(self):
        with patch.object(target,'hud_links',side_effect=ValueError('Explicit handle generation differs')):
            with self.assertRaisesRegex(ValueError,'Explicit handle generation'):
                hud_pose_links(None,{},dict(rows=[dict(model_name='active.vmdl')]))


if __name__=='__main__':unittest.main()
