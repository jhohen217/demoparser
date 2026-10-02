"""Narrow CPU-side qualification for a proven native eflags refresh transition.

This add-on never changes the source census or its strict `verified` value. It
only classifies one exact, hash-pinned native refresh-bit difference when the
paired identity/presentation rows are otherwise byte-for-byte equivalent.
It makes no pose, body, rendering, or GPU acceptance claim.
"""
from __future__ import annotations

import copy
import hashlib
import json
import argparse
from pathlib import Path
from typing import Any


PROOF_SHA256 = "71D048E57BC13CAF9FB49D645BB1B19916B27AA81EF802F7D7920A35FC14371F"
CLIENT_SHA256 = "9DDF30D68B8EF66607783D418C4F74A6004CF2104572E6C630625E52C1C1202D"
SCHEMA_SOURCE = "reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1/current14188-world-schema-v1.json"
SCHEMA_SHA256 = "4BB55EDBADD211C198F00ECBEFA8DF4CD465C73F086C7DC004CE332A49D0052C"
FIELD_PATH = "presentation.entity_eflags_raw_u32"
ALLOWED_CHANGED_BITS = 0x18000
TARGET_INDEX = 783
TARGET_FULL_HANDLE = 24969999
TARGET_CLASS = "weapon_glock"


class QualificationError(ValueError):
    pass


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def _exact_uint32(value: Any, label: str) -> int:
    if type(value) is not int or value < 0 or value > 0xFFFFFFFF:
        raise QualificationError(f"{label} must be an exact uint32 integer")
    return value


def _row_key(section: str, row: dict) -> tuple:
    if section == "player_pawns":
        identity = row.get("pawn")
        prefix = "pawn"
    elif section == "world_weapons":
        identity = row.get("identity")
        prefix = "weapon"
    elif section == "hud_models":
        identity = row.get("hud")
        prefix = "hud"
    elif section == "resource_models":
        identity = row.get("identity") or row.get("resource")
        prefix = "resource"
    else:
        raise QualificationError(f"unexpected census section {section}")
    if not isinstance(identity, dict) or identity.get("valid") is not True:
        raise QualificationError(f"{section} row has no valid typed identity")
    handle = identity.get("handle")
    index = identity.get("index")
    if type(handle) is not int or not 0 <= handle <= 0xFFFFFFFF:
        raise QualificationError(f"{section} row has invalid full handle")
    if type(index) is not int or not 0 <= index <= 0x7FFF:
        raise QualificationError(f"{section} row has invalid entity index")
    return (prefix, index, handle)


def _normalized_without_eflags(value: Any, *, remove: bool = False) -> Any:
    if isinstance(value, dict):
        return {key: _normalized_without_eflags(item, remove=remove)
                for key, item in value.items()
                if not (remove and key == "entity_eflags_raw_u32")}
    if isinstance(value, list):
        return [_normalized_without_eflags(item, remove=remove) for item in value]
    return value


def _paired_rows(before: dict, after: dict, section: str) -> tuple[dict, dict]:
    left_rows, right_rows = before.get(section), after.get(section)
    if not isinstance(left_rows, list) or not isinstance(right_rows, list):
        raise QualificationError(f"missing/non-list {section} records")
    if len(left_rows) != len(right_rows):
        raise QualificationError(f"{section} record count changed")
    left: dict[tuple, dict] = {}
    right: dict[tuple, dict] = {}
    for row in left_rows:
        if not isinstance(row, dict):
            raise QualificationError(f"malformed {section} row")
        key = _row_key(section, row)
        if key in left:
            raise QualificationError(f"duplicate {section} identity")
        left[key] = row
    for row in right_rows:
        if not isinstance(row, dict):
            raise QualificationError(f"malformed {section} row")
        key = _row_key(section, row)
        if key in right:
            raise QualificationError(f"duplicate {section} identity")
        right[key] = row
    if left.keys() != right.keys():
        raise QualificationError(f"{section} identities changed or records are missing")
    return left, right


