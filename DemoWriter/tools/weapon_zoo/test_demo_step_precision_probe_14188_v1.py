from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).with_name("demo_step_precision_probe_14188_v1.py")
SPEC = importlib.util.spec_from_file_location("demo_step_precision_probe_14188_v1_test", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)


class DemoStepPrecisionProbeTests(unittest.TestCase):
    def test_exact_single_dispatch_trial_matrix_and_preseek_setup(self) -> None:
        self.assertEqual(
            [(row["seek_tick"], row["argument_literal"]) for row in probe.TRIALS],
            [(144, "0"), (144, "1"), (144, "0.0"), (144, "0.01"),
             (1314, "0.01"), (1547, "0.01")],
        )
        self.assertEqual(probe.MAX_SEMANTIC_SECONDS, 360)
        self.assertEqual(probe.POST_FENCE_SECONDS, 180)

    def test_prepared_plan_is_pending_and_does_not_launch(self) -> None:
        plan_path = Path("C:/demoparser/DemoWriter/reports/build-transition-14188-20261001/demo-step-precision-probe-v1.json")
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        self.assertEqual(plan["native_arg0_review"]["status"], "pending")
        self.assertIs(plan["execution_performed"], False)
        self.assertEqual(plan["setup_commands"], ["demo_timescale 1", "demo_pause"])
        self.assertEqual(len(plan["experiment"]["trials"]), 6)
        self.assertIn("exactly one literal demo_step_tick argument", plan["experiment"]["dispatch"])
        self.assertIn("never invent a pass", plan["experiment"]["measurement"])

    def test_pending_arg0_gate_refuses_before_creating_run_directory(self) -> None:
        plan_path = Path("C:/demoparser/DemoWriter/reports/build-transition-14188-20261001/demo-step-precision-probe-v1.json")
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory(prefix="step-probe-gate-") as temporary:
            run_plan = Path(temporary) / "pending.json"
            run_plan.write_text(json.dumps(plan), encoding="utf-8")
            with self.assertRaisesRegex(probe.ProbeError, "blocked until independent current-server arg0 proof"):
                probe.execute(run_plan, probe.sha(run_plan), Path("missing-review.json"), "0" * 64)
            self.assertFalse(Path(plan["output"]).exists())


if __name__ == "__main__":
    unittest.main()
