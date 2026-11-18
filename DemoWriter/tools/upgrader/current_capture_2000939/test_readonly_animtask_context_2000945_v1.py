import copy
import struct
import unittest

from .readonly_animtask_context_2000945_v1 import task_context, PROFILE
from ..current_capture_2000938 import destination_dockcase_v1 as io


class Memory:
    def __init__(self):
        _,self.profile=io.document(PROFILE);self.client=0x10000000
        self.modules={'client.dll':{'sha256':self.profile['client']['sha256']}}
        self.actor=dict(index=302,source_wire_handle=344366,pawn_full_handle=688430,pawn_entity=0x20000,
            weapon_entity=0x70000,active_weapon_full_handle=1868017,active_weapon_wire_handle=934129,
            animation={'pawn':{'m_nSerializePoseRecipeVersionAG2':65539}})
        self.actor['raw_clock']=self.clock()
        self.memory={};self.reads=[];self.versions=0;self.drift=False;self.mask_reads=0;self.mask_drift=False
        for w in self.profile['witnesses']:self.put(self.client+int(w['rva'],16),bytes.fromhex(w['bytes']))
        self.body=0x30000;self.graph=self.body+0x510;self.context=self.graph+0x458
        self.put(0x20030,struct.pack('<Q',self.body));self.put(self.graph+0x3fc,struct.pack('<i',65539))
        self.put(self.graph+0x450,struct.pack('<Q',0x40000));self.put(self.context,struct.pack('<Q',0x50000))
        self.put(self.context+0xa0,struct.pack('<i',134));self.put(self.context+0x208,struct.pack('<I',11))
        self.put(self.context+0x1f0,struct.pack('<iIQQ',1234,0,0x60000,2048))
        self.put(self.context+0x1c8,struct.pack('<I',5))
        self.put(self.context+0x1b0,struct.pack('<iIQQ',16,0,0x90000,32))
    def put(self,at,value):
        for i,b in enumerate(value):self.memory[at+i]=b
    def read_bytes(self,address,size):
        self.reads.append((address,size))
        if address==self.context+0x208:
            self.versions+=1
            if self.drift and self.versions==2:return struct.pack('<I',10)
        if address==self.context+0x1c8:
            self.mask_reads+=1
            if self.mask_drift and self.mask_reads==2:return struct.pack('<I',4)
        return bytes(self.memory[address+i]for i in range(size))
    def clock(self):return dict(pointer=0x80000,frame_candidate=100,tick_candidate=1904,time_candidate=29.75)
    def field(self,cls,name):return {'m_CBodyComponent':0x30,'m_nSerializePoseRecipeVersionAG2':0x3fc}[name]
    def bound_actor(self,index,wire):return copy.deepcopy(self.actor)


class ContextTests(unittest.TestCase):
    def test_reads_context_width_instead_of_hardcoded_ten_without_dereferencing_resources(self):
        m=Memory();r=task_context(m,m.actor)
        self.assertEqual(r['resource_index_bits'],11)
        self.assertEqual(r['mask_index_bits'],5)
        self.assertEqual((r['recipe_version_low16'],r['recipe_version_high16']),(3,1))
        self.assertTrue(r['two_pass_equal'])
        self.assertFalse(r['resource_vector_layout_qualified'])
        self.assertFalse(any(0x60000<=a<0x70000 for a,n in m.reads))
        self.assertLessEqual(max(n for a,n in m.reads),70)

    def test_refuses_changed_context_instead_of_selecting_one_read(self):
        m=Memory();m.drift=True
        with self.assertRaisesRegex(ValueError,'paired reads'):task_context(m,m.actor)

    def test_refuses_wrong_loaded_code(self):
        m=Memory();w=m.profile['witnesses'][0];m.put(m.client+int(w['rva'],16),b'\xcc')
        with self.assertRaisesRegex(ValueError,'Loaded task-context code differs'):task_context(m,m.actor)

    def test_refuses_unbound_or_unbounded_width(self):
        for width in(0,17,0xffffffff):
            with self.subTest(width=width):
                m=Memory();m.put(m.context+0x208,struct.pack('<I',width))
                with self.assertRaisesRegex(ValueError,'resource-index width'):task_context(m,m.actor)
        for width in(0,17):
            with self.subTest(mask_width=width):
                m=Memory();m.put(m.context+0x1c8,struct.pack('<I',width))
                with self.assertRaisesRegex(ValueError,'mask-index width'):task_context(m,m.actor)
        m=Memory();m.put(m.context,b'\0'*8)
        with self.assertRaisesRegex(ValueError,'Bound current serialization context'):task_context(m,m.actor)

    def test_refuses_generation_and_recipe_version_drift(self):
        m=Memory();actor=copy.deepcopy(m.actor);actor['pawn_full_handle']+=1
        with self.assertRaisesRegex(ValueError,'lifetime'):task_context(m,actor)
        m=Memory();m.put(m.graph+0x3fc,struct.pack('<i',2))
        with self.assertRaisesRegex(ValueError,'recipe version'):task_context(m,m.actor)

    def test_refuses_unrelated_pose_tick_without_reading_context(self):
        m=Memory();m.actor['raw_clock']['tick_candidate']+=1
        with self.assertRaisesRegex(ValueError,'another pose tick/time'):task_context(m,m.actor)
        self.assertFalse(any(m.context<=a<m.context+0x210 for a,n in m.reads))

    def test_refuses_mask_width_drift(self):
        m=Memory();m.mask_drift=True
        with self.assertRaisesRegex(ValueError,'paired reads'):task_context(m,m.actor)


if __name__=='__main__':unittest.main()
