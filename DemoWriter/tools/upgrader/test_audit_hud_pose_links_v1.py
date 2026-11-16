import math
import unittest
from unittest.mock import patch
from . import audit_hud_pose_links_v1 as audit
from .audit_hud_pose_links_v1 import hand_transforms,compare


class HudTransformAuditTests(unittest.TestCase):
    def test_root_space_removes_world_translation_and_rotation(self):
        identity=[0,0,0,1];quarter=[0,0,math.sqrt(.5),math.sqrt(.5)]
        a=hand_transforms(dict(names=['hand_R','hand_L'],records=[[1,0,0,1,*identity],[0,2,0,1,*identity]]),
                          dict(records=[[0,0,0,1,*identity]]))
        b=hand_transforms(dict(names=['hand_L','hand_R'],records=[[8,20,30,1,*quarter],[10,21,30,1,*quarter]]),
                          dict(records=[[10,20,30,1,*quarter]]))
        for name in a:
            for x,y in zip(a[name]['position'],b[name]['position']):self.assertAlmostEqual(x,y)
            for x,y in zip(a[name]['rotation'],b[name]['rotation']):self.assertAlmostEqual(x,y)

    def test_camera_or_resource_mismatch_is_not_a_reference(self):
        a=dict(mode=2,weapon_model='awp',arm_model='sas')
        for field,value in [('mode',3),('weapon_model','ak'),('arm_model','phoenix')]:
            with self.assertRaisesRegex(ValueError,'No genuine reference'):
                compare([dict(a,**{field:value})],[a])

    def test_restored_demo_cannot_supply_its_own_genuine_reference(self):
        with patch.object(audit.io,'document',return_value=({},dict(schema='owned-readonly-r22-poses.2000943.v1'))):
            with self.assertRaisesRegex(ValueError,'genuine current-build'):
                list(audit.rows('ignored',require_genuine=True))


if __name__=='__main__':unittest.main()
