import unittest
from fractions import Fraction

from .animtask_context_codec_2000943_v1 import decode
from .build_r22_fractional_jump_probe_v1 import jump_offsets, retime
from .test_animtask_context_codec_2000943_v1 import OLD
from .test_build_r22_jump_additive_exit_probe_v1 import PAYLOAD, TOPOLOGY


class FractionalJumpProbeTests(unittest.TestCase):
    def test_recorded_fraction_retimes_only_the_three_jump_samplers(self):
        clips = {7: 'jump_n_rifle', 8: 'jump_e_rifle', 18: 'jump_additive_start_rifle',
                 16: 'jump_additive_land_rifle'}
        stream = decode(TOPOLOGY, PAYLOAD, OLD)['payload']
        fields = {field['name']: field for field in stream['fields']}
        expected = {name: field['raw'] for name, field in fields.items()}
        first = {clips[i]: expected[f'task{i}.sample.normalized_time_raw16'] for i in (7, 8, 18)}
        offsets = jump_offsets(Fraction(17, 64), first)
        result, edits = retime((TOPOLOGY, PAYLOAD, stream, fields), clips, offsets, OLD)
        after = decode(TOPOLOGY, result, OLD)['payload']
        self.assertEqual([edit['after'] for edit in edits], [1880, 1880, 1254])
        expected.update({edit['name']: edit['after'] for edit in edits})
        self.assertEqual({field['name']: field['raw'] for field in after['fields']}, expected)
        self.assertEqual(after['opaque_tail_raw'], stream['opaque_tail_raw'])
