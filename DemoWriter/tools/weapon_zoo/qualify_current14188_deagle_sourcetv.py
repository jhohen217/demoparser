#!/usr/bin/env python3
"""Offline qualification of a captured current-build SourceTV Deagle interval.

This tool only reads an already closed SourceTV demo with the pinned 9FE6
demo-writer. It does not launch/control CS2 and does not assume a player model.
It finds an exact CDEagle/subclass active-handle interval, then checks the
recorded pawn/controller reciprocity, model resource ID, and per-public-tick
active handle. A Phoenix/model match is reported only as a measured ID; callers
may optionally supply an independently established expected model ID.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Any


WRITER_SHA256 = "9FE66D90DDDF3D89126841319B57D3C59E1F041D9B7597D3AD1447DF22E92DEA"
EXPECTED_CLASS = "CDEagle"
EXPECTED_SUBCLASS = 628863847
U32 = 0xFFFFFFFF
CONTROLLER_INDEX_MASK = 0x7FF  # recorded player-controller entity-handle domain
MAX_INTERVAL_TICKS = 4096


class QualificationError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def run_writer(writer: Path, args: list[str], timeout: int = 180) -> str:
    cp = subprocess.run([str(writer), *args], capture_output=True, text=True,
                        timeout=timeout, check=False)
    if cp.returncode:
        raise QualificationError(
            f"demo-writer returned {cp.returncode} for {args[0]}: {cp.stderr[-1000:]}"
        )
    return cp.stdout


def parse_u32_field(text: str, field: str) -> list[int]:
    return [int(v) for v in re.findall(re.escape(field) + r"\s+U32\((\d+)\)", text)]


def parse_model_ids(text: str) -> list[int]:
    rows = re.findall(r"(?:^|\s)[^\r\n]*\.m_hModel\s+U64\((\d+)\)", text, re.M)
    return [int(v) for v in rows]


def read_timeline(path: Path) -> list[dict[str, Any]]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    need = {"tick", "pawn_entity", "handle", "weapon_class", "subclass_id",
            "item_def_index", "resolution", "handle_proof"}
    if not rows or not need.issubset(rows[0]):
        raise QualificationError("weapon timeline is empty or has an unexpected header")
    return rows


def find_exact_intervals(rows: list[dict[str, Any]], min_ticks: int,
                         expected_item: int | None = None) -> list[dict[str, int]]:
    """Build active spans from actual active-handle writes; require exact serial proof."""
    by_pawn: dict[int, dict[int, set[tuple[int, str, int, int | None, str]]]] = {}
    for r in rows:
        try:
            pawn, tick = int(r["pawn_entity"]), int(r["tick"])
            handle = int(r["handle"])
            weapon_class = r["weapon_class"]
            subclass = int(r["subclass_id"])
            item = int(r["item_def_index"]) if r["item_def_index"].strip() else None
        except (TypeError, ValueError) as e:
            raise QualificationError("malformed weapon timeline row") from e
        by_pawn.setdefault(pawn, {}).setdefault(tick, set()).add(
            (handle, weapon_class, subclass, item, r["resolution"] + ":" + r["handle_proof"])
        )
    found = []
    for pawn, ticks in by_pawn.items():
        ordered = sorted(ticks)
        for i, tick in enumerate(ordered):
            at_tick = ticks[tick]
            if len(at_tick) != 1:
                targeted = [v for v in at_tick if v[1] == EXPECTED_CLASS and v[2] == EXPECTED_SUBCLASS]
                if targeted:
                    raise QualificationError(f"conflicting target active-handle rows pawn={pawn} tick={tick}")
                continue
            handle, klass, subclass, item, proof = next(iter(at_tick))
            if klass != EXPECTED_CLASS or subclass != EXPECTED_SUBCLASS:
                continue
            if not proof.startswith("exact_handle:") or proof.split(":", 1)[1] not in {"m_hOuter", "entity_serial"}:
                continue
            if expected_item is not None and item != expected_item:
                continue
            end = ordered[i + 1] - 1 if i + 1 < len(ordered) else tick
            if end - tick + 1 >= min_ticks:
                found.append({"pawn_entity": pawn, "start_tick": tick, "end_tick": end,
                              "active_weapon_handle": handle, "item_def_index": item})
    return sorted(found, key=lambda x: (x["start_tick"], x["pawn_entity"], x["active_weapon_handle"]))


def validate_pose(csv_path: Path, interval: dict[str, int]) -> dict[str, Any]:
    with csv_path.open(newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    lo, hi, wanted = interval["start_tick"], interval["end_tick"], interval["active_weapon_handle"]
    selected = [r for r in rows if lo <= int(r["tick"]) <= hi]
    expected_count = hi - lo + 1
    ticks = [int(r["tick"]) for r in selected]
    if ticks != list(range(lo, hi + 1)):
        raise QualificationError("pose export does not contain every public tick in active interval")
    active = [int(r["active_weapon_handle"]) if r["active_weapon_handle"] else None for r in selected]
    if any(v != wanted for v in active):
        raise QualificationError("recorded active handle changed inside qualified interval")
    models = [int(r["m_hModel"]) for r in selected if r.get("m_hModel", "").strip()]
    return {"tick_count": expected_count, "public_tick_range": [lo, hi],
            "active_weapon_handle": wanted, "active_handle_stable": True,
            "pose_ticks_contiguous": True, "model_ids_from_pose": sorted(set(models))}


def verify_controller(writer: Path, demo: Path, pawn: int, out: Path) -> dict[str, Any]:
    pawn_text = run_writer(writer, ["fields", str(demo), "--entity", str(pawn),
                                   "--from", "1", "--to", "1", "--only", "m_hController", "--raw"])
    (out / "pawn-controller-tick1.txt").write_text(pawn_text, encoding="utf-8")
    handles = parse_u32_field(pawn_text, "m_hController")
    if not handles or len(set(handles)) != 1 or handles[0] in (0, U32):
        raise QualificationError("recorded pawn controller handle is missing or unstable")
    controller_handle = handles[0]
    controller = controller_handle & CONTROLLER_INDEX_MASK
    if controller <= 0:
        raise QualificationError("recorded controller entity index is invalid")
    ctrl_text = run_writer(writer, ["fields", str(demo), "--entity", str(controller),
                                   "--from", "1", "--to", "1", "--raw"])
    (out / "controller-tick1-fields.txt").write_text(ctrl_text, encoding="utf-8")
    names = re.findall(r'm_iszPlayerName\s+String\("([^"\r\n]*)"\)', ctrl_text)
    hp = parse_u32_field(ctrl_text, "m_hPlayerPawn")
    h = parse_u32_field(ctrl_text, "m_hPawn")
    if not names or len(set(names)) != 1 or not names[0] or not hp or not h:
        raise QualificationError("recorded controller name or reciprocal pawn fields are absent")
    if len(set(hp)) != 1 or len(set(h)) != 1 or (hp[0] & CONTROLLER_INDEX_MASK) != pawn or (h[0] & CONTROLLER_INDEX_MASK) != pawn:
        raise QualificationError("recorded controller does not reciprocally point to candidate pawn")
    return {"recorded_controller_entity": controller, "pawn_controller_handle": controller_handle,
            "controller_name": names[0], "controller_player_pawn_handle": hp[0],
            "controller_pawn_handle": h[0], "reciprocal_recorded_identity": True}


def qualify(writer: Path, demo: Path, out: Path, *, min_ticks: int,
            expected_model: int | None, expected_item: int | None) -> dict[str, Any]:
    if not writer.is_absolute() or not writer.is_file() or sha256(writer) != WRITER_SHA256:
        raise QualificationError("writer is not the pinned current 9FE6 build")
    if not demo.is_absolute() or not demo.is_file():
        raise QualificationError("SourceTV demo must be an existing absolute file")
    if not out.is_absolute() or out.drive.lower() != "c:" or out.exists():
        raise QualificationError("output must be a new absolute C: directory")
    if min_ticks < 2 or min_ticks > MAX_INTERVAL_TICKS:
        raise QualificationError("minimum interval outside bounded range")
    out.mkdir(parents=True, exist_ok=False)
    timeline_path = out / "weapon-timeline.csv"
    timeline_raw = run_writer(writer, ["weapon-timeline", str(demo), "--output", str(timeline_path)], timeout=300)
    (out / "weapon-timeline-stdout.txt").write_text(timeline_raw, encoding="utf-8")
    intervals = find_exact_intervals(read_timeline(timeline_path), min_ticks, expected_item)
    if len(intervals) != 1:
        raise QualificationError(f"expected one exact active CDEagle interval, found {len(intervals)}")
    interval = intervals[0]
    if interval["end_tick"] - interval["start_tick"] + 1 > MAX_INTERVAL_TICKS:
        raise QualificationError("candidate active interval exceeds bounded pose query")
    pawn = interval["pawn_entity"]
    pose_path = out / "active-pose.csv"
    run_writer(writer, ["pose", str(demo), "--entity", str(pawn), "--from", str(interval["start_tick"]),
                       "--to", str(interval["end_tick"]), "--output", str(pose_path)], timeout=180)
    pose = validate_pose(pose_path, interval)
    model_text = run_writer(writer, ["fields", str(demo), "--entity", str(pawn), "--from", "1",
                                     "--to", str(interval["end_tick"]), "--only", "m_hModel", "--raw"], timeout=180)
    (out / "pawn-model-fields.txt").write_text(model_text, encoding="utf-8")
    models = sorted(set(parse_model_ids(model_text)))
    if len(models) != 1:
        raise QualificationError(f"recorded pawn model resource ID missing/unstable: {models}")
    if expected_model is not None and models[0] != expected_model:
        raise QualificationError("measured recorded model ID differs from independently supplied expected ID")
    controller = verify_controller(writer, demo, pawn, out)
    report = {"schema": "current14188-deagle-sourcetv-qualification.v1",
              "demo_path": str(demo.resolve()), "demo_sha256": sha256(demo),
              "writer_path": str(writer.resolve()), "writer_sha256": sha256(writer),
              "recorded_pawn_entity": pawn, "recorded_controller": controller,
              "active_interval": interval, "pose_audit": pose,
              "pawn_model_resource_id_u64": models[0], "model_matches_expected": expected_model is not None,
              "weapon_class": EXPECTED_CLASS, "weapon_subclass_id": EXPECTED_SUBCLASS,
              "item_definition_index_observed": interval["item_def_index"],
              "evidence": {name: {"path": str((out / name).resolve()), "sha256": sha256(out / name)}
                           for name in ("weapon-timeline.csv", "active-pose.csv", "pawn-model-fields.txt",
                                        "pawn-controller-tick1.txt", "controller-tick1-fields.txt")},
              "pass": True, "native_execution_performed": False,
              "limits": ["The recorded pawn/entity handles belong only to this SourceTV recording.",
                         "A numeric model resource ID is measured; naming it Phoenix requires a separate pinned asset/catalog join."]}
    report_path = out / "qualification.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    report["report_path"] = str(report_path.resolve())
    report["report_sha256"] = sha256(report_path)
    return report


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--writer", type=Path, default=Path(r"C:\demoparser\DemoWriter\.scratch\current-slotpool-target\release\demo-writer.exe"))
    p.add_argument("--demo", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--min-stable-ticks", type=int, default=3)
    p.add_argument("--expected-model-u64", type=int)
    p.add_argument("--expected-item-def", type=int)
    a = p.parse_args()
    try:
        result = qualify(a.writer, a.demo, a.out, min_ticks=a.min_stable_ticks,
                         expected_model=a.expected_model_u64, expected_item=a.expected_item_def)
    except (QualificationError, OSError, subprocess.SubprocessError) as e:
        print(json.dumps({"pass": False, "native_execution_performed": False, "error": str(e)}))
        return 2
    print(json.dumps({"pass": True, "report_path": result["report_path"],
                      "report_sha256": result["report_sha256"],
                      "pawn": result["recorded_pawn_entity"],
                      "controller": result["recorded_controller"]["recorded_controller_entity"],
                      "name": result["recorded_controller"]["controller_name"],
                      "interval": result["active_interval"],
                      "model_u64": result["pawn_model_resource_id_u64"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
