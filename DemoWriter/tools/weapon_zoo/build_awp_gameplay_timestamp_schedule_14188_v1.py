"""Prepare (but do not apply) the AWP gameplay-state timestamp schedule."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import struct
from pathlib import Path

ROOT = Path(r"C:\demoparser\DemoWriter")
SOURCE_198F_SHA = "198F381A900A9A14AFE2822AB746A4F6462434D15960EC080D5406CC78A820B6"
APPLIED_2FIELD_SHA = "AC60548A843C222663E123997003F26BAFDC16B5B896841FAD8113E1A08EF3C9"
EXPECTED_MODEL = 8629077258365044185
EXPECTED_DONOR = (493, 189, 116, 1901037, 1425573)
EXPECTED_TARGET = (574, 184, 483, 7914046, 11288902)
EXPECTED_PAWN = (326, 41, 689)
SOURCE_ROWS = ROOT / ".scratch/awp-timestamp-derived-v1/donor-audit.json"
TARGET_ROWS = ROOT / ".scratch/awp-timestamp-derived-v1/applied-target-audit.json"
BASE_SCHEDULE = ROOT / "reports/build-transition-14188-20261001/awp-sequence-age-derived-wb326-v3b/schedule.json"
OUT = ROOT / "reports/build-transition-14188-20261001/awp-timestamp-derived-v1"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def pin(path: Path) -> dict:
    path = path.resolve()
    return {"path": str(path), "sha256": sha(path), "bytes": path.stat().st_size}


def typed(row: dict, typ: str):
    value = row["value"]
    prefix = typ + "("
    if not isinstance(value, str) or not value.startswith(prefix) or not value.endswith(")"):
        raise ValueError(f"{row.get('field_name')} expected {typ}, got {value!r}")
    raw = value[len(prefix):-1]
    number = float(raw) if typ == "F32" else int(raw, 10)
    if typ == "F32" and not math.isfinite(number):
        raise ValueError("non-finite F32")
    return f32(number) if typ == "F32" else number


def f32(value: float) -> float:
    return struct.unpack("<f", struct.pack("<f", value))[0]


def index_rows(path: Path) -> dict[tuple[int, int, str], dict]:
    rows = json.loads(path.read_text(encoding="utf-8"))
    index = {}
    for row in rows:
        key = (int(row["tick"]), int(row["entity_id"]), str(row["field_name"]))
        if key in index:
            raise ValueError(f"duplicate audit row {key}")
        index[key] = row
    return index


def require(index: dict, tick: int, entity: int, field_suffix: str) -> dict:
    matches = [r for (t, e, n), r in index.items() if t == tick and e == entity and n.endswith("." + field_suffix)]
    if len(matches) != 1:
        raise ValueError(f"expected one {field_suffix} row at tick={tick} entity={entity}, got {len(matches)}")
    return matches[0]


def prepare() -> dict:
    if sha(ROOT / ".scratch/final-graft-cumulative-v6-wb326-v10/wF2/old-demo-engine-recipes.dem") != SOURCE_198F_SHA:
        raise ValueError("source 198F changed")
    if sha(ROOT / ".scratch/awp-sequence-age-applied-198f-v1/awp-sequence-age-applied.dem") != APPLIED_2FIELD_SHA:
        raise ValueError("two-field candidate changed")
    base = json.loads(BASE_SCHEDULE.read_text(encoding="utf-8"))
    frames = base.get("frames")
    if len(frames) != 153 or (frames[0]["target_demo_tick"], frames[-1]["target_demo_tick"]) != (1549, 1701):
        raise ValueError("base schedule is not the exact 153-frame window")
    donor = index_rows(SOURCE_ROWS)
    target = index_rows(TARGET_ROWS)
    writes = []
    evidence = []
    target_owner = EXPECTED_TARGET[4]
    donor_entity, donor_class, donor_serial, donor_handle, donor_owner = EXPECTED_DONOR
    target_entity, target_class, target_serial, target_handle, target_owner = EXPECTED_TARGET
    pawn_entity, pawn_class, pawn_serial = EXPECTED_PAWN
    offsets = set()
    for frame in frames:
        tt = int(frame["target_demo_tick"])
        dt = int(frame["donor_capture_demo_tick"])
        tn = int(frame["target_net_tick"])
        dn = int(frame["donor_net_tick"])
        if frame["target_active_slot_from_actual_slotstream"] < 0:
            raise ValueError("invalid target active slot")
        offsets.add(tn - dn)
        d_owner = typed(require(donor, dt, donor_entity, "m_hOwnerEntity"), "U32")
        d_seq = typed(require(donor, dt, donor_entity, "m_hSequence"), "U64")
        d_model = typed(require(donor, dt, donor_entity, "m_hModel"), "U64")
        d_item = typed(require(donor, dt, donor_entity, "m_iItemDefinitionIndex"), "U32")
        d_sub = typed(require(donor, dt, donor_entity, "m_nSubclassID"), "U32")
        d_stamp = typed(require(donor, dt, donor_entity, "m_flWeaponGameplayAnimStateTimestamp"), "F32")
        t_owner = typed(require(target, tt, target_entity, "m_hOwnerEntity"), "U32")
        t_seq = typed(require(target, tt, target_entity, "m_hSequence"), "U64")
        t_model = typed(require(target, tt, target_entity, "m_hModel"), "U64")
        t_item = typed(require(target, tt, target_entity, "m_iItemDefinitionIndex"), "U32")
        t_sub = typed(require(target, tt, target_entity, "m_nSubclassID"), "U32")
        t_stamp = typed(require(target, tt, target_entity, "m_flWeaponGameplayAnimStateTimestamp"), "F32")
        active = typed(require(target, tt, pawn_entity, "m_hActiveWeapon"), "U32")
        if (d_owner, d_seq, d_model, d_item, d_sub) != (donor_owner, 1, EXPECTED_MODEL, 9, 2473296462):
            raise ValueError(f"donor identity/state mismatch at {dt}")
        if (t_owner, t_model, t_item, t_sub) != (target_owner, EXPECTED_MODEL, 9, 2473296462):
            raise ValueError(f"target identity/model mismatch at {tt}")
        if t_seq != 1 or active == target_handle:
            raise ValueError(f"target is not the expected inactive AWP state at {tt}")
        if not math.isclose(t_stamp, 1776.09375, rel_tol=0.0, abs_tol=1e-7):
            raise ValueError(f"source timestamp baseline changed at {tt}: {t_stamp}")
        shift = (tn - dn) / 64.0
        offsets.add(tn - dn)
        derived = f32(d_stamp + shift)
        writes.append({"tick": tt, "entity_index": target_entity, "class_id": target_class,
                       "serial": target_serial, "field_path": [138],
                       "value": {"type": "f32", "value": derived}})
        evidence.append({"target_tick": tt, "donor_tick": dt, "target_net_tick": tn,
                         "donor_net_tick": dn, "offset_ticks": tn-dn,
                         "donor_timestamp_f32": d_stamp, "derived_timestamp_f32": derived,
                         "source_timestamp_f32": t_stamp, "target_model_resource_id": t_model,
                         "active_weapon_handle": active})
    if offsets != {90815}:
        raise ValueError(f"per-frame offset changed: {sorted(offsets)}")
    # Restore to the source's actual serialized timestamp after the derived interval.
    restore = typed(require(target, 1702, target_entity, "m_flWeaponGameplayAnimStateTimestamp"), "F32")
    if (typed(require(target, 1702, target_entity, "m_hOwnerEntity"), "U32"),
        typed(require(target, 1702, target_entity, "m_hModel"), "U64")) != (target_owner, EXPECTED_MODEL):
        raise ValueError("target lifetime/model does not extend through restore tick 1702")
    if typed(require(target, 1702, target_entity, "m_hSequence"), "U64") != 5:
        raise ValueError("source sequence is not restored at tick 1702")
    writes.append({"tick": 1702, "entity_index": target_entity, "class_id": target_class,
                   "serial": target_serial, "field_path": [138],
                   "value": {"type": "f32", "value": restore}})
    if OUT.exists():
        raise FileExistsError(OUT)
    OUT.mkdir(parents=True, exist_ok=False)
    schedule = {"schema": "awp-gameplay-animation-timestamp-derived-schedule.v1",
                "apply_authorized": False, "native_acceptance": False,
                "required_rewrite_input_sha256": APPLIED_2FIELD_SHA,
                "scope": "One added F32 timestamp field for the exact matched AWP lifetime; un-applied contingency only.",
                "field": {"name": "CWeaponAWP.m_flWeaponGameplayAnimStateTimestamp",
                          "field_path": [138], "wire_type": "F32"},
                "derivation": {"formula": "f32(donor_timestamp + (target_net_tick - donor_net_tick)/64)",
                               "constant_offset_ticks": 90815, "donor_rows": len(evidence),
                               "target_source_value_f32": 1776.09375,
                               "explicit_restore_tick": 1702, "restore_value_f32": restore},
                "identity": {"donor": {"entity": donor_entity, "class_id": donor_class, "serial": donor_serial,
                                         "entity_handle": donor_handle, "owner_handle": donor_owner,
                                         "item_def": 9, "subclass": 2473296462,
                                         "model_resource_id": EXPECTED_MODEL},
                            "target": {"entity": target_entity, "class_id": target_class, "serial": target_serial,
                                         "entity_handle": target_handle, "owner_handle": target_owner,
                                         "item_def": 9, "subclass": 2473296462,
                                         "model_resource_id": EXPECTED_MODEL}},
                "writes": writes,
                "limits": ["Schedule is not applied; two-field native comparison is still pending.",
                           "The timestamp is derived only after exact per-frame AWP identity, owner, item, subclass and model checks; it is not a blind global clock shift.",
                           "U64 m_hSequence remains wire-domain; no local ASEQ ordinal is claimed.",
                           "No native acceptance or visual/animation success is asserted."]}
    (OUT / "schedule.json").write_text(json.dumps(schedule, indent=2) + "\n", encoding="utf-8")
    proof = {"schema": "awp-gameplay-timestamp-derived-proof.v1", "status": "prepared_unapplied_contingency",
             "apply_authorized": False, "native_acceptance": False,
             "candidate_input": {"path": str((ROOT/".scratch/awp-sequence-age-applied-198f-v1/awp-sequence-age-applied.dem").resolve()),
                                "sha256": APPLIED_2FIELD_SHA},
             "source_198f_sha256": SOURCE_198F_SHA, "schedule_sha256": sha(OUT/"schedule.json"),
             "donor_audit": pin(SOURCE_ROWS), "target_audit": pin(TARGET_ROWS),
             "base_two_field_derivation": pin(BASE_SCHEDULE),
             "model_and_lifetime_rows": evidence,
             "formula": "f32(donor m_flWeaponGameplayAnimStateTimestamp + mapped net-tick delta / 64)",
             "clock_basis": "Each donor/target net-tick pair is present in the actual 153-frame V3 slotstream; all offsets are 90815 and the existing V3 proof qualifies 64 Hz.",
             "restore": {"tick": 1702, "source_value_f32": restore,
                         "entity_lifetime_retained": True, "source_generation": [574,184,483]},
             "limits": ["No DEM writes were performed by this builder.",
                        "The timestamp is treated as an animation-time field for a narrow derived experiment, not proven causal native state.",
                        "This is an additional field contingency, not a three-field fix or acceptance claim."]}
    (OUT / "proof.json").write_text(json.dumps(proof, indent=2) + "\n", encoding="utf-8")
    return {"schedule": str(OUT/"schedule.json"), "proof": str(OUT/"proof.json"),
            "rows": len(writes), "frame_rows": len(evidence), "constant_offset_ticks": 90815,
            "source_restore_f32": restore}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--prepare", action="store_true", help="prepare an unapplied schedule (default)")
    parser.parse_args()
    print(json.dumps(prepare(), indent=2))


if __name__ == "__main__":
    main()
