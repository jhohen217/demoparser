import struct
import unittest

from . import readonly_scene_metadata_v1 as metadata
from .current_capture_2000939.readonly_pose_2000943_v1 import OwnedReader, projected_handle, leaf_i32_member, CHUNKS


class Memory:
    def __init__(self):
        self.data = bytearray(0x80000)

    def put(self, address, fmt, *values):
        struct.pack_into('<'+fmt, self.data, address, *values)

    def text(self, address, value):
        raw = value.encode()+b'\0'
        self.data[address:address+len(raw)] = raw

    def read_bytes(self, address, size):
        return bytes(self.data[address:address+size])


class SceneMetadataTests(unittest.TestCase):
    def test_static_model_missing_binding_is_explicit_and_generation_is_checked(self):
        mem,scene,entity=self.model();index=95;full=(327<<15)|index;record=0x30000+112*index
        mem.put(0x20000,'Q',0x30000);mem.put(record,'Q',entity);mem.put(record+16,'I',full)
        mem.put(entity+16,'Q',record)
        reader=OwnedReader.__new__(OwnedReader);reader.client=0x10000000
        reader.read_bytes=lambda address,size:struct.pack('<Q',0x20000) if address==reader.client+CHUNKS else mem.read_bytes(address,size)
        vtables=dict(entity=0x17000,scene=0x18000)
        mem.put(entity,'Q',reader.client+vtables['entity']);mem.put(scene,'Q',reader.client+vtables['scene'])
        self.assertTrue(reader.static_model_entity(index,projected_handle(full),vtables)['resource_binding_present'])
        mem.put(0x12000,'Q',0)
        self.assertFalse(reader.static_model_entity(index,projected_handle(full),vtables)['resource_binding_present'])
        mem.put(record+16,'I',full+(1<<15))
        self.assertFalse(reader.source_generation_presence(index,projected_handle(full))['source_generation_present'])
        with self.assertRaisesRegex(ValueError,'generation differs'):
            reader.static_model_entity(index,projected_handle(full),vtables)

    def test_tick_getter_whitelist_rejects_nonleaf_and_negative_member(self):
        self.assertEqual(leaf_i32_member(bytes.fromhex('8b8134020000c3')),0x234)
        self.assertEqual(leaf_i32_member(bytes.fromhex('8b4124c3')),0x24)
        for raw in ('8b81fcffffffc3','8b4130e900000000','e800000000c3'):
            with self.subTest(code=raw),self.assertRaises(ValueError):
                leaf_i32_member(bytes.fromhex(raw))

    def model(self):
        mem = Memory(); scene = 0x11000; entity = 0x60000
        mem.put(entity+0x330, 'Q', scene); mem.put(scene+0x30, 'Q', entity)
        mem.put(scene+0x1e0, 'Q', 0x12000); mem.put(0x12000, 'Q', 0x13000)
        mem.put(0x13000+0x178, 'i', 2); mem.put(scene+0x1d4, 'H', 2)
        mem.put(0x13000+0x168, 'Q', 0x14000); mem.put(0x13000+0x180, 'Q', 0x15000)
        mem.put(0x14000, 'QQ', 0x16001, 0x16021)
        mem.text(0x16001, 'root'); mem.text(0x16021, 'hand_R')
        mem.put(0x15000, 'hh', -1, 0)
        mem.put(scene+0x1e8, 'Q', 0x17001); mem.text(0x17001, 'agents/models/test.vmdl')
        mem.put(scene+0x1c0, 'Q', 0x18000)
        mem.put(0x18000, '8f', 1, 2, 3, 1, 0, 0, 0, 1)
        mem.put(0x18020, '8f', 1, 2, 20, 1, 0, 0, 0, 1)
        mem.put(scene+0xc8, '3f', 1, 2, 3)
        return mem, scene, entity

    def test_named_model_hierarchy_and_corrupt_parent_refusal(self):
        mem, scene, _ = self.model()
        result = metadata.bone_order(mem, scene)
        self.assertEqual(result['names'], ['root', 'hand_R'])
        self.assertEqual(result['parents'], [-1, 0])
        mem.put(0x15000, 'hh', 1, 0)
        with self.assertRaisesRegex(ValueError, 'cyclic'):
            metadata.bone_order(mem, scene)

    def test_model_scene_count_must_agree(self):
        mem, scene, _ = self.model()
        mem.put(scene+0x1d4, 'H', 3)
        with self.assertRaisesRegex(ValueError, 'count differs'):
            metadata.bone_order(mem, scene)

    def test_reused_entity_generation_cannot_resolve(self):
        mem = Memory(); index = 95; full = (327 << 15) | index
        record = 0x30000+112*index
        mem.put(0x20000, 'Q', 0x30000); mem.put(record, 'Q', 0x60000)
        mem.put(record+16, 'I', full); mem.put(0x60010, 'Q', record)
        self.assertEqual(metadata.resolve(mem, 0x20000, full), (0x60000, record))
        mem.put(record+16, 'I', full+(1 << 15))
        with self.assertRaisesRegex(ValueError, 'generation/backlink'):
            metadata.resolve(mem, 0x20000, full)

    def test_pose_records_require_valid_quaternions(self):
        mem, _, entity = self.model()
        reader = OwnedReader.__new__(OwnedReader)
        reader.read_bytes = mem.read_bytes
        self.assertEqual(reader.object_pose(entity)['bone_count'], 2)
        mem.put(0x18020+16, '4f', 0, 0, 0, 0)
        with self.assertRaisesRegex(ValueError, 'quaternion'):
            reader.object_pose(entity)

    def test_native_full_handle_projection_preserves_recorded_serial(self):
        self.assertEqual(projected_handle((327 << 15) | 95), 5357663)
        # Extra native serial bits are retained for live identity, but cannot be
        # recovered from the recording's 10-bit serial projection.
        self.assertEqual(projected_handle(((327+1024) << 15) | 95), 5357663)
        self.assertNotEqual(projected_handle((328 << 15) | 95), 5357663)

    def test_unknown_scene_vtable_refuses_model_cast(self):
        mem, scene, _ = self.model()
        mem.put(scene, 'Q', 0x1811110)
        reader = OwnedReader.__new__(OwnedReader); reader.read_bytes = mem.read_bytes
        row = reader.scene_model(scene, {0x1812220})
        self.assertIn('model_read_refused', row)
        self.assertNotIn('model_name', row)

    def test_child_model_may_have_no_entity_owner_without_inventing_one(self):
        mem, scene, _ = self.model()
        mem.put(scene, 'Q', 0x1811110); mem.put(scene+0x30, 'Q', 0)
        mem.put(scene+0x348, 'Q', 4)
        reader = OwnedReader.__new__(OwnedReader); reader.read_bytes = mem.read_bytes
        row = reader.scene_model(scene, {0x1811110})
        self.assertEqual(row['model_name'], 'agents/models/test.vmdl')
        self.assertEqual(row['mesh_group_mask'], 4)
        self.assertFalse(row['owner_entity_present'])
        self.assertIsNone(row['primary_scene_of_owner'])
        # Root pawn/weapon observations still enforce their owner backlinks.
        with self.assertRaisesRegex(ValueError, 'Invalid metadata pointer'):
            reader.object_pose(0x60000)

    def test_fast_pose_rechecks_model_identity_and_count(self):
        mem,scene,entity=self.model()
        mem.put(entity+0x30,'Q',0x19000)
        reader=OwnedReader.__new__(OwnedReader);reader.read_bytes=mem.read_bytes
        fields=('m_nAnimationAlgorithm','m_nSecondarySkeletonMasterCount',
                'm_nSerializePoseRecipeAG2ActiveSlot','m_nSerializePoseRecipeVersionAG2')
        reader._graph_offsets=dict(zip(fields,(0x18,0x50,0x3f8,0x3fc)))
        reader.clock=lambda:dict(pointer=0x70000,frame_candidate=20,tick_candidate=30)
        bound=dict(index=95,source_wire_handle=5357663,pawn_full_handle=(327<<15)|95,
                   active_weapon_full_handle=(50<<15)|123,pawn_entity=entity,weapon_entity=entity)
        reader.bound_actor=lambda index,wire:dict(bound)
        pose=reader.object_pose(entity)
        cached=dict(**bound,pawn=pose,weapon=pose)
        result=reader.fast_actor(cached)
        self.assertTrue(result['two_pass_equal'])
        self.assertEqual(result['pawn']['records'],pose['records'])
        mem.put(scene+0x1d4,'H',1)
        with self.assertRaisesRegex(ValueError,'model identity/count changed'):
            reader.fast_actor(cached)


if __name__ == '__main__':
    unittest.main()
