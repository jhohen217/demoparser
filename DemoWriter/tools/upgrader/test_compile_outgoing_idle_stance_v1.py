import unittest

from .animtask_context_codec_2000943_v1 import decode
from .compile_crouched_jump_body_v1 import pack
from .compile_outgoing_idle_stance_v1 import compile_outgoing_idle_stance
from .test_animtask_context_codec_2000943_v1 import OLD


class OutgoingIdleStanceTests(unittest.TestCase):
    def test_insert_under_outgoing_side_and_keep_weapon_fade(self):
        context = dict(OLD, resource_count=976)
        top = pack([(2, 4), (3, 2), (1, 5), (1, 5), (7, 5), (0, 2), (1, 2)])
        payload = pack([(1234, 32), (20, 10), (0, 16), (30, 10), (0, 16),
                        (60, 8), (0, 1), (3, 3)])
        new_top, new_payload = compile_outgoing_idle_stance(top, payload, context,
            standing=10, crouched=20, incoming=30, weight=40)
        graph = decode(new_top, new_payload, context)
        fields = {field['name']: field['raw'] for field in graph['payload']['fields']}
        self.assertEqual([task['dependencies'] for task in graph['tasks']], [[], [], [], [0, 2], [3, 1]])
        self.assertEqual([fields[f'task{i}.sample.resource_index'] for i in (0, 1, 2)], [10, 30, 20])
        self.assertEqual(fields['task3.blend.weight_raw8'], 40)
        self.assertEqual(fields['task4.blend.weight_raw8'], 60)
        self.assertEqual(graph['payload']['opaque_tail_raw'], 3)
