from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SCRIPT = Path(__file__).with_name("current14188_deagle_control.py")
spec = importlib.util.spec_from_file_location("current14188_deagle_control", SCRIPT)
module = importlib.util.module_from_spec(spec)
assert spec.loader
sys.modules[spec.name] = module
spec.loader.exec_module(module)


class FakeProcess:
    pid = 4242
    returncode = None

    def __init__(self, state, timeout=False):
        self.state = state
        self.timeout = timeout
        self.wait_calls = 0

    def poll(self):
        return 0 if self.state["ended"] else None

    def wait(self, timeout=None):
        self.wait_calls += 1
        if self.timeout:
            raise module.subprocess.TimeoutExpired("cs2", timeout)
        self.state["ended"] = True
        self.returncode = 0
        return 0


class FakeHost:
    def __init__(self, *, preexisting=False, foreign_listener=False, wrong_path=False, stuck=False):
        self.state = {"started": False, "ended": False, "recording": False, "map": False}
        self.preexisting = preexisting
        self.foreign_listener = foreign_listener
        self.wrong_path = wrong_path
        self.proc = None
        self.popen_calls = 0
        self.commands = []
        self.stuck = stuck

    def snapshot(self):
        processes = []
        listeners = []
        if self.preexisting:
            processes.append({"pid": 55, "name": "cs2.exe", "path": str(module.CS2_EXE),
                              "created": "pre", "command": "cs2.exe"})
        if self.state["started"] and not self.state["ended"]:
            processes.append({"pid": 4242, "name": "cs2.exe",
                              "path": str(Path("C:/wrong.exe") if self.wrong_path else module.CS2_EXE),
                              "created": "2026-10-01T00:00:00Z",
                              "command": f'"{module.CS2_EXE}" -insecure -netconport 31441'})
            listeners.append({"port": 31441, "pid": 9999 if self.foreign_listener else 4242})
        return {"processes": processes, "listeners": listeners}

    def popen(self, args, **kwargs):
        self.popen_calls += 1
        self.state["started"] = True
        self.proc = FakeProcess(self.state, timeout=self.stuck)
        return self.proc

    def net(self, port, command, raw_path):
        self.commands.append(command)
        raw_path.write_bytes(b"AG2DEAGLE_BEGIN_fixture\n" + command.encode() +
                             b"\nAG2DEAGLE_END_fixture\n")
        if command.startswith("echo AG2DEAGLE_TOKEN_"):
            reply = command.split("echo ", 1)[1]
        elif command == "map de_nuke":
            self.state["map"] = True
            reply = "map loading"
        elif command == "status":
            reply = "de_nuke" if self.state["map"] else "loading"
        elif command.startswith('tv_record '):
            self.state["recording"] = True
            reply = "recording"
        elif command == "tv_stoprecord":
            self.state["recording"] = False
            demo = module.GAME_CSGO / f"ag2_deagle_{self._token}.dem"
            demo.write_bytes(b"fake SourceTV bytes")
            reply = "stopped"
        elif command == "quit":
            if not self.stuck:
                self.state["ended"] = True
            reply = "quitting"
        else:
            reply = "ok"
        # Token is derived from the record stem after launch; retain it in fake.
        if command.startswith('tv_record "'):
            self._token = command.split("ag2_deagle_", 1)[1].split('"', 1)[0]
        return reply


class DeagleControlTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.exe = self.root / "cs2.exe"
        self.exe.write_bytes(b"pinned-test-binary")
        self.out = self.root / "run"
        self.game = self.root / "game"
        self.game.mkdir()
        self.addCleanup(self.temp.cleanup)

    def test_default_is_a_read_only_plan(self):
        summary = module.plan_summary()
        self.assertFalse(summary["execution_default"])
        self.assertIn("give weapon_deagle", summary["commands"])
        self.assertIn("sv_cheats 1", summary["commands"])
        self.assertIn("measure from captured", summary["expected_recording_assertions"]["model"])

    def test_preflight_rejects_existing_game_or_port(self):
        clean = {"processes": [], "listeners": []}
        module.preflight(clean, 31441)
        with self.assertRaisesRegex(module.ControlError, "any CS2"):
            module.preflight({"processes": [{"name": "CS2.EXE"}], "listeners": []}, 31441)
        with self.assertRaisesRegex(module.ControlError, "already listening"):
            module.preflight({"processes": [], "listeners": [{"port": 31441, "pid": 2}]}, 31441)

    def test_owned_identity_binds_exe_creation_argument_and_listener(self):
        snap = {"processes": [{"pid": 4, "name": "cs2.exe", "path": str(self.exe),
                               "created": "start", "command": "cs2.exe -netconport 31441"}],
                "listeners": [{"pid": 4, "port": 31441}]}
        module.verify_owned(snap, 4, self.exe, "start", 31441)
        for changed in (
                {**snap, "listeners": [{"pid": 5, "port": 31441}]},
                {**snap, "processes": [{**snap["processes"][0], "created": "other"}]},
                {**snap, "processes": [{**snap["processes"][0], "command": "cs2.exe -netconport 5"}]},
                {**snap, "processes": snap["processes"] + [{**snap["processes"][0], "pid": 5}]},
                {**snap, "processes": [{**snap["processes"][0], "path": "C:/other.exe"}]},):
            with self.assertRaises(module.ControlError):
                module.verify_owned(changed, 4, self.exe, "start", 31441)

    def run_fake(self, **host_args):
        host = FakeHost(**host_args)
        config = module.Config(self.exe, self.out, port=31441, record_seconds=0.5, ready_seconds=4,
                               close_seconds=1)
        def fake_net(port, command, path):
            result = host.net(port, command, path)
            if command.startswith("echo AG2DEAGLE_TOKEN_"):
                return result
            return result
        with patch.object(module, "CS2_EXE", self.exe), patch.object(module, "GAME_CSGO", self.game), \
                patch.object(module, "_hash_and_validate_exe", lambda *_a, **_k: None):
            runner = module.DeagleControl(config, snapshot=host.snapshot, popen=host.popen,
                                          net=fake_net, sleep=lambda _s: None,
                                          monotonic=iter(range(1000)).__next__)
            result = runner.run()
        return host, runner, result

    def test_success_is_pending_until_source_tv_identity_passes(self):
        host, runner, result = self.run_fake()
        self.assertEqual(result["status"], "captured_pending_sourcetv_qualification")
        self.assertEqual(result["native_validation"], "pending")
        self.assertEqual(result["validation_required"]["recorded_weapon_class"], "CDEagle")
        self.assertEqual(result["validation_required"]["subclass"], 628863847)
        self.assertIn("give weapon_deagle", host.commands)
        self.assertIn("slot2", host.commands)
        self.assertEqual(host.commands[-1], "quit")
        self.assertTrue(result["owned_pid_absent"])
        self.assertTrue(result["port_clear"])
        self.assertTrue(Path(result["demo"]["path"]).is_file())
        self.assertTrue(all(Path(c["raw"]).is_file() for c in result["commands"]))

    def test_existing_process_fails_before_popen(self):
        host, _runner, result = self.run_fake(preexisting=True)
        self.assertEqual(host.popen_calls, 0)
        self.assertEqual(result["status"], "failed_or_unqualified")
        self.assertIn("any CS2", result["failure"])

    def test_wrong_executable_fails_before_any_console_command(self):
        host, _runner, result = self.run_fake(wrong_path=True)
        self.assertEqual(host.commands, [])
        self.assertEqual(result["status"], "failed_or_unqualified")
        self.assertIn("identity", result["failure"])

    def test_foreign_listener_fails_closed_before_command(self):
        host, _runner, result = self.run_fake(foreign_listener=True)
        self.assertEqual(host.commands, [])
        self.assertEqual(result["status"], "failed_or_unqualified")
        self.assertIn("listener", result["failure"])

    def test_quit_timeout_never_force_kills_or_claims_close(self):
        host, runner, result = self.run_fake(stuck=True)
        self.assertEqual(result["status"], "failed_or_unqualified")
        self.assertIn("do not force-kill", result["failure"])
        self.assertTrue(result.get("owned_process_retained"))
        self.assertFalse(result.get("owned_pid_absent", False))
        self.assertFalse(hasattr(runner.proc, "kill_called"))


if __name__ == "__main__":
    unittest.main()
