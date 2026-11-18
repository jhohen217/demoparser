import copy
import struct
import unittest
from unittest.mock import patch
from .readonly_task_resources_2000945_v1 import task_resources,PROFILE
from ..current_capture_2000938 import destination_dockcase_v1 as io


class Memory:
    def __init__(self):
        _,self.profile=io.document(PROFILE);self.client=0x10000000;self.module_base=0x20000000
        self.modules={'client.dll':{'sha256':self.profile['client_sha256']}}
        self.module=dict(base=self.module_base,image_size=0x90000,**self.profile['module'])
        self.memory={};self.reads=[];self.binding_reads=0;self.drift=False;self.frames=False;self.clocks=0
        self.actor=dict(index=302,source_wire_handle=344366,pawn_full_handle=688430,pawn_entity=0x30000,
            weapon_entity=0x40000,active_weapon_full_handle=1868017,active_weapon_wire_handle=934129,
            raw_clock=self.clock())
        self.ctx=0x50000;self.table=0x60000;self.system=0x80000
        self.header=struct.pack('<iIQQ',3,0,self.table,4)
        self.context=dict(two_pass_equal=True,context=self.ctx,resource_table=self.table,resource_index_bits=2,
            resource_vector_candidate=dict(count=3),resource_header_hex=self.header.hex())
        self.put(self.ctx+0x1f0,self.header)
        self.put(self.table,struct.pack('<QQQ',0,0x70000,0x71000))
        p=self.profile
        self.put(self.client+p['system_global_rva'],struct.pack('<Q',self.system))
        self.put(self.client+p['utils_global_rva'],struct.pack('<Q',self.system+p['utils_in_system']))
        self.put(self.system,struct.pack('<Q',self.module_base+p['system_vtable_rva']))
        self.put(self.system+p['utils_in_system'],struct.pack('<Q',self.module_base+p['utils_vtable_rva']))
        for slot,rva in((33,0x13270),(34,0x13350),(36,0x13380)):
            self.put(self.module_base+p['system_vtable_rva']+slot*8,struct.pack('<Q',self.module_base+rva))
        for key,base in(('witnesses',self.module_base),('client_witnesses',self.client)):
            for w in p[key]:self.put(base+int(w['rva'],16),bytes.fromhex(w['bytes']))
        for index,kind in enumerate(('vnmclip','vnmgraph')):
            self.put(self.system+0x50+index*0xa8,kind.encode().ljust(8,b'\0'))
        for binding,index,name_info,text in((0x70000,0,0x72000,b'animation/anims/world/a.vnmclip'),
                                           (0x71000,1,0x73000,b'animation/graphs/worldmodel/b.vnmgraph')):
            self.put(binding,struct.pack('<QQQHHb3x',0x90000+index*0x1000,name_info,123+index,0x81,0,index))
            self.put(name_info,struct.pack('<Q',name_info+0x20));self.put(name_info+0x20,text+b'\0')
        self.allowed={'animation/anims/world/a.vnmclip','animation/graphs/worldmodel/b.vnmgraph'}
    def put(self,address,data):
        for i,b in enumerate(data):self.memory[address+i]=b
    def read_bytes(self,address,size):
        self.reads.append((address,size))
        raw=bytes(self.memory[address+i]for i in range(size))
        if address==0x70000 and size==32:
            self.binding_reads+=1
            if self.drift and self.binding_reads==2:return raw[:16]+struct.pack('<Q',999)+raw[24:]
        return raw
    def clock(self):
        self.clocks+=1
        return dict(pointer=0x81000,frame_candidate=100+self.clocks if self.frames else 100,tick_candidate=1904,time_candidate=29.75)
    def bound_actor(self,index,wire):return copy.deepcopy(self.actor)


def observe(m,indices=None):
    with patch('tools.upgrader.current_capture_2000939.readonly_task_resources_2000945_v1.loaded_resource_module',return_value=m.module):
        return task_resources(m,m.actor,m.context,m.allowed,indices)


class ResourceTableTests(unittest.TestCase):
    def test_reads_names_ids_and_types_without_touching_resource_data(self):
        m=Memory();r=observe(m)
        self.assertTrue(r['two_pass_equal']);self.assertTrue(r['complete_table'])
        self.assertEqual(r['entries'][1]['name'],'animation/anims/world/a.vnmclip')
        self.assertEqual(r['entries'][2]['resource_id'],124)
        self.assertTrue(r['entries'][0]['is_null'])
        self.assertEqual(r['unresolved_indices'],[])
        self.assertFalse(any(0x90000<=address<0xa0000 for address,size in m.reads))

    def test_allows_display_frame_change_only_for_stable_tick_and_metadata(self):
        m=Memory();m.frames=True;r=observe(m)
        self.assertTrue(r['same_tick_time']);self.assertFalse(r['same_display_frame'])

    def test_selected_indices_remain_explicit(self):
        m=Memory();r=observe(m,[2])
        self.assertFalse(r['complete_table']);self.assertEqual([x['index']for x in r['entries']],[2])
        with self.assertRaisesRegex(ValueError,'in-range'):observe(m,[3])

    def test_refuses_changed_binding_or_context_header(self):
        m=Memory();m.drift=True
        with self.assertRaisesRegex(ValueError,'paired reads'):observe(m)
        m=Memory();m.put(m.ctx+0x1f0,struct.pack('<i',4))
        with self.assertRaisesRegex(ValueError,'context header changed'):observe(m)

    def test_refuses_other_type_name_or_loaded_code(self):
        m=Memory();m.put(0x71000+28,b'\0')
        with self.assertRaisesRegex(ValueError,'type differs'):observe(m)
        m=Memory();m.allowed.remove('animation/anims/world/a.vnmclip')
        with self.assertRaisesRegex(ValueError,'absent from installed animation inventory'):observe(m)
        m=Memory();w=m.profile['witnesses'][0];m.put(m.module_base+int(w['rva'],16),b'\xcc')
        with self.assertRaisesRegex(ValueError,'code differs'):observe(m)

    def test_anonymous_binding_stays_explicitly_unresolved(self):
        m=Memory();m.put(0x70000+24,struct.pack('<H',0x181));r=observe(m)
        self.assertEqual(r['unresolved_indices'],[1]);self.assertFalse(r['entries'][1]['identity_qualified'])


if __name__=='__main__':unittest.main()
