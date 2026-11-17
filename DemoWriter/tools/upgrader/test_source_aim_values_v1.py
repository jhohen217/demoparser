import math
import unittest
from .source_aim_values_v1 import source_angles,angle_raw16,Blend,StandingC4AKDraw


class SourceAimTests(unittest.TestCase):
    def test_original_relative_yaw_and_pitch_are_distinct_axes(self):
        r=source_angles([.09681702,-37.642242,0],[0,-47.999954,0])
        self.assertEqual((r['member74_raw16'],r['member78_raw16']),(36539,32803))
        self.assertAlmostEqual(r['yaw'],10.357712,places=5)
        r=source_angles([.09681702,-37.642242,0],[0,-37.642242,0])
        self.assertEqual((r['member74_raw16'],r['member78_raw16']),(32768,32803))

    def test_quantization_wrap_and_clamp(self):
        self.assertEqual([angle_raw16(v)for v in(-90,0,90)],[0,32768,65535])
        self.assertEqual(source_angles([0,-179,0],[0,179,0])['yaw'],2)
        self.assertEqual(source_angles([180,170,0],[0,0,0])['pitch'],-89)
        self.assertEqual(source_angles([0,170,0],[0,0,0])['yaw'],89)
        for bad in(float('nan'),float('inf'),91):
            with self.assertRaises(ValueError):angle_raw16(bad)
        with self.assertRaises(ValueError):source_angles([0,0,0],[1,0,0])

    def test_observed_current_draw_transition_and_reversal(self):
        b=StandingC4AKDraw(hand_ik_seconds=.30000001192092896,action_seconds=.4000000059604645,
            transition_seconds=.30000001192092896,disable_until=.30000001192092896,
            action_ending_at=.4333333373069763,recovery_seconds=.3499999940395355)
        rows=[b.step(1/64)for _ in range(64)]
        # Directly recorded current-client golden values, including reversal.
        self.assertEqual([rows[i]['member80.raw8']for i in(0,1,2,5,10,15,18,19,20,24,25,26,27,33,63)],
                         [242,228,215,175,109,43,3,16,29,82,96,109,122,202,255])
        self.assertEqual([rows[i]['member84.raw8']for i in(0,1,2,5,10,15,18,19,20,24,25,26,27,30,33,63)],
                         [1,3,7,28,94,183,221,231,239,255,255,255,254,243,217,0])
        self.assertEqual([rows[i]['member90.raw8']for i in(0,1,18,19,20,26,33,63)],
                         [13,27,252,255,242,162,69,0])
        self.assertEqual([rows[i]['member8c.raw8']for i in(0,26,27,30,33,63)],[0,0,11,46,80,255])
        self.assertEqual((rows[18]['member95.raw3'],rows[18]['member96.raw5']),(5,9))
        self.assertEqual((rows[19]['member95.raw3'],rows[19]['member96.raw5']),(3,15))
        self.assertEqual([rows[i]['member94.raw1']for i in(0,18,19,33,63)],[0,0,1,1,0])

    def test_linear_reversal_preserves_progress_and_target(self):
        b=Blend(.3,True)
        a=b.update(.1,False);c=b.update(0,True)
        self.assertAlmostEqual(a,c,places=6)
        self.assertAlmostEqual(b.update(.1,True),1,places=6)
        with self.assertRaises(ValueError):b.update(float('nan'),True)
        with self.assertRaises(ValueError):b.update(.1,1)


if __name__=='__main__':unittest.main()
