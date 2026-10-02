import importlib.util
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("qualify_current14188_deagle_sourcetv.py")
spec = importlib.util.spec_from_file_location("qualify_deagle_sourcetv", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def row(tick, *, pawn=41, handle=12345, klass="CDEagle", sub=628863847,
        item=1, resolution="exact_handle", proof="entity_serial"):
    return {"tick": str(tick), "pawn_entity": str(pawn), "handle": str(handle),
            "weapon_class": klass, "subclass_id": str(sub), "item_def_index": str(item),
            "resolution": resolution, "handle_proof": proof}


class DeagleSourceTvTests(unittest.TestCase):
    def test_finds_exact_class_subclass_active_span_only(self):
        rows = [row(10), row(20, handle=12346, klass="CWeaponAK47", sub=42),
                row(30, resolution="index_snapshot"), row(40, sub=99),
                row(50, pawn=42)]
        got = mod.find_exact_intervals(rows, 3, expected_item=1)
        self.assertEqual(got, [{"pawn_entity": 41, "start_tick": 10, "end_tick": 19,
                                "active_weapon_handle": 12345, "item_def_index": 1}])

    def test_rejects_conflicting_active_rows_at_same_tick(self):
        with self.assertRaisesRegex(mod.QualificationError, "conflicting target active-handle"):
            mod.find_exact_intervals([row(10), row(10, handle=12346)], 2)

    def test_requires_contiguous_pose_and_exact_full_handle(self):
        interval = {"start_tick": 10, "end_tick": 12, "active_weapon_handle": 12345}
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "pose.csv"
            p.write_text("tick,active_weapon_handle\n10,12345\n11,12345\n12,12345\n", encoding="utf-8")
            self.assertTrue(mod.validate_pose(p, interval)["active_handle_stable"])
            p.write_text("tick,active_weapon_handle\n10,12345\n12,12345\n", encoding="utf-8")
            with self.assertRaisesRegex(mod.QualificationError, "every public tick"):
                mod.validate_pose(p, interval)
            p.write_text("tick,active_weapon_handle\n10,12345\n11,12346\n12,12345\n", encoding="utf-8")
            with self.assertRaisesRegex(mod.QualificationError, "active handle changed"):
                mod.validate_pose(p, interval)

    def test_model_ids_are_observed_without_name_assumptions(self):
        text = "CCSPlayerPawn.CBody.m_hModel U64(14379379687539722497) path [9, 15]\n"
        self.assertEqual(mod.parse_model_ids(text), [14379379687539722497])
        self.assertEqual(mod.parse_model_ids("no model write\n"), [])


if __name__ == "__main__":
    unittest.main()
