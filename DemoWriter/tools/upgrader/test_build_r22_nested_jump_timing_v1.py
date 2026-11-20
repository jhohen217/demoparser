from fractions import Fraction
import unittest

from .animtask_context_codec_2000943_v1 import decode
from .build_r22_nested_jump_timing_v1 import timed_weights
from .test_animtask_context_codec_2000943_v1 import OLD


class NestedJumpTimingTests(unittest.TestCase):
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
