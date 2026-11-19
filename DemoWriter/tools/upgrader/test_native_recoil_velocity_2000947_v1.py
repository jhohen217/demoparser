"""Actual nonzero-velocity client samples, independent of the generator."""
import hashlib
import json
from pathlib import Path
import struct
import unittest

from .recoil_cache_values_2000947_v1 import cache_values


class NativeRecoilVelocityTests(unittest.TestCase):
    def test_two_complete_observed_velocity_caches_are_bit_exact(self):
        path = Path(__file__).parents[2]/'reports/current-native-pose-2000946-20261118/RECOIL_NONZERO_VELOCITY_NATIVE_FIXTURES_2000947.json'
        raw = path.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest().upper(),
                         '044CC8DCBA5F86D17D3F5D4DE977063C90E4B64DD59BC61D878B67FC05962F70')
        rows = json.loads(raw)['rows']
        self.assertEqual([row['count'] for row in rows], [129,40])
        self.assertEqual(len({tuple(row['base_velocity']) for row in rows}), 2)
        for row in rows:
            self.assertTrue(any(row['base_velocity']))
            native = bytes.fromhex(row['samples_hex'])
            self.assertEqual(len(native), row['count']*12)
            self.assertEqual(hashlib.sha256(native).hexdigest().upper(),row['samples_sha256'])
            built = cache_values(row['base_angle'],row['base_velocity'],row['count'])
            self.assertEqual(b''.join(struct.pack('<3f',*value) for value in built),native)


if __name__ == '__main__':
    unittest.main()
