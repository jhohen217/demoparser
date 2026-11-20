import unittest

from .animtask_context_codec_2000943_v1 import decode
from .build_r22_jump_additive_exit_probe_v1 import fade_completed_draw, fade_grounded_landing, replace_mix
from .test_animtask_context_codec_2000943_v1 import OLD


TOPOLOGY = bytes.fromhex('7543382084234638a484700e3a2605a45650ac85701e0c274ae4a6a3a502')
PAYLOAD = bytes.fromhex(
    '5525020016bc2433f2927c24a8976400b2010000a80f40811300853f288a0400f81f00'
    '28feffd30d005bffff49b0615934f1aa01857f00806483ff00009f0301'
)
CLIPS = {15:'jump_additive_land',16:'jump_additive_land_rifle',18:'jump_additive_start_rifle'}
GROUNDED_TOPOLOGY = bytes.fromhex('f4211c88706402a20aca2e84938a701d9706')
GROUNDED_PAYLOAD = bytes.fromhex(
    '52250200164ce93232a57b24a8295d00450200fc0f0014ffff5f0780ad53f624106540f907004836f80f00f03910'
)


class JumpAdditiveExitTests(unittest.TestCase):
    def test_grounded_fade_edits_only_the_outer_landing_weight(self):
        topology, payload = GROUNDED_TOPOLOGY, GROUNDED_PAYLOAD
        clips = {9: 'jump_additive_land', 10: 'jump_additive_land_rifle'}
        for tick, weight in zip(range(3957, 3962), (228, 165, 90, 27, 0), strict=True):
            with self.subTest(tick=tick):
                before = decode(topology, payload, OLD)['payload']
                fields = {cell['name']: cell for cell in before['fields']}
                expected = {name: cell['raw'] for name, cell in fields.items()}
                edited, changes = fade_grounded_landing((topology, payload, before, fields), clips, tick, OLD)
                after = decode(topology, edited, OLD)['payload']
                expected['task12.blend.weight_raw8'] = weight
                self.assertEqual([cell['name'] for cell in changes], ['task12.blend.weight_raw8'])
                self.assertEqual({cell['name']: cell['raw'] for cell in after['fields']}, expected)
                self.assertEqual(after['opaque_tail_raw'], before['opaque_tail_raw'])

    def test_completed_draw_fades_across_ground_and_air_topologies(self):
        samples = (
            (GROUNDED_TOPOLOGY, GROUNDED_PAYLOAD, 7, 3959, 'task8.blend.weight_raw8', 83),
            (TOPOLOGY, PAYLOAD, 13, 3962, 'task14.blend.weight_raw8', 0),
        )
        for topology, payload, sampler, tick, field_name, weight in samples:
            with self.subTest(tick=tick):
                before = decode(topology, payload, OLD)['payload']
                fields = {cell['name']: cell for cell in before['fields']}
                expected = {name: cell['raw'] for name, cell in fields.items()}
                edited, change = fade_completed_draw((topology, payload, before, fields),
                                                     {sampler: 'draw_awp'}, tick, 235, OLD)
                after = decode(topology, edited, OLD)['payload']
                expected[field_name] = weight
                self.assertEqual(change['name'], field_name)
                self.assertEqual({cell['name']: cell['raw'] for cell in after['fields']}, expected)
                self.assertEqual(after['opaque_tail_raw'], before['opaque_tail_raw'])

    def test_moves_the_start_share_to_the_outer_additive(self):
        edited, changes = replace_mix(TOPOLOGY, PAYLOAD, CLIPS, OLD)
        before = decode(TOPOLOGY, PAYLOAD, OLD)['payload']
        after = decode(TOPOLOGY, edited, OLD)['payload']
        expected = {row['name']: row['raw'] for row in before['fields']}
        self.assertEqual(expected['task19.blend.weight_raw8'], 20)
        self.assertEqual(expected['task20.blend.weight_raw8'], 255)
        expected['task19.blend.weight_raw8'] = 255
        expected['task20.blend.weight_raw8'] = 20
        self.assertEqual(len(changes), 2)
        self.assertEqual({row['name']: row['raw'] for row in after['fields']}, expected)
        self.assertEqual(after['opaque_tail_raw'], before['opaque_tail_raw'])

    def test_rejects_a_landing_sampler_outside_the_outgoing_branch(self):
        unrelated = {5:'jump_additive_land_rifle',18:'jump_additive_start_rifle'}
        with self.assertRaisesRegex(ValueError, 'Landing sampler must be under'):
            replace_mix(TOPOLOGY, PAYLOAD, unrelated, OLD)


if __name__ == '__main__':
    unittest.main()
