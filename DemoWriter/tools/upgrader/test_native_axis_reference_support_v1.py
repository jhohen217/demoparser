import unittest
from .audit_native_axis_reference_support_v1 import matches


class SourceAxisSupportTests(unittest.TestCase):
    def setUp(self):
        self.rules=dict(relative_aim_step_bins=[.1,.35,.7,1.4,2.8,5])
        self.target=dict(yaw_rate=3.97,pitch_rate=0,direction=-138.7)

    def test_pitch_only_group_cannot_satisfy_yaw_support(self):
        self.assertFalse(matches(0,3.97,-138,self.rules,self.target))
        self.assertTrue(matches(3.4,0,-138,self.rules,self.target))

    def test_other_side_and_sector_cannot_supply_negative_backward_support(self):
        for angle in (150,-120,-135):
            self.assertFalse(matches(3.4,0,angle,self.rules,self.target))
        for angle in (-180,-135.01):
            self.assertTrue(matches(3.4,0,angle,self.rules,self.target))
        self.assertFalse(matches(2.8,0,-150,self.rules,self.target))
        self.assertFalse(matches(5.01,0,-150,self.rules,self.target))


if __name__=='__main__':unittest.main()
