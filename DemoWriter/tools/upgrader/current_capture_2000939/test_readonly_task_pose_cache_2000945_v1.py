import struct
import unittest

from .test_readonly_animtask_context_2000945_v1 import Memory as ContextMemory
from .readonly_task_pose_cache_2000945_v1 import task_pose_cache,PROFILE
from ..current_capture_2000938 import destination_dockcase_v1 as io


class Memory(ContextMemory):
    def __init__(self):
        super().__init__();_,self.cache_profile=io.document(PROFILE)
        for w in self.cache_profile['witnesses']:self.put(self.client+int(w['rva'],16),bytes.fromhex(w['bytes']))
        self.cache_context=dict(two_pass_equal=True,controller=self.graph,graph_instance=0x40000,context=self.context)
        self.system=0x100000;self.pool=self.system+0x18;self.cache=self.pool+0x2308;self.group=self.cache+8
        self.skeleton=0x200000;self.local=0x210000;self.reference=0x220000
        self.put(0x40000+0x108,struct.pack('<Q',self.system));self.put(self.system+0x4798,struct.pack('<Q',self.pool))
        self.put(0x50000,struct.pack('<Q',self.skeleton));self.put(self.cache,struct.pack('<iI',1,10))
        self.put(self.group+0x380,b'\x00\x00\x01\x00');self.put(self.group,struct.pack('<iI',2,10))
        pose=self.group+8
        self.put(pose,struct.pack('<Q',self.skeleton));self.put(self.skeleton+8,struct.pack('<i',2))
        self.put(pose+8,struct.pack('<iIQII',2,0,self.local,2,0))
        self.put(pose+0x20,struct.pack('<iIQII',0,0,0,0,0));self.put(pose+0x38,struct.pack('<I',1))
        self.put(self.skeleton+0x30,struct.pack('<iIQII',2,0,self.reference,2,0))
        raw=struct.pack('<16f',0,0,0,1,0,0,0,1,0,0,0,1,1,2,3,1)
        self.put(self.reference,raw);self.put(self.local,raw)
        self.put(pose+0x58,struct.pack('<Q',0x300000))  # Unqualified secondary skeleton: must not dereference.
        self.cache_drift=False;self.status_reads=0
    def read_bytes(self,address,size):
        raw=super().read_bytes(address,size)
        if address==self.group+0x380:
            self.status_reads+=1
            if self.cache_drift and self.status_reads==2:return b'\x00\x00\x00\x00'
        return raw


def observe(m):return task_pose_cache(m,m.actor,m.cache_context)


class PoseCacheTests(unittest.TestCase):
    def test_reads_primary_reference_comparison_without_dereferencing_secondary_skeleton(self):
        m=Memory();r=observe(m);poses=r['groups'][0]['poses']
        self.assertTrue(r['cache_zero_present']);self.assertTrue(r['two_pass_equal'])
        self.assertTrue(poses[0]['local_equals_reference']);self.assertEqual(poses[0]['different_reference_bones'],[])
        self.assertFalse(poses[1]['primary_skeleton'])
        self.assertFalse(any(0x300000<=a<0x301000 for a,n in m.reads))
        self.assertFalse(r['native_lookup_called']);self.assertFalse(r['transform_component_layout_qualified'])

    def test_reports_animated_cache_and_absent_zero_separately(self):
        m=Memory();m.put(m.local+48,struct.pack('<f',9));r=observe(m)
        self.assertFalse(r['groups'][0]['poses'][0]['local_equals_reference'])
        self.assertEqual(r['groups'][0]['poses'][0]['different_reference_bones'],[1])
        m=Memory();m.put(m.group+0x380,b'\xff\x00\x00\x00');r=observe(m)
        self.assertFalse(r['cache_zero_present']);self.assertEqual(r['groups'][0]['poses'],[])
        m=Memory();m.put(m.cache,struct.pack('<iI',0,10));self.assertEqual(observe(m)['groups'],[])

    def test_heap_cache_vector_and_id_scan_do_not_assume_zero_is_first_slot(self):
        m=Memory();m.put(m.cache,struct.pack('<iIQ',2,11,0x400000))
        m.put(0x400000+0x380,b'\xff\0\0\0');m.put(0x400388+0x380,b'\0\0\1\0')
        m.put(0x400388,struct.pack('<iI',0,10));r=observe(m)
        self.assertEqual([x['cache_id']for x in r['groups']],[255,0]);self.assertTrue(r['cache_zero_present'])

    def test_unbounded_vectors_and_duplicate_ids_refuse(self):
        m=Memory();m.put(m.cache,struct.pack('<iI',129,129))
        with self.assertRaisesRegex(ValueError,'Bounded task pose-cache inline'):observe(m)
        m=Memory();m.put(m.group,struct.pack('<iI',0,10));m.put(m.cache,struct.pack('<iI',2,10))
        m.put(m.group+0x388+0x380,b'\0\0\1\0')
        with self.assertRaisesRegex(ValueError,'Unique active cached'):observe(m)

    def test_drift_and_wrong_pool_binding_refuse(self):
        m=Memory();m.cache_drift=True
        with self.assertRaisesRegex(ValueError,'paired reads'):observe(m)
        m=Memory();m.put(m.system+0x4798,struct.pack('<Q',0x170000))
        with self.assertRaisesRegex(ValueError,'frame/pool binding'):observe(m)

    def test_wrong_code_and_nonfinite_local_pose_refuse(self):
        m=Memory();w=m.cache_profile['witnesses'][0];m.put(m.client+int(w['rva'],16),b'\xcc')
        with self.assertRaisesRegex(ValueError,'Loaded task pose-cache code differs'):observe(m)
        m=Memory();m.put(m.local,struct.pack('<f',float('nan')))
        with self.assertRaisesRegex(ValueError,'Finite cached'):observe(m)


if __name__=='__main__':unittest.main()
