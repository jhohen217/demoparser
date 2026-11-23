import unittest

from .animtask_context_codec_2000943_v1 import decode
from .compile_crouched_jump_body_v1 import compile_body_blend, compile_body_stance, pack
from .test_animtask_context_codec_2000943_v1 import OLD


class CrouchedJumpBodyTests(unittest.TestCase):
    def test_nested_direction_tree_keeps_both_blend_weights_and_sampler_clocks(self):
        nodes = [(1, []), (1, []), (7, [0, 1]), (1, []), (7, [2, 3]), (1, []), (8, [4, 5])]
        topology = pack([(3, 4), (len(nodes), 3)] + [
            cell for kind, parents in nodes for cell in [(kind, 5), *((i, 3) for i in parents)]
        ])
        values = [(10, 10), (400, 16), (11, 10), (400, 16), (189, 8), (0, 1),
                  (12, 10), (400, 16), (61, 8), (0, 1), (13, 10), (0, 16), (255, 8), (0, 1)]
        payload = pack([(1234, 32), *values, (3, 3)])
        replacements = {10: 20, 11: 21, 12: 22}
        mixed = decode(*compile_body_stance(
            topology, payload, OLD, standing_root=4, crouch_resources=replacements, crouch_weight=60,
        ), OLD)
        self.assertEqual([t['dependencies'] for t in mixed['tasks'][6:]],
                         [[], [], [6, 7], [], [8, 9], [4, 10], [11, 5]])
        fields = {v['name']:v['raw'] for v in mixed['payload']['fields']}
        self.assertEqual([fields[f'task{i}.sample.resource_index'] for i in (6, 7, 9)], [20, 21, 22])
        self.assertEqual([fields[f'task{i}.sample.normalized_time_raw16'] for i in (6, 7, 9)], [400, 400, 400])
        self.assertEqual([fields[f'task{i}.blend.weight_raw8'] for i in (8, 10, 11)], [189, 61, 60])
        self.assertEqual(mixed['payload']['opaque_tail_raw'], 3)

        top, settled = compile_body_stance(
            topology, payload, OLD, standing_root=4, crouch_resources=replacements, crouch_weight=255,
        )
        self.assertEqual(top, topology)
        before = {v['name']:v['raw'] for v in decode(topology, payload, OLD)['payload']['fields']}
        after = {v['name']:v['raw'] for v in decode(top, settled, OLD)['payload']['fields']}
        self.assertEqual({name:raw for name,raw in after.items() if before[name]!=raw},
                         {f'task{i}.sample.resource_index':raw for i,raw in zip((0, 1, 3), replacements.values())})

    def test_lower_body_blend_preserves_draw_aim_and_snap_task_fields(self):
        topology = bytes.fromhex('3543382084700639a284700e422605a55608a739c49e832502')
        payload = bytes.fromhex(
            'f02d0200cb1286d00100806247000ac601280e41291200003500000aff03a072'
            '6bf6ff01f04b55c3d2ab061450000076f9fd03fcef0c04'
        )
        new_topology, new_payload = compile_body_blend(
            topology, payload, OLD, standing_root=5, crouch_samples=[(252,5120), (947,5120)],
            direction_weight=135, crouch_weight=20,
        )
        old = decode(topology,payload,OLD)
        new = decode(new_topology,new_payload,OLD)
        self.assertEqual(len(new['tasks']),len(old['tasks'])+4)
        self.assertEqual(new['tasks'][9]['dependencies'], [5, 8])
        self.assertEqual(new['tasks'][10]['dependencies'], [2, 9])
        self.assertEqual(new['tasks'][-1]['dependencies'], [len(new['tasks'])-2])
        pre = {cell['name']:cell['raw'] for cell in old['payload']['fields']}
        post = {cell['name']:cell['raw'] for cell in new['payload']['fields']}
        expected_added = {
            'task6.sample.resource_index':252, 'task6.sample.normalized_time_raw16':5120,
            'task7.sample.resource_index':947, 'task7.sample.normalized_time_raw16':5120,
            'task8.blend.weight_raw8':135, 'task8.blend.has_mask':0,
            'task9.blend.weight_raw8':20, 'task9.blend.has_mask':0,
        }
        for name,value in expected_added.items():
            self.assertEqual(post.pop(name),value)
        for name,value in pre.items():
            if name == 'header':
                self.assertEqual(post.pop(name),value)
                continue
            task, member = name.split('.',1)
            i = int(task[4:])
            self.assertEqual(post.pop(f'task{i+4 if i>=6 else i}.{member}'),value)
        self.assertEqual(post,{})
        self.assertEqual(old['payload']['opaque_tail_raw'],new['payload']['opaque_tail_raw'])

        full_topology, full_payload = compile_body_blend(
            topology, payload, OLD, standing_root=5, crouch_samples=[(252,5120), (947,5120)],
            direction_weight=135, crouch_weight=255,
        )
        full = decode(full_topology, full_payload, OLD)
        full_fields = {cell['name']:cell['raw'] for cell in full['payload']['fields']}
        self.assertEqual(full_topology, new_topology)
        self.assertEqual(full_fields['task9.blend.weight_raw8'], 255)
