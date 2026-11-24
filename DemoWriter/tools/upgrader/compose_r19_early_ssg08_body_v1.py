"""Compile the original r19 early airborne SSG 08 body window.

The bounded trial uses current installed resources and measured graph shapes.
The gait phase at the first available packet is a seed estimate. Aim unit
angles and the classified action clocks come from the original demo. One
unidentified Aim scalar uses a shared stock curve. No donor frame is copied.
"""
import argparse
from itertools import pairwise
import json
from math import dist
from pathlib import Path
import subprocess

from .animtask_context_codec_2000943_v1 import decode, encode_fields
from .apply_grounded_fade_cohort_v1 import dump
from .current_capture_2000938.destination_dockcase_v1 import SCRATCH, pin, require
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .numeric_report_io_v1 import document
from .restore_movement_render_gate_v1 import audit_resident, frame_positions, reviewed_tools
from .source_aim_overlay_values_v1 import AimOverlayValues
from .source_aim_values_v1 import source_angles
from .source_scene_origin_v1 import FIELDS, origin


EARLY_STOCK = SCRATCH / "stock-phoenix-ssg08-airborne-equip-2000950-v3"
ORIGINAL = SCRATCH / "r19-public-agent-models-2000950-v1"
SLOT = 143, 41, 847
KNIFE, RIFLE = 1327886, 8323869
WARMUP = 6
FIRST_MOVE = 2630
GAIT = "task0.sample.normalized_time_raw16"
KNIFE_CONTEXT = {"category": 1, "type": 13}
RIFLE_CONTEXT = {"category": 3, "type": 13}


def aim_state_builder():
    return AimOverlayValues(
        hand_ik_seconds=.3, action_seconds=.4, transition_seconds=.3,
        recovery_in_seconds=.35, recovery_out_seconds=.1,
        initial_context=KNIFE_CONTEXT, initial_hand_enabled=True,
        initial_action_active=False, initial_recovery_active=False,
    )


def aim_fields(model, drawing, eye, body):
    current = RIFLE_CONTEXT if drawing else KNIFE_CONTEXT
    values = model.step(1 / 64, current, hand_enabled=not drawing, action_active=drawing, action_ending=False)
    angles = source_angles(eye, body)
    values.update({
        "member74.raw16": angles["member74_raw16"], "member78.raw16": angles["member78_raw16"],
        "member97.raw3": current["category"], "member98.raw5": current["type"],
    })
    return values


def phase_group(age, draw_age):
    if age < 0:
        return "running"
    if draw_age < 0:
        return "takeoff"
    if age < 6:
        return "early_draw"
    if draw_age < 6:
        return "air_draw_mask_blend"
    return "air_draw_mask_settled"


def field_values(row):
    return {field["name"]: field["raw"] for field in row["fields"]}


def dynamic(row, roles, clocks, gait, aim, extra_scalar):
    changes = dict(header=clocks["header"])
    active = {field["name"] for field in row["fields"]}
    if row["age"] < 6:
        require(GAIT in active, "Ground knife loop must exist until its blend exits")
        changes[GAIT] = gait
    for name, role in roles.items():
        changes[name] = clocks[role]
    for task in row["tasks"]:
        index = task["index"]
        mask_weight = f"task{index}.mask.op2.weight_raw8"
        if mask_weight not in active:
            continue
        # A draw mask uses its own blend weight. The weapon overlay mask
        # takes the weight from the right child that mixes the two idle clips.
        source = index if task["type_id"] == 10 else task["dependencies"][1]
        role = roles[f"task{source}.blend.weight_raw8"]
        require(role in ("draw_weight", "weapon_overlay_weight"), "Unknown interpolated mask weight")
        changes[mask_weight] = clocks[role]
    aim_task, = [task["index"] for task in row["tasks"] if task["type_id"] == 14]
    prefix = f"task{aim_task}.aim."
    changes.update({prefix + name: value for name, value in aim.items()})
    changes[prefix + "member7c.raw8"] = extra_scalar
    require(changes.keys() <= active, "Every generated field must exist in the selected task shape")
    return changes


