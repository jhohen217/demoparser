"""Read-only per-frame m_hModel join for the pinned WB326 AWP schedule.

This wrapper reuses the frozen V2 age derivation, but binds it to the final
198F DEM and separately requires identical typed m_hModel resource IDs for the
same weapon lifetime in donor, original base, and final candidate streams.
It never writes a DEM or applies scheduled fields.
"""
from __future__ import annotations

import re
from typing import Any

from tools.weapon_zoo.derive_awp_sequence_age_schedule_14188_v2 import derive_schedule

_U64 = re.compile(r"U64\(([0-9]+)\)\Z")
MODEL_PATH = [4, 16]


def _parse_model(value: Any) -> int:
    if not isinstance(value, str):
        raise ValueError("m_hModel value must be a typed U64 string")
    m = _U64.fullmatch(value)
    if not m:
        raise ValueError(f"m_hModel expected U64, got {value!r}")
    n = int(m.group(1), 10)
    if not 0 <= n < (1 << 64):
        raise ValueError("m_hModel resource ID outside U64 range")
    return n


def _model_rows(records, *, ticks, entity, class_id, serial, label):
    expected = set(ticks)
    found = {}
    for row in records:
        if row.get("entity_id") != entity or row.get("field_path") != MODEL_PATH:
            continue
        if (row.get("class_id"), row.get("serial")) != (class_id, serial):
            raise ValueError(f"{label} m_hModel entity/class/serial changed")
        tick = row.get("tick")
        if type(tick) is not int or tick not in expected or tick in found:
            raise ValueError(f"{label} m_hModel tick is invalid, out of range, or duplicated")
        found[tick] = _parse_model(row.get("value"))
    if set(found) != expected:
        raise ValueError(f"{label} m_hModel does not cover the exact 153-frame window")
    return found


def derive_schedule_with_model(*, frames, donor_records, target_records, base_records,
                               donor_model_records, base_model_records,
                               target_model_records, donor_net, target_net,
                               prime_arm_server_tick, prime_arm_service_time,
                               donor_awp, target_awp, pack_weaponselects,
                               expected_model_resource_id: int,
                               final_candidate_sha256: str):
    """Require a 3-stream exact model-ID join, then derive against final target rows."""
    if type(expected_model_resource_id) is not int or not 0 <= expected_model_resource_id < (1 << 64):
        raise ValueError("expected current AWP model resource ID must be U64 integer")
    if not isinstance(final_candidate_sha256, str) or not re.fullmatch(r"[0-9A-Fa-f]{64}", final_candidate_sha256):
        raise ValueError("final candidate rewrite input must be pinned by a SHA-256")
    donor_ticks = [r.get("source_tick") for r in frames]
    target_ticks = [r.get("target_tick") for r in frames]
    dm = _model_rows(donor_model_records, ticks=donor_ticks, entity=donor_awp["entity"],
                     class_id=donor_awp["class_id"], serial=donor_awp["serial"], label="donor")
    bm = _model_rows(base_model_records, ticks=target_ticks, entity=target_awp["entity"],
                     class_id=target_awp["class_id"], serial=target_awp["serial"], label="base")
    tm = _model_rows(target_model_records, ticks=target_ticks, entity=target_awp["entity"],
                     class_id=target_awp["class_id"], serial=target_awp["serial"], label="final candidate")
    for tick, dt in zip(target_ticks, donor_ticks):
        values = (dm[dt], bm[tick], tm[tick])
        if values != (expected_model_resource_id,) * 3:
            raise ValueError(f"AWP m_hModel resource ID differs across donor/base/final candidate at target tick {tick}: {values}")

    # The target resident query contains the V2 fields plus m_hModel. Pass only
    # the V2 field rows into the immutable derivation, after the model join above.
    target_without_model = [r for r in target_records if not (
        r.get("entity_id") == target_awp["entity"] and r.get("field_path") == MODEL_PATH)]
    result = derive_schedule(frames=frames, donor_records=donor_records,
        target_records=target_without_model, base_records=base_records,
        donor_net=donor_net, target_net=target_net,
        prime_arm_server_tick=prime_arm_server_tick,
        prime_arm_service_time=prime_arm_service_time,
        donor_awp=donor_awp, target_awp=target_awp,
        pack_weaponselects=pack_weaponselects)
    result["schema"] = "awp-age-preserving-derived-field-schedule.v3"
    result["required_rewrite_input_sha256"] = final_candidate_sha256.upper()
    result["required_rewrite_input_scope"] = "Final 198F only; intermediate W_B and earlier candidates are not valid rewrite inputs."
    result["model_identity"] = {
        "field": "CBodyComponentBaseAnimGraph.m_hModel",
        "field_path": MODEL_PATH,
        "wire_type": "U64",
        "resource_id": expected_model_resource_id,
        "donor_rows": len(dm), "base_rows": len(bm), "final_candidate_rows": len(tm),
        "all_frames_match_same_current_asset_resource_id": True,
    }
    for row in result["frames"]:
        row["donor_awp_model_resource_id"] = dm[row["donor_capture_demo_tick"]]
        row["base_awp_model_resource_id"] = bm[row["target_demo_tick"]]
        row["final_candidate_awp_model_resource_id"] = tm[row["target_demo_tick"]]
    result["limits"].append("Per-frame m_hModel resource-ID equality is not a presentation or physical attachment acceptance result.")
    return result
