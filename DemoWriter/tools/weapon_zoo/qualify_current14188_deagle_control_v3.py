#!/usr/bin/env python3
"""CPU-only SourceTV qualifier for a one-actor current-build Deagle control.

This tool only reads a closed control capture and runs pinned offline exporters.
It never launches CS2/HLAE or edits a demo. The output records a three-public-tick
Phoenix/CDEagle identity window; it does not claim a live runtime identity or pose.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import math
import re
import subprocess
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
EXPECTED_WRITER = ROOT / ".scratch/current-slotpool-target/release/demo-writer.exe"
EXPECTED_WRITER_SHA = "9FE66D90DDDF3D89126841319B57D3C59E1F041D9B7597D3AD1447DF22E92DEA"
EXPECTED_EVENTS_TOOL = ROOT / "target/release/inspect-entity-events.exe"
EXPECTED_EVENTS_SHA = "F5254DF33648EF1A362CB859C97483F88FF8F026812AF669184F82AFD18B4D8A"
EXPECTED_RESIDENT_TOOL = ROOT / "target/release/audit-entity-fields.exe"
EXPECTED_RESIDENT_SHA = "ABEE96D30B8B5E4555ACD2F20F5F7E3FCB28E63DB20B66190BBF2B1C0DF300BB"
EXPECTED_ASSET_PROOF = ROOT / ".scratch/current14188-deagle-c4-rigs-cpu-v1/proof.json"
EXPECTED_ASSET_PROOF_SHA = "0FCADBE46BB4767104F5838C8821E07E0AD55A04142DA0508FA8A9DFC7B63743"
CURRENT_BUILD_MANIFEST = ROOT / "reports/build-transition-14188-20261001/installed-build-manifest.json"
CURRENT_BUILD_MANIFEST_SHA = "91917793E96FEC8C0B138AF7FE69EB2EEF440E8820E467E80A3430EF6A0F64F6"
CURRENT_CENSUS_COLLECTOR = ROOT / "tools/collect_conversion_lane_census_14188_v2.ps1"
CURRENT_CENSUS_COLLECTOR_SHA = "8B1C731AD0DBA8DD2D4430D9F187FF8EA76E05CF5934A04E9ABA4C40BF7815F7"
CURRENT_GAME_EXE = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Counter-Strike Global Offensive\game\bin\win64\cs2.exe")
CURRENT_GAME_EXE_SHA = "BB25389A10B381B0B50C984087F34E6B30F2919108751A0FDD97CF0DFC142C7B"
CURRENT_GENERATOR = ROOT / "tools/weapon_zoo/current14188_deagle_control.py"
CURRENT_GENERATOR_SHA = "CC46B22755692EDE08B0322D6C328BA27C9BA5DB31CB636AEB2A9FACC22C1D60"
CURRENT_GENERATOR_TEST = ROOT / "tools/weapon_zoo/test_current14188_deagle_control.py"
CURRENT_GENERATOR_TEST_SHA = "5E152A19F39B0590B604F3F5088A9DD5C98724BB4353C95567497B2F4FA527F3"
CURRENT_PYTHON_SHA = "42AC541168E97DEDB9AABD8BE335539FC41C682E414B9E8D137B164FB68683B0"
CONTROL_PORT = 31402
EXPECTED_PHOENIX_MODEL = "agents/models/tm_phoenix/tm_phoenix.vmdl"
EXPECTED_PHOENIX_MODEL_ID = 14379379687539722497
EXPECTED_DEAGLE_MODEL = "weapons/models/deagle/weapon_pist_deagle.vmdl"
EXPECTED_DEAGLE_CLASS = "CDEagle"
EXPECTED_DEAGLE_SUBCLASS = 628863847
EXPECTED_LIVE_ITEM = 1
CONTROL_SCHEMA = "current14188-deagle-control.v1"
CENSUS_SCHEMA = "conversion-lane-read-only-census.14188.v2"
CENSUS_BASELINES = {
    r"C:\Program Files (x86)\Steam\steamapps\common\Counter-Strike Global Offensive\game\csgo\gameinfo.gi": "8835DD99A78AF3064018388E09CEBE384D48B6B1F1C21B848E47C4FAEEADD621",
    r"C:\temp\ag2-native-finalization-20260930\lookat.txt": "8113F3E307FCDF61AD7B7A1E6B6A5C6B6140C60EDBC3332D139BEEDE9A4472F7",
    r"C:\demoparser\lookat.txt": "7A5445AF88B705D585B916A4F8E8C1BE444852588C6890AE8E0AD62835E13CB7",
}
CENSUS_PORT_SCOPE = "Local OR Remote ports 31339/31341/31402, ALL returned TCP states"
MAX_CAPTURE_TICKS = 10000
MAX_EXPORT_BYTES = 64 * 1024 * 1024
HANDLE_INDEX_MASK = 0x3FFF


class QualificationError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def pin(path: Path) -> dict[str, Any]:
    path = Path(path).resolve(strict=True)
    return {"path": str(path), "sha256": sha256(path), "bytes": path.stat().st_size}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise QualificationError(message)


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    require(type(value) is dict, f"expected JSON object: {path}")
    return value


def require_pin(path: Path, expected: str | None = None) -> dict[str, Any]:
    row = pin(path)
    if expected is not None:
        require(row["sha256"] == expected, f"pinned input hash changed: {path}")
    return row


def parse_field_writes(text: str) -> dict[str, list[tuple[int, str]]]:
    """Parse demo-writer's human-readable exact-value field listing."""
    result: dict[str, list[tuple[int, str]]] = {}
    current_tick: int | None = None
    tick_re = re.compile(r"^\s*tick\s+(\d+)\s*$")
    value_re = re.compile(r"\b(?:U32|U64|I32|I64|F32|F64|String|VecXYZ|QAngle|Bool)\(.*\)")
    for line in text.splitlines():
        match = tick_re.match(line)
        if match:
            current_tick = int(match.group(1))
            continue
        if current_tick is None:
            continue
        field_match = re.match(r"^\s+([A-Za-z0-9_.]+)\s+(.+?)\s+path\s+\[", line)
        if not field_match:
            continue
        field_name, remainder = field_match.groups()
        value_match = value_re.search(remainder)
        if value_match:
            result.setdefault(field_name, []).append((current_tick, value_match.group(0)))
    return result


