import json
import struct
import unittest
from unittest.mock import patch

from tools.weapon_zoo import read_owned_awp_phase_operands_14188_v5 as m
from tools.weapon_zoo.test_read_owned_awp_phase_operands_14188_v4 import fixture as parent_fixture


def fixture():
    r, args, awp_scene, awp_bones, awp_mask = parent_fixture()
    record = args[6]
    client, size, system = args[2], args[3], args[1]
    owner = record['presentation']['owner']
    pawn = int(owner['entity'], 0)
    body, scene = 0x2D100000, 0x2D200000
    bones, mask = 0x2D300000, 0x2D400000
    model_addr = 0x2D500003
    # Synthetic current-client RTTI/COL rows exercise the same production RTTI reader.
    body_vt, body_col, body_type = 0x16000, 0x17000, 0x18000
    r.u(pawn + 48, body)
    r.u(pawn + 816, scene)
    r.u(body, client + body_vt)
    r.u(client + body_vt - 8, client + body_col)
    r.put(client + body_col, struct.pack('<6I', 1, 0, 0, body_type, 0x888, body_col))
    r.names[client + body_type + 16] = m.BODY_COMPONENT_RTTI

    scene_vt, scene_col = m.SCENE_TYPES['.?AVCSkeletonInstance@@']
    proof = json.loads(m.SCENE_PROOF.read_text(encoding='utf-8'))
    scene_row = next(row for row in proof['rows'] if row['name'] == '.?AVCSkeletonInstance@@'
                     and row['object_suboffset'] == 0 and int(row['locator_rva'], 0) == scene_col)
    scene_type = int(scene_row['type_rva'], 0)
    r.u(scene, client + scene_vt)
    r.u(client + scene_vt - 8, client + scene_col)
    r.put(client + scene_col, struct.pack('<6I', 1, 0, 0, scene_type, 0x888, scene_col))
    r.names[client + scene_type + 16] = '.?AVCSkeletonInstance@@'
    r.u(scene + 48, pawn)
    r.u(scene + 56, 0)
    r.u(scene + 320 + 168, model_addr)
    r.names[model_addr] = m.SAS_MODEL
    r.u(scene + 0x1D4, 94, 'H')
    r.u(scene + 0x1C0, bones)
    r.u(scene + 0x1C8, mask)
    r.put(mask, struct.pack('<3I', 1, 0, 0))
    r.put(scene + 184, struct.pack('<3f', 147.5, 0.0, 0.0))
    r.put(scene + 200, struct.pack('<3f', 10.0, 20.0, 30.0))
    r.put(scene + 212, struct.pack('<3f', 147.5, 0.0, 0.0))
    r.put(scene + 320 + 232, struct.pack('<3f', 0.0, 0.0, -5.9769287))
    r.u(scene + 320 + 244, 7, 'I')
    r.put(bones, struct.pack('<8f', 0.0, 0.0, -5.9769, 1.0, 0.0, 0.0, 0.0, 1.0))
    return r, args, scene, bones, mask, pawn, system, client, size


