"""Read the installed CS2 weapon VData catalog through ValveResourceFormat.

This is shipped-data cataloging only. It does not claim that any item can be
granted or that a grant has been proven in a running server.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
from typing import Any


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _brace_delta(line: str, quoted: bool = False) -> tuple[int, bool]:
    """Count structural braces on one KV3 line, ignoring strings/comments."""
    delta = 0
    escaped = False
    i = 0
    while i < len(line):
        char = line[i]
        if quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
            i += 1
            continue
        if char == '"':
            quoted = True
        elif char == "/" and i + 1 < len(line) and line[i + 1] == "/":
            break
        elif char == "{":
            delta += 1
        elif char == "}":
            delta -= 1
        i += 1
    return delta, quoted


def _matching_brace(text: str, opening: int) -> int:
    """Return the close-brace offset paired with opening, respecting KV3 strings."""
    depth = 0
    quoted = False
    escaped = False
    i = opening
    while i < len(text):
        char = text[i]
        if quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char == "/" and i + 1 < len(text) and text[i + 1] == "/":
            newline = text.find("\n", i)
            if newline < 0:
                break
            i = newline
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise ValueError("unbalanced object in weapons DATA block")


def _root_records(text: str) -> list[tuple[str, str]]:
    """Read object-valued root keys only; never mistake nested children for items."""
    root_match = re.search(r"(?m)^\s*\{\s*$", text)
    if root_match is None:
        raise ValueError("VRF DATA block has no root object")
    root_open = text.find("{", root_match.start(), root_match.end())
    records: list[tuple[str, str]] = []
    depth = 1
    quoted = False
    offset = root_open + 1
    for line in text[root_open + 1 :].splitlines(keepends=True):
        content = line.rstrip("\r\n")
        if depth == 1:
            key_match = re.match(r'^\s*(?:"(\d+)"|([A-Za-z_][A-Za-z0-9_]*))\s*=\s*$', content)
            if key_match:
                key = key_match.group(1) or key_match.group(2)
                opening = text.find("{", offset + len(content))
                if opening < 0:
                    raise ValueError(f"object missing for root key {key}")
                # Reject a later unrelated block if this assignment is scalar.
                between = text[offset + len(content) : opening]
                if between.strip():
                    raise ValueError(f"unexpected value before object for root key {key}")
                closing = _matching_brace(text, opening)
                records.append((key, text[opening : closing + 1]))
        delta, quoted = _brace_delta(line, quoted)
        depth += delta
        offset += len(line)
    return records


def _scalar(value: str) -> Any:
    value = value.strip()
    if value.startswith("resource_name:"):
        value = value[len("resource_name:") :].strip()
    if len(value) >= 2 and value[0] == value[-1] == '"':
        return bytes(value[1:-1], "utf-8").decode("unicode_escape")
    if value.lower() in ("true", "false"):
        return value.lower() == "true"
    if re.fullmatch(r"[+-]?\d+", value):
        return int(value)
    if re.fullmatch(r"[+-]?(?:\d+\.\d*|\.\d+)(?:[eE][+-]?\d+)?", value):
        return float(value)
    if value.startswith("[") and value.endswith("]"):
        body = value[1:-1].strip()
        return [_scalar(part) for part in body.split(",")] if body else []
    return None


def _direct_fields(block: str) -> dict[str, Any]:
    """Parse scalar assignments one level below a record, ignoring descendants."""
    fields: dict[str, Any] = {}
    depth = 1
    quoted = False
    for line in block[1:-1].splitlines():
        if depth == 1:
            match = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$", line)
            if match:
                name, raw = match.groups()
                raw = re.sub(r"\s+//.*$", "", raw).strip()
                parsed = _scalar(raw)
                if parsed is not None:
                    if name in fields:
                        raise ValueError(f"duplicate direct field {name}")
                    fields[name] = parsed
        delta, quoted = _brace_delta(line, quoted)
        depth += delta
    return fields


def parse_weapon_data(data: str, listed_assets: set[str]) -> tuple[list[dict], list[dict]]:
    """Build usable numeric item records and explain every incomplete numeric record."""
    entries: list[dict] = []
    excluded: list[dict] = []
    seen_ids: set[int] = set()
    for key, block in _root_records(data):
        if not key.isdecimal():
            continue
        item_id = int(key)
        if item_id in seen_ids:
            raise ValueError(f"duplicate numeric item definition {item_id}")
        seen_ids.add(item_id)
        fields = _direct_fields(block)
        name = fields.get("m_szName")
        engine_class = fields.get("_class")
        weapon_type = fields.get("m_WeaponType")
        gear_slot = fields.get("m_GearSlot")
        model = fields.get("m_szWorldModel")
        skeleton = fields.get("m_szAnimSkeleton")
        reasons = []
        if isinstance(name, str) and name.startswith("item_"):
            reasons.append("non_weapon_inventory_equipment")
        elif not isinstance(name, str) or not name.startswith("weapon_"):
            reasons.append("missing_weapon_designer_name")
        if not isinstance(engine_class, str) or not engine_class.startswith("weapon_"):
            reasons.append("missing_weapon_engine_class")
        if not isinstance(model, str) or not model:
            reasons.append("missing_world_model")
        elif (model + "_c").lower() not in listed_assets:
            reasons.append("world_model_absent_from_installed_vpk")
        if skeleton is not None and (skeleton + "_c").lower() not in listed_assets:
            reasons.append("animation_skeleton_absent_from_installed_vpk")
        if reasons:
            excluded.append({"item_def_index": item_id, "name": name, "engine_class": engine_class,
                             "weapon_type": weapon_type, "gear_slot": gear_slot,
                             "world_model": model, "reasons": reasons})
            continue
        entry = {
            "item_def_index": item_id,
            "name": name,
            "engine_class": engine_class,
            "weapon_type": fields.get("m_WeaponType"),
            "gear_slot": fields.get("m_GearSlot"),
            "world_model": model,
            "anim_skeleton": skeleton,
            "max_clip": fields.get("m_iMaxClip1"),
            "primary_reserve_max": fields.get("m_nPrimaryReserveAmmoMax"),
            "cycle_time_primary": fields.get("m_flCycleTime"),
            "silencer_type": fields.get("m_eSilencerType"),
            "has_burst_mode": fields.get("m_bHasBurstMode"),
            "is_full_auto": fields.get("m_bIsFullAuto"),
            "zoom_levels": fields.get("m_nZoomLevels"),
            "reloads_single_shells": fields.get("m_bReloadsSingleShells"),
            "is_revolver": fields.get("m_bIsRevolver"),
            "asset_presence": {
                "world_model": (model + "_c").lower() in listed_assets,
                "anim_skeleton": (skeleton + "_c").lower() in listed_assets if skeleton else None,
            },
            "anim_skeleton_status": "present" if skeleton else "not_declared_unverified",
        }
        entries.append(entry)
    if not entries:
        raise ValueError("no numeric weapon records with installed model assets were found")
    ids_by_model: dict[str, list[int]] = {}
    for entry in entries:
        ids_by_model.setdefault(entry["world_model"], []).append(entry["item_def_index"])
    for entry in entries:
        aliases = ids_by_model[entry["world_model"]]
        if len(aliases) > 1:
            entry["shared_model_item_def_indices"] = aliases
    return entries, excluded


def _run(vrf: Path, vpk: Path, *args: str) -> str:
    completed = subprocess.run([str(vrf), "-i", str(vpk), *args], check=True,
                               capture_output=True, text=True, errors="replace", timeout=60)
    return completed.stdout


def write_catalog_exclusive(path: Path, catalog: dict) -> None:
    """Create the requested output once; never replace an existing zoo file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(catalog, stream, indent=2)
        stream.write("\n")


