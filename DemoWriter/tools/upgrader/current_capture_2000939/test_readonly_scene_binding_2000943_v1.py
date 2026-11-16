import unittest
from unittest.mock import patch
from types import SimpleNamespace
from . import readonly_pose_2000943_v1 as target
from . import readonly_scene_owner_2000943_v1 as owners


class NullableSceneBindingTests(unittest.TestCase):
    def setUp(self):
        self.scene=0x100000;self.vtable=0x200000
        self.memory={self.scene+0x30:0,self.scene+0x38:0,self.scene+0x103:0,
                     self.scene+0x1e0:0,self.scene+0x1e8:0,self.scene+0x1d4:0,self.scene+0x348:1}
        self.reader=SimpleNamespace()
        for p in [patch.object(target,'pointer',return_value=self.vtable),
                  patch.object(target,'number',side_effect=lambda _,address,*args:self.memory[address]),
                  patch.object(target,'string',return_value='weapons/models/awp/weapon_snip_awp.vmdl')]:
            p.start();self.addCleanup(p.stop)

    def test_null_child_binding_is_explicit_not_a_whole_tree_failure(self):
        row=target.OwnedReader.scene_model(self.reader,self.scene,{self.vtable})
        self.assertFalse(row['resource_binding_present'])
        self.assertIsNone(row['model_name']);self.assertIsNone(row['model_bone_count'])

    def test_nonnull_binding_requires_model_name(self):
        self.memory.update({self.scene+0x1e0:0x300000,0x300000:0x400000,0x400178:7})
        with self.assertRaisesRegex(ValueError,'no model name'):
            target.OwnedReader.scene_model(self.reader,self.scene,{self.vtable})
        self.memory[self.scene+0x1e8]=0x500000
        row=target.OwnedReader.scene_model(self.reader,self.scene,{self.vtable})
        self.assertTrue(row['resource_binding_present']);self.assertEqual(row['model_bone_count'],7)

    def test_unrecognized_vtable_still_refuses_model_reads(self):
        row=target.OwnedReader.scene_model(self.reader,self.scene,set())
        self.assertIn('model_read_refused',row);self.assertNotIn('model_binding',row)

    def test_owner_render_flags_and_attachment_use_schema_offsets(self):
        entity=0x300000;self.memory.update({self.scene+0x30:entity,entity+0x330:self.scene,
                                          entity+0x52c:32,entity+0x56a:1,self.scene+0x100:4})
        self.reader.field=lambda cls,name:dict(m_fEffects=0x52c,m_bRenderWithViewModels=0x56a,m_nParentAttachmentOrBone=0x100)[name]
        with patch.object(owners,'scene_owner',return_value=dict(rtti=dict(type_name='.?AVC_CS2HudModelWeapon@@'))):
            row=target.OwnedReader.scene_model(self.reader,self.scene,{self.vtable})
        self.assertEqual(row['effects'],32);self.assertTrue(row['render_with_viewmodels']);self.assertEqual(row['parent_attachment'],4)


if __name__=='__main__':unittest.main()
