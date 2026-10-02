"""Actual closed donor words plus explicit pure premise refusal cases; no native I/O."""
import copy, json, struct, unittest
from tools.weapon_zoo import build_awp_animtime_diagnostic_schedule_14188_v1 as m

STAGE = m.ROOT / '.scratch/controller-words-diagnostic-v2-root/reference-b3fe/partial-evidence.json'
STAGE_SHA = 'DC407B0269095423942CECB2A0C7B116818F0A3F940FBA61ADF3856144F56887'

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if m.sha(STAGE) != STAGE_SHA: raise ValueError('Actual closed donor stage changed')
        cls.stage = json.loads(STAGE.read_text())
        cls.words = m.reopen(cls.stage['words']); cls.world = m.reopen(cls.stage['world_binding'])
        cls.session = m.reopen({'path': cls.stage['cleanup']['session_path'], 'sha256': cls.stage['cleanup']['session_sha256']})
        cls.validator = staticmethod(m.pause_api().validate_observations)

    def admit(self, stage=None, words=None, world=None, session=None):
        return m.admit_case(stage or self.stage, words or self.words, world or self.world,
                            session or self.session, 'reference-b3fe', self.validator)

    def test_actual_closed_donor_word_receipt_and_raw_relation(self):
        result = self.admit()
        self.assertEqual(result['animtime_native_f32'], 364.9375)
        self.assertEqual(result['animtime_raw_hex'], struct.pack('<f', 23356 / 64).hex())
        self.assertFalse(result['phase_qualified'])

    def test_premise_requires_donor_native_relation_and_positive_target_zero(self):
        donor = {'animtime_raw_hex': '0078b643'}
        target = {'animtime_raw_hex': '00000000'}
        m.admit_premises(donor, target)
        for raw in ['00000080', struct.pack('<f', 1.0).hex(), struct.pack('<f', float('nan')).hex()]:
            with self.assertRaisesRegex(ValueError, 'baseline'):
                m.admit_premises(donor, {'animtime_raw_hex': raw})
        with self.assertRaisesRegex(ValueError, 'wire23356'):
            m.admit_premises({'animtime_raw_hex': struct.pack('<f', 23356 / 30).hex()}, target)

    def test_exact_public_bracket_and_case_tick_refuse_bool_or_wrong_tick(self):
        for field, value in [('public_tick', True), ('public_tick', 6987)]:
            stage = copy.deepcopy(self.stage); stage['case'][field] = value
            with self.assertRaisesRegex(ValueError, 'scope'): self.admit(stage=stage)
        stage = copy.deepcopy(self.stage); stage['words']['public_tick_bracket'][1]['tick'] = 6987
        with self.assertRaisesRegex(ValueError, 'public brackets'): self.admit(stage=stage)

    def test_original_owner_generation_and_two_pass_changes_refuse(self):
        session = copy.deepcopy(self.session); session['expected_process_start_utc_ticks'] += 1
        with self.assertRaisesRegex(ValueError, 'ownership'): self.admit(session=session)
        words = copy.deepcopy(self.words); words['observation']['after']['weapon']['handle'] ^= 1 << 15
        stage = copy.deepcopy(self.stage); stage['words']['raw'] = words
        with self.assertRaisesRegex(ValueError, 'two-pass'): self.admit(stage=stage, words=words)

    def test_native_word_exact_bits_and_typed_flags(self):
        word = copy.deepcopy(self.words['observation']['before']['float_words']['m_flAnimTime'])
        word['f32'] += 1.0
        with self.assertRaisesRegex(ValueError, 'exact bits'): m.float_word(word)
        word['f32'] = 364.9375; word['finite'] = 1
        with self.assertRaisesRegex(ValueError, 'exact bits'): m.float_word(word)
        words = copy.deepcopy(self.words); words['images'] = False
        with self.assertRaisesRegex(ValueError, 'read-only'): self.admit(words=words)

    def test_missing_native_receipt_cannot_emit_schedule(self):
        absent = {'path': str(m.ROOT / '.scratch/this-successful-native-word-result-does-not-exist.json'), 'sha256': '0' * 64}
        with self.assertRaises(FileNotFoundError):
            m.build(absent, absent, absent, absent)

if __name__ == '__main__': unittest.main()
