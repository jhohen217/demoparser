import importlib.util
import json
import math
import unittest
from pathlib import Path

ROOT = Path(r"C:\demoparser\DemoWriter")
MOD_PATH = ROOT / "tools/weapon_zoo/build_awp_gameplay_timestamp_schedule_14188_v1.py"
SPEC = importlib.util.spec_from_file_location("awp_timestamp_v1", MOD_PATH)
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)
OUT = ROOT / "reports/build-transition-14188-20261001/awp-timestamp-derived-v1"


class TimestampScheduleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schedule = json.loads((OUT / "schedule.json").read_text(encoding="utf-8"))
        cls.proof = json.loads((OUT / "proof.json").read_text(encoding="utf-8"))

    def test_exact_lifetime_and_per_frame_clock_join(self):
        evidence = self.proof["model_and_lifetime_rows"]
        self.assertEqual(len(evidence), 153)
        self.assertEqual([(x["target_tick"], x["donor_tick"]) for x in (evidence[0], evidence[-1])],
                         [(1549, 6988), (1701, 7140)])
        self.assertEqual({x["offset_ticks"] for x in evidence}, {90815})
        self.assertEqual({x["target_model_resource_id"] for x in evidence}, {8629077258365044185})
        self.assertTrue(all(x["active_weapon_handle"] != 7914046 for x in evidence))

    def test_schedule_has_only_timestamp_interval_and_restore(self):
        writes = self.schedule["writes"]
        self.assertEqual(len(writes), 154)
        self.assertEqual([writes[0]["tick"], writes[-2]["tick"], writes[-1]["tick"]], [1549, 1701, 1702])
        self.assertEqual({w["field_path"] and tuple(w["field_path"]) for w in writes}, {(138,)})
        self.assertTrue(all((w["entity_index"], w["class_id"], w["serial"]) == (574, 184, 483) for w in writes))
        self.assertTrue(all(w["value"]["type"] == "f32" for w in writes))
        self.assertEqual({w["value"]["value"] for w in writes[:-1]}, {1783.921875})
        self.assertEqual(writes[-1]["value"]["value"], 1776.09375)

    def test_candidate_and_acceptance_are_explicitly_scoped(self):
        self.assertEqual(self.schedule["required_rewrite_input_sha256"], MOD.APPLIED_2FIELD_SHA)
        self.assertEqual(self.proof["source_198f_sha256"], MOD.SOURCE_198F_SHA)
        self.assertFalse(self.schedule["apply_authorized"])
        self.assertFalse(self.schedule["native_acceptance"])
        self.assertFalse(self.proof["apply_authorized"])

    def test_typed_f32_parser_rejects_wrong_type_and_nonfinite(self):
        with self.assertRaises(ValueError):
            MOD.typed({"field_name": "x", "value": "U64(1)"}, "F32")
        with self.assertRaises(ValueError):
            MOD.typed({"field_name": "x", "value": "F32(nan)"}, "F32")
        self.assertTrue(math.isfinite(MOD.typed({"field_name": "x", "value": "F32(364.9375)"}, "F32")))

    def test_clock_formula_uses_mapped_ticks(self):
        row = self.proof["model_and_lifetime_rows"][0]
        expected = MOD.f32(row["donor_timestamp_f32"] + (row["target_net_tick"] - row["donor_net_tick"]) / 64.0)
        self.assertEqual(expected, row["derived_timestamp_f32"])


if __name__ == "__main__":
    unittest.main()
