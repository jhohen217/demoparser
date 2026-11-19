import hashlib
import json
from pathlib import Path
import struct
import unittest

from .recoil_cache_values_2000947_v1 import cache_values
from .current_capture_2000939.readonly_recoil_cache_2000947_v1 import cache_layout


class RecoilCacheTests(unittest.TestCase):
    def test_two_complete_actual_native_caches_reproduce_bit_exactly(self):
        path = Path(__file__).parents[2]/'reports/current-native-pose-2000946-20261118/RECOIL_CACHE_NATIVE_FIXTURES_2000947.json'
        raw = path.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest().upper(),
                         'F59CDE4CC29B3C2AECCC85B6D6C77528CD7E506E0658395870C122C7A8873CC2')
        fixtures = json.loads(raw)['rows']
        self.assertEqual(len(fixtures), 2)
        for fixture in fixtures:
            observed = [run['value'] for run in fixture['runs'] for _ in range(run['count'])]
            packed = b''.join(struct.pack('<3f', *v) for v in observed)
            self.assertEqual(len(observed), fixture['count'])
            self.assertEqual(hashlib.sha256(packed).hexdigest().upper(), fixture['sample_sha256'])
            built = cache_values(fixture['base_angle'], fixture['base_velocity'], fixture['count'])
            self.assertEqual(b''.join(struct.pack('<3f', *v) for v in built), packed)

    def test_zero_state_and_immutable_inputs(self):
        angle, velocity = [0., 0., 0.], [0., 0., 0.]
        self.assertEqual(cache_values(angle, velocity, 129), [[0., 0., 0.]]*129)
        self.assertEqual(angle, [0., 0., 0.])
        self.assertEqual(velocity, [0., 0., 0.])

    def test_velocity_enters_after_initial_sample_and_keeps_signed_axes(self):
        result = cache_values([0., 0., 0.], [10., -20., 0.], 4)
        self.assertEqual(result[0], [0., 0., 0.])
        self.assertTrue(all(v[0] > 0 and v[1] < 0 and v[2] == 0 for v in result[1:]))
        self.assertLess(abs(result[1][0]*2+result[1][1]), 1e-7)

    def test_small_impulse_decays_to_zero_without_sign_flip(self):
        result = cache_values([.1, -.1, 0.], [0., 0., 0.], 10)
        self.assertEqual(result[1:], [[0., 0., 0.]]*9)

    def test_unknown_invalid_or_unbounded_inputs_refused(self):
        for angle, velocity, count in [(None, [0, 0, 0], 2), ([0, 0], [0, 0, 0], 2),
                ([float('nan'), 0, 0], [0, 0, 0], 2), ([0, 0, 0], [0, 0, 0], 0),
                ([0, 0, 0], [0, 0, 0], 130), ([0, 0, 0], [0, 0, 0], True)]:
            with self.assertRaises(ValueError):
                cache_values(angle, velocity, count)

    def test_native_header_count_pointer_and_time_guards(self):
        raw = bytearray(56)
        struct.pack_into('<if', raw, 0, 1400, .5)
        struct.pack_into('<i4xQii', raw, 32, 129, 0x100000, 192, 0)
        layout = cache_layout(raw)
        self.assertEqual((layout['count'], layout['data'], layout['fraction']), (129, 0x100000, .5))
        for offset, fmt, value in [(32, '<i', 130), (40, '<Q', 1), (4, '<f', float('nan'))]:
            changed = bytearray(raw)
            struct.pack_into(fmt, changed, offset, value)
            with self.assertRaises(ValueError):
                cache_layout(changed)


if __name__ == '__main__':
    unittest.main()
