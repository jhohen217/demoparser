import copy
import importlib.util
import json
import pathlib
import unittest

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
spec = importlib.util.spec_from_file_location("eflags_refresh_v1", HERE / "qualify_native_eflags_refresh_14188_v1.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

RAW = ROOT / ".scratch/final-14188-backward-hud-world-v2-root/backward-1549-target-298.json"
PROOF = ROOT / "reports/build-transition-14188-20261001/eflags-native-refresh-proof-v1.json"


def fixture():
    return json.loads(RAW.read_text(encoding="utf-8-sig"))


def target(snapshot):
    return next(row for row in snapshot["world_weapons"] if row["identity"]["index"] == 783)


class NativeEflagsRefreshTests(unittest.TestCase):
    def test_actual_1549_census_qualifies_only_additional_identity_scope(self):
        raw = fixture()
        original = copy.deepcopy(raw)
        result = mod.qualify(raw, PROOF)
        self.assertFalse(result["raw_strict_comparison"]["verified"])
        self.assertEqual(result["raw_strict_comparison"]["failed_comparisons"], 1)
        self.assertTrue(result["additional_identity_comparison_qualified"])
        self.assertEqual(result["raw_xor_hex"], "0x18000")
        self.assertFalse(result["body_pose_gpu_or_presentation_acceptance"])
        self.assertEqual(raw, original, "qualification must not rewrite the archived strict result")

    def test_owner_serial_model_and_other_flag_mutations_fail_closed(self):
        mutations = {
            "owner": lambda r: target(r["after"])["presentation"].update(owner_handle=123),
            "serial": lambda r: target(r["after"])["identity"].update(handle=mod.TARGET_FULL_HANDLE + 1),
            "model": lambda r: target(r["after"])["presentation"].update(scene_model_name="weapons/other.vmdl"),
            "other_flag": lambda r: target(r["after"])["presentation"].update(entity_effects_raw_u32=1),
        }
        for label, mutate in mutations.items():
            with self.subTest(label=label):
                raw = fixture()
                mutate(raw)
                with self.assertRaises(mod.QualificationError):
                    mod.qualify(raw, PROOF)

    def test_missing_record_and_invalid_uint32_fail_closed(self):
        raw = fixture()
        raw["after"]["world_weapons"] = [row for row in raw["after"]["world_weapons"] if row["identity"]["index"] != 783]
        with self.assertRaisesRegex(mod.QualificationError, "record count changed"):
            mod.qualify(raw, PROOF)

        raw = fixture()
        target(raw["after"])["presentation"]["entity_eflags_raw_u32"] = "33837058"
        with self.assertRaises(mod.QualificationError):
            mod.qualify(raw, PROOF)

    def test_stale_or_wrong_client_proof_pin_is_rejected(self):
        raw = fixture()
        with self.assertRaisesRegex(mod.QualificationError, "proof SHA-256"):
            mod.qualify(raw, PROOF, expected_proof_sha256="0" * 64)
        with self.assertRaisesRegex(mod.QualificationError, "current client"):
            mod.qualify(raw, PROOF, expected_client_sha256="0" * 64)


if __name__ == "__main__":
    unittest.main(verbosity=2)
