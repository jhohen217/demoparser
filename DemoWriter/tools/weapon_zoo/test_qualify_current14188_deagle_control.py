from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("qualify_current14188_deagle_control.py")
spec = importlib.util.spec_from_file_location("qualify_current14188_deagle_control", SCRIPT)
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
assert spec.loader
spec.loader.exec_module(module)


class DeagleSourceTvQualificationTests(unittest.TestCase):
    def test_real_current_static_manifest_and_asset_proof_rehash(self):
        manifest_pin, inputs = module.validate_current_build_manifest(module.CURRENT_BUILD_MANIFEST)
        asset = module.validate_asset_proof(module.read_json(module.EXPECTED_ASSET_PROOF))
        self.assertEqual(manifest_pin["sha256"], module.CURRENT_BUILD_MANIFEST_SHA)
        self.assertEqual(len(inputs), 1 + 14 + 6)
        self.assertEqual(asset["expected_live_item_definition"], 1)
        self.assertEqual(asset["weapon_model_bone_count"], 7)
        self.assertIn("does not serialize", asset["item_definition_provenance"])

    def test_source_field_state_tracks_full_handle_writes(self):
        text = '''file demo\nentity 1, ticks 0..5\n1 field writes\n\n  tick 1\n    CCSPlayerPawn.m_hController U32(4294967295) path [94] bits 32:ffffffff\n  tick 2\n    CCSPlayerPawn.m_hController U32(12345) path [94] bits 32:39300000\n'''
        writes = module.parse_field_writes(text)
        self.assertEqual(module.state_at(writes, "m_hController", 1), "U32(4294967295)")
        self.assertEqual(module.state_at(writes, "m_hController", 3), "U32(12345)")
        with self.assertRaisesRegex(module.QualificationError, "no prior serialized write"):
            module.state_at(writes, "m_hModel", 1)

    def test_three_tick_run_requires_one_contiguous_identity(self):
        rows = []
        for tick in [4, 5, 6]:
            rows.append({"tick": str(tick), "pawn_entity": "15", "handle": "170001",
                         "weapon_entity": "821", "weapon_class": "CDEagle",
                         "subclass_id": str(module.EXPECTED_DEAGLE_SUBCLASS), "item_def_index": ""})
        rows.append(dict(rows[0]))  # repeated identical source report is deduplicated
        selected = module.find_three_tick_run(rows, 15)
        self.assertEqual([int(r["tick"]) for r in selected], [4, 5, 6])
        broken = [r for r in rows if r["tick"] != "5"]
        with self.assertRaisesRegex(module.QualificationError, "contiguous CDEagle run"):
            module.find_three_tick_run(broken, 15)

    def test_disagreeing_same_tick_identities_are_rejected(self):
        rows = []
        for tick in [4, 5, 6]:
            row = {"tick": str(tick), "pawn_entity": "15", "handle": "170001",
                   "weapon_entity": "821", "weapon_class": "CDEagle",
                   "subclass_id": str(module.EXPECTED_DEAGLE_SUBCLASS), "item_def_index": ""}
            rows.append(row)
            if tick == 5:
                rows.append({**row, "handle": "170002"})
        with self.assertRaisesRegex(module.QualificationError, "contiguous CDEagle run"):
            module.find_three_tick_run(rows, 15)

    def test_capture_result_requires_owned_normal_exit_and_port_31402(self):
        with tempfile.TemporaryDirectory() as td:
            demo = Path(td) / "control.dem"
            demo.write_bytes(b"demo")
            digest = module.sha256(demo)
            base = {"schema": module.CONTROL_SCHEMA, "status": "captured_pending_sourcetv_qualification",
                    "native_validation": "pending", "ownership_ready": True, "normal_quit_sent": True,
                    "exit_code": 0, "owned_pid_absent": True, "all_cs2_absent": True, "port_clear": True,
                    "exe": str(module.CURRENT_GAME_EXE), "exe_sha256": module.CURRENT_GAME_EXE_SHA,
                    "port": 31402, "argv": ["cs2.exe", "-netconport", "31402"],
                    "commands": [{"name": "record-start", "command": "tv_record control"},
                                 {"name": "give-deagle", "command": "give weapon_deagle"},
                                 {"name": "select-pistol", "command": "slot2"},
                                 {"name": "record-stop", "command": "tv_stoprecord"},
                                 {"name": "normal-quit", "command": "quit"}],
                    "demo": {"path": str(demo), "sha256": digest, "size": demo.stat().st_size}}
            module.validate_capture_result(base, demo, digest)
            for key, value in (("exit_code", 1), ("cleanup_error", "quit failed"), ("port", 31441)):
                changed = {**base, key: value}
                with self.subTest(key=key), self.assertRaises(module.QualificationError):
                    module.validate_capture_result(changed, demo, digest)

    def test_closed_census_requires_full_empty_lane_and_current_collector(self):
        manifest = module.read_json(module.CURRENT_BUILD_MANIFEST)
        census = {"schema": module.CENSUS_SCHEMA, "build_manifest_sha256": module.CURRENT_BUILD_MANIFEST_SHA,
                  "occupancy_and_known_baselines_clear": True, "apps": [], "ports": [],
                  "port_scope": "Local OR Remote ports 31339/31341/31402, ALL returned TCP states",
                  "baselines": [{"path": path, "expected_sha256": digest,
                                 "observed_sha256": digest, "matches": True}
                                for path, digest in module.CENSUS_BASELINES.items()],
                  "latest_all_nvidia_provider_event": {"id": 153, "record_id": 76139, "provider": "nvlddmkm"},
                  "collector": {"path": str(module.CURRENT_CENSUS_COLLECTOR),
                                "sha256": module.CURRENT_CENSUS_COLLECTOR_SHA}}
        module.validate_census(census, after=False)
        changed = dict(census)
        changed["baselines"] = census["baselines"][:2] + [{**census["baselines"][2], "path": "C:\\other\\file"}]
        with self.assertRaisesRegex(module.QualificationError, "baseline path set"):
            module.validate_census(changed, after=False)
        with self.assertRaisesRegex(module.QualificationError, "still has an app"):
            module.validate_census({**census, "apps": ["cs2.exe"]}, after=False)
        module.validate_census({**census, "owner_cleanup_proved": False}, after=True)

    def test_pose_vector_and_scalar_parsers_reject_missing_or_nonfinite_data(self):
        row = {key: "1.0" for key in ("body_x", "body_y", "body_yaw", "eye_pitch", "eye_yaw")}
        self.assertEqual(module.pose_vector(row)["body_x"], 1.0)
        with self.assertRaisesRegex(module.QualificationError, "non-finite"):
            module.pose_vector({**row, "body_x": "NaN"})
        with self.assertRaisesRegex(module.QualificationError, "expected U32"):
            module.scalar("U64(12)", "U32")


if __name__ == "__main__":
    unittest.main()