def state_at(writes: dict[str, list[tuple[int, str]]], suffix: str, tick: int) -> str:
    matches = [(t, v) for name, rows in writes.items() if name.endswith(suffix)
               for t, v in rows if t <= tick]
    require(matches, f"no prior serialized write for {suffix} by tick {tick}")
    last_tick = max(t for t, _ in matches)
    values = {v for t, v in matches if t == last_tick}
    require(len(values) == 1, f"ambiguous same-tick value for {suffix} at {last_tick}")
    return next(iter(values))


def scalar(value: str, kind: str) -> int:
    match = re.fullmatch(re.escape(kind) + r"\((-?\d+)\)", value)
    require(match is not None, f"expected {kind} scalar, got {value}")
    return int(match.group(1))


def string_value(value: str) -> str:
    match = re.fullmatch(r'String\("((?:[^"\\]|\\.)*)"\)', value)
    require(match is not None, f"expected serialized String, got {value}")
    return bytes(match.group(1), "utf-8").decode("unicode_escape")


def parse_pose(path: Path) -> list[dict[str, str]]:
    with Path(path).open(newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    require(rows, "pose exporter returned no rows")
    return rows


def pose_vector(row: dict[str, str]) -> dict[str, float]:
    keys = ("body_x", "body_y", "body_yaw", "eye_pitch", "eye_yaw")
    values: dict[str, float] = {}
    for key in keys:
        raw = row.get(key, "")
        require(raw not in (None, ""), f"pose row omitted vector field {key}")
        value = float(raw)
        require(math.isfinite(value), f"pose vector field {key} is non-finite")
        values[key] = value
    return values


def validate_capture_result(result: dict[str, Any], demo: Path, demo_sha: str) -> None:
    require(result.get("schema") == CONTROL_SCHEMA, "capture result schema mismatch")
    require(result.get("status") == "captured_pending_sourcetv_qualification",
            "capture is not a normally closed pending SourceTV control")
    require(result.get("native_validation") == "pending", "capture improperly claims native validation")
    require("failure" not in result and "cleanup_error" not in result and "post_census_error" not in result,
            "capture contains failure or cleanup error")
    require(result.get("ownership_ready") is True and result.get("normal_quit_sent") is True,
            "capture did not prove owned startup and normal quit")
    require(type(result.get("exit_code")) is int and result["exit_code"] == 0,
            "owned CS2 did not exit normally with code zero")
    require(result.get("owned_pid_absent") is True and result.get("all_cs2_absent") is True
            and result.get("port_clear") is True, "capture result did not prove owned process/listener absence")
    require(result.get("port") == CONTROL_PORT, f"control must use censused NetCon port {CONTROL_PORT}")
    require(Path(result.get("exe", "")).resolve() == CURRENT_GAME_EXE.resolve() and
            result.get("exe_sha256") == CURRENT_GAME_EXE_SHA,
            "capture executable path/hash is not the pinned current CS2 build")
    argv = result.get("argv")
    require(type(argv) is list and "-netconport" in argv and
            argv[argv.index("-netconport") + 1] == str(CONTROL_PORT),
            "capture command line does not bind the required NetCon port")
    commands = result.get("commands")
    require(type(commands) is list, "capture result omits its fenced command journal")
    command_names = [r.get("name") for r in commands if type(r) is dict]
    required = ("record-start", "give-deagle", "select-pistol", "record-stop", "normal-quit")
    for name in required:
        require(command_names.count(name) == 1, f"capture command journal must contain exactly one {name}")
    positions = [command_names.index(name) for name in required]
    require(positions == sorted(positions), "capture weapon command order differs from the reviewed control recipe")
    expected_commands = {"give-deagle": "give weapon_deagle", "select-pistol": "slot2",
                         "record-stop": "tv_stoprecord", "normal-quit": "quit"}
    for row in commands:
        if row.get("name") in expected_commands:
            require(row.get("command") == expected_commands[row["name"]],
                    f"capture mutated the reviewed {row['name']} command")
    require(Path(result.get("demo", {}).get("path", "")).resolve() == demo.resolve(),
            "capture DEM path does not match selected input")
    require(result.get("demo", {}).get("sha256") == demo_sha, "capture DEM SHA does not match result pin")
    require(type(result["demo"].get("size")) is int and result["demo"]["size"] == demo.stat().st_size,
            "capture DEM length does not match result")


def validate_census(census: dict[str, Any], *, after: bool) -> None:
    require(census.get("schema") == CENSUS_SCHEMA, "closed-lane census schema mismatch")
    require(census.get("build_manifest_sha256") == CURRENT_BUILD_MANIFEST_SHA,
            "closed-lane census is not bound to the pinned current build manifest")
    require(census.get("occupancy_and_known_baselines_clear") is True,
            "closed-lane census does not report a clear lane")
    require(census.get("apps") == [] and census.get("ports") == [],
            "closed-lane census still has an app or endpoint")
    require(census.get("port_scope") == CENSUS_PORT_SCOPE,
            "closed-lane census port scope differs from the exact all-state collector contract")
    baselines = census.get("baselines")
    require(type(baselines) is list and len(baselines) == len(CENSUS_BASELINES),
            "closed-lane census does not contain the exact three baseline rows")
    by_path = {row.get("path"): row for row in baselines if type(row) is dict}
    require(set(by_path) == set(CENSUS_BASELINES), "closed-lane census baseline path set differs")
    require(all(row.get("matches") is True and
                row.get("expected_sha256") == CENSUS_BASELINES[path] and
                row.get("observed_sha256") == CENSUS_BASELINES[path]
                for path, row in by_path.items()), "closed-lane baseline mismatch")
    if after:
        require(census.get("owner_cleanup_proved") is False,
                "post-run census must remain current-host-only; owned cleanup is proven by result")
    nvidia = census.get("latest_all_nvidia_provider_event")
    require(type(nvidia) is dict and nvidia.get("id") == 153 and nvidia.get("record_id") == 76139
            and nvidia.get("provider") == "nvlddmkm",
            "census does not preserve the admitted NVIDIA provider-event baseline")
    collector = census.get("collector")
    require(type(collector) is dict and Path(collector.get("path", "")).resolve() == CURRENT_CENSUS_COLLECTOR.resolve() and
            collector.get("sha256") == CURRENT_CENSUS_COLLECTOR_SHA,
            "closed-lane census collector pin differs")


def validate_current_build_manifest(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    manifest_pin = require_pin(path, CURRENT_BUILD_MANIFEST_SHA)
    manifest = read_json(path)
    require(manifest.get("schema") == "installed-cs2-build-transition.v1" and
            manifest.get("current_build") == "1.41.8.8/2000922/rev11064488" and
            manifest.get("native_launch_after_update") is False,
            "installed current build manifest metadata differs")
    files = manifest.get("files")
    require(type(files) is list and len(files) == 7, "current installed build manifest must pin seven files")
    inputs = [manifest_pin]
    for entry in files:
        require(type(entry) is dict and set(entry) >= {"source", "snapshot", "bytes", "sha256"},
                "malformed installed build source/snapshot row")
        expected = str(entry["sha256"]).upper()
        source = require_pin(Path(entry["source"]), expected)
        snapshot = require_pin(Path(entry["snapshot"]), expected)
        require(source["bytes"] == snapshot["bytes"] == entry["bytes"],
                "installed build source/snapshot byte lengths differ")
        inputs.extend([source, snapshot])
    fixed = [
        (CURRENT_GENERATOR, CURRENT_GENERATOR_SHA),
        (CURRENT_GENERATOR_TEST, CURRENT_GENERATOR_TEST_SHA),
        (CURRENT_GAME_EXE, CURRENT_GAME_EXE_SHA),
        (EXPECTED_WRITER, EXPECTED_WRITER_SHA),
        (Path(sys.executable), CURRENT_PYTHON_SHA),
        (CURRENT_CENSUS_COLLECTOR, CURRENT_CENSUS_COLLECTOR_SHA),
    ]
    inputs.extend(require_pin(path, expected) for path, expected in fixed)
    return manifest_pin, inputs


def find_three_tick_run(rows: list[dict[str, str]], pawn: int) -> list[dict[str, str]]:
    """Request three ticks within a sparse active interval; pose proves existence.

    weapon-timeline emits changes. Returned rows are a requested schedule, not
    fictitious dense CSV observations. Later pose and exact resident reads must
    independently establish all three actual ticks and full active identities.
    """
    grouped = {}
    for row in rows:
        if int(row["pawn_entity"]) != pawn:
            continue
        key = (int(row["handle"]), int(row["weapon_entity"]), row["weapon_class"],
               int(row["subclass_id"]), row.get("item_def_index", ""))
        grouped.setdefault(int(row["tick"]), {})[key] = row
    require(grouped and all(len(values) == 1 for values in grouped.values()),
            "ambiguous same-tick active timeline identities")
    changes = []
    for tick, values in sorted(grouped.items()):
        key, row = next(iter(values.items()))
        if not changes or changes[-1][1] != key:
            changes.append((tick, key, row))
    candidates = []
    for i, (start, key, row) in enumerate(changes):
        next_tick = changes[i+1][0] if i+1 < len(changes) else None
        if key[2] == EXPECTED_DEAGLE_CLASS and key[3] == EXPECTED_DEAGLE_SUBCLASS and (next_tick is None or next_tick > start+2):
            candidates.append([dict(row, tick=str(t), source_change_tick=str(start)) for t in range(start,start+3)])
    require(len(candidates) == 1,
            f"expected one unique sparse CDEagle interval covering three requested ticks, found {len(candidates)}")
    return candidates[0]


def validate_asset_proof(proof: dict[str, Any]) -> dict[str, Any]:
    models = proof.get("models")
    require(type(models) is list, "current asset proof lacks model rows")
    matches = [m for m in models if m.get("model") == EXPECTED_DEAGLE_MODEL]
    require(len(matches) == 1, "current item proof does not uniquely bind Deagle model")
    model = matches[0]
    metadata = model.get("weapon_metadata", {})
    require(metadata.get("current_item") == EXPECTED_LIVE_ITEM and
            metadata.get("designer") == "weapon_deagle" and
            len(model.get("names", [])) == 7 and len(model.get("parents", [])) == 7,
            "current items_game/VPK proof does not establish the Deagle item/model/skeleton")
    return {"expected_live_item_definition": EXPECTED_LIVE_ITEM,
            "allowed_live_item_definitions": [EXPECTED_LIVE_ITEM],
            "item_definition_provenance": "current pinned items_game item 1 plus current VPK/VRF Deagle model and seven-bone rig proof; this SourceTV export does not serialize or prove runtime item identity",
            "weapon_model": EXPECTED_DEAGLE_MODEL,
            "weapon_model_bone_count": 7,
            "weapon_bone_order_sha256": model.get("bone_order_sha256")}


def command_text(writer: Path, args: list[str], timeout: int = 180,
                 receipts: list[dict[str, Any]] | None = None) -> str:
    proc = subprocess.run([str(writer), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout, check=False)
    if proc.returncode != 0:
        raise QualificationError(f"offline exporter failed ({proc.returncode}): {' '.join(args[:2])}: {proc.stderr[-1500:]}")
    if len(proc.stdout.encode("utf-8")) > MAX_EXPORT_BYTES:
        raise QualificationError("offline writer output exceeded the bounded export size")
    if receipts is not None:
        receipts.append({"executable": str(writer.resolve()), "argv_tail": list(args),
                         "return_code": proc.returncode, "stdout_bytes": len(proc.stdout.encode("utf-8")),
                         "stderr": proc.stderr})
    return proc.stdout


def write_new(path: Path, data: bytes | str) -> None:
    mode = "xb" if isinstance(data, bytes) else "x"
    with path.open(mode) as f:
        f.write(data)


def resolve_actor_window(timeline_rows, actor_name, read_fields):
    """Pure roster join; never assumes tick-one equipment or native handles."""
    candidates = sorted({int(r["pawn_entity"]) for r in timeline_rows
                         if r.get("weapon_class") == EXPECTED_DEAGLE_CLASS
                         and int(r.get("subclass_id", "-1")) == EXPECTED_DEAGLE_SUBCLASS})
    require(candidates, "timeline contains no CDEagle control actors")
    matches = []
    for pawn in candidates:
        selected = find_three_tick_run(timeline_rows, pawn)
        ticks = [int(r["tick"]) for r in selected]
        pwrites = read_fields(pawn, "pawn", ticks[-1])
        links = [scalar(state_at(pwrites, "m_hController", t), "U32") for t in ticks]
        require(len(set(links)) == 1 and links[0] not in (0, 0xffffffff),
                "sampled pawn controller generation changes or is invalid")
        controller_full = links[0]
        controller = controller_full & HANDLE_INDEX_MASK
        require(controller > 0, "sampled controller entity index is invalid")
        cwrites = read_fields(controller, "controller", ticks[-1])
        names = [string_value(state_at(cwrites, "m_iszPlayerName", t)) for t in ticks]
        if actor_name not in names:
            continue
        require(names == [actor_name] * 3, "named actor changes inside selected control window")
        ph = [scalar(state_at(cwrites, "m_hPlayerPawn", t), "U32") for t in ticks]
        backlinks = [scalar(state_at(cwrites, "m_hPawn", t), "U32") for t in ticks]
        require(len(set(ph)) == 1 and ph == backlinks and ph[0] not in (0, 0xffffffff)
                and (ph[0] & HANDLE_INDEX_MASK) == pawn,
                "sampled controller does not reciprocally identify exact pawn generation")
        matches.append((pawn, controller, controller_full, ph[0], names[0], selected))
    require(len(matches) == 1, f"expected one exact controller name {actor_name!r}, found {len(matches)}")
    return matches[0]


def qualify(args: argparse.Namespace) -> dict[str, Any]:
    result_path, demo, out = args.result.resolve(strict=True), args.demo.resolve(strict=True), args.out_dir
    require(out.is_absolute() and out.drive.lower() == "c:", "qualification output must be absolute on C:")
    require(not out.exists(), "qualification output must be create-new")
    require(demo.suffix.lower() == ".dem" and demo.stat().st_size > 0, "input SourceTV DEM is missing/empty")
    writer = args.writer.resolve(strict=True)
    events_tool = args.events_tool.resolve(strict=True)
    resident_tool = args.resident_tool.resolve(strict=True)
    require_pin(writer, EXPECTED_WRITER_SHA)
    require_pin(events_tool, EXPECTED_EVENTS_SHA)
    require_pin(resident_tool, EXPECTED_RESIDENT_SHA)
    asset_path = args.asset_proof.resolve(strict=True)
    asset_pin = require_pin(asset_path, EXPECTED_ASSET_PROOF_SHA)
    asset_proof = read_json(asset_path)
    asset_expectation = validate_asset_proof(asset_proof)

    result = read_json(result_path)
    demo_pin = pin(demo)
    validate_capture_result(result, demo, demo_pin["sha256"])
    pre_path, post_path = args.preflight_census.resolve(strict=True), args.closed_census.resolve(strict=True)
    pre_census, post_census = read_json(pre_path), read_json(post_path)
    validate_census(pre_census, after=False)
    validate_census(post_census, after=True)
    started = dt.datetime.fromisoformat(result["started_utc"].replace("Z", "+00:00"))
    finished = dt.datetime.fromisoformat(result["finished_utc"].replace("Z", "+00:00"))
    pre_time = dt.datetime.fromisoformat(pre_census["observed_utc"].replace("Z", "+00:00"))
    post_time = dt.datetime.fromisoformat(post_census["observed_utc"].replace("Z", "+00:00"))
    require(pre_time <= started and post_time >= finished, "closed-lane census timestamps do not bracket the control run")

    manifest_pin, input_pins = validate_current_build_manifest(CURRENT_BUILD_MANIFEST)

    out.mkdir(parents=True, exist_ok=False)
    # Save evidence before any semantic assertion so a failed qualification is diagnosable.
    evidence = out / "raw"
    evidence.mkdir()
    exporter_receipts: list[dict[str, Any]] = []
    timeline_path = evidence / "weapon-timeline.csv"
    timeline = command_text(writer, ["weapon-timeline", "--output", str(timeline_path), str(demo)],
                             receipts=exporter_receipts)
    require(timeline == "" or len(timeline.encode("utf-8")) < 4096, "unexpected weapon-timeline stdout")
    require(timeline_path.is_file() and timeline_path.stat().st_size <= MAX_EXPORT_BYTES,
            "weapon timeline file missing or oversized")
    events_path = evidence / "entity-events.json"
    events_proc = subprocess.run([str(events_tool), str(demo)], capture_output=True, text=True,
                                 encoding="utf-8", errors="replace", timeout=180, check=False)
    exporter_receipts.append({"executable": str(events_tool.resolve()), "argv_tail": [str(demo)],
                              "return_code": events_proc.returncode,
                              "stdout_bytes": len(events_proc.stdout.encode("utf-8")),
                              "stderr": events_proc.stderr})
    write_new(events_path, events_proc.stdout)
    write_new(evidence / "entity-events.stderr.txt", events_proc.stderr)
    require(events_proc.returncode == 0, "entity-lifetime exporter failed")
    event_rows = json.loads(events_proc.stdout)
    require(type(event_rows) is list and len(event_rows) <= 1_000_000, "entity-lifetime export shape/size invalid")
    event_path = evidence / "entity-events.parsed.json"
    write_new(event_path, json.dumps(event_rows, separators=(",", ":")))
    timeline_rows = list(csv.DictReader(timeline_path.open(newline="", encoding="utf-8-sig")))
    require(timeline_rows and all(0 <= int(r["tick"]) <= MAX_CAPTURE_TICKS for r in timeline_rows),
            "timeline is empty or exceeds bounded capture ticks")

    # A newly given control weapon can first become active after tick one.
    # Resolve exact controller reciprocals at the three actual control ticks.
    def roster_read(entity, label, last):
        text = command_text(writer, ["fields", str(demo), "--entity", str(entity),
            "--from", "0", "--to", str(last), "--raw"], receipts=exporter_receipts)
        write_new(evidence / f"roster-{label}-{entity}-fields.txt", text)
        return parse_field_writes(text)
    pawn, controller, controller_full, pawn_full, actor_name, selected = resolve_actor_window(
        timeline_rows, args.actor_name, roster_read)
    ticks = [int(r["tick"]) for r in selected]
    first, last = ticks[0], ticks[-1]
    deagle_handle = int(selected[0]["handle"])
    deagle_entity = int(selected[0]["weapon_entity"])
    deagle_life = [e for e in event_rows if e.get("entity") == deagle_entity and
                   e.get("class_name") == EXPECTED_DEAGLE_CLASS and e.get("kind") == "create" and
                   int(e.get("tick", -1)) <= first]
    require(deagle_life, "CDEagle has no recorded create event before sampled active window")
    deagle_life.sort(key=lambda e: int(e["tick"]))
    deagle_identity = deagle_life[-1]
    require(not any(e.get("entity") == deagle_entity and e.get("class_name") == EXPECTED_DEAGLE_CLASS
                    and e.get("kind") == "delete" and
                    int(deagle_identity["tick"]) < int(e.get("tick", -1)) <= last for e in event_rows),
            "CDEagle entity was deleted during the sampled active window")
    require(type(deagle_identity.get("serial")) is int and type(deagle_identity.get("class_id")) is int,
            "CDEagle source entity lifetime lacks class/serial identity")
    require((int(deagle_identity["serial"]) << 14) | deagle_entity == deagle_handle,
            "CDEagle full handle and entity-lifetime serial disagree")

    pose_path = evidence / "phoenix-pose.csv"
    pose_stdout = command_text(writer, ["pose", "--entity", str(pawn), "--from", str(first), "--to", str(last),
                                       "--output", str(pose_path), str(demo)], receipts=exporter_receipts)
    write_new(evidence / "pose.stdout.txt", pose_stdout)
    pose_rows = [r for r in parse_pose(pose_path) if int(r["tick"]) in ticks]
    require([int(r["tick"]) for r in pose_rows] == ticks, "pose output is missing one or more exact public ticks")
    vectors = []
    topologies = set()
    widths = set()
    for row, timeline_row in zip(pose_rows, selected):
        active = int(row["active_weapon_handle"])
        require(active == int(timeline_row["handle"]) == deagle_handle,
                f"pose active handle disagrees with exact CDEagle timeline at tick {row['tick']}")
        topology = row.get("topology_hex", "")
        width = int(row.get("payload_len", "0"))
        require(topology and width > 4, "sample lacks a qualified skeleton topology/payload")
        topologies.add(topology.lower())
        widths.add(width)
        vectors.append({"tick": int(row["tick"]), **pose_vector(row)})
    require(len(topologies) == 1 and len(widths) == 1, "Phoenix pose topology/payload width changes inside control window")

    # Export exact serialized reads across the short capture so state at each sample
    # is established by its latest preceding write and entity lifetime serial.
    entity_fields: dict[tuple[int, str], dict[str, list[tuple[int, str]]]] = {}
    for ent, label, selectors in [
            (pawn, "pawn", ["m_hController", "m_hModel", "m_lifeState"]),
            (controller, "controller", ["m_iszPlayerName", "m_hPlayerPawn", "m_hPawn"]),
            (deagle_entity, "deagle", ["m_hOwnerEntity", "m_hModel"])]:
        all_text = command_text(writer, ["fields", str(demo), "--entity", str(ent), "--from", "0", "--to", str(last), "--raw"],
                                receipts=exporter_receipts)
        raw_path = evidence / f"{label}-{ent}-all-fields.txt"
        write_new(raw_path, all_text)
        entity_fields[(ent, label)] = parse_field_writes(all_text)
    pawn_fields = entity_fields[(pawn, "pawn")]
    controller_fields = entity_fields[(controller, "controller")]
    weapon_fields = entity_fields[(deagle_entity, "deagle")]
    actor_model_values = [scalar(state_at(pawn_fields, "CBodyComponentBaseAnimGraph.m_hModel", tick), "U64")
                          for tick in ticks]
    require(actor_model_values == [EXPECTED_PHOENIX_MODEL_ID] * 3,
            f"recorded actor model is not stable Phoenix resource {EXPECTED_PHOENIX_MODEL_ID}: {actor_model_values}")
    for tick in ticks:
        require(scalar(state_at(pawn_fields, "m_hController", tick), "U32") == controller_full,
                "pawn controller full handle changed during sample")
        require(scalar(state_at(controller_fields, "m_hPlayerPawn", tick), "U32") == pawn_full and
                scalar(state_at(controller_fields, "m_hPawn", tick), "U32") == pawn_full,
                "controller reciprocal full pawn handle changed during sample")
        require(string_value(state_at(controller_fields, "m_iszPlayerName", tick)) == actor_name,
                "controller name changed during sample")
        require(scalar(state_at(weapon_fields, "m_hOwnerEntity", tick), "U32") == pawn_full,
                "Deagle owner full handle is not the recorded Phoenix pawn")
    weapon_model_ids = [scalar(state_at(weapon_fields, "CBodyComponentBaseAnimGraph.m_hModel", tick), "U64")
                        for tick in ticks]
    require(len(set(weapon_model_ids)) == 1 and weapon_model_ids[0] != 0,
            "recorded Deagle model resource handle is absent or changes during sample")

    # Event lifetime identities drive the exact resident export query; no entity
    # serial is guessed from a native handle namespace.
    life_index: dict[tuple[int, str], dict[str, Any]] = {}
    for e in event_rows:
        if type(e) is dict and e.get("kind") == "create":
            life_index[(int(e.get("entity", -1)), str(e.get("class_name", "")))] = e
    def active_lifetime(entity: int, classname: str) -> dict[str, Any] | None:
        creates = [e for e in event_rows if e.get("entity") == entity and e.get("class_name") == classname
                   and e.get("kind") == "create" and int(e.get("tick", -1)) <= first]
        if not creates:
            return None
        chosen = max(creates, key=lambda e: int(e["tick"]))
        if any(e.get("entity") == entity and e.get("class_name") == classname and e.get("kind") == "delete"
               and int(chosen["tick"]) < int(e.get("tick", -1)) <= last for e in event_rows):
            return None
        return chosen

    pawn_life = active_lifetime(pawn, "CCSPlayerPawn")
    controller_life = active_lifetime(controller, "CCSPlayerController")
    require(pawn_life is not None and controller_life is not None, "pawn/controller lifetime class rows are missing")
    residents = [(pawn, pawn_life), (controller, controller_life), (deagle_entity, deagle_identity)]
    query = {"queries": [{"tick": tick, "entity_id": ent, "class_id": int(life["class_id"]),
                           "serial": int(life["serial"]), "field_paths": []}
                          for tick in ticks for ent, life in residents]}
    query_path = evidence / "resident-queries.json"
    write_new(query_path, json.dumps(query, indent=2) + "\n")
    resident_path = evidence / "resident-raw.json"
    proc = subprocess.run([str(resident_tool), str(demo), str(query_path)], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=180, check=False)
    write_new(resident_path, proc.stdout)
    write_new(evidence / "resident.stderr.txt", proc.stderr)
    require(proc.returncode == 0, "resident exporter failed")
    resident_rows = json.loads(proc.stdout)
    require(type(resident_rows) is list and resident_rows, "resident exporter returned no exact rows")
    for tick in ticks:
        for ent, life in residents:
            rows = [r for r in resident_rows if r.get("tick") == tick and r.get("entity_id") == ent
                    and r.get("class_id") == life["class_id"] and r.get("serial") == life["serial"]]
            require(rows, f"exact resident snapshot missing entity={ent} tick={tick}")

    resident_receipt_path = evidence / "resident-invocation.json"
    write_new(resident_receipt_path, json.dumps({"executable": str(resident_tool.resolve()),
        "argv_tail": [str(demo), str(query_path)], "return_code": proc.returncode,
        "stdout_bytes": len(proc.stdout.encode("utf-8")), "stderr": proc.stderr}, indent=2) + "\n")
    exporter_receipts_path = evidence / "exporter-invocations.json"
    write_new(exporter_receipts_path, json.dumps(exporter_receipts, indent=2) + "\n")

    census_pins = {"preflight": pin(pre_path), "closed_postrun": pin(post_path)}
    generator_pin = pin(result_path)
    evidence_inputs = [generator_pin, demo_pin, require_pin(writer, EXPECTED_WRITER_SHA),
                       require_pin(events_tool, EXPECTED_EVENTS_SHA), require_pin(resident_tool, EXPECTED_RESIDENT_SHA),
                       asset_pin, manifest_pin, *input_pins, *census_pins.values(),
                       pin(timeline_path), pin(events_path), pin(event_path), pin(pose_path),
                       pin(query_path), pin(resident_path)]
    evidence_inputs.extend(pin(path) for path in sorted(evidence.rglob("*")) if path.is_file())
    # Collapse duplicate path references only when their hashes are identical.
    unique: dict[str, dict[str, Any]] = {}
    for item in evidence_inputs:
        old = unique.setdefault(item["path"], item)
        require(old["sha256"] == item["sha256"], "same evidence path was pinned with conflicting hashes")
    report = {
        "schema": "current-one-actor-sourceTV-control.14188.v1",
        "status": "recorded_control_qualified_pending_live_playback",
        "roster_admission": "three_actual_active_control_ticks_exact_controller_reciprocals",
        "timeline_semantics": "sparse change interval; all three requested ticks independently verified by pose and resident fields",
        "scope": "Three contiguous public SourceTV ticks for one named Phoenix actor with an exact active CDEagle generation; no native runtime/readback, HLAE attachment, rendered visibility, or conversion-fidelity claim.",
        "qualifier": {**pin(Path(__file__)), "schema": "current-one-actor-sourceTV-control.14188.v1"},
        "generator": {**require_pin(CURRENT_GENERATOR, CURRENT_GENERATOR_SHA), "schema": CONTROL_SCHEMA},
        "original_result": generator_pin,
        "demo": demo_pin,
        "inputs": list(unique.values()),
        "host_fences": census_pins,
        "current_build_manifest": manifest_pin,
        "recorded_actor": {"index": pawn, "controller_index": controller, "name": actor_name,
            "model": EXPECTED_PHOENIX_MODEL, "model_resource_id": EXPECTED_PHOENIX_MODEL_ID,
            "recorded_pawn_handle": pawn_full, "recorded_controller_handle": controller_full,
            "native_handle_namespace": "fresh typed runtime readback required"},
        "active_control": {**asset_expectation, "public_ticks": ticks,
            "recorded_active_handle": deagle_handle, "recorded_weapon_entity": deagle_entity,
            "class": EXPECTED_DEAGLE_CLASS, "designer": "weapon_deagle", "subclass_id": EXPECTED_DEAGLE_SUBCLASS,
            "recorded_model_resource_id": weapon_model_ids[0],
            "runtime_identity_status": "pending fresh typed runtime readback; SourceTV does not prove live item/class"},
        "recorded_entities": [{"entity_id": ent, "class_id": int(life["class_id"]), "serial": int(life["serial"])}
                              for ent, life in residents],
        "vectors": vectors,
        "skeleton": {"topology_hex": next(iter(topologies)), "payload_len": next(iter(widths)),
                     "sample_count": 3, "weapon_rig_bone_count": 7,
                     "weapon_rig_bone_order_sha256": asset_expectation["weapon_bone_order_sha256"]},
        "schedule": {"kind": "bounded_exact_public_ticks", "start": first, "end": last,
                     "ticks": ticks, "query_entities_per_tick": 3,
                     "order": ["pawn/controller identity", "CDEagle owner/model", "pose active handle/vector/topology",
                               "resident exact class/serial field snapshot"]},
        "resident_export": {"producer": pin(resident_tool), "query": pin(query_path), "stdout": pin(resident_path),
                            "stderr": pin(evidence / "resident.stderr.txt"),
                            "invocation_receipt": pin(resident_receipt_path), "ticks": ticks,
                            "rows": len(resident_rows)},
        "exporter_invocation_receipts": pin(exporter_receipts_path),
        "pass": True,
        "limits": ["No native_inventory_item_definition value is claimed from SourceTV.",
                   "Live item definition 1 is an expected runtime identity, backed by the separately pinned current items_game/VPK Deagle asset proof.",
                   "Recorded entity indices, serials and full handles are SourceTV-only and are not reused as native handles.",
                   "Playback must freshly prove Phoenix/CDEagle RTTI, owner/controller reciprocals, item 1, exact active handle, skeleton and attachment rig before physical calibration."]
    }
    report_path = out / "qualification.json"
    write_new(report_path, json.dumps(report, indent=2) + "\n")
    return {"report": str(report_path.resolve()), "sha256": sha256(report_path),
            "ticks": ticks, "actor": actor_name, "pawn": pawn, "weapon": deagle_entity, "pass": True}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--result", type=Path, required=True, help="closed current14188_deagle_control result.json")
    ap.add_argument("--demo", type=Path, required=True, help="exact DEM path/hash in result.json")
    ap.add_argument("--actor-name", required=True, help="exact unique recorded controller name from the run")
    ap.add_argument("--preflight-census", type=Path, required=True)
    ap.add_argument("--closed-census", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True, help="create-new absolute C: output directory")
    ap.add_argument("--writer", type=Path, default=EXPECTED_WRITER)
    ap.add_argument("--events-tool", type=Path, default=EXPECTED_EVENTS_TOOL)
    ap.add_argument("--resident-tool", type=Path, default=EXPECTED_RESIDENT_TOOL)
    ap.add_argument("--asset-proof", type=Path, default=EXPECTED_ASSET_PROOF)
    args = ap.parse_args(argv)
    try:
        print(json.dumps(qualify(args), indent=2))
        return 0
    except Exception as exc:
        if args.out_dir.is_absolute() and args.out_dir.drive.lower() == "c:" and args.out_dir.is_dir():
            failure_path = args.out_dir / "qualification-failure.json"
            if not failure_path.exists():
                try:
                    write_new(failure_path, json.dumps({"schema": "current-one-actor-sourceTV-control.14188.v1",
                        "pass": False, "native_action_performed": False,
                        "error": f"{type(exc).__name__}: {exc}"}, indent=2) + "\n")
                except OSError:
                    pass
        print(json.dumps({"status": "unqualified", "error": f"{type(exc).__name__}: {exc}",
                          "native_action_performed": False}), flush=True)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
