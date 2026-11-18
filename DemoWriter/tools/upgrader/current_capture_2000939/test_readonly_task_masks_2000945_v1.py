import struct
import unittest
from unittest.mock import patch
from .test_readonly_task_resources_2000945_v1 import Memory as ResourceMemory
from .readonly_task_masks_2000945_v1 import task_masks,PROFILE
from ..current_capture_2000938 import destination_dockcase_v1 as io


class Memory(ResourceMemory):
    def __init__(self):
        super().__init__();_,p=io.document(PROFILE);self.mask_profile=p;self.token_reads=0;self.token_drift=False
        for w in p['witnesses']:self.put(self.client+int(w['rva'],16),bytes.fromhex(w['bytes']))
        self.put(self.system+0x50+2*0xa8,b'vnmskel\0')
        self.put(self.ctx,struct.pack('<Q',0xb0000));self.put(self.ctx+0x38,struct.pack('<Q',0xb1000))
        for binding,data,name_info,identity,type_index,name in(
            (0xb0000,0xc0000,0xd0000,222,2,b'animation/skeletons/characters/worldmodel.vnmskel'),
            (0xb1000,0xc1000,0xd1000,333,1,b'animation/graphs/worldmodel/worldmodel.vnmgraph')):
            self.put(binding,struct.pack('<QQQHHb3x',data,name_info,identity,0x81,0,type_index))
            self.put(name_info,struct.pack('<Q',name_info+0x20));self.put(name_info+0x20,name+b'\0')
        self.put(0xc0000+0x98,struct.pack('<iIQ',2,0x80000002,0xa0000))
        self.put(0xa0000,struct.pack('<Q',0x111));self.put(0xa0000+0xb0,struct.pack('<Q',0x222))
        self.put(0xe0000,struct.pack('<QQ',0x222,0x111))
        header=struct.pack('<iIQQ',2,0,0xe0000,2);self.put(self.ctx+0x1b0,header)
        self.context.update(mask_vector_candidate=dict(count=2),mask_table=0xe0000,mask_header_hex=header.hex())
    def read_bytes(self,address,size):
        raw=super().read_bytes(address,size)
        if address==0xa0000:
            self.token_reads+=1
            if self.token_drift and self.token_reads==2:return struct.pack('<Q',0x333)
        return raw


def observe(m):
    with patch('tools.upgrader.current_capture_2000939.readonly_task_masks_2000945_v1.loaded_resource_module',return_value=m.module):
        return task_masks(m,m.actor,m.context)


class MaskBindingTests(unittest.TestCase):
    def test_resolves_tokens_to_actual_definition_indices(self):
        m=Memory();r=observe(m)
        self.assertEqual(r['context_to_definition_index'],[1,0])
        self.assertEqual(r['skeleton']['resource_id_hex'],'00000000000000DE')
        self.assertTrue(r['expected_skeleton_name_matches']);self.assertTrue(r['two_pass_equal'])
        self.assertFalse(any(0xc1000<=address<0xc2000 for address,size in m.reads))
        self.assertEqual([address for address,size in m.reads if 0xa0000<=address<0xa0200],[0xa0000,0xa00b0]*2)

    def test_unknown_mask_name_is_an_explicit_missing_lookup(self):
        m=Memory();m.put(0xe0000,struct.pack('<Q',0x999));r=observe(m)
        self.assertEqual(r['context_to_definition_index'],[None,0])

    def test_optional_primary_graph_binding_is_explicit(self):
        m=Memory();m.put(m.ctx+0x38,struct.pack('<Q',0));r=observe(m)
        self.assertIsNone(r['primary_graph'])
        self.assertEqual(r['context_to_definition_index'],[1,0])

    def test_changed_tokens_or_duplicate_definitions_refuse(self):
        m=Memory();m.token_drift=True
        with self.assertRaisesRegex(ValueError,'paired reads'):observe(m)
        m=Memory();m.put(0xa0000+0xb0,struct.pack('<Q',0x111))
        with self.assertRaisesRegex(ValueError,'Unique skeleton'):observe(m)

    def test_unbounded_count_wrong_type_and_loaded_code_refuse(self):
        m=Memory();m.put(0xc0000+0x98,struct.pack('<i',257))
        with self.assertRaisesRegex(ValueError,'Bounded native skeleton'):observe(m)
        m=Memory();m.put(0xb0000+28,b'\x01')
        with self.assertRaisesRegex(ValueError,'type differs'):observe(m)
        m=Memory();w=m.mask_profile['witnesses'][0];m.put(m.client+int(w['rva'],16),b'\xcc')
        with self.assertRaisesRegex(ValueError,'code differs'):observe(m)


if __name__=='__main__':unittest.main()
