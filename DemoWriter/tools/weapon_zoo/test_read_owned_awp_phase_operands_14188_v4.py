"""Real V2/V1 identity acquisition and sample paths; only memory I/O is replaced."""
import struct
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.weapon_zoo import read_owned_awp_phase_operands_14188_v4 as m
from tools.weapon_zoo.test_read_owned_awp_phase_operands_14188_v2 import fixture as parent_fixture


def fixture():
    r, args, controller, holder, entity = parent_fixture()
    scene = int(args[6]['presentation']['scene'], 0)
    bones, mask = 0x2E000000, 0x2F000000
    r.u(scene + 0x1C0, bones)
    r.u(scene + 0x1C8, mask)
    r.u(scene + 0x1D4, 7, 'H')
    r.u(mask, 3, 'I')
    r.put(scene + 0x10, struct.pack('<8f', 1, 2, 3, 1, 0, 0, 0, 1))
    r.put(bones, struct.pack('<8f', 4, 5, 6, 1, 0, 0, 0, 1))
    return r, args, scene, bones, mask


class RootSceneOperands(unittest.TestCase):
    def test_actual_parent_sample_keeps_phase_and_typed_root_raw(self):
        r, args, scene, bones, mask = fixture()
        result = m.sample_with_operands(*args)
        self.assertTrue(result['original_sample_stable'])
        self.assertTrue(result['provider_chain_stable'])
        self.assertEqual(result['phase_operands']['controller_c8']['f32'], 0.25)
        root = result['root_scene_operands']
        self.assertEqual(root['before'], root['after'])
        self.assertEqual(root['before']['scene_transform']['position_f32'], [1, 2, 3])
        self.assertEqual(root['before']['evaluated_root_bone']['raw_hex'],
                         struct.pack('<8f', 4, 5, 6, 1, 0, 0, 0, 1).hex())
        self.assertEqual(root['before']['unused_invalid_bone_indices'], [2, 3, 4, 5, 6])
        self.assertFalse(root['render_output_basis_read'])
        self.assertFalse(root['physical_acceptance'])
        self.assertIs(m.v2.raw_operands, m.ORIGINAL_RAW)

    def test_moving_bone_or_mask_pointer_is_refused(self):
        for address_kind in ('bone', 'mask'):
            with self.subTest(address_kind=address_kind):
                r, args, scene, bones, mask = fixture()
                original = r.read
                done = False
                def read(address, size):
                    nonlocal done
                    raw = original(address, size)
                    if address == bones and not done:
                        done = True
                        if address_kind == 'bone':
                            r.u(scene + 0x1C0, bones + 0x100)
                            r.put(bones + 0x100, original(bones, 32))
                        else:
                            r.u(scene + 0x1C8, mask + 0x100)
                            r.u(mask + 0x100, 3, 'I')
                    return raw
                r.read = read
                with self.assertRaisesRegex(ValueError, 'operand bytes moved') as caught:
                    m.sample_with_operands(*args)
                self.assertIsNotNone(caught.exception.root_scene_operand_evidence['after'])
                self.assertIs(m.v2.raw_operands, m.ORIGINAL_RAW)

    def test_wrong_count_missing_root_and_nonfinite_are_refused(self):
        for mode in ('count', 'mask', 'scene_nan', 'root_nan'):
            with self.subTest(mode=mode):
                r, args, scene, bones, mask = fixture()
                if mode == 'count': r.u(scene + 0x1D4, 8, 'H')
                elif mode == 'mask': r.u(mask, 2, 'I')
                elif mode == 'scene_nan': r.u(scene + 0x20, 0x7FC00000, 'I')
                else: r.u(bones, 0x7F800000, 'I')
                with self.assertRaises(ValueError): m.sample_with_operands(*args)
                self.assertIs(m.v2.raw_operands, m.ORIGINAL_RAW)

    def test_actual_parent_generation_guard_not_replaced(self):
        r, args, scene, bones, mask = fixture()
        original = r.read
        def read(address, size):
            raw = original(address, size)
            if address == bones:
                entity = int(args[6]['identity']['entity'], 0)
                r.u(entity + 0x520, 0xFFFFFFFF, 'I')
            return raw
        r.read = read
        with self.assertRaisesRegex(ValueError, 'owner'): m.sample_with_operands(*args)
        self.assertIs(m.v2.raw_operands, m.ORIGINAL_RAW)

    def test_actual_byte_drift_both_operands_retained(self):
        r, args, scene, bones, mask = fixture()
        original = r.read
        def read(address, size):
            raw = original(address, size)
            if address == bones: r.u(bones, 7, 'f')
            return raw
        r.read = read
        with self.assertRaisesRegex(ValueError, 'operand bytes moved') as caught:
            m.sample_with_operands(*args)
        evidence = caught.exception.root_scene_operand_evidence
        self.assertEqual(evidence['before']['evaluated_root_bone']['position_f32'][0], 4)
        self.assertEqual(evidence['after']['evaluated_root_bone']['position_f32'][0], 7)

    def test_capture_restores_callback_after_real_sample_success_or_failure(self):
        for fail in (False, True):
            with self.subTest(fail=fail):
                r, args, scene, bones, mask = fixture()
                if fail: r.u(mask, 0, 'I')
                def capture(unused):
                    self.assertIs(m.v2.sample_with_operands, m.sample_with_operands)
                    observation = m.v2.sample_with_operands(*args)
                    return {'source_pins': {}, 'observation': observation}
                with patch.object(m.v2, 'capture', capture):
                    if fail:
                        with self.assertRaisesRegex(ValueError, 'validity bit'): m.capture(None)
                    else:
                        result = m.capture(None)
                        self.assertEqual(result['schema'], 'owned-awp-phase-root-scene-operands.14188.v4')
                self.assertIs(m.v2.sample_with_operands, m.ORIGINAL_SAMPLE)
                self.assertIs(m.v2.raw_operands, m.ORIGINAL_RAW)
                self.assertFalse(m._capture_active)
                self.assertFalse(m._sample_active)

    def test_foreign_callbacks_refused_without_overwriting_them(self):
        r, args, *_ = fixture()
        foreign = lambda *a: None
        with patch.object(m.v2, 'raw_operands', foreign):
            with self.assertRaisesRegex(ValueError, 'Foreign'): m.sample_with_operands(*args)
            self.assertIs(m.v2.raw_operands, foreign)
        with patch.object(m.v2, 'sample_with_operands', foreign):
            with self.assertRaisesRegex(ValueError, 'Foreign'): m.capture(None)
            self.assertIs(m.v2.sample_with_operands, foreign)

    def test_unaligned_character_address_passes_actual_parent_and_root_sample(self):
        r, args, scene, bones, mask = fixture()
        name = 0x2C000003
        r.u(scene + 0x1E8, name)
        r.names[name] = m.v2.v1.AWP_MODEL
        result = m.sample_with_operands(*args)
        self.assertEqual(result['root_scene_operands']['before']['model'], m.v2.v1.AWP_MODEL)

    def test_main_retains_original_failure_with_real_exclusive_sidecar_writer(self):
        with tempfile.TemporaryDirectory(prefix='awp-v4-reader-test-', dir=m.ROOT / '.scratch') as folder:
            output = Path(folder) / 'result.json'
            original = ValueError('intentional root observation failure')
            original.root_scene_operand_evidence = {'before': None, 'after': None}
            argv = ['reader', '--pid', '1', '--expected-process-start-utc-ticks', '2',
                    '--owner-token', 'test', '--target-index', '493',
                    '--binding-receipt', str(Path(folder) / 'binding.json'),
                    '--binding-receipt-sha256', 'A' * 64, '--output', str(output)]
            with patch.object(m.sys, 'argv', argv), patch.object(m, 'capture', side_effect=original):
                with self.assertRaises(ValueError) as caught:
                    m.main()
            self.assertIs(caught.exception, original)
            self.assertFalse(output.exists())
            sidecar = output.with_name(output.name + '.failure.json')
            evidence = json.loads(sidecar.read_text(encoding='utf-8'))
            self.assertEqual(evidence['original_output'], str(output))
            self.assertEqual(evidence['error']['message'], str(original))
            self.assertTrue(evidence['measurement_unadmitted'])
            self.assertFalse(evidence['acceptance'])

    def test_pinned_layout_model_and_parent_verify(self):
        self.assertEqual(len(m.verify()), 5)


if __name__ == '__main__': unittest.main()
