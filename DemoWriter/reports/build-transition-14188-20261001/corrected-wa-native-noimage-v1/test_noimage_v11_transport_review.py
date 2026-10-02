from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).with_name("run_corrected_combined_noimage_14188_v11.py")
spec = importlib.util.spec_from_file_location("noimage_v11_review_target", SCRIPT)
runner = importlib.util.module_from_spec(spec)
assert spec.loader
spec.loader.exec_module(runner)


class FakeNetCon:
    def __init__(self, *, unsolicited="", reply_text="fresh command reply", drain_error=None,
                 connect_error=None, command_error=None):
        self.sock = object()
        self.events = []
        self.unsolicited = unsolicited
        self.reply_text = reply_text
        self.drain_error = drain_error
        self.connect_error = connect_error
        self.command_error = command_error
        self.dispatches = []

    def drain(self, timeout):
        self.events.append(("drain", timeout))
        if self.drain_error:
            raise self.drain_error
        value, self.unsolicited = self.unsolicited, ""
        return value

    def close(self):
        self.events.append(("close",))
        self.sock = None

    def connect(self):
        self.events.append(("connect",))
        if self.connect_error:
            raise self.connect_error
        # The frozen helper's connect performs owner verification before use.
        self.sock = object()

    def command(self, commands, timeout=5.0):
        self.events.append(("dispatch", list(commands), timeout))
        self.dispatches.append((list(commands), timeout))
        if self.command_error:
            raise self.command_error
        return self.reply_text


class V11TransportReview(unittest.TestCase):
    def run_wrapper(self, nc, *, assert_error=None):
        temp = tempfile.TemporaryDirectory()
        out = Path(temp.name)
        ownership_calls = []

        def assert_owned():
            ownership_calls.append(len(nc.dispatches))
            if assert_error:
                raise assert_error

        runner.record_console_commands(nc, out, assert_owned)
        reply = nc.command(["demo_marktick"], timeout=8)
        return temp, out, ownership_calls, reply

    def test_unsolicited_eof_is_saved_before_single_fresh_dispatch(self):
        nc = FakeNetCon(unsolicited="Demo playback finished at tick 7859\n")
        temp, out, owner_calls, reply = self.run_wrapper(nc)
        row = json.loads((out / "console-command-00001.json").read_text())
        self.assertEqual(nc.events[:4], [("drain", 0.05), ("close",), ("connect",),
                                         ("dispatch", ["demo_marktick"], 8)])
        self.assertEqual(len(nc.dispatches), 1)
        self.assertEqual(row["dispatch_count"], 1)
        self.assertTrue(row["fresh_connection"])
        self.assertIn("Demo playback finished", row["pre_dispatch_unsolicited"])
        self.assertEqual(row["reply"], "fresh command reply")
        self.assertEqual(reply, "fresh command reply")
        self.assertEqual(nc.last_transport_unsolicited, "Demo playback finished at tick 7859\n")
        self.assertEqual(owner_calls, [1])
        temp.cleanup()

    def test_stale_marked_tick_cannot_satisfy_fresh_tick_parse(self):
        stale = "Marked tick 4321 in stale.dem\n"
        nc = FakeNetCon(unsolicited=stale, reply_text="fresh reply without tick")
        temp, _out, _owner_calls, returned = self.run_wrapper(nc)
        self.assertEqual(returned, "fresh reply without tick")
        self.assertEqual(nc.last_transport_unsolicited, stale)
        self.assertEqual(runner.re.findall(r"Marked tick\s+(-?\d+)\s+in", returned), [])
        temp.cleanup()

    def test_unsolicited_eof_is_diagnostic_but_tick_parse_uses_fresh_reply(self):
        stale = "Demo playback finished at tick 7859\n"
        fresh = "Marked tick 7859 in candidate.dem\n"
        nc = FakeNetCon(unsolicited=stale, reply_text=fresh)
        temp, _out, _owner_calls, returned = self.run_wrapper(nc)
        diagnostic = nc.last_transport_unsolicited + returned
        self.assertRegex(diagnostic, r"(?im)^.*Demo playback finished[^\r\n]*")
        self.assertEqual(runner.re.findall(r"Marked tick\s+(-?\d+)\s+in", returned), ["7859"])
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("diagnostic=asynchronous+text", source)
        self.assertIn("re.findall(r'Marked tick\\s+(-?\\d+)\\s+in',text)", source)
        temp.cleanup()

    def test_first_connection_does_not_drain_or_reconnect(self):
        nc = FakeNetCon()
        nc.sock = None
        temp, out, _, _reply = self.run_wrapper(nc)
        row = json.loads((out / "console-command-00001.json").read_text())
        self.assertEqual([x[0] for x in nc.events], ["close", "connect", "dispatch"])
        self.assertEqual(row["pre_dispatch_unsolicited"], "")
        self.assertEqual(row["dispatch_count"], 1)
        temp.cleanup()

    def test_drain_failure_is_durable_and_never_dispatches(self):
        nc = FakeNetCon(drain_error=TimeoutError("receive-only drain failed"))
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            runner.record_console_commands(nc, out, lambda: None)
            with self.assertRaises(TimeoutError):
                nc.command(["demo_marktick"], timeout=8)
            row = json.loads((out / "console-command-00001.json").read_text())
            self.assertEqual(row["dispatch_count"], 0)
            self.assertEqual(nc.dispatches, [])
            self.assertEqual(row["error"]["type"], "TimeoutError")

    def test_connect_failure_is_durable_and_never_dispatches(self):
        nc = FakeNetCon(connect_error=ConnectionError("fresh connect rejected"))
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            runner.record_console_commands(nc, out, lambda: None)
            with self.assertRaisesRegex(ConnectionError, "fresh connect"):
                nc.command(["demo_marktick"], timeout=8)
            row = json.loads((out / "console-command-00001.json").read_text())
            self.assertEqual(row["dispatch_count"], 0)
            self.assertFalse(row["fresh_connection"])
            self.assertEqual(nc.dispatches, [])

    def test_uncertain_command_error_is_not_redispatched(self):
        nc = FakeNetCon(command_error=TimeoutError("reply lost after dispatch"))
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            runner.record_console_commands(nc, out, lambda: None)
            with self.assertRaisesRegex(TimeoutError, "reply lost"):
                nc.command(["demo_marktick"], timeout=8)
            row = json.loads((out / "console-command-00001.json").read_text())
            self.assertEqual(row["dispatch_count"], 1)
            self.assertEqual(len(nc.dispatches), 1)
            self.assertEqual(row["error"]["type"], "TimeoutError")

    def test_row_is_written_before_post_dispatch_ownership_failure(self):
        nc = FakeNetCon()
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            runner.record_console_commands(nc, out, lambda: (_ for _ in ()).throw(RuntimeError("owner changed")))
            with self.assertRaisesRegex(RuntimeError, "owner changed"):
                nc.command(["demo_marktick"], timeout=8)
            row = json.loads((out / "console-command-00001.json").read_text())
            self.assertEqual(row["dispatch_count"], 1)
            self.assertEqual(row["reply"], "fresh command reply")

    def test_eight_second_stability_commands_and_no_retry_contract_remain(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("nc.command(commands,timeout=8)", source)
        self.assertIn("a=nc.stable_tick(3,8);b=nc.stable_tick(3,8)", source)
        self.assertIn("automatic_command_redispatch':False", source)
        self.assertEqual(source.count("original(commands,timeout=timeout)"), 1)


if __name__ == "__main__":
    unittest.main()