def learn_shapes(stock, clock_plan, packet, takeoff_offset):
    shapes = {}
    extra = {}
    intervals = []
    checked = 0
    for attempt in stock["windows"]:
        model = aim_state_builder()
        trial = packet["trials"][attempt["attempt"]]
        lift = trial["lift"]["label"]
        physical = {row["label"]: row for row in trial["window"]}
        clock_rows = {row["jump_offset"]: row for row in clock_plan["observed_holdout_shapes"]
                      if row["attempt"] == attempt["attempt"]}
        previous = None
        for row in attempt["rows"]:
            age = row["age"]
            if not -WARMUP <= age < 14:
                continue
            draw_age = age - takeoff_offset
            key = phase_group(age, draw_age)
            captured = field_values(row)
            roles = {field["field"]: field["role"] for field in clock_rows.get(age, {}).get("clock_fields", [])}
            observed_clock = {role: captured[name] for name, role in roles.items()}
            observed_clock["header"] = physical[lift + age]["clock"]
            model_fields = aim_fields(model, draw_age >= 0,
                                      [float(row["eye_pitch"]), float(row["eye_yaw"]), 0],
                                      [0, float(row["body_yaw"]), 0])
            recovery, = [value for name, value in captured.items() if name.endswith(".aim.member7c.raw8")]
            require(extra.setdefault(draw_age, recovery) == recovery, "The unexplained Aim scalar varies between controls")
            changed = dynamic(row, roles, observed_clock, captured.get(GAIT), model_fields, extra[draw_age])
            require(all(captured[name] == value for name, value in changed.items()),
                    f"Known action/Aim values differ from native body fields at age {age}")
            layout = [(f["name"], f["offset"], f["width"]) for f in row["fields"]]
            constant = {name: value for name, value in captured.items() if name not in changed}
            previous_shape = shapes.setdefault(key, dict(row=row, roles=roles, layout=layout, constant=constant))
            require((previous_shape["row"]["top"], previous_shape["row"]["width"], previous_shape["row"]["tail_bits"],
                     previous_shape["layout"], previous_shape["constant"], previous_shape["roles"]) ==
                    (row["top"], row["width"], row["tail_bits"], layout, constant, roles),
                    f"Inconsistent shape {key} at age {age}. Varying fields: "
                    f"{[k for k, v in constant.items() if previous_shape['constant'].get(k) != v]}")
            if age < 0 and previous:
                planar = dist(physical[lift + age - 1]["position"][:2], physical[lift + age]["position"][:2])
                intervals.append((planar, (captured[GAIT] - previous) % 65536))
            previous = captured.get(GAIT)
            checked += len(captured)
    require(len(shapes) == 5 and intervals, "Complete set of airborne prefix shapes required")
    stride = 65536 * sum(d for d, _ in intervals) / sum(v for _, v in intervals)
    require(all(abs(round(65536 * d / stride) - v) <= 2 for d, v in intervals), "Prelaunch gait cadence varies")
    return shapes, extra, stride, checked


def source_packets(demo, labels, out):
    tools = reviewed_tools()
    frames, clocks = frame_positions(demo, set(labels), set(labels))
    wanted = set(FIELDS) | {"m_angEyeAngles", "m_angRotation", "m_hActiveWeapon", "m_fFlags", "m_flDuckAmount"}
    paths = {}
    schema = subprocess.check_output([tools["schema"]["path"], "class-paths", "--class", "CCSPlayerPawn",
                                     demo["path"]], timeout=90)
    for line in schema.decode().splitlines():
        name, path = line.split("\t")
        leaf = name.rsplit(".", 1)[-1]
        if leaf not in wanted:
            continue
        if leaf in FIELDS and ".CBodyComponentBaseAnimGraph." not in name:
            continue
        require(leaf not in paths, "Ambiguous source motion field " + leaf)
        paths[leaf] = tuple(json.loads(path))
    require(paths.keys() == wanted and clocks.keys() == set(labels), "Complete source motion and wire clock required")
    positions = {(frames[7, label], 7, label, SLOT) for label in labels}
    raw = audit_resident(demo["path"], tools["resident"], positions, list(paths.values()), out, "source-early-flight")
    rows = {}
    for position in sorted(positions):
        _, _, label, _ = position
        values = {}
        for name, path in paths.items():
            datum = raw[position, path]
            require(datum != "<absent/default>", "Explicit source motion field required")
            values[name] = json.loads(datum[datum.index("(") + 1:-1])
        rows[label] = dict(clock=clocks[label], position=origin(values), eye=values["m_angEyeAngles"],
                           body=values["m_angRotation"], knife=values["m_hActiveWeapon"] == KNIFE,
                           held=values["m_hActiveWeapon"], duck=values["m_flDuckAmount"],
                           ground=bool(values["m_fFlags"] & 1))
    return rows


