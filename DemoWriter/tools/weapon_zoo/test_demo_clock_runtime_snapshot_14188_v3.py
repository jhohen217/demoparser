import importlib.util
import pathlib
import struct
import unittest

HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("clock_snapshot_v3", HERE / "demo_clock_runtime_snapshot_14188_v3.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

BASE = 0x180000000


class FakeReader:
    def __init__(self):
        self.mem = {}
        self.reads = []
        self.fail_at = None

    def put(self, address, data): self.mem[address] = bytes(data)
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


def populated(player_vtable=None, clock_vtable=None):
    r = FakeReader()
    player, session, clock = 0x300000, 0x320000, 0x330000
    pvt = BASE + mod.EXPECTED_PLAYER_VTABLE_RVA if player_vtable is None else player_vtable
    cvt = BASE + mod.EXPECTED_CLOCK_VTABLE_RVA if clock_vtable is None else clock_vtable
    r.put64(BASE + mod.OFFSETS["demo_player_global"], player)
    r.put64(BASE + mod.OFFSETS["step_session_global"], session)
    r.put64(BASE + mod.OFFSETS["clock_interface_global"], clock)
    r.put64(player, pvt)
    r.put64(pvt + mod.OFFSETS["demo_player_tick_method_slot"], BASE + mod.EXPECTED_PLAYER_METHOD_RVA)
    r.put32(player + mod.OFFSETS["demo_player_tick_origin"], 113629)
    r.put64(clock, cvt)
    r.put64(cvt + mod.OFFSETS["clock_interface_tick_method_slot"], BASE + mod.EXPECTED_CLOCK_METHOD_RVA)
    r.put32(clock + mod.OFFSETS["clock_interface_public_tick"], 227402)
    r.put32(session + mod.OFFSETS["step_session_whole_tick"], 113773)
    r.putf(session + mod.OFFSETS["step_session_fraction"], 0.0)
    r.put(BASE + mod.OFFSETS["step_target_pair"], struct.pack("<if", 113773, 0.0))
    return r


class SnapshotTests(unittest.TestCase):
    def test_static_vtable_targets_reconstruct_integer_getter_without_call(self):
        r = populated()
        got = mod.snapshot(r, BASE)
        self.assertTrue(got["available"])
        self.assertTrue(got["demo_player"]["vtable_matches_static"])
        self.assertTrue(got["demo_player"]["method_matches_static"])
        self.assertTrue(got["clock_interface"]["vtable_matches_static"])
        self.assertTrue(got["clock_interface"]["method_matches_static"])
        self.assertEqual(got["public_cursor_reconstruction"]["method_result_i32_reconstructed"], 113773)
        self.assertTrue(got["public_cursor_reconstruction"]["qualified"])
        self.assertFalse(got["function_pointers_invoked"])

    def test_unexpected_player_or_clock_vtable_is_unqualified(self):
        r = populated(player_vtable=0x350000)
        r.put64(0x350000 + 0x18, BASE + mod.EXPECTED_PLAYER_METHOD_RVA)
        got = mod.snapshot(r, BASE)
        self.assertTrue(got["available"])
        self.assertFalse(got["public_cursor_reconstruction"]["qualified"])
        self.assertFalse(got["demo_player"]["vtable_matches_static"])
        r = populated(clock_vtable=0x360000)
        r.put64(0x360000 + 0x1C0, BASE + mod.EXPECTED_CLOCK_METHOD_RVA)
        got = mod.snapshot(r, BASE)
        self.assertFalse(got["public_cursor_reconstruction"]["qualified"])

    def test_signed_32_bit_subtraction_wraps_like_eax(self):
        r = populated()
        r.put32(0x300000 + 0x204, 0x7FFFFFFF)
        r.put32(0x330000 + 0x90, -0x80000000)
        got = mod.snapshot(r, BASE)
        self.assertEqual(got["public_cursor_reconstruction"]["method_result_i32_reconstructed"], 1)

    def test_bad_origin_read_fails_closed_but_keeps_no_invocation_claim(self):
        r = populated()
        r.fail_at = 0x300000 + 0x204
        got = mod.snapshot(r, BASE)
        self.assertFalse(got["available"])
        self.assertIn("read failed", got["reason"])
        self.assertFalse(got["function_pointers_invoked"])

    def test_rip_targets_and_vtable_indices_are_exact(self):
        self.assertEqual(mod.STATIC_PROOFS["player_global_rip"]["instruction_rva"] + 7 + 0x5E6958, 0x61F1A0)
        self.assertEqual(mod.STATIC_PROOFS["step_session_global_rip"]["instruction_rva"] + 7 + 0x8E308C, 0x91AFC0)
        self.assertEqual(mod.STATIC_PROOFS["player_vtable_slot3"]["vtable_rva"] + 8 * 3, 0x537320)
        self.assertEqual(mod.STATIC_PROOFS["clock_vtable_slot56"]["vtable_rva"] + 8 * 56, 0x57FC30)


if __name__ == "__main__":
    unittest.main()
