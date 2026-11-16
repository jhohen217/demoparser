from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch
from . import readonly_pose_2000943_v1 as target
from . import readonly_scene_owner_2000943_v1 as owners


class TypedObserverModelProbeTests(unittest.TestCase):
    def setUp(self):
        self.base=0x100000;self.entity=0x800000;self.scene=0x900000;self.chunk=0xa00000
        self.index=74;self.full=(781<<15)|self.index;self.wire=(781<<14)|self.index
        self.record=self.chunk+112*self.index;self.field=self.base+0x5000
        self.profile=dict(expected_type='.?AVC_CSObserverPawn@@',expected_scene_type='.?AVCSkeletonInstance@@',
            vtables=dict(entity=0x1000,scene=0x2000),effects_field=dict(offset=0x52c,field_record_rva='0x5000'))
        self.identity=dict(rtti=dict(type_name=self.profile['expected_type']))
        self.scene_type=dict(type_name=self.profile['expected_scene_type'])
        self.pointers={self.base+target.CHUNKS:0xb00000,0xb00000:self.chunk,
            self.entity:self.base+0x1000,self.entity+0x330:self.scene,self.scene+0x30:self.entity,self.field:0xc00000}
        self.numbers={self.record+16:self.full,self.field+16:0x52c,self.entity+0x52c:32,self.scene+0x38:0}
        self.model=Mock(return_value=dict(entity=self.entity,scene=self.scene,resource_binding_present=False))
        self.reader=SimpleNamespace(client=self.base,static_model_entity=self.model)
        for p in [patch.object(target,'pointer',side_effect=lambda _,address,*args:self.pointers[address]),
                  patch.object(target,'number',side_effect=lambda _,address,*args:self.numbers[address]),
                  patch.object(target,'resolve',return_value=(self.entity,self.record)),
                  patch.object(target,'string',return_value='m_fEffects'),
                  patch.object(owners,'scene_owner',side_effect=lambda *args:self.identity),
                  patch.object(owners,'object_rtti',side_effect=lambda *args:self.scene_type)]:
            p.start();self.addCleanup(p.stop)

    def test_observer_effects_and_null_binding_are_preserved(self):
        row=target.OwnedReader.observer_model_entity(self.reader,self.index,self.wire,self.profile)
        self.assertEqual(row['effects'],32);self.assertFalse(row['resource_binding_present'])
        self.model.assert_called_once()

    def test_plain_node_is_never_read_with_skeleton_offsets(self):
        self.scene_type=dict(type_name='.?AVCGameSceneNode@@')
        with self.assertRaisesRegex(ValueError,'skeleton class'):
            target.OwnedReader.observer_model_entity(self.reader,self.index,self.wire,self.profile)
        self.model.assert_not_called()

    def test_different_generation_or_effects_schema_is_rejected(self):
        with self.assertRaisesRegex(ValueError,'entity differs'):
            target.OwnedReader.observer_model_entity(self.reader,self.index,self.wire+16384,self.profile)
        self.numbers[self.field+16]=0x530
        with self.assertRaisesRegex(ValueError,'effects field'):
            target.OwnedReader.observer_model_entity(self.reader,self.index,self.wire,self.profile)


if __name__=='__main__':unittest.main()