class OwnerBodyOperands(unittest.TestCase):
    def test_real_v4_sample_path_adds_exact_two_pass_owner_body_fields(self):
        r, args, scene, bones, mask, pawn, *_ = fixture()
        result = m.sample_with_operands(*args)
        self.assertTrue(result['original_sample_stable'])
        self.assertTrue(result['provider_chain_stable'])
        body = result['root_scene_operands']['owner_body_operands']
        self.assertTrue(body['two_pass_equal'])
        self.assertEqual(body['before']['owner_identity']['handle'], args[6]['presentation']['owner_handle'])
        self.assertEqual(body['before']['owner_model'], m.SAS_MODEL)
        self.assertEqual(body['before']['bone_count'], 94)
        self.assertEqual(body['before']['root_bone'], {'name': 'root_motion', 'index': 0,
                                                       'parent': -1, 'valid': True})
        self.assertEqual(body['before']['m_angRotation_f32'], [147.5, 0.0, 0.0])
        self.assertEqual(body['before']['model_state_root_offsets_f32'], [0.0, 0.0, -5.9769287109375])
        self.assertEqual(body['before']['root_offset_reset_serial_u32'], 7)
        self.assertEqual(body['before']['scene_parent'], '0x0')
        self.assertFalse(body['native_acceptance'])
        self.assertEqual(m.v4.root_scene_operands, m.ORIGINAL_ROOT_SCENE)
        self.assertIs(m.v4.v2.raw_operands, m.v4.ORIGINAL_RAW)

    def test_owner_model_parent_root_bit_and_rtti_are_required(self):
        for kind in ('model', 'parent', 'mask', 'scene_rtti', 'body_rtti'):
            with self.subTest(kind=kind):
                r, args, scene, bones, mask, pawn, *_ = fixture()
                if kind == 'model':
                    name = 0x2D500003
                    r.names[name] = 'agents/models/tm_phoenix/tm_phoenix.vmdl'
                elif kind == 'parent':
                    r.u(scene + 56, 0x2D600000)
                elif kind == 'mask':
                    r.u(mask, 0, 'I')
                elif kind == 'scene_rtti':
                    r.names[args[2] + 0x22C0E78 + 16] = '.?AVCGameSceneNode@@'
                else:
                    r.names[args[2] + 0x18000 + 16] = '.?AVCBodyComponentSkeletonInstance@@'
                with self.assertRaises(ValueError):
                    m.sample_with_operands(*args)
                self.assertEqual(m.v4.root_scene_operands, m.ORIGINAL_ROOT_SCENE)
                self.assertIs(m.v4.v2.raw_operands, m.v4.ORIGINAL_RAW)

    def test_mutation_between_body_passes_is_retained_and_rejected(self):
        r, args, scene, *_ = fixture()
        address = scene + 320 + 232
        original = r.read
        changed = False
        def drifting_read(a, n):
            nonlocal changed
            data = original(a, n)
            if a == address and not changed:
                changed = True
                r.put(address, struct.pack('<3f', 0.0, 0.0, -6.0))
            return data
        r.read = drifting_read
        with self.assertRaisesRegex(ValueError, 'body/scene/root operands moved'):
            m.sample_with_operands(*args)
        self.assertEqual(m.v4.root_scene_operands, m.ORIGINAL_ROOT_SCENE)
        self.assertIs(m.v4.v2.raw_operands, m.v4.ORIGINAL_RAW)

    def test_actual_capture_restores_all_callbacks_on_success_and_failure(self):
        for fail in (False, True):
            with self.subTest(fail=fail):
                r, args, scene, bones, mask, *_ = fixture()
                if fail:
                    r.u(mask, 0, 'I')
                def fake_capture(unused):
                    self.assertIs(m.v4.v2.sample_with_operands, m.sample_with_operands)
                    observation = m.v4.v2.sample_with_operands(*args)
                    return {'source_pins': {}, 'observation': observation}
                with patch.object(m.v4.v2, 'capture', fake_capture):
                    if fail:
                        with self.assertRaisesRegex(ValueError, 'root_motion valid bit'):
                            m.capture(None)
                    else:
                        output = m.capture(None)
                        self.assertEqual(output['schema'], 'owned-awp-phase-root-owner-body-operands.14188.v5')
                        self.assertFalse(output['owner_body_scope']['physical_acceptance'])
                self.assertIs(m.v4.v2.sample_with_operands, m.ORIGINAL_SAMPLE)
                self.assertEqual(m.v4.root_scene_operands, m.ORIGINAL_ROOT_SCENE)
                self.assertFalse(m._capture_active)
                self.assertFalse(m._sample_active)

    def test_proof_offsets_and_exact_model_are_rejoined(self):
        schema, model, pins = m.verify()
        self.assertEqual(schema['CModelState']['fields']['m_flRootBoneOffset_z'], 240)
        self.assertEqual(model['model'], m.SAS_MODEL)
        self.assertEqual(model['names'][0], 'root_motion')
        self.assertEqual(pins[str(m.SAS_MANIFEST.resolve())], m.SAS_MANIFEST_SHA)


if __name__ == '__main__':
    unittest.main()
