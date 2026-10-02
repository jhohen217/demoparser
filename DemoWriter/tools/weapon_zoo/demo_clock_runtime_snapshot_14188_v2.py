"""Bounded, read-only snapshot of current engine2 demo clock state.

The caller must supply a Reader already opened under its existing process
ownership guard and the base of the exact pinned engine2 image. This module
never opens a process, invokes a function pointer, writes memory, or sends a
console command.
"""
from __future__ import annotations

import math
import struct
from typing import Protocol


ENGINE_SHA256 = "D51F38D013ADC2E97448116E0FE3BDDB31CF2340A18C353D3CE46AABA520D712"
OFFSETS = {
    # demo_marktick active-player interface global; RIP references resolve to engine2+0x61f1a0
    "demo_player_global": 0x61F1A0,
    "demo_player_tick_method_slot": 0x18,
    # Current playback clock/session global; RIP reference at +0x37f2d resolves to engine2+0x91afc0
    "step_session_global": 0x91AFC0,
    "step_session_whole_tick": 0x398,
    "step_session_fraction": 0x2C355C,
    # Normalized target pair written by demo_step_tick at +0x3807e
    "step_target_pair": 0x69A1BC,
    # Interface global used by the concrete demo_marktick getter at +0x35629
    "clock_interface_global": 0x696A58,
    "clock_interface_tick_method_slot": 0x1C0,
}
EXPECTED_MARKTICK_METHOD_RVA = 0x38F30
STATIC_RIP_PROOFS = {
    "demo_player_global": {"instruction_rva": 0x38841, "instruction_size": 7, "displacement": 0x5E6958, "resolved_rva": 0x61F1A0},
    "step_session_global": {"instruction_rva": 0x37F2D, "instruction_size": 7, "displacement": 0x8E308C, "resolved_rva": 0x91AFC0},
    "step_target_pair": {"instruction_rva": 0x3807E, "instruction_size": 7, "displacement": 0x662137, "resolved_rva": 0x69A1BC},
    "clock_interface_global": {"instruction_rva": 0x35629, "instruction_size": 7, "displacement": 0x661428, "resolved_rva": 0x696A58},
    "demo_player_static_vtable_slot": {"vtable_rva": 0x537728, "slot": 0x18, "target_rva": 0x38F30},
}


class Reader(Protocol):
    def read(self, address: int, size: int) -> bytes: ...


class SnapshotReadError(RuntimeError):
    pass


def _read(reader: Reader, address: int, size: int) -> bytes:
    if type(address) is not int or address <= 0 or address > 0x00007FFFFFFFFFFF:
        raise SnapshotReadError(f"invalid address 0x{address:x}")
    if type(size) is not int or size <= 0 or size > 16:
        raise SnapshotReadError(f"invalid read size {size}")
    try:
        data = reader.read(address, size)
    except Exception as exc:
        raise SnapshotReadError(f"read failed at 0x{address:x}: {exc}") from exc
    if not isinstance(data, (bytes, bytearray)) or len(data) != size:
        raise SnapshotReadError(f"short read at 0x{address:x}: expected {size} bytes")
    return bytes(data)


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


def snapshot(reader: Reader, engine2_base: int) -> dict:
    """Read the clock fields and concrete vtable targets without invoking them."""
    if type(engine2_base) is not int or engine2_base <= 0 or engine2_base & 0xFFFF:
        raise SnapshotReadError("engine2 base must be a nonzero 64-KiB-aligned integer")
    out = {
        "schema": "demo-clock-runtime-snapshot-14188.v2",
        "engine2_sha256": ENGINE_SHA256,
        "engine2_base": engine2_base,
        "reads_are_readonly": True,
        "function_pointers_invoked": False,
        "offsets": dict(OFFSETS),
        "static_rip_proofs": dict(STATIC_RIP_PROOFS),
    }
    try:
        player = _u64(reader, engine2_base + OFFSETS["demo_player_global"])
        session = _u64(reader, engine2_base + OFFSETS["step_session_global"])
        clock_interface = _u64(reader, engine2_base + OFFSETS["clock_interface_global"])
        target_raw = _read(reader, engine2_base + OFFSETS["step_target_pair"], 8)
        target_tick, target_fraction = struct.unpack("<if", target_raw)
        out["demo_player"] = _object_method(reader, player, OFFSETS["demo_player_tick_method_slot"])
        out["demo_player"]["static_expected_method"] = engine2_base + EXPECTED_MARKTICK_METHOD_RVA
        out["demo_player"]["method_matches_static_expected"] = (
            out["demo_player"]["method"] == engine2_base + EXPECTED_MARKTICK_METHOD_RVA
        ) if out["demo_player"]["method"] is not None else False
        out["clock_interface"] = _object_method(reader, clock_interface, OFFSETS["clock_interface_tick_method_slot"])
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
        out["available"] = player != 0 and session != 0 and clock_interface != 0
        out["reason"] = None if out["available"] else "one or more runtime globals are null (no active playback state)"
    except SnapshotReadError as exc:
        out["available"] = False
        out["reason"] = str(exc)
    return out
