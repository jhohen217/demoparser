import json
import struct
import unittest
from pathlib import Path
from .audit_live_server_stationary_2000947_v1 import evaluate as old_evaluate
from .audit_live_server_stationary_2000947_v2 import evaluate
from .source_aim_values_v1 import f32
from .tier0_cosf_values_2000947_v1 import cosf


class NativeStationaryRegression(unittest.TestCase):
    def test_actual_native_pairs_including_three_previous_rounding_failures(self):
        path=Path(__file__).with_name('fixtures')/'stationary_turn_native_2000947_v1.json'
        fixtures=json.loads(path.read_text())['fixtures'];failed=0
        for row in fixtures:
            with self.subTest(case=row['case'],tick=row['tick']):
                for sample in(row['before'],row['after']):
                    raw=bytes.fromhex(sample['state_hex'])
                    self.assertEqual(sample['values']['aim_yaw'],struct.unpack_from('<f',raw,0xc4)[0])
                    self.assertEqual(sample['values']['body_yaw'],struct.unpack_from('<f',raw,0xd8)[0])
                result=evaluate(row['before'],row['after'])
                self.assertTrue(result['eligible']);self.assertTrue(result['exact'],result.get('errors'))
                if row['old_math_cos_mismatch']:
                    self.assertFalse(old_evaluate(row['before'],row['after'])['exact']);failed+=1
        self.assertEqual(failed,3)

    def test_both_installed_cpu_paths_agree_over_complete_discrete_curve_domain(self):
        for elapsed in range(87):
            t=f32(f32(elapsed)/47.);twice=f32(t+t);halfpi=f32(1.5707963705062866)
            angle=f32(twice*halfpi)if t<.5 else f32(f32(1.-f32(twice-1.))*halfpi)
            self.assertEqual(cosf(angle),cosf(angle,fma=True))

    def test_huge_and_nonfinite_cosine_arguments_are_refused(self):
        for value in(100000.,float('inf'),float('nan')):
            with self.assertRaises(ValueError):cosf(value)


if __name__=='__main__':unittest.main()
