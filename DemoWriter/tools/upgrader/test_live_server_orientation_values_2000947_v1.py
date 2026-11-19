import json
import math
from pathlib import Path
import struct
import unittest

from .body_orientation_values_2000947_v2 import airborne_yaw,moving_yaw


class NativeOrientationRegression(unittest.TestCase):
    def test_native_moving_fixtures_preserve_float32_output_bits(self):
        data=json.loads((Path(__file__).parent/'fixtures/live_server_moving_yaw_2000947_v2.json').read_text())
        self.assertFalse(data['builder_inputs']);self.assertEqual(len(data['fixtures']),18)
        self.assertEqual(len({row['case']for row in data['fixtures']}),6)
        for row in data['fixtures']:
            with self.subTest(case=row['case'],tick=row['after_global_tick']):
                self.assertEqual(struct.pack('<f',moving_yaw(**row['inputs'])).hex(),row['native_bits'])
                self.assertEqual(struct.pack('<f',row['native_body_yaw']).hex(),row['native_bits'])

    def test_airborne_primitive_refuses_unobserved_initialization_or_angles(self):
        for flag in(1,-1,False,None):
            with self.subTest(flag=flag),self.assertRaises(ValueError):airborne_yaw(effective_aim_yaw=20,initialization_flag=flag)
        for yaw in(math.nan,math.inf,361,True):
            with self.subTest(yaw=yaw),self.assertRaises(ValueError):airborne_yaw(effective_aim_yaw=yaw,initialization_flag=0)


if __name__=='__main__':unittest.main()
