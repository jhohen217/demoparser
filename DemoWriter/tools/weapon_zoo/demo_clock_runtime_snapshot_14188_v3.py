"""Bounded read-only snapshot of current engine2 demo-clock state (v3).

The caller supplies a Reader already protected by its existing process
ownership guard and the base of the exact pinned engine2 image. This helper
never opens a process, invokes a function pointer, writes memory, or sends a
console command. The static targets qualify only the two observed clock
consumers; arithmetic below reconstructs their integer return without calling
them.
"""
from __future__ import annotations

import math
import struct
from typing import Protocol


ENGINE_SHA256 = "D51F38D013ADC2E97448116E0FE3BDDB31CF2340A18C353D3CE46AABA520D712"
OFFSETS = {
    "demo_player_global": 0x61F1A0,
    "demo_player_tick_method_slot": 0x18,
    "demo_player_tick_origin": 0x204,
    "step_session_global": 0x91AFC0,
    "step_session_whole_tick": 0x398,
    "step_session_fraction": 0x2C355C,
    "step_target_pair": 0x69A1BC,
    "clock_interface_global": 0x696A58,
    "clock_interface_tick_method_slot": 0x1C0,
    "clock_interface_public_tick": 0x90,
}
EXPECTED_PLAYER_VTABLE_RVA = 0x537308
EXPECTED_PLAYER_METHOD_RVA = 0x35620
EXPECTED_CLOCK_VTABLE_RVA = 0x57FA70
EXPECTED_CLOCK_METHOD_RVA = 0x1D8A60
STATIC_PROOFS = {
    "player_global_rip": {"instruction_rva": 0x38841, "size": 7, "displacement": 0x5E6958, "resolved_rva": 0x61F1A0},
    "step_session_global_rip": {"instruction_rva": 0x37F2D, "size": 7, "displacement": 0x8E308C, "resolved_rva": 0x91AFC0},
    "step_target_rip": {"instruction_rva": 0x3807E, "size": 7, "displacement": 0x662137, "resolved_rva": 0x69A1BC},
    "clock_interface_global_rip": {"instruction_rva": 0x35629, "size": 7, "displacement": 0x661428, "resolved_rva": 0x696A58},
    "player_vtable_slot3": {"vtable_rva": 0x537308, "slot": 3, "target_rva": 0x35620},
    "clock_vtable_slot56": {"vtable_rva": 0x57FA70, "slot": 56, "target_rva": 0x1D8A60},
    "player_method_logic": "0x35620 calls [clock_vtable+0x1c0], then returns EAX - dword [player+0x204]",
    "clock_method_logic": "0x1d8a60 returns dword [clock_interface+0x90]",
}


class Reader(Protocol):
    def read(self, address: int, size: int) -> bytes: ...


class SnapshotReadError(RuntimeError):
    pass


def _read(reader: Reader, address: int, size: int) -> bytes:
    if type(address) is not int or address <= 0 or address > 0x00007FFFFFFFFFFF:
        raise SnapshotReadError(f"invalid address 0x{address:x}")
    if type(size) is not int or size not in (4, 8):
        raise SnapshotReadError(f"invalid read size {size}")
    try:
        value = reader.read(address, size)
    except Exception as exc:
        raise SnapshotReadError(f"read failed at 0x{address:x}: {exc}") from exc
    if not isinstance(value, (bytes, bytearray)) or len(value) != size:
        raise SnapshotReadError(f"short read at 0x{address:x}: expected {size} bytes")
    return bytes(value)


def _u64(reader: Reader, address: int) -> int:
    return struct.unpack("<Q", _read(reader, address, 8))[0]


def _i32(reader: Reader, address: int) -> int:
    return struct.unpack("<i", _read(reader, address, 4))[0]


def _f32(reader: Reader, address: int) -> float:
    value = struct.unpack("<f", _read(reader, address, 4))[0]
    if not math.isfinite(value):
        raise SnapshotReadError(f"non-finite float at 0x{address:x}")
    return value


def _object_method(reader: Reader, obj: int, slot: int) -> dict:
    if obj == 0:
        return {"object": 0, "vtable": None, "method": None}
    if obj & 7:
        raise SnapshotReadError(f"unaligned object pointer 0x{obj:x}")
    vtable = _u64(reader, obj)
    if vtable == 0 or vtable & 7:
        raise SnapshotReadError(f"invalid vtable pointer 0x{vtable:x}")
    method = _u64(reader, vtable + slot)
    if method == 0 or method > 0x00007FFFFFFFFFFF:
        raise SnapshotReadError(f"invalid vtable method pointer 0x{method:x}")
    return {"object": obj, "vtable": vtable, "method": method}


