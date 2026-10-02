"""Derive a read-only age-preserving AWP sequence/start-time schedule from pinned rows.

This module never edits a DEM. It requires all 153 actual graft-slotstream frames,
exact per-frame donor and target entity-field rows, and exact per-frame 64 Hz net ticks.
The output is a proposed narrow data schedule only; it does not establish native
consumer semantics or presentation acceptance.
"""
from __future__ import annotations

from collections import Counter
from decimal import Decimal
import re
import struct
from typing import Any, Iterable

_TYPED = re.compile(r"(U32|U64|F32)\(([^()]*)\)\Z")
_PACK_HEADER = struct.Struct("<4sIIiI")
_PACK_PLAYER = struct.Struct("<IIII")
_PACK_RECORD_SIZE = 328
_PACK_WEAPONSELECT_OFFSET = 52


def _typed(raw: str, expected: str) -> int | float:
    if not isinstance(raw, str):
        raise ValueError("field value must be a typed string")
    match = _TYPED.fullmatch(raw)
    if not match or match.group(1) != expected:
        raise ValueError(f"expected {expected}, got {raw!r}")
    if expected in ("U32", "U64"):
        value = int(match.group(2), 10)
        limit = (1 << (32 if expected == "U32" else 64)) - 1
        if not 0 <= value <= limit:
            raise ValueError(f"{expected} outside unsigned range")
        return value
    value = float(match.group(2))
    if not (value == value and abs(value) != float("inf")):
        raise ValueError("non-finite F32")
    # audit-entity-fields formats F32 for display. Convert that display to the
    # nearest IEEE binary32 value before doing clock arithmetic.
    return struct.unpack("<f", struct.pack("<f", value))[0]


def _index(records: Iterable[dict[str, Any]]) -> dict[tuple[int, int, tuple[int, ...]], str]:
    out = {}
    for row in records:
        key = (row.get("tick"), row.get("entity_id"), tuple(row.get("field_path", ())))
        if type(key[0]) is not int or type(key[1]) is not int or not key[2]:
            raise ValueError("malformed audit row key")
        if key in out:
            raise ValueError(f"duplicate audit row {key}")
        out[key] = row.get("value")
    return out


def _validate_entity_rows(records, ticks, entity, class_id, serial, paths, label):
    expected = {(tick, entity, tuple(path)) for tick in ticks for path in paths}
    actual = set()
    for row in records:
        if row.get("entity_id") != entity:
            continue
        if (row.get("entity_id"), row.get("class_id"), row.get("serial")) != (entity, class_id, serial):
            raise ValueError(f"{label} audit entity/class/serial identity changed")
        key = (row.get("tick"), row.get("entity_id"), tuple(row.get("field_path", ())))
        if key in actual:
            raise ValueError(f"{label} duplicate field row {key}")
        actual.add(key)
    if actual != expected:
        raise ValueError(f"{label} audit field coverage differs from exact 153-frame identity")


def _get(index, tick, entity, path, typ):
    key = (tick, entity, tuple(path))
    if key not in index:
        raise ValueError(f"missing audited field {key}")
    return _typed(index[key], typ)


def _clock_map(rows: dict[int, int], ticks: list[int], label: str) -> None:
    if set(rows) != set(ticks):
        raise ValueError(f"{label} net-tick coverage differs from exact frame list")
    values = [rows[t] for t in ticks]
    if any(type(v) is not int for v in values) or any(b != a + 1 for a, b in zip(values, values[1:])):
        raise ValueError(f"{label} net ticks are not consecutive 64 Hz frames")


def read_pack_weaponselects(payload: bytes, *, pawn: int, first_tick: int, last_tick: int) -> dict[int, int | None]:
    """Read only the pinned AG2P header/roster and one actor's weaponselect fields."""
    if not isinstance(payload, bytes) or len(payload) < _PACK_HEADER.size:
        raise ValueError("truncated AG2P header")
    magic, version, players, first, ticks = _PACK_HEADER.unpack_from(payload)
    if (magic, version, players) != (b"AG2P", 1, 10) or first != first_tick or not (last_tick < first + ticks):
        raise ValueError("AG2P header differs from the pinned replay interval/roster")
    data_at = _PACK_HEADER.size + players * _PACK_PLAYER.size
    if len(payload) != data_at + players * ticks * _PACK_RECORD_SIZE:
        raise ValueError("AG2P payload byte length differs from fixed record geometry")
    roster = [_PACK_PLAYER.unpack_from(payload, _PACK_HEADER.size + i*_PACK_PLAYER.size) for i in range(players)]
    matches = [i for i, row in enumerate(roster) if row[0] == pawn]
    if len(matches) != 1:
        raise ValueError("AG2P roster does not contain exactly one requested pawn")
    player = matches[0]
    selected = {}
    for tick in range(first_tick, last_tick+1):
        offset = data_at + (player*ticks + tick-first)*_PACK_RECORD_SIZE
        present = payload[offset]
        if present not in (0, 1):
            raise ValueError("invalid AG2P present flag")
        weapon = struct.unpack_from("<i", payload, offset+_PACK_WEAPONSELECT_OFFSET)[0]
        selected[tick] = weapon if present and weapon >= 0 else None
    return selected