def encoded_record(shape, age, draw_age, changes, original):
    row = shape["row"]
    fields = [dict(field, raw=changes.get(field["name"], field["raw"])) for field in row["fields"]]
    if field_values(dict(fields=fields)) != shape["constant"] | changes:
        raise ValueError("Generated fields do not cover the typed shape")
    payload = dict(fields=fields, consumed_bits=row["width"] * 8 - row["tail_bits"],
                   byte_count=row["width"], opaque_tail_bits=row["tail_bits"], opaque_tail_raw=0)
    original_tail = dict(payload, opaque_tail_raw=int(row["opaque"], 16))
    cleared, reference = map(encode_fields, (payload, original_tail))
    require(decode(bytes.fromhex(row["top"]), cleared, original["context"])["payload"] == payload
            and decode(bytes.fromhex(row["top"]), reference, original["context"])["payload"] == original_tail,
            "Complete 96-byte body vector must round-trip")
    return dict(topology=row["top"], payload=reference.hex(), payload_zero_tail=cleared.hex(),
                graph_iteration=1, context_iteration=3, recipe_version=65539, packet_role="ordinary",
                launch_age=age, draw_age=draw_age)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args(argv)
    fresh_directory(args.out)
    source_ref, source = document(ORIGINAL / "ssg08-airborne-equip-control-input.json")
    draft_ref, clock = document(EARLY_STOCK / "tracked-clock-rebuild-v2/early-source-airborne-clock-rules.json")
    census_ref, census = document(EARLY_STOCK / "airborne-stock-task-field-census.json")
    stock_ref, packet = document(EARLY_STOCK / "airborne-equip-audit.json")
    require(census["control"] == stock_ref == clock["holdout"] and clock["source"] == source_ref
            and pin_demo(source["source"]["path"]) == source["source"]
            and (source["takeoff"], source["equip"], source["landing"]) == (3083, 3085, 3130),
            "Original source action labels and stock calibration must agree")
    proof_ref, proof = document(EARLY_STOCK / "native-airborne-control-proof.json")
    require(proof["source_packet_audit"] == stock_ref and proof["pairs"] == 116, "Exact stock chase holdout required")
    shapes, extra, stride, checked = learn_shapes(census, clock, packet, source["equip_after_takeoff_ticks"])
    args.out.mkdir()
    source_rows = source_packets(source["source"], range(FIRST_MOVE, source["takeoff"] + 14), args.out)
    generated_clocks = {row["label"]:row["values"] for row in clock["source_event_clocks"]}
    tick0 = source["takeoff"] - WARMUP
    model = aim_state_builder()
    phase = 0.0
    ready = []
    pool = {}
    for older, label in pairwise(source_rows):
        row = source_rows[label]
        age, draw_age = label-source["takeoff"], label-source["equip"]
        require(row["held"] == (RIFLE if draw_age >= 0 else KNIFE) and row["ground"] == (age < 0),
                "Source movement must retain the observed knife takeoff and airborne rifle equip")
        phase = (phase + dist(row["position"][:2], source_rows[older]["position"][:2]) * 65536 / stride) % 65536
        if label < tick0:
            continue
        require(row["duck"] == 0, "Standing source trial required")
        key = phase_group(age,draw_age)
        shape = shapes[key]
        clocks = dict(generated_clocks.get(label, {}), header=row["clock"])
        change = dynamic(shape["row"], shape["roles"], clocks, round(phase) % 65536,
                         aim_fields(model, draw_age >= 0, row["eye"], row["body"]), extra[draw_age])
        output = encoded_record(shape, age, draw_age, change, census)
        topology = output["topology"]
        output.update(label=label, server_tick=row["clock"], active_weapon=row["held"],
                      active_slot=pool.setdefault(topology,len(pool)), phase_group=key)
        ready.append(output)
    require([row["label"] for row in ready] == list(range(tick0, source["takeoff"] + 14)),
            "Full prelaunch and early airborne window required")
    result = dict(schema="r19-early-airborne-ssg08-body.v1", producer=pin(__file__), source=source_ref,
                  stock_audit=stock_ref, clock_model=draft_ref, stock_shapes=census_ref, stock_native=proof_ref,
                  actor=list(SLOT), supported_labels=[row["label"] for row in ready], rows=ready,
                  calibrated_stock_fields_checked=checked, estimated_gait_seed_packet=FIRST_MOVE, stride_units=stride,
                  derived_aim_angles=True, unidentified_aim_scalar_uses_stock_age_curve=True,
                  per_tick_donor_payloads_used=False, conversion_qualified=False)
    print(dump(args.out / "generated-source-body.json", result))


if __name__ == "__main__":
    main()
