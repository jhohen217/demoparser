"""Continue the authored r19 SSG 08 body through midair and landing."""
import argparse
from collections import Counter
from fractions import Fraction
from pathlib import Path

from .apply_grounded_fade_cohort_v1 import dump
from .body_aim_event_inputs_v1 import AimEventInputs
from .compose_r19_early_ssg08_body_v1 import (
    EARLY_STOCK, ORIGINAL, RIFLE, RIFLE_CONTEXT, aim_state_builder, encoded_record, field_values, source_packets,
)
from .current_capture_2000938.destination_dockcase_v1 import SCRATCH, pin, require
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .landing_height_blend_v1 import raw_unit
from .numeric_report_io_v1 import document
from .source_aim_values_v1 import source_angles

LAUNCH = 3083
EQUIP = 3085
LANDING = 3130
FIRST = 14
LAST = 53
CLIP_FAMILIES = {
    "jump_n_knife": "jump",
    "inair_n_knife": "inair",
    "draw_ssg08": "draw",
    "jump_additive_start": "jump_additive_start",
    "planted_start_n": "planted_start",
    "jump_additive_land": "jump_additive_land",
}


def phase_key(age, inair):
    if age < 25:
        return "jump"
    if age < 47:
        return "inair_weighted" if inair["weighted"] else "inair_single"
    if age == 47:
        return "landing_entry"
    if age < 50:
        return "landing_blend"
    return "landed"


def leaf(resource):
    return resource.rsplit("/", 1)[1].split(".")[0]


def duration_clock(age, zero, duration, fraction=0):
    return raw_unit((age - zero - fraction) / (64 * duration), 65535)


def aim_inputs(proof):
    ref, catalog = document(proof["clip_metadata"]["path"])
    require(ref == proof["clip_metadata"], "Installed draw-event metadata changed")
    selected, = [row for row in catalog["clips"] if leaf(row["name"]) == "draw_ssg08"]
    require(selected["source"]["sha256"] == proof["asset"]["sha256"], "Exact draw clip event payload required")
    name = selected["name"]
    rules = dict(schema="body-deploy-event-rules.v1", clips={
        name: dict(disable_until_seconds=proof["observed_disable_until_seconds"]),
    })
    return name, AimEventInputs({name: selected["metadata"]}, rules)


def apply_aim(model, events, clip, draw):
    flags = events.derive("action_deploy", [(clip, draw)], active_deploy_clip=clip)
    values = model.step(1/64, RIFLE_CONTEXT, **{key: flags[key] for key in (
        "hand_enabled", "action_active", "action_ending",
    )})
    return {**values, "member97.raw3": 3, "member98.raw5": 13}, flags["hand_enabled"]


def dynamic(template, age, phase, duration, inair, aim, extra, pitch_bias, fraction):
    changes = {"header": phase["clock"]}
    clips = {}
    air_nodes = []
    for key, resource in template["clips"].items():
        idx = int(key.split(".")[0][4:])
        family = CLIP_FAMILIES.get(leaf(resource))
        if family is None:
            continue
        clips[idx] = family
        if family == "inair":
            air_nodes.append(idx)
    for index, family in clips.items():
        if family == "inair":
            if age > 47:
                clock = 65535
            else:
                require(inair is not None, "A midair height projection is required")
                clock = inair["height_pose"] if len(air_nodes) == 2 and index == air_nodes[0] else inair["playing_phase"]
        elif family == "draw":
            clock = raw_unit((age - 1)/64, 65535)
        elif family in ("jump", "jump_additive_start"):
            clock = duration_clock(age, -1, duration[family], fraction)
        else:
            clock = duration_clock(age, 46 if family == "planted_start" else 47, duration[family])
        changes[f"task{index}.sample.normalized_time_raw16"] = clock

    for node in template["tasks"]:
        if node["type_id"] != 7:
            continue
        left, right = node["dependencies"]
        key = f"task{node['index']}.blend.weight_raw8"
        if len(air_nodes) == 2 and [left, right] == air_nodes:
            changes[key] = inair["playing_weight"]
        elif clips.get(right) == "planted_start":
            changes[key] = raw_unit((age - 46)/3.2, 255)

    angle = source_angles(phase["eye"], phase["body"])
    aim_node, = [node["index"] for node in template["tasks"] if node["type_id"] == 14]
    prefix = f"task{aim_node}.aim."
    aim_values, hand_enabled = aim
    values = dict(aim_values, **{"member74.raw16": angle["member74_raw16"],
                          "member78.raw16": angle["member78_raw16"] + pitch_bias,
                          "member7c.raw8": extra})
    changes.update({prefix + name: value for name, value in values.items()})
    snap_node, = [node["index"] for node in template["tasks"] if node["type_id"] == 5]
    changes[f"task{snap_node}.snap.raw2"] = int(hand_enabled)
    require(changes.keys() <= field_values(template).keys(), "Generated value has no home in the observed shape")
    return changes


