from __future__ import annotations

import importlib.util
import ast
import hashlib
import json
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
RUNNER_PATH = HERE / "run_corrected_combined_noimage_14188_v12.py"
BASE_PATH = Path("H:/ag2-parity/native-finalization-20260930/graceful-finish-helper-scratch/scripts/ag2-native-pose-capture.py")


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    assert spec.loader
    spec.loader.exec_module(module)
    return module


runner = load(RUNNER_PATH, "noimage_v12_seek_budget_test_runner")
base = load(BASE_PATH, "noimage_v12_frozen_netcon_for_test")
HLAE_SOURCE = Path("H:/ag2-parity/native-finalization-20260930/ag2-current-native-pose-capture-hlae-side-v1.py")
assert hashlib.sha256(HLAE_SOURCE.read_bytes()).hexdigest().upper() == "F4F4CE7354D9E65C644A8B5CE65A8366C1D79941AE8018194698158AED9F8AD0"
assert hashlib.sha256(BASE_PATH.read_bytes()).hexdigest().upper() == "013C906FFAF6FD1190A41BB6C447A80450715DC9A67E21920A0BC6A2AF3EFF11"
tree = ast.parse(HLAE_SOURCE.read_text(encoding="utf-8"), filename=str(HLAE_SOURCE))
seek_node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "seek_paused_tick")
seek_module = ast.Module(body=[seek_node], type_ignores=[])
ast.fix_missing_locations(seek_module)
seek_ns = {"NetCon": object, "time": time, "now": lambda: "fixture-utc", "SystemExit": SystemExit}
exec(compile(seek_module, str(HLAE_SOURCE), "exec"), seek_ns)
seek_paused_tick = seek_ns["seek_paused_tick"]


class Clock:
    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class TimedFakeNetCon:
    """Use the frozen NetCon.stable_tick/marked_tick with deterministic command costs."""
    def __init__(self, clock: Clock, *, dispatch_cost=2.6, tick=600, command_error=None):
        self.clock = clock
        self.dispatch_cost = dispatch_cost
        self.tick = tick
        self.command_error = command_error
        self.sock = object()
        self.events = []
        self.dispatches = []
        self.marked_tick = types.MethodType(base.NetCon.marked_tick, self)
        self.stable_tick = types.MethodType(base.NetCon.stable_tick, self)

    def drain(self, _seconds):
        self.events.append("drain")
        return ""

    def close(self):
        self.events.append("close")
        self.sock = None

    def connect(self):
        self.events.append("connect")
        self.sock = object()

    def command(self, commands, timeout=5.0):
        self.events.append(("dispatch", list(commands), timeout))
        self.dispatches.append(list(commands))
        self.clock.now += self.dispatch_cost
        if self.command_error:
            raise self.command_error
        if list(commands) == ["demo_marktick"]:
            return f"Marked tick {self.tick} in fixture.dem\n"
        return "ok\n"


