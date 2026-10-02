from __future__ import annotations

import unittest
from pathlib import Path
import tempfile
import json

from tools.weapon_zoo import run_systemic_body_native_gate_14188_v1 as gate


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
        v1, v2, startup, _ = gate.modules()
        manifest = gate.REPORTS / 'clean-recovery-diagnostic-manifest-v1/manifest-event76277-current.json'
        manifest_sha = gate.sha(manifest)
        out = gate.ROOT / '.scratch' / 'systemic-native-prepare-test-no-create'
        self.assertFalse(out.exists())
        base, verifier, *_ = gate.load_systemic_base(v1, v2, startup, manifest, manifest_sha, runtime=False)
        self.assertEqual(base.READER.resolve(), (base.HERE / 'read_owned_world_14188_v7.py').resolve())
        plan = v1._systemic_original_prepare(
            base, verifier, 'v20', manifest, manifest_sha, out, gate.BASE, gate.BASE_SHA,
            gate.BASE_SCHEDULE, 'diagnostic', gate.BASE_PROOF, gate.BASE_PROOF_SHA, 'standard')
        self.assertEqual(plan['schema'], gate.PLAN_SCHEMA)
        self.assertEqual(plan['candidate_sha256'], gate.BASE_SHA)
        self.assertEqual(plan['recovery_context_admission']['expected_nvidia_event_record_id'], 76277)
        self.assertFalse(out.exists())
        self.assertFalse(plan.get('native_success_inherited', False))

    def test_runtime_load_binds_only_pinned_world8_and_startup(self):
        v1, v2, startup, _ = gate.modules()
        manifest = gate.REPORTS / 'clean-recovery-diagnostic-manifest-v1/manifest-event76277-current.json'
        base, _, *_ = gate.load_systemic_base(v1, v2, startup, manifest, gate.sha(manifest), runtime=True)
        self.assertEqual(base.READER.resolve(), gate.WORLD.resolve())
        self.assertIs(base.parent.cadence.startup, startup.pause_first_load)

    def test_manifest_hash_mismatch_refuses_before_loading_backend(self):
        v1, v2, startup, _ = gate.modules()
        manifest = gate.REPORTS / 'clean-recovery-diagnostic-manifest-v1/manifest-event76277-current.json'
        with self.assertRaisesRegex(ValueError, 'manifest'):
            gate.load_systemic_base(v1, v2, startup, manifest, '0' * 64, runtime=False)


if __name__ == '__main__':
    unittest.main()
