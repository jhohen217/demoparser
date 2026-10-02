"""CPU-only body-state transfer proposal. Does not edit a DEM or emit an executable schedule.

Read current flattened descriptors and existing raw packet values. Keep absent
recipient restore values explicit; a missing value must never become zero.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import augment_ag2_schema as schema

NAMES = ("m_angRotation", "m_flRootBoneOffset_x", "m_flRootBoneOffset_y", "m_flRootBoneOffset_z")
SYMBOL_TAGS = {1, 2, 7, 9, 10, 12}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()


def descriptors(demo, version, prefix):
    symbols, _, desc, named = schema.unpack(schema.sendtable(Path(demo).read_bytes())[0])
    _, body = named[("CBodyComponentBaseAnimGraph", version)]
    result = {}
    indices = [v for k, _, v, _ in schema.fields(body) if k == 3]
    for index, field_id in enumerate(indices):
        raw = desc[field_id]
        name = schema.name_of(raw, symbols)
        if name not in NAMES:
            continue
        metadata = []
        for tag, wire, value, _ in schema.fields(raw):
            value = symbols[value] if tag in SYMBOL_TAGS else value.hex() if isinstance(value, bytes) else value
            metadata.append([tag, wire, value])
        result[name] = {"field_path": [prefix, index], "metadata": metadata}
    if set(result) != set(NAMES):
        raise ValueError("body serializer lacks an exact requested definition")
    return result


def raw_writes(path):
    tick = None
    result = []
    for line in Path(path).read_text().splitlines():
        match = re.fullmatch(r"\s+tick (-?\d+)", line)
        if match:
            tick = int(match[1])
        match = re.fullmatch(r"\s+(\S+)\s+(.+?)\s+path (\[[^]]+\]) bits (\d+):([0-9a-f]+)", line)
        if match:
            name, value, field_path, width, bits = match.groups()
            width = int(width)
            if tick is None or width <= 0 or len(bytes.fromhex(bits)) != (width + 7) // 8:
                raise ValueError("malformed raw packet field")
            result.append({"tick": tick, "name": name.rsplit(".", 1)[-1], "value": value,
                           "field_path": json.loads(field_path), "bit_length": width, "bits_hex": bits})
    return result


def prepare(recipient, donor, slots, rotation_raw, offsets_raw, recipient_resident=None, donor_baseline=None):
    target = descriptors(recipient, 4, 12)
    source = descriptors(donor, 3, 9)
    for name in NAMES:
        if target[name]["metadata"] != source[name]["metadata"]:
            raise ValueError(f"encoded donor field is not descriptor-compatible: {name}")
    stream = json.loads(Path(slots).read_text())
    if (stream["target_pawn"], stream["target_serial"], stream["class_id"], stream["source_entity"]) != (326, 689, 41, 165):
        raise ValueError("slot stream has a foreign lifetime")
    frames = stream["frames"]
    if [(r["target_tick"], r["source_tick"]) for r in frames] != [(t, t + 5439) for t in range(1549, 1702)]:
        raise ValueError("body and recipe windows differ")
    writes = raw_writes(rotation_raw) + raw_writes(offsets_raw)
    baseline_rows = [] if donor_baseline is None else json.loads(Path(donor_baseline).read_text())
    for row in baseline_rows:
        name = row["name"].rsplit(".", 1)[-1]
        if name in NAMES:
            if row["path"] != source[name]["field_path"]:
                raise ValueError("donor baseline path differs from serializer")
            writes.append({"tick": -1, "name": name, "value": row["value"], "field_path": row["path"],
                           "bits_hex": row["bits"], "bit_length": row["bit_length"], "origin": "actual_class45_baseline"})
    rows = []
    missing = []
    for frame in frames:
        values = {}
        for name in NAMES:
            candidates = [r for r in writes if r["name"] == name and r["tick"] <= frame["source_tick"]]
            if not candidates:
                # A baseline-aware exact-bit export is required, never manufacture encoded zero.
                values[name] = {"status": "raw_packet_value_absent_requires_baseline_bits"}
                missing.append(name)
                continue
            row = max(candidates, key=lambda r: r["tick"])
            if row["field_path"] != source[name]["field_path"]:
                raise ValueError("donor field path differs from serializer")
            values[name] = {**row, "target_field_path": target[name]["field_path"]}
        rows.append({"target_tick": frame["target_tick"], "source_tick": frame["source_tick"], "values": values})
    restore = None if recipient_resident is None else [r for r in json.loads(Path(recipient_resident).read_text()) if r["tick"] == 1702]
    return {"schema": "pawn-body-state-transfer-cpu-proposal.v1", "native_execution": False,
            "acceptance_passed": False, "executable_schedule_emitted": False,
            "schema_augmentation_required": False, "target_descriptors": target, "donor_descriptors": source,
            "frames": rows, "missing_raw_baseline_fields": sorted(set(missing)),
            "recipient_restore_resident": restore,
            "restore_policy": "Use exact recipient resident bits at 1702; absent/default requires separately qualified native/reset semantics, never absence-to-zero.",
            "allowed_changes": {"pawn": 326, "class_id": 41, "serial": 689, "ticks": [1549, 1701], "restore_tick": 1702,
                                "field_paths": [target[n]["field_path"] for n in NAMES]},
            "preserve": ["origin", "velocity", "eye angles", "events", "inventory and lifetimes", "existing recipes and slot pools", "all other fields"],
            "writer_requirement": "Lifetime-scoped encoded Bits copy with descriptor equality and decode/full-consumption validation; existing scalar writer rejects QAnglePrecise and quantized root offsets.",
            "checkpoint_requirement": "Reapply all four scheduled fields to every matching create/fullpacket copy inside window, reject reused serial; explicitly restore at1702 and audit1703 plus later checkpoints.",
            "pins": [{"path": str(Path(p).resolve()), "sha256": sha(p)} for p in [recipient, donor, slots, rotation_raw, offsets_raw] + ([] if recipient_resident is None else [recipient_resident]) + ([] if donor_baseline is None else [donor_baseline])]}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("recipient", "donor", "slots", "rotation-raw", "offsets-raw", "out"):
        ap.add_argument("--" + name, type=Path, required=True)
    ap.add_argument("--recipient-resident", type=Path)
    ap.add_argument("--donor-baseline", type=Path)
    args = ap.parse_args()
    report = prepare(args.recipient, args.donor, args.slots, args.rotation_raw, args.offsets_raw, args.recipient_resident, args.donor_baseline)
    with args.out.open("x") as output:
        json.dump(report, output, indent=2)
    print(json.dumps({"output": str(args.out), "sha256": sha(args.out), "frames": len(report["frames"]), "missing_raw_baseline_fields": report["missing_raw_baseline_fields"]}))


if __name__ == "__main__":
    main()
