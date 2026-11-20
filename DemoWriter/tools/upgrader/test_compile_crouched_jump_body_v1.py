import unittest

from .animtask_context_codec_2000943_v1 import decode
from .compile_crouched_jump_body_v1 import compile_body_blend
from .test_animtask_context_codec_2000943_v1 import OLD


class CrouchedJumpBodyTests(unittest.TestCase):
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