class V12SeekBudgetReview(unittest.TestCase):
    def make_wrapped(self, *, dispatch_cost=2.6, tick=600, command_error=None):
        temp = tempfile.TemporaryDirectory()
        out = Path(temp.name)
        clock = Clock()
        nc = TimedFakeNetCon(clock, dispatch_cost=dispatch_cost, tick=tick, command_error=command_error)
        with patch.object(base.time, "monotonic", clock.monotonic), patch.object(base.time, "sleep", clock.sleep):
            runner.record_console_commands(nc, out, lambda: None)
            return temp, out, nc, clock

    def test_original_five_second_budget_fails_after_two_slow_reads(self):
        clock = Clock()
        nc = TimedFakeNetCon(clock, dispatch_cost=2.6)
        with patch.object(base.time, "monotonic", clock.monotonic), patch.object(base.time, "sleep", clock.sleep):
            with self.assertRaises(TimeoutError):
                nc.stable_tick(3, 5)
        self.assertEqual(len(nc.dispatches), 2)

    def test_seek_five_second_request_maps_to_eight_and_still_requires_three_equal_reads(self):
        temp, out, nc, clock = self.make_wrapped()
        with patch.object(base.time, "monotonic", clock.monotonic), patch.object(base.time, "sleep", clock.sleep):
            result = seek_paused_tick(nc, 600)
        self.assertEqual(result["readbacks"], [600, 600])
        self.assertEqual(len([c for c in nc.dispatches if c == ["demo_marktick"]]), 6)
        self.assertEqual(nc.dispatches[:2], [["demo_pause", "demo_goto 600 0 1"], ["demo_pause"]])
        row = json.loads((out / "stable-read-budget-0001.json").read_text())
        self.assertEqual((row["reads"], row["requested_seconds"], row["effective_seconds"], row["result"]), (3, 5, 8, 600))
        self.assertIsNone(row["error"])
        self.assertEqual(len(list(out.glob("console-command-*.json"))), 8)
        temp.cleanup()

    def test_stable_wrong_tick_is_not_accepted_by_larger_budget(self):
        temp, out, nc, clock = self.make_wrapped(tick=601)
        with patch.object(base.time, "monotonic", clock.monotonic), patch.object(base.time, "sleep", clock.sleep):
            with self.assertRaisesRegex(SystemExit, "seek did not remain paused"):
                seek_paused_tick(nc, 600)
        self.assertEqual(len([c for c in nc.dispatches if c == ["demo_marktick"]]), 6)
        self.assertEqual(json.loads((out / "stable-read-budget-0001.json").read_text())["result"], 601)
        self.assertEqual(len(list(out.glob("stable-read-budget-*.json"))), 1)
        temp.cleanup()

    def test_timeout_and_command_errors_are_saved_without_retry(self):
        temp, out, nc, clock = self.make_wrapped(dispatch_cost=4.1)
        with patch.object(base.time, "monotonic", clock.monotonic), patch.object(base.time, "sleep", clock.sleep):
            with self.assertRaises(TimeoutError):
                nc.stable_tick(3, 5)
        budget = json.loads((out / "stable-read-budget-0001.json").read_text())
        self.assertEqual((budget["requested_seconds"], budget["effective_seconds"]), (5, 8))
        self.assertEqual(budget["error"]["type"], "TimeoutError")
        self.assertEqual(len(nc.dispatches), 2)
        temp.cleanup()

        temp, out, nc, clock = self.make_wrapped(command_error=OSError("fixture command failed"))
        with patch.object(base.time, "monotonic", clock.monotonic), patch.object(base.time, "sleep", clock.sleep):
            with self.assertRaisesRegex(OSError, "fixture command failed"):
                nc.stable_tick(3, 5)
        budget = json.loads((out / "stable-read-budget-0001.json").read_text())
        command_row = json.loads((out / "console-command-00001.json").read_text())
        self.assertEqual(budget["error"]["type"], "OSError")
        self.assertEqual(command_row["dispatch_count"], 1)
        self.assertEqual(len(nc.dispatches), 1)
        temp.cleanup()

    def test_eight_and_twenty_second_brackets_remain_unmapped(self):
        temp, out, nc, clock = self.make_wrapped()
        with patch.object(base.time, "monotonic", clock.monotonic), patch.object(base.time, "sleep", clock.sleep):
            self.assertEqual(nc.stable_tick(3, 8), 600)
            self.assertEqual(nc.stable_tick(3, 20), 600)
        self.assertEqual(len(list(out.glob("stable-read-budget-*.json"))), 0)
        self.assertEqual(len(nc.dispatches), 6)
        src = RUNNER_PATH.read_text(encoding="utf-8")
        self.assertIn("a=nc.stable_tick(3,8);b=nc.stable_tick(3,8)", src)
        self.assertIn("settled=nc.stable_tick(3,20)", src)
        self.assertIn("effective=8 if type(reads) is int and reads==3 and timeout==5 else timeout", src)
        temp.cleanup()


if __name__ == "__main__":
    unittest.main()