def derive_schedule(*, frames: list[dict[str, Any]], donor_records: list[dict[str, Any]],
                    target_records: list[dict[str, Any]], base_records: list[dict[str, Any]],
                    donor_net: dict[int, int], target_net: dict[int, int],
                    prime_arm_server_tick: int, prime_arm_service_time: str,
                    donor_awp: dict[str, int], target_awp: dict[str, int],
                    pack_weaponselects: dict[int, int | None] | None = None) -> dict[str, Any]:
    """Return narrow per-frame donor-age-preserving sequence fields for one AWP life.

    donor_awp and target_awp carry demo-local entity/class/serial/owner/weapon-handle
    identities; handles are never compared across demos.
    """
    if type(prime_arm_server_tick) is not int or prime_arm_server_tick <= 0:
        raise ValueError("invalid prime arm tick")
    if _typed(f"F32({prime_arm_service_time})", "F32") != prime_arm_server_tick / 64:
        raise ValueError("prime service_time does not verify the 64 Hz donor clock")
    if len(frames) != 153:
        raise ValueError("expected the exact 153-frame graft window")
    target_ticks = [r.get("target_tick") for r in frames]
    donor_ticks = [r.get("source_tick") for r in frames]
    if target_ticks != list(range(1549, 1702)):
        raise ValueError("target frames must be the exact 1549..1701 slotstream rows")
    if any(type(t) is not int for t in donor_ticks) or donor_ticks != list(range(6988, 7141)):
        raise ValueError("donor ticks must come from the actual 6988..7140 slotstream rows")
    if any(type(r.get("active_slot")) is not int for r in frames):
        raise ValueError("slotstream active_slot must be typed integer data")
    _clock_map(donor_net, donor_ticks, "donor")
    _clock_map(target_net, target_ticks, "target")
    if pack_weaponselects is not None:
        if set(pack_weaponselects) != set(target_ticks):
            raise ValueError("AG2P selection rows do not cover the exact graft window")
        if any(value == target_awp["entity"] for value in pack_weaponselects.values()):
            raise ValueError("effective pack selects the target AWP during the derived window")
    offsets = {target_net[t] - donor_net[d] for t, d in zip(target_ticks, donor_ticks)}
    if len(offsets) != 1:
        raise ValueError("source/donor net-tick offset changes inside the window")

    di, ti, bi = map(_index, (donor_records, target_records, base_records))
    da, ta = donor_awp, target_awp
    if da.get("class_name") != "CWeaponAWP" or ta.get("class_name") != "CWeaponAWP":
        raise ValueError("expected the exact CWeaponAWP lifetime on both demos")
    if (da.get("item_def"), da.get("subclass_id")) != (9, 2473296462) or \
       (ta.get("item_def"), ta.get("subclass_id")) != (9, 2473296462):
        raise ValueError("AWP item/subclass identity mismatch")
    if da.get("entity_handle") != ((da["serial"] << 14) | da["entity"]):
        raise ValueError("donor AWP full handle does not match its demo-local entity/serial")
    if ta.get("entity_handle") != ((ta["serial"] << 14) | ta["entity"]):
        raise ValueError("target AWP full handle does not match its demo-local entity/serial")
    if da["owner_handle"] != ((da["owner_serial"] << 14) | da["owner_entity"]):
        raise ValueError("donor owner handle does not match its demo-local pawn")
    if ta["owner_handle"] != ((ta["owner_serial"] << 14) | ta["owner_entity"]):
        raise ValueError("target owner handle does not match its demo-local pawn")
    if (da["owner_entity"], ta["owner_entity"]) != (165, 326):
        raise ValueError("expected donor source_entity 165 and target pawn 326")
    donor_fields = ([2], [4, 9], [4, 10], [9], [83])
    target_fields = ([2], [4, 9], [4, 10], [10], [80])
    _validate_entity_rows(donor_records, donor_ticks, da["entity"], da["class_id"], da["serial"], donor_fields, "donor weapon")
    _validate_entity_rows(target_records, target_ticks, ta["entity"], ta["class_id"], ta["serial"], target_fields, "target weapon")
    _validate_entity_rows(base_records, target_ticks, ta["entity"], ta["class_id"], ta["serial"], target_fields, "base weapon")
    _validate_entity_rows(donor_records, donor_ticks, da["owner_entity"], da["owner_class_id"], da["owner_serial"], ([87, 1],), "donor pawn active weapon")
    _validate_entity_rows(target_records, target_ticks, ta["owner_entity"], ta["owner_class_id"], ta["owner_serial"], ([88, 1],), "target pawn active weapon")
    _validate_entity_rows(base_records, target_ticks, ta["owner_entity"], ta["owner_class_id"], ta["owner_serial"], ([88, 1],), "base pawn active weapon")

    rows = []
    for frame, dt, tt in zip(frames, donor_ticks, target_ticks):
        d_owner = _get(di, dt, da["entity"], [2], "U32")
        d_seq = _get(di, dt, da["entity"], [4, 9], "U64")
        d_start = _get(di, dt, da["entity"], [4, 10], "F32")
        d_sub = _get(di, dt, da["entity"], [9], "U32")
        d_item = _get(di, dt, da["entity"], [83], "U32")
        d_active = _get(di, dt, da["owner_entity"], [87, 1], "U32")
        t_owner = _get(ti, tt, ta["entity"], [2], "U32")
        t_seq = _get(ti, tt, ta["entity"], [4, 9], "U64")
        t_start = _get(ti, tt, ta["entity"], [4, 10], "F32")
        t_sub = _get(ti, tt, ta["entity"], [10], "U32")
        t_item = _get(ti, tt, ta["entity"], [80], "U32")
        t_active = _get(ti, tt, ta["owner_entity"], [88, 1], "U32")
        b_fields = (
            _get(bi, tt, ta["entity"], [2], "U32"),
            _get(bi, tt, ta["entity"], [4, 9], "U64"),
            _get(bi, tt, ta["entity"], [4, 10], "F32"),
            _get(bi, tt, ta["entity"], [10], "U32"),
            _get(bi, tt, ta["entity"], [80], "U32"),
        )
        if (d_owner, d_sub, d_item) != (da["owner_handle"], da["subclass_id"], da["item_def"]):
            raise ValueError(f"donor AWP identity/lifetime changed at capture tick {dt}")
        if (t_owner, t_sub, t_item) != (ta["owner_handle"], ta["subclass_id"], ta["item_def"]):
            raise ValueError(f"target AWP identity/lifetime changed at public tick {tt}")
        if b_fields != (t_owner, t_seq, t_start, t_sub, t_item):
            raise ValueError(f"base-to-graft AWP fields differ at public tick {tt}")
        if d_active == da["entity_handle"] or t_active == ta["entity_handle"]:
            raise ValueError("AWP is active in at least one exact per-frame resident sample")

        donor_time = Decimal(donor_net[dt]) / 64
        target_time = Decimal(target_net[tt]) / 64
        age_seconds = Decimal(str(donor_time)) - Decimal(str(d_start))
        age_ticks = age_seconds * 64
        if age_ticks != age_ticks.to_integral_value() or age_ticks < 0:
            raise ValueError(f"donor AWP age is not a nonnegative integer 64 Hz tick at {dt}")
        mapped_start = target_time - age_seconds
        mapped_float = struct.unpack("<f", struct.pack("<f", float(mapped_start)))[0]
        if Decimal(str(mapped_float)) != mapped_start:
            raise ValueError(f"mapped target start is not exactly representable at tick {tt}")
        rows.append({
            "target_demo_tick": tt,
            "donor_capture_demo_tick": dt,
            "target_net_tick": target_net[tt],
            "donor_net_tick": donor_net[dt],
            "target_active_slot_from_actual_slotstream": frame["active_slot"],
            "donor_awp_sequence_wire": f"U64({d_seq})",
            "donor_awp_sequence_start_wire": f"F32({d_start})",
            "donor_age_ticks_64hz": int(age_ticks),
            "donor_age_seconds": format(age_seconds, "f"),
            "derived_target_sequence_wire": f"U64({d_seq})",
            "derived_target_sequence_start_seconds": format(mapped_start, "f"),
            "current_target_sequence_wire": f"U64({t_seq})",
            "current_target_sequence_start_seconds": format(Decimal(str(t_start)), "f"),
        })
    if len({r["derived_target_sequence_wire"] for r in rows}) != 1:
        raise ValueError("donor sequence changes; this schedule must be split at that state transition")
    return {
        "schema": "awp-age-preserving-derived-field-schedule.v1",
        "scope": "CPU-only derived schedule for the exact inactive AWP lifetime and exact 153 slotstream frames. No writes applied.",
        "apply_authorized": False,
        "native_acceptance": False,
        "frame_count": len(rows),
        "donor_to_target_net_tick_offset": next(iter(offsets)),
        "donor_to_target_clock_offset_seconds": format(Decimal(next(iter(offsets))) / 64, "f"),
        "derived_sequence_values": dict(Counter(r["derived_target_sequence_wire"] for r in rows)),
        "derived_start_values": dict(Counter(r["derived_target_sequence_start_seconds"] for r in rows)),
        "frames": rows,
        "limits": [
            "Raw U64 sequence values are copied from the exact donor lifetime; no ASEQ or semantic sequence mapping is inferred.",
            "m_flSeqStartTime is derived by preserving donor age at each actual donor/target net-tick pair, using 64 Hz verified by the donor arm service_time receipt.",
            "The resident audits establish the AWP is not active at these sampled frames; the AG2P parser checks weaponselect only for target pawn 326 and does not interpret other commands.",
            "This does not establish native animation consumer behavior, physical attachment correctness, or presentation acceptance.",
            "No DEM, pack, or resident field was modified."
        ]
    }
