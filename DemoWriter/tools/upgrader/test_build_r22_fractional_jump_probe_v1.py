import unittest
from fractions import Fraction

from .animtask_context_codec_2000943_v1 import decode
from .build_r22_fractional_jump_probe_v1 import jump_offsets, retime, shifted_blend, time_blends
from .test_animtask_context_codec_2000943_v1 import OLD
from .build_r22_jump_additive_exit_probe_v1 import replace_mix
from .test_build_r22_jump_additive_exit_probe_v1 import CLIPS, PAYLOAD, TOPOLOGY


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

    def test_fraction_retimes_only_body_and_additive_blend_weights(self):
        payload, _ = replace_mix(TOPOLOGY, PAYLOAD, CLIPS, OLD)
        stream = decode(TOPOLOGY, payload, OLD)['payload']
        fields = {field['name']: field for field in stream['fields']}
        expected = {name: field['raw'] for name, field in fields.items()}
        clips = {**CLIPS, 0: 'run_ne_rifle', 1: 'walk_ne_rifle', 3: 'walk_n_rifle', 5: 'idle_rifle',
                 7: 'jump_n_rifle', 8: 'jump_e_rifle', 11: 'idle_awp', 13: 'draw_awp'}
        result, edits = time_blends((TOPOLOGY, payload, stream, fields), clips, {}, Fraction(17, 64), 3962, OLD)
        after = decode(TOPOLOGY, result, OLD)['payload']
        self.assertEqual({change['blend']: change['after'] for change in edits}, {'body': 29, 'additive': 15})
        expected.update({change['name']: change['after'] for change in edits})
        self.assertEqual({field['name']: field['raw'] for field in after['fields']}, expected)
        self.assertEqual(after['opaque_tail_raw'], stream['opaque_tail_raw'])

    def test_blend_interpolation_reaches_the_original_plateau(self):
        fraction = Fraction(17, 64)
        self.assertEqual(shifted_blend(255, 239, fraction), 251)
        self.assertEqual(shifted_blend(255, 255, fraction), 255)
