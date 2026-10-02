"""Actual target native words; pure integer tick/boundary refusal tests."""
import hashlib, json, struct, unittest
from tools.weapon_zoo import build_awp_animtime_diagnostic_schedule_14188_v1 as old
from tools.weapon_zoo import build_awp_animtime_diagnostic_schedule_14188_v2 as m

TARGET_WORDS = m.ROOT / '.scratch/controller-words-diagnostic-v3-root/candidate-ac605/candidate-ac605-controller-words.json'

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        words = json.loads(TARGET_WORDS.read_text())
        before, after = words['observation']['before'], words['observation']['after']
        if before != after: raise ValueError('Actual target words moved')
        raw, value = m.float_word(before['float_words']['m_flAnimTime'])
        if bytes.fromhex(before['entity_3b4_3bb_raw_hex'])[:4] != raw: raise ValueError('Actual raw block differs')
        cls.target = {'animtime_raw_hex': raw.hex(), 'animtime_native_f32': value}
        cls.donor = {'animtime_raw_hex': '0078b643'}

    def test_actual_nonzero_native_restore_is113669(self):
        self.assertEqual(self.target, {'animtime_raw_hex': '8002de44', 'animtime_native_f32': 1776.078125})
        self.assertEqual(m.admit_premises(self.donor, self.target), 113669)

    def test_preserved_v1_still_refuses_actual_nonzero_native(self):
        self.assertEqual(old.sha(old.__file__), '36E5BC9AF52AFC3FDD3FE1DC8088EC7CF28489A77785EB63CF50C1F3EA065023')
        with self.assertRaisesRegex(ValueError, 'positive zero'): old.admit_premises(self.donor, self.target)

    def test_fractional_negative_nonfinite_and_overflow_refuse(self):
        for value in [1 / 128, -1.0, float('nan'), float('inf'), 4294967296 / 64]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                m.admit_premises(self.donor, {'animtime_raw_hex': struct.pack('<f', value).hex(), 'animtime_native_f32': value})

    def test_positive_exact_wire_bounds_and_negative_zero_bits(self):
        for ticks in [0, 23356, 114171, 4294967040]:
            value = ticks / 64
            self.assertEqual(m.admit_premises(self.donor, {'animtime_raw_hex': struct.pack('<f', value).hex(), 'animtime_native_f32': value}), ticks)
        with self.assertRaisesRegex(ValueError, 'restore bits'):
            m.admit_premises(self.donor, {'animtime_raw_hex': '00000080', 'animtime_native_f32': -0.0})

    def test_native_float_metadata_must_match_exact_observed_bits(self):
        changed = dict(self.target); changed['animtime_native_f32'] = 1776.09375
        with self.assertRaisesRegex(ValueError, 'exact F32'): m.admit_premises(self.donor, changed)
        with self.assertRaisesRegex(ValueError, 'wire23356'):
            m.admit_premises({'animtime_raw_hex': struct.pack('<f', 23356 / 30).hex()}, self.target)

if __name__ == '__main__': unittest.main()