def build_catalog(game_root: Path, vrf: Path) -> dict:
    """Read installed CS2 data and return a build-pinned weapon/equipment catalog."""
    game_root, vrf = Path(game_root).resolve(), Path(vrf).resolve()
    if game_root.name.lower() != "csgo":
        raise ValueError("game_root must be the installed game/csgo directory")
    vpk = game_root / "pak01_dir.vpk"
    steam_inf = game_root / "steam.inf"
    client = game_root / "bin" / "win64" / "client.dll"
    server = game_root / "bin" / "win64" / "server.dll"
    for path in (vpk, steam_inf, client, server, vrf):
        if not path.is_file():
            raise FileNotFoundError(path)
    pin_paths = {
        label: path
        for label, path in (("steam_inf", steam_inf), ("client", client),
                            ("server", server), ("pak01_dir", vpk), ("vrf", vrf))
    }
    pins = {label: {"path": str(path), "sha256": _sha256(path)}
            for label, path in pin_paths.items()}
    build_fields = {}
    for line in steam_inf.read_text(encoding="utf-8", errors="replace").splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            build_fields[key.strip()] = value.strip()
    data = _run(vrf, vpk, "-f", "scripts/weapons.vdata_c", "-b", "DATA")
    listing = _run(vrf, vpk, "--vpk_list")
    listed_assets = {
        line.split(" CRC:", 1)[0].strip().lower()
        for line in listing.splitlines() if " CRC:" in line
    }
    entries, excluded = parse_weapon_data(data, listed_assets)
    for label, path in pin_paths.items():
        if _sha256(path) != pins[label]["sha256"]:
            raise RuntimeError(f"input changed during VRF extraction: {label}")
    return {
        "schema": "weapon-zoo-catalog.v1",
        "game_root": str(game_root),
        "build": {
            "product": build_fields.get("ProductName"),
            "patch_version": build_fields.get("PatchVersion"),
            "client_version": build_fields.get("ClientVersion"),
            "server_version": build_fields.get("ServerVersion"),
            "source_revision": build_fields.get("SourceRevision"),
            "version_date": build_fields.get("VersionDate"),
        },
        "build_pins": pins,
        "entries": sorted(entries, key=lambda item: item["item_def_index"]),
        "excluded": sorted(excluded, key=lambda item: item["item_def_index"]),
        "evidence_scope": "Installed VData and VPK asset presence only; no native grant or gameplay proof.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game-root", required=True, type=Path,
                        help="installed game/csgo directory containing pak01_dir.vpk")
    parser.add_argument("--vrf", required=True, type=Path, help="ValveResourceFormat CLI executable")
    parser.add_argument("--out", required=True, type=Path, help="output JSON path")
    args = parser.parse_args()
    catalog = build_catalog(args.game_root, args.vrf)
    write_catalog_exclusive(args.out, catalog)
    print(f"{len(catalog['entries'])} catalog entries; {len(catalog['excluded'])} excluded numeric records")


if __name__ == "__main__":
    main()