def _signed32(value: int) -> int:
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value & 0x80000000 else value


def snapshot(reader: Reader, engine2_base: int) -> dict:
    if type(engine2_base) is not int or engine2_base <= 0 or engine2_base & 0xFFFF:
        raise SnapshotReadError("engine2 base must be a nonzero 64-KiB-aligned integer")
    out = {
        "schema": "demo-clock-runtime-snapshot-14188.v3",
        "engine2_sha256": ENGINE_SHA256,
        "engine2_base": engine2_base,
        "reads_are_readonly": True,
        "function_pointers_invoked": False,
        "offsets": dict(OFFSETS),
        "static_proofs": dict(STATIC_PROOFS),
    }
    try:
        player = _u64(reader, engine2_base + OFFSETS["demo_player_global"])
        session = _u64(reader, engine2_base + OFFSETS["step_session_global"])
        clock = _u64(reader, engine2_base + OFFSETS["clock_interface_global"])
        target_raw = _read(reader, engine2_base + OFFSETS["step_target_pair"], 8)
        target_tick, target_fraction = struct.unpack("<if", target_raw)

        player_obj = _object_method(reader, player, OFFSETS["demo_player_tick_method_slot"])
        clock_obj = _object_method(reader, clock, OFFSETS["clock_interface_tick_method_slot"])
        player_expected_vt = engine2_base + EXPECTED_PLAYER_VTABLE_RVA
        player_expected_method = engine2_base + EXPECTED_PLAYER_METHOD_RVA
        clock_expected_vt = engine2_base + EXPECTED_CLOCK_VTABLE_RVA
        clock_expected_method = engine2_base + EXPECTED_CLOCK_METHOD_RVA
        player_obj["static_expected_vtable"] = player_expected_vt
        player_obj["static_expected_method"] = player_expected_method
        player_obj["vtable_matches_static"] = player_obj["vtable"] == player_expected_vt
        player_obj["method_matches_static"] = player_obj["method"] == player_expected_method
        clock_obj["static_expected_vtable"] = clock_expected_vt
        clock_obj["static_expected_method"] = clock_expected_method
        clock_obj["vtable_matches_static"] = clock_obj["vtable"] == clock_expected_vt
        clock_obj["method_matches_static"] = clock_obj["method"] == clock_expected_method
        out["demo_player"] = player_obj
        out["clock_interface"] = clock_obj

        if player and clock:
            origin = _i32(reader, player + OFFSETS["demo_player_tick_origin"])
            clock_tick = _i32(reader, clock + OFFSETS["clock_interface_public_tick"])
            out["public_cursor_reconstruction"] = {
                "player_origin_address": player + OFFSETS["demo_player_tick_origin"],
                "player_origin_i32": origin,
                "clock_tick_address": clock + OFFSETS["clock_interface_public_tick"],
                "clock_tick_i32": clock_tick,
                "method_result_i32_reconstructed": _signed32(clock_tick - origin),
                "method_was_invoked": False,
                "qualified": bool(player_obj["vtable_matches_static"] and player_obj["method_matches_static"] and clock_obj["vtable_matches_static"] and clock_obj["method_matches_static"]),
            }
        else:
            out["public_cursor_reconstruction"] = None

        if session == 0:
            out["step_session"] = {"object": 0, "whole_tick": None, "fraction": None}
        else:
            if session & 7:
                raise SnapshotReadError(f"unaligned step-session pointer 0x{session:x}")
            out["step_session"] = {
                "object": session,
                "whole_tick": _i32(reader, session + OFFSETS["step_session_whole_tick"]),
                "fraction": _f32(reader, session + OFFSETS["step_session_fraction"]),
            }
        out["step_target"] = {
            "address": engine2_base + OFFSETS["step_target_pair"],
            "raw_hex": target_raw.hex(),
            "whole_tick": target_tick,
            "fraction": target_fraction if math.isfinite(target_fraction) else None,
        }
        if not math.isfinite(target_fraction):
            raise SnapshotReadError("step target fraction is non-finite")
        out["available"] = player != 0 and session != 0 and clock != 0
        out["reason"] = None if out["available"] else "one or more runtime globals are null (no active playback state)"
    except SnapshotReadError as exc:
        out["available"] = False
        out["reason"] = str(exc)
    return out
