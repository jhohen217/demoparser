import math
import unittest

from .cached_joint_kinematics_v1 import forward


class CachedJointKinematicsTests(unittest.TestCase):
    def test_parent_rotation_translation_and_scale_are_composed(self):
        half=math.sqrt(.5)
        result=forward([(1.,2.,3.,2.,0.,0.,half,half),(1.,0.,0.,.5,0.,0.,0.,1.)],[-1,0])
        for actual,expected in zip(result[1][:4],(1.,4.,3.,1.)):
            self.assertAlmostEqual(actual,expected)
        self.assertEqual(result[1][4:],(0.,0.,half,half))

    def test_cycles_forward_parents_nonfinite_values_and_invalid_quaternions_refuse(self):
        valid=(0.,0.,0.,1.,0.,0.,0.,1.)
        for local,parents in (([valid],[0]),([valid],[1]),([valid],[-2]),
                              ([(math.nan,*valid[1:])],[-1]),
                              ([(*valid[:4],0.,0.,0.,0.)],[-1])):
            with self.subTest(parents=parents),self.assertRaises(ValueError):forward(local,parents)


if __name__=='__main__':unittest.main()
