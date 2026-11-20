from fractions import Fraction
import unittest

from .animtask_context_codec_2000943_v1 import decode
from .build_r22_nested_jump_timing_v1 import timed_weights
from .test_animtask_context_codec_2000943_v1 import OLD


class NestedJumpTimingTests(unittest.TestCase):
    def test_previous_flight_mix_keeps_its_copy_of_the_new_jump_pose(self):
        topology = bytes.fromhex(
            '76867080201c6108e11446380772882484b330e134ce519e104e24853351e154d681ae104ea685b'
            '37107eb02f2be104e28227074642901'
        )
        payload = bytes.fromhex(
            '3b2e02005abce74cf69e43a999f71c075a703b4ec6ed48a9196e470761400450280d40811227000a0e28c80600912b'
            '00c412ac012022c9060040010a88000aa5012850e20440c1018a220100fe070009441913af1a50f80700c8c5f80f00b03810'
        )
        clips = {
            0: 'inair_s_rifle', 1: 'inair_stand_rifle', 3: 'inair_e_rifle',
            5: 'inair_s_rifle', 6: 'inair_stand_rifle', 8: 'inair_e_rifle',
            11: 'jump_s_rifle', 12: 'jump_stand_rifle', 14: 'jump_e_rifle', 17: 'idle_rifle',
            18: 'walk_se_rifle', 20: 'walk_s_rifle', 22: 'idle_rifle', 25: 'jump_s_rifle',
            26: 'jump_stand_rifle', 28: 'jump_e_rifle', 31: 'idle_awp',
            33: 'jump_additive_land_rifle', 34: 'jump_additive_start_rifle',
        }
        stream = decode(topology, payload, OLD)['payload']
        fields = {cell['name']: cell for cell in stream['fields']}
        recipe = (topology, payload, stream, fields)
        result, edits = timed_weights(recipe, clips, 0, Fraction(21, 64), {}, OLD, rejoin_elapsed=5)
        self.assertEqual({cell['name']: cell['after'] for cell in edits},
                         {'task30.blend.weight_raw8': 27, 'task35.blend.weight_raw8': 13})
        expected = {name: cell['raw'] for name, cell in fields.items()}
        expected.update({cell['name']: cell['after'] for cell in edits})
        observed = decode(topology, result, OLD)['payload']
        self.assertEqual({cell['name']: cell['raw'] for cell in observed['fields']}, expected)
        self.assertEqual(observed['opaque_tail_raw'], stream['opaque_tail_raw'])

        with self.assertRaisesRegex(ValueError, 'same directional jump pose'):
            timed_weights(recipe, clips | {28: 'jump_n_rifle'}, 0, Fraction(21, 64), {}, OLD)

    def test_crouch_transition_keeps_inner_landing_and_start_weights(self):
        topology = bytes.fromhex('7543382084700609a798234e082729845608a7b9100e8ce749c4a6a3a502')
        payload = bytes.fromhex(
            '132e0200522b96b802004086930099d20264d4d4172053ec58910000a8010050f81f00241cca9c1d65406162ab106f570d'
            '2890f9070098e0f80ff0af3310'
        )
        clips = {
            0: 'crouch_n_rifle', 1: 'idle_crouch_rifle', 3: 'jump_e_rifle', 4: 'jump_stand_rifle',
            6: 'jump_n_rifle', 9: 'idle_awp', 10: 'idle_crouch_awp', 13: 'jump_additive_land_rifle',
            14: 'jump_additive_crouch_land_rifle', 16: 'jump_additive_start_rifle',
            17: 'jump_additive_crouch_start_rifle',
        }
        stream = decode(topology, payload, OLD)['payload']
        fields = {cell['name']: cell for cell in stream['fields']}
        before = {name: cell['raw'] for name, cell in fields.items()}
        prior = {'body': (120, 159), 'landing_to_start': (60, 80)}
        result, edits = timed_weights((topology, payload, stream, fields), clips, 4, Fraction(35, 64), prior, OLD)
        self.assertEqual({cell['blend']: cell['after'] for cell in edits}, {'body': 177, 'landing_to_start': 89})
        expected = dict(before)
        expected.update({cell['name']: cell['after'] for cell in edits})
        observed = decode(topology, result, OLD)['payload']
        self.assertEqual({cell['name']: cell['raw'] for cell in observed['fields']}, expected)
        self.assertEqual(observed['opaque_tail_raw'], stream['opaque_tail_raw'])

        prior = {'body': (120, 159), 'landing_to_start': (60, 80)}
        result, edits = timed_weights((topology, payload, stream, fields), clips, 4, Fraction(35, 64), prior, OLD,
                                     rejoin_elapsed=4)
        self.assertEqual((result, edits), (payload, []))
