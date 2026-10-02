import importlib.util
import pathlib
import struct
import unittest

HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("clock_snapshot_v2", HERE / "demo_clock_runtime_snapshot_14188_v2.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

BASE = 0x180000000


class FakeReader:
    def __init__(self):
        self.mem = {}
        self.reads = []
        self.fail_at = None

    def put(self, address, data):
        self.mem[address] = bytes(data)

    def put64(self, address, value): self.put(address, struct.pack("<Q", value))
    def put32(self, address, value): self.put(address, struct.pack("<i", value))
    def putf(self, address, value): self.put(address, struct.pack("<f", value))

    def read(self, address, size):
        self.reads.append((address, size))
        if address == self.fail_at:
            raise OSError("denied")
        for start, data in self.mem.items():
            if start <= address and address + size <= start + len(data):
                offset = address - start
                return data[offset:offset + size]
        raise OSError("unmapped")


def populated():
    r = FakeReader()
    player, player_vt = 0x300000, 0x310000
    session, clock, clock_vt = 0x320000, 0x330000, 0x340000
    r.put64(BASE + mod.OFFSETS["demo_player_global"], player)
    r.put64(BASE + mod.OFFSETS["step_session_global"], session)
    r.put64(BASE + mod.OFFSETS["clock_interface_global"], clock)
    r.put64(player, player_vt)
    r.put64(player_vt + 0x18, BASE + mod.EXPECTED_MARKTICK_METHOD_RVA)
    r.put32(player + 0x204, 1234)
    r.put64(clock, clock_vt)
    r.put64(clock_vt + 0x1C0, 0x7FF612345670)
    r.put32(session + 0x398, 144)
    r.putf(session + 0x2C355C, 0.25)
    r.put(BASE + mod.OFFSETS["step_target_pair"], struct.pack("<if", 145, 0.5))
    return r


class SnapshotTests(unittest.TestCase):
    def test_reads_typed_values_and_expected_vtable_without_invocation(self):
        r = populated()
        got = mod.snapshot(r, BASE)
        self.assertTrue(got["available"])
        self.assertEqual(got["step_session"], {"object": 0x320000, "whole_tick": 144, "fraction": 0.25})
        self.assertEqual(got["step_target"]["whole_tick"], 145)
        self.assertEqual(got["step_target"]["fraction"], 0.5)
        self.assertTrue(got["demo_player"]["method_matches_static_expected"])
        self.assertEqual(got["clock_interface"]["method"], 0x7FF612345670)
        self.assertFalse(got["function_pointers_invoked"])

    def test_null_playback_globals_return_unavailable_without_dereference(self):
        r = FakeReader()
        for name in ("demo_player_global", "step_session_global", "clock_interface_global"):
            r.put64(BASE + mod.OFFSETS[name], 0)
        r.put(BASE + mod.OFFSETS["step_target_pair"], struct.pack("<if", -1, 0.0))
        got = mod.snapshot(r, BASE)
        self.assertFalse(got["available"])
        self.assertEqual(got["demo_player"]["method"], None)
        self.assertEqual(got["step_session"]["whole_tick"], None)

    def test_short_read_and_bad_pointer_fail_closed(self):
        r = populated()
        r.fail_at = BASE + mod.OFFSETS["demo_player_global"]
        self.assertFalse(mod.snapshot(r, BASE)["available"])
        r = populated()
        r.put64(BASE + mod.OFFSETS["demo_player_global"], 0x300001)
        self.assertFalse(mod.snapshot(r, BASE)["available"])

    def test_rip_arithmetic_uses_correct_pointer_slots_not_mask_table(self):
        self.assertEqual(mod.OFFSETS["demo_player_global"], 0x61F1A0)
        self.assertEqual(mod.OFFSETS["step_session_global"], 0x91AFC0)
        self.assertEqual(mod.OFFSETS["step_target_pair"], 0x69A1BC)
        r = populated()
        mod.snapshot(r, BASE)
        addresses = {address for address, _ in r.reads}
        self.assertIn(BASE + 0x61F1A0, addresses)
        self.assertIn(BASE + 0x91AFC0, addresses)
        self.assertNotIn(BASE + 0x61B1A0, addresses)
        self.assertNotIn(BASE + 0x8C10C0, addresses)
        self.assertEqual(mod.STATIC_RIP_PROOFS["demo_player_global"]["instruction_rva"] + 7 + 0x5E6958, 0x61F1A0)
        self.assertEqual(mod.STATIC_RIP_PROOFS["step_session_global"]["instruction_rva"] + 7 + 0x8E308C, 0x91AFC0)
    def test_bad_base_rejected_and_no_writes_are_possible(self):
        with self.assertRaises(mod.SnapshotReadError):
            mod.snapshot(FakeReader(), BASE + 1)
        r = populated()
        mod.snapshot(r, BASE)
        self.assertGreater(len(r.reads), 0)
        self.assertTrue(all(size in (4, 8) for _, size in r.reads))


if __name__ == "__main__":
    unittest.main()