def overlay_at_age(model, age, clip, events):
    if age < 2:
        model.step(1/64, {"category": 1, "type": 13}, hand_enabled=True, action_active=False, action_ending=False)
        return None
    return apply_aim(model, events, clip, raw_unit((age - 1)/64, 65535))


def learn_shapes(census, height, duration, clip, event):
    shapes, stock_scalars, raw_pitch_bias = {}, {}, {}
    observed_pitch = 34770
    checked = Counter()
    for window in census["windows"]:
        trial, = [row for row in height["rows"]["training"] if row["attempt"] == window["attempt"]]
        launch = trial["landing_label"] - trial["flight"]
        projections = {row["label"] - launch: row["predicted"] for row in trial["rows"]}
        model = aim_state_builder()
        last_airborne_body = None
        for row in window["rows"]:
            age = row["age"]
            if age > LAST:
                break
            aim = overlay_at_age(model, age, clip, event)
            if age < FIRST:
                continue
            inair = projections.get(age)
            phase = dict(clock=field_values(row)["header"],
                         eye=[float(row["eye_pitch"]), float(row["eye_yaw"]), 0],
                         body=[0, float(row["body_yaw"]), 0])
            if age == 46:
                last_airborne_body = phase["body"]
            elif 47 <= age < 50:
                phase["body"] = last_airborne_body
            values = field_values(row)
            extra, = [value for name, value in values.items() if name.endswith(".aim.member7c.raw8")]
            pitch, = [value for name, value in values.items() if name.endswith(".aim.member78.raw16")]
            bias = pitch - observed_pitch
            require(stock_scalars.setdefault(age, extra) == extra and
                    abs(raw_pitch_bias.setdefault(age, bias)-bias) <= 1, "Stock auxiliary Aim curves differ")
            changes = dynamic(row, age, phase, duration, inair, aim, stock_scalars[age], raw_pitch_bias[age], 0)
            for name, value in changes.items():
                require(abs(value-values[name]) <= (1 if name.endswith(".aim.member78.raw16") else 0),
                        f"Stock body projection mismatch at age {age} for {name}")
            stable = {key: value for key, value in values.items() if key not in changes}
            layout = [(f["name"], f["width"], f["offset"]) for f in row["fields"]]
            key = phase_key(age, inair)
            held = shapes.setdefault(key, dict(row=row, constant=stable, layout=layout))
            require((held["row"]["top"], held["row"]["width"], held["layout"], held["constant"]) ==
                    (row["top"], row["width"], layout, stable),
                    f"Typed phase {key} changed at age {age}: "
                    f"{[name for name, value in stable.items() if held['constant'].get(name) != value]}")
            checked[key] += len(values)
    return shapes, stock_scalars, raw_pitch_bias, dict(checked)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("early", "height-proof", "out"):
        cli.add_argument("--" + name, type=Path, required=True)
    args = cli.parse_args(argv)
    fresh_directory(args.out)
    early_ref, early = document(args.early)
    height_ref, height = document(args.height_proof)
    census_ref, census = document(EARLY_STOCK/"airborne-stock-task-field-census.json")
    source_ref, source = document(ORIGINAL/"ssg08-airborne-equip-control-input.json")
    clip_ref, clips = document(EARLY_STOCK/"ssg08-flight-single-sampler-proof.json")
    aim_ref, aim_proof = document(EARLY_STOCK/"ssg08-flight-aim-event-proof.json")
    require(early["source"] == source_ref and early["stock_shapes"] == census_ref and
            early["stock_audit"] == height["training"] and clips["stock"] == aim_proof["control_fields"] == census_ref and
            pin_demo(source["source"]["path"]) == source["source"] and
            all(not x["branch_errors"] and not any(x["max_error"].values()) for x in height["summary"].values()),
            "Exact early recipes, height proof, stock clips and original source required")
    _, early_clock = document(early["clock_model"]["path"])
    fraction = Fraction(early_clock["source_jump_press"])
    require(fraction == Fraction(9,64), "Exact source command jump fraction required")
    duration = {}
    for name, row in clips["results"].items():
        require(row["maximum_error"] == 0, "Exact stock sampler durations required")
        duration[CLIP_FAMILIES[name]] = row["asset"]["duration"]
    clip, event = aim_inputs(aim_proof)
    shapes, scalar_curve, pitch_curve, fields = learn_shapes(census, height, duration, clip, event)
    ref, movement = document(height["source"]["path"])
    require(ref == height["source"] and movement["source"] == source["source"], "Original height and body motions must agree")
    scope = {row["label"]:row for row in movement["rows"]}
    projection = {row["label"]:row for row in height["source_projection"]}
    require(projection.keys() == set(range(LAUNCH+25, LANDING+1)), "Exact source midair projection clock required")
    args.out.mkdir()
    native = source_packets(source["source"], range(LAUNCH+FIRST, LAUNCH+LAST+1), args.out)
    model = aim_state_builder()
    for age in range(-6,FIRST):
        overlay_at_age(model,age,clip,event)

    records = list(early["rows"])
    slots = {row["topology"]:row["active_slot"] for row in records}
    for age in range(FIRST, LAST+1):
        label = LAUNCH + age
        row = native[label]
        require(row["held"] == RIFLE and row["ground"] == (label>=LANDING) and row["duck"]==0 and
                scope[label]["scoped"] is False and scope[label]["clock"] == row["clock"],
                "The original source leaves the standing-airborne/landing trial scope")
        inair = projection.get(label)
        key = phase_key(age, inair)
        shape = shapes[key]
        aim = overlay_at_age(model, age, clip, event)
        aim_source = dict(row, body=native[LANDING-1]["body"]) if 47 <= age < 50 else row
        changes = dynamic(shape["row"], age, aim_source, duration, inair, aim, scalar_curve[age],
                          pitch_curve[age], fraction)
        record = encoded_record(shape, age, label-EQUIP, changes, census)
        record.update(label=label, server_tick=row["clock"], active_weapon=RIFLE,
                      active_slot=slots.setdefault(record["topology"], len(slots)), phase_group=key)
        records.append(record)
    labels = [row["label"] for row in records]
    require(labels == list(range(LAUNCH-6,LAUNCH+LAST+1)) and max(slots.values()) < 16,
            "A continuous publication with bounded topology slots is required")
    print(dump(args.out/"generated-source-body.json", dict(
        schema="r19-source-ssg08-flight-body.v1", producer=pin(__file__), early=early_ref, height_proof=height_ref,
        source=source_ref, stock=census_ref, clip_clocks=clip_ref, aim_events=aim_ref,
        stock_fields_checked=fields, actor=early["actor"], supported_labels=labels, rows=records,
        landing_pitch_uses_stock_bias=True, unidentified_aim_scalar_uses_stock_age_curve=True,
        first_landing_aim_uses_last_airborne_yaw=True,
        conversion_qualified=False, frames_saved=0,
    )))


if __name__ == "__main__":
    main()
