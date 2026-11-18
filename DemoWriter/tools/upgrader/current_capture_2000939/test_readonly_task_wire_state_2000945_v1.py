import struct
import unittest

from .test_readonly_animtask_context_2000945_v1 import Memory as ContextMemory
from .readonly_task_wire_state_2000945_v1 import task_wire_state


class Memory(ContextMemory):
    def __init__(self):
        super().__init__();self.header_reads=0;self.header_drift=False
        self.put(self.graph+0x3e0,struct.pack('<IIQQ',64,0,0xa0000,128))
        self.put(0xa0000,bytes(range(64)))
    def field(self,cls,name):
        if name=='m_SerializePoseRecipeAG2Dynamic':return 0x3e0
        return super().field(cls,name)
    def read_bytes(self,at,size):
        raw=super().read_bytes(at,size)
        if at==self.graph+0x3e0:
            self.header_reads+=1
            if self.header_drift and self.header_reads==2:return bytes(size)
        return raw


class WireStateTests(unittest.TestCase):
    def test_header_observation_does_not_dereference_candidate_data_pointer(self):
        m=Memory();r=task_wire_state(m,m.actor)
        self.assertEqual(r['dynamic_header_u32'][0],64)
        self.assertFalse(any(0xa0000<=at<0xb0000 for at,size in m.reads))
        self.assertFalse(r['dynamic_container_layout_qualified']);self.assertFalse(r['rendered_phase_qualified'])

    def test_changed_header_is_not_selected_as_one_valid_snapshot(self):
        m=Memory();m.header_drift=True
        with self.assertRaisesRegex(ValueError,'paired reads'):task_wire_state(m,m.actor)

    def test_explicit_bounded_data_observation_and_refusal(self):
        m=Memory();r=task_wire_state(m,m.actor,read_data=True)
        self.assertEqual(r['candidate_dynamic_data_hex'],bytes(range(64)).hex())
        self.assertTrue(r['vector_data_read']);self.assertFalse(r['dynamic_container_layout_qualified'])
        m=Memory();m.put(m.graph+0x3e0,struct.pack('<IIQQ',513,0,0xa0000,1024))
        with self.assertRaisesRegex(ValueError,'Bounded candidate'):task_wire_state(m,m.actor,read_data=True)


if __name__=='__main__':unittest.main()
