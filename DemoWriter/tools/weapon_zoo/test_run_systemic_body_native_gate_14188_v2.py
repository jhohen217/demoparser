from __future__ import annotations

import unittest
from pathlib import Path
import tempfile
import json
from unittest import mock

from tools.weapon_zoo import run_systemic_body_native_gate_14188_v2 as gate


class SystemicNativeGateTests(unittest.TestCase):
    def test_schedule_is_exact_template_with_only_mapping_receipt_rebound(self):
        digest = 'A' * 64
        path = gate.ROOT / '.scratch' / 'fake-systemic-admission.json'
        actual = gate.expected_schedule(path, digest)
        expected = gate.read(gate.TEMPLATE)
        expected['mapping_proof'] = {'path': str(path.resolve()), 'sha256': digest}
        self.assertEqual(actual, expected)
        self.assertEqual(actual['samples'][0]['tick'], 1549)
        self.assertEqual(actual['observer_control_index'], 298)

    def test_wrong_schedule_sample_is_not_admitted(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'schedule.json'
            original = gate.expected_schedule(gate.ROOT / '.scratch' / 'fake-admission.json', 'B' * 64)
            original['samples'][0]['tick'] = 1550
            path.write_text(json.dumps(original), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'exact Attachment15'):
                gate.validate_schedule_file(path, gate.ROOT / '.scratch' / 'fake-admission.json', 'B' * 64)

    def test_actual_v20_ancestry_prepare_is_read_only_and_manifest_bound(self):
        v1, v2, startup, _, manifest_v3 = gate.modules()
        manifest = gate.REPORTS / 'clean-recovery-diagnostic-manifest-v1/manifest-event76277-current.json'
        manifest_sha = gate.sha(manifest)
        out = gate.ROOT / '.scratch' / 'systemic-native-prepare-test-no-create'
        self.assertFalse(out.exists())
        base, verifier, *_ = gate.load_systemic_base(v1, v2, startup, manifest_v3,
                                                    manifest, manifest_sha, runtime=False)
        self.assertEqual(base.READER.resolve(), (base.HERE / 'read_owned_world_14188_v7.py').resolve())
        self.assertEqual(Path(base.root_only_capture.__file__).resolve(), gate.ROOT_METRIC.resolve())
        plan = manifest_v3.prepare(
            base, verifier, 'v20', manifest, manifest_sha, out, gate.BASE, gate.BASE_SHA,
            gate.BASE_SCHEDULE, 'diagnostic', gate.BASE_PROOF, gate.BASE_PROOF_SHA, 'standard')
        self.assertEqual(plan['schema'], gate.PLAN_SCHEMA)
        self.assertEqual(plan['candidate_sha256'], gate.BASE_SHA)
        self.assertEqual(plan['recovery_context_admission']['expected_nvidia_event_record_id'], 76277)
        self.assertEqual(plan['root_only_metric_sha256'], gate.ROOT_METRIC_SHA)
        self.assertEqual(plan['manifest_adapter_v3_sha256'], gate.V3_SHA)
        self.assertFalse(out.exists())
        self.assertFalse(plan.get('native_success_inherited', False))

    def test_actual_systemic_prepare_composes_v3_root_metric_without_creating_output(self):
        v1, v2, startup, _, manifest_v3 = gate.modules()
        manifest = gate.REPORTS / 'clean-recovery-diagnostic-manifest-v1/manifest-event76277-current.json'
        manifest_sha = gate.sha(manifest)
        out = gate.ROOT / '.scratch' / 'systemic-native-v3-prepare-boundary-test'
        self.assertFalse(out.exists())
        with tempfile.TemporaryDirectory() as td:
            candidate = Path(td) / 'candidate.dem'
            candidate.write_bytes(b'CPU fixture only')
            with mock.patch.object(gate, 'CANDIDATE', candidate), \
                 mock.patch.object(gate, '_admission', return_value={
                     'native_execution': False, 'native_acceptance': False,
                     'physical_acceptance': False, 'acceptance': False}), \
                 mock.patch.object(gate, 'validate_schedule_file'):
                base, verifier, *_ = gate.load_systemic_base(
                    v1, v2, startup, manifest_v3, manifest, manifest_sha, runtime=False)
                plan = gate.prepare(
                    base, verifier, v1, v2, startup, manifest_v3, manifest, manifest_sha,
                    out, candidate, gate.sha(candidate), gate.TEMPLATE,
                    gate.BASE_PROOF, gate.sha(gate.BASE_PROOF), gate.BASE, gate.TEMPLATE, gate.BASE_PROOF)
            self.assertEqual(plan['candidate_sha256'], gate.sha(candidate))
            self.assertEqual(plan['manifest_adapter_v3_sha256'], gate.V3_SHA)
            self.assertEqual(plan['root_only_metric_sha256'], gate.ROOT_METRIC_SHA)
            self.assertEqual(plan['systemic_native_adapter_sha256'], gate.sha(Path(__file__).with_name(
                'run_systemic_body_native_gate_14188_v2.py')))
            self.assertFalse(plan['native_success_inherited'])
            self.assertFalse(plan['acceptance'])
            self.assertIn(str(gate.V3_PATH.resolve()), plan['pins'])
            self.assertIn(str(gate.ROOT_METRIC.resolve()), plan['pins'])
        self.assertFalse(out.exists())

    def test_runtime_load_binds_only_pinned_world8_and_startup(self):
        v1, v2, startup, _, manifest_v3 = gate.modules()
        manifest = gate.REPORTS / 'clean-recovery-diagnostic-manifest-v1/manifest-event76277-current.json'
        base, _, *_ = gate.load_systemic_base(v1, v2, startup, manifest_v3,
                                             manifest, gate.sha(manifest), runtime=True)
        self.assertEqual(base.READER.resolve(), gate.WORLD.resolve())
        self.assertIs(base.parent.cadence.startup, startup.pause_first_load)
        self.assertEqual(Path(base.root_only_capture.__file__).resolve(), gate.ROOT_METRIC.resolve())
        self.assertEqual(Path(base.bone_metric.__file__).resolve(), gate.ROOT_METRIC.resolve())

    def test_manifest_hash_mismatch_refuses_before_loading_backend(self):
        v1, v2, startup, _, manifest_v3 = gate.modules()
        manifest = gate.REPORTS / 'clean-recovery-diagnostic-manifest-v1/manifest-event76277-current.json'
        with self.assertRaisesRegex(ValueError, 'manifest'):
            gate.load_systemic_base(v1, v2, startup, manifest_v3, manifest, '0' * 64, runtime=False)

    def test_actual_root_only_capture_path_preserves_unrequested_bones(self):
        v1, v2, startup, _, manifest_v3 = gate.modules()
        manifest = gate.REPORTS / 'clean-recovery-diagnostic-manifest-v1/manifest-event76277-current.json'
        base, _, *_ = gate.load_systemic_base(v1, v2, startup, manifest_v3,
                                             manifest, gate.sha(manifest), runtime=True)
        models = base.bone_metric.models()
        model = next(row for row in models if row['model'] == 'weapons/models/knife/knife_ursus/weapon_knife_ursus.vmdl')
        eye = [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0]
        measured = {'all_bones_valid': False, 'row': {
            'bone_order_sha256': model['bone_order_sha256'], 'bone_count': 3,
            'valid_mask': [3], 'transforms': [eye, eye, eye]}}
        weapon_row = {'presentation': {'scene_model_name': model['model']}}
        qualified = base.root_only_capture.qualify_capture(measured, weapon_row, models)
        self.assertTrue(qualified['qualified'])
        self.assertFalse(qualified['all_bones_valid_original'])
        self.assertEqual(qualified['valid_mask_words_u32'], [3])
        self.assertEqual(qualified['required_named_root_index'], 0)
        self.assertEqual(qualified['invalid_bone_indices'], [2])
        self.assertEqual(qualified['invalid_bone_names'], [model['names'][2]])

        missing_root = {'all_bones_valid': False, 'row': {
            'bone_order_sha256': model['bone_order_sha256'], 'bone_count': 3,
            'valid_mask': [2], 'transforms': [eye, eye, eye]}}
        with self.assertRaisesRegex(ValueError, 'Required named weapon root is invalid'):
            base.root_only_capture.qualify_capture(missing_root, weapon_row, models)

        body_row = {'pawn': {'full_handle': 123}, **weapon_row}
        with self.assertRaisesRegex(ValueError, 'weapon-capture-only'):
            base.root_only_capture.qualify_capture(measured, body_row, models)


if __name__ == '__main__':
    unittest.main()
