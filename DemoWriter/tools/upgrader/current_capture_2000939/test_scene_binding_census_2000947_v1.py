import struct
import unittest

from .readonly_scene_binding_census_2000947_v1 import primary_base_profile,binding_metadata


class Memory:
    def __init__(self):
        self.client=0x100000
        self.modules={'client.dll':dict(image_size=0x10000)}
        self.raw=bytearray(0x10000)
    def read_bytes(self,address,size):
        at=address-self.client
        if at<0 or at+size>len(self.raw): raise OSError('Outside fixture memory')
        return bytes(self.raw[at:at+size])
    def put(self,offset,data): self.raw[offset:offset+len(data)]=data


class SceneBindingCensusTests(unittest.TestCase):
    def hierarchy(self,displacement=0):
        reader=Memory()
        reader.put(0x100,struct.pack('<4I',0,0,1,0x200))
        reader.put(0x200,struct.pack('<I',0x300))
        reader.put(0x300,struct.pack('<IIiiiII',0x400,0,displacement,-1,0,0x40,0x100))
        reader.put(0x410,b'.?AVC_BaseEntity@@\0')
        return reader,dict(vtable_rva='0x10',hierarchy_rva='0x100')

    def test_primary_base_is_required_before_base_entity_fields(self):
        reader,witness=self.hierarchy()
        self.assertTrue(primary_base_profile(reader,witness)['primary_base_entity'])
        reader,witness=self.hierarchy(displacement=16)
        self.assertFalse(primary_base_profile(reader,witness)['primary_base_entity'])

    def test_hierarchy_extent_escape_is_refused(self):
        reader,witness=self.hierarchy()
        reader.put(0x100,struct.pack('<4I',0,0,256,0xfffe))
        with self.assertRaises(ValueError): primary_base_profile(reader,witness)

    def test_named_model_and_anonymous_flags_are_distinguished(self):
        reader=Memory();base=reader.client
        reader.put(0x100,struct.pack('<QQQH2xb3x',base+0x900,base+0x200,123,0,1))
        reader.put(0x200,struct.pack('<Q',base+0x300));reader.put(0x300,b'models/control.vmdl\0')
        system=dict(system=base+0x1000,type_table_offset=80,type_record_size=168)
        reader.put(0x1000+80+168,b'vmdl\0\0\0\0')
        row=binding_metadata(reader,base+0x100,system)
        self.assertEqual(row['resolved_resource_name'],'models/control.vmdl')
        reader.put(0x118,struct.pack('<H',0x140))
        row=binding_metadata(reader,base+0x100,system)
        self.assertFalse(row['named_identity_qualified'])
        self.assertEqual(row['anonymous_or_error_mask'],0x140)
        self.assertNotIn('resolved_resource_name',row)

    def test_named_wrong_resource_type_is_not_accepted_as_a_model(self):
        reader=Memory();base=reader.client
        reader.put(0x100,struct.pack('<QQQH2xb3x',base+0x900,base+0x200,123,0,1))
        reader.put(0x200,struct.pack('<Q',base+0x300));reader.put(0x300,b'models/control.vmdl\0')
        system=dict(system=base+0x1000,type_table_offset=80,type_record_size=168)
        reader.put(0x1000+80+168,b'vmat\0\0\0\0')
        with self.assertRaises(ValueError): binding_metadata(reader,base+0x100,system)


if __name__=='__main__': unittest.main()