def qualify(raw_census: dict, proof_path: str | Path, *,
            expected_proof_sha256: str = PROOF_SHA256,
            expected_client_sha256: str = CLIENT_SHA256) -> dict:
    """Return an additive classification while preserving raw strict failure.

    Inputs are an actual paired census object and the pinned native proof file.
    Exceptions are fail-closed. The returned object contains copies of the
    original strict comparison fields; `verified` remains false.
    """
    if not isinstance(raw_census, dict) or raw_census.get("schema") != "owned-world-HUD-census.14188.v2":
        raise QualificationError("unsupported raw census schema")
    if raw_census.get("no_native_calls_or_writes") is not True:
        raise QualificationError("raw census is not a read-only measurement")
    if raw_census.get("acceptance") is not False:
        raise QualificationError("raw census must retain its original non-acceptance state")

    proof_path = Path(proof_path).resolve(strict=True)
    proof_sha = _sha256(proof_path)
    if proof_sha != expected_proof_sha256.upper() or proof_sha != PROOF_SHA256:
        raise QualificationError("native refresh proof SHA-256 differs from the pinned proof")
    try:
        proof = json.loads(proof_path.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        raise QualificationError(f"cannot parse pinned native proof: {exc}") from exc
    if not isinstance(proof, dict) or proof.get("schema") != "current-14188-eflags-native-refresh-proof.v1":
        raise QualificationError("native proof schema mismatch")
    if proof.get("client_sha256", "").upper() != expected_client_sha256.upper() or expected_client_sha256.upper() != CLIENT_SHA256:
        raise QualificationError("native proof is not pinned to the expected current client")
    field = proof.get("field", {})
    if field != {"name": "C_BaseEntity.m_iEFlags", "offset": 884, "schema": SCHEMA_SOURCE}:
        raise QualificationError("native proof field/schema pin differs")
    actual = proof.get("actual", {})
    if actual.get("index") != TARGET_INDEX or actual.get("status") != "Original comparison false retained":
        raise QualificationError("native proof does not bind the retained target observation")
    if proof.get("native_execution") is not False:
        raise QualificationError("native proof unexpectedly claims an execution")

    sources = raw_census.get("sources")
    if not isinstance(sources, dict):
        raise QualificationError("raw census does not name the proof-bound current world schema")
    schema_pins = {str(path).replace("\\", "/").lower(): str(digest).upper()
                   for path, digest in sources.items()}
    schema_entries = [(path, digest) for path, digest in schema_pins.items()
                      if path.endswith(SCHEMA_SOURCE.lower())]
    if len(schema_entries) != 1 or schema_entries[0][1] != SCHEMA_SHA256:
        raise QualificationError("raw census current world schema path/hash differs from the proof pin")

    comparison = raw_census.get("comparison")
    if not isinstance(comparison, dict) or comparison.get("verified") is not False:
        raise QualificationError("strict comparison must remain explicitly false")
    failures = comparison.get("failures")
    if (type(comparison.get("comparisons")) is not int or comparison["comparisons"] <= 0 or
            type(comparison.get("failed_comparisons")) is not int or comparison["failed_comparisons"] != 1 or
            not isinstance(failures, list) or len(failures) != 1):
        raise QualificationError("strict comparison has missing, multiple, or uncounted failures")
    failure = failures[0]
    if (failure.get("record") != f"world_weapon:{TARGET_INDEX}" or failure.get("field") != FIELD_PATH or
            failure.get("reason") != "stable identity/presentation field changed between passes"):
        raise QualificationError("strict failure is not the one exact qualified eflags field")

    before = raw_census.get("before")
    after = raw_census.get("after")
    if not isinstance(before, dict) or not isinstance(after, dict):
        raise QualificationError("raw paired census records are missing")
    paired: dict[str, tuple[dict, dict]] = {}
    for section in ("player_pawns", "world_weapons", "hud_models", "resource_models"):
        paired[section] = _paired_rows(before, after, section)
    weapon_left, weapon_right = paired["world_weapons"]
    target_key = next((key for key in weapon_left if key[1] == TARGET_INDEX), None)
    if target_key is None or target_key not in weapon_right:
        raise QualificationError("target weapon record is missing")
    left_row, right_row = weapon_left[target_key], weapon_right[target_key]
    if target_key[2] != TARGET_FULL_HANDLE or left_row.get("identity", {}).get("class_name") != TARGET_CLASS:
        raise QualificationError("target full generation/class differs from the pinned observation")

    # All census records and every field except the exact target eflags word
    # must be unchanged. This explicitly rejects identity/serial/owner/model
    # changes even if a stale comparison summary omitted them.
    for section, (left, right) in paired.items():
        for key in left:
            remove_target_flag = section == "world_weapons" and key == target_key
            if _normalized_without_eflags(left[key], remove=remove_target_flag) != _normalized_without_eflags(right[key], remove=remove_target_flag):
                raise QualificationError(f"unreported record change in {section} identity {key}")

    before_flag = _exact_uint32(left_row.get("presentation", {}).get("entity_eflags_raw_u32"), "raw before eflags")
    after_flag = _exact_uint32(right_row.get("presentation", {}).get("entity_eflags_raw_u32"), "raw after eflags")
    proof_before = _exact_uint32(actual.get("before"), "proof before eflags")
    proof_after = _exact_uint32(actual.get("after"), "proof after eflags")
    if (before_flag, after_flag) != (proof_before, proof_after) or (failure.get("before"), failure.get("after")) != (before_flag, after_flag):
        raise QualificationError("raw strict failure does not equal the proof-bound before/after values")
    changed = before_flag ^ after_flag
    if changed == 0 or changed & ~ALLOWED_CHANGED_BITS:
        raise QualificationError("eflags XOR is zero or changes bits outside the proven refresh mask")
    if actual.get("xor") != f"0x{changed:x}":
        raise QualificationError("proof XOR does not match the raw uint32 values")

    return {
        "schema": "native-eflags-refresh-classification.14188.v1",
        "raw_strict_comparison": {
            "verified": False,
            "comparisons": comparison["comparisons"],
            "failed_comparisons": comparison["failed_comparisons"],
            "failures": copy.deepcopy(failures),
        },
        "additional_identity_comparison_qualified": True,
        "qualified_field": FIELD_PATH,
        "target_entity_index": TARGET_INDEX,
        "target_full_handle": target_key[2],
        "raw_before_uint32": before_flag,
        "raw_after_uint32": after_flag,
        "raw_xor_hex": f"0x{changed:x}",
        "allowed_changed_bits_hex": f"0x{ALLOWED_CHANGED_BITS:x}",
        "native_proof_sha256": proof_sha,
        "current_client_sha256": expected_client_sha256.upper(),
        "native_execution_claimed": False,
        "body_pose_gpu_or_presentation_acceptance": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-census", required=True, type=Path)
    parser.add_argument("--proof", type=Path, default=Path("reports/build-transition-14188-20261001/eflags-native-refresh-proof-v1.json"))
    parser.add_argument("--proof-sha256", default=PROOF_SHA256)
    args = parser.parse_args(argv)
    try:
        raw = json.loads(args.raw_census.read_text(encoding="utf-8-sig"))
        report = qualify(raw, args.proof, expected_proof_sha256=args.proof_sha256)
    except (OSError, json.JSONDecodeError, QualificationError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
