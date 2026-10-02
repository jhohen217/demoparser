import copy
import importlib.util
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('tp3', HERE / 'engine_pause_two_pass_14188_v3.py')
tp3 = importlib.util.module_from_spec(spec)
sys.modules['tp3'] = tp3
spec.loader.exec_module(tp3)


def state(flags=33918976):
    return {'player_pawns': [{'pawn': {'index': 95, 'handle': 10715231},
                              'presentation': {'entity_eflags_raw_u32': flags, 'owner_handle': 4294967295}}],
            'hud_models': [{'owner_presentation': {'entity_eflags_raw_u32': 33820672, 'model': 'a.vmdl'}}]}


class VolatileEflags(unittest.TestCase):
    def test_identical_states_equal(self):
        self.assertTrue(tp3.equal_modulo_volatile_eflags(state(), state()))
        self.assertEqual(tp3.eflags_differences(state(), state()), [])

    def test_only_dirty_bits_1000_8000_10000_ignored(self):
        a, b = state(33918976), state(33918976 ^ 0x18000)
        self.assertTrue(tp3.equal_modulo_volatile_eflags(a, b))
        self.assertTrue(tp3.equal_modulo_volatile_eflags(a, state(33918976 ^ 0x19000)))
        self.assertEqual(len(tp3.eflags_differences(a, b)), 1)  # raw values retained as evidence
        self.assertEqual(tp3.eflags_differences(a, b)[0]['first'], 33918976)

    def test_either_single_dirty_bit_is_ignored(self):
        for bit in (0x1000, 0x8000, 0x10000):
            self.assertTrue(tp3.equal_modulo_volatile_eflags(state(), state(33918976 ^ bit)))

    def test_any_other_eflags_bit_still_rejected(self):
        for bit in (0x1, 0x2000, 0x20000, 0x4000, 0x80000000):
            self.assertFalse(tp3.equal_modulo_volatile_eflags(state(), state(33918976 ^ bit)))

    def test_other_field_difference_rejected_even_with_dirty_bit_flip(self):
        b = state(33918976 ^ 0x18000)
        b['player_pawns'][0]['presentation']['owner_handle'] = 1
        self.assertFalse(tp3.equal_modulo_volatile_eflags(state(), b))
        c = state(); c['hud_models'][0]['owner_presentation']['model'] = 'b.vmdl'
        self.assertFalse(tp3.equal_modulo_volatile_eflags(state(), c))

    def test_non_integer_eflags_rejected(self):
        b = state(); b['player_pawns'][0]['presentation']['entity_eflags_raw_u32'] = '33918976'
        self.assertFalse(tp3.equal_modulo_volatile_eflags(state(), b))
        c = state(); c['player_pawns'][0]['presentation']['entity_eflags_raw_u32'] = True
        self.assertFalse(tp3.equal_modulo_volatile_eflags(state(), c))

    def test_list_length_change_rejected(self):
        b = state(); b['hud_models'].append(copy.deepcopy(b['hud_models'][0]))
        self.assertFalse(tp3.equal_modulo_volatile_eflags(state(), b))

    def test_actual_failed_passes_are_accepted(self):
        import json
        p = Path('C:/demoparser/DemoWriter/.scratch/noimage-v19-6b61-claude-v1/held-145.json.failure.json')
        if not p.is_file():
            self.skipTest('retained failure sidecar absent')
        ev = json.loads(p.read_text(encoding='utf-8-sig'))['engine_pause_two_pass_evidence']
        self.assertFalse(ev['first'] == ev['second'])
        self.assertTrue(tp3.equal_modulo_volatile_eflags(ev['first'], ev['second']))
        self.assertEqual(len(tp3.eflags_differences(ev['first'], ev['second'])), 3)


if __name__ == '__main__':
    unittest.main()
