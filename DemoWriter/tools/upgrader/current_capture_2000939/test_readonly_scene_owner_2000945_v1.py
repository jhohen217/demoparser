from types import SimpleNamespace
import struct
import unittest
from unittest.mock import patch
from . import readonly_scene_owner_2000945_v1 as target


class SceneOwnerIdentityTests(unittest.TestCase):
    def setUp(self):
        self.base=0x100000;self.entity=0x800000;self.record=0x900000;self.table=self.base+0x1000
        self.full=(500<<15)|17125
        self.ptrs={self.entity:self.table,self.entity+16:self.record,self.base+target.CHUNKS:0xa00000,self.table-8:self.base+0x2000}
        self.values={self.record+16:self.full};self.col=struct.pack('<6I',1,0,0,0x3000,0x4000,0x2000)
        self.reader=SimpleNamespace(client=self.base,modules={'client.dll':dict(sha256=target.CLIENT_SHA,image_size=0x4000000)})
        for p in [patch.object(target,'pointer',side_effect=lambda _,address,*args:self.ptrs[address]),
                  patch.object(target,'number',side_effect=lambda _,address,*args:self.values[address]),
                  patch.object(target,'read',side_effect=lambda *args:self.col),
                  patch.object(target,'string',return_value='.?AVC_BaseViewModel@@'),
                  patch.object(target,'resolve',return_value=(self.entity,self.record))]:
            p.start();self.addCleanup(p.stop)

    def test_client_only_owner_has_named_type_and_exact_generation(self):
        row=target.scene_owner(self.reader,self.entity)
        self.assertEqual(row['entity_index'],17125);self.assertFalse(row['network_index_range'])
        self.assertEqual(row['rtti']['type_name'],'.?AVC_BaseViewModel@@')

    def test_bad_self_pointer_or_secondary_table_is_not_a_type_witness(self):
        for values in [(1,0,0,0x3000,0x4000,0x2001),(1,8,0,0x3000,0x4000,0x2000),(0,0,0,0x3000,0x4000,0x2000)]:
            self.col=struct.pack('<6I',*values)
            with self.assertRaisesRegex(ValueError,'object locator'):target.scene_owner(self.reader,self.entity)

    def test_generation_change_cannot_reuse_the_cached_type(self):
        target.scene_owner(self.reader,self.entity)
        with patch.object(target,'resolve',return_value=(self.entity+8,self.record)):
            with self.assertRaisesRegex(ValueError,'generation'):target.scene_owner(self.reader,self.entity)

    def test_wrong_module_and_external_table_are_rejected(self):
        self.reader.modules['client.dll']['sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'current client'):target.scene_owner(self.reader,self.entity)
        self.reader.modules['client.dll']['sha256']=target.CLIENT_SHA;self.ptrs[self.entity]=self.base-8
        with self.assertRaisesRegex(ValueError,'outside'):target.scene_owner(self.reader,self.entity)

    def test_named_nested_skeleton_wrapper_can_be_witnessed(self):
        name='.?AVNetworkVar_m_skeletonInstance@CBodyComponentSkeletonInstance@@'
        with patch.object(target,'string',return_value=name):
            self.assertEqual(target.object_rtti(self.reader,self.entity)['type_name'],name)


if __name__=='__main__':unittest.main()
