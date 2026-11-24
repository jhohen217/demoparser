"""Decode the grounded SSG 08 follow-through in genuine current-build controls."""
import argparse
import csv
from math import atan2, degrees, dist
from pathlib import Path
import subprocess

from .animtask_context_codec_2000943_v1 import decode
from .apply_bounded_timing_timeline_v1 import retire
from .apply_grounded_fade_cohort_v1 import dump
from .audit_asset_resource_context_v1 import GRAPH, census, graph_resources
from .current_capture_2000938.destination_dockcase_v1 import pin, require
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .numeric_report_io_v1 import document
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap

VERSION = 65539


def collect(control, mapping, tools, out, index):
    demo = pin_demo(control["demo"]["path"])
    recording_ref, recording = document(control["recording"]["path"])
    require(demo == control["demo"] == recording["recorded_demo"] and recording_ref == control["recording"]
            and recording["recording_kind"] == "sourcetv" and recording["owned_process_closed"]
            and recording["runtime_unchanged"] and recording["process_exit_code"] == recording["frames_saved"] == 0,
            "Pinned genuine control demo required")
    trials = [trial for trial in control["trials"] if trial.get("equip_delay") == 2 and "landing" in trial]
    require(trials, "Stock knife to SSG 08 two-tick equip controls required")
    labels = {row["label"] for trial in trials for row in trial["window"]
              if row["label"] >= trial["landing"]["label"]-1}
    labels.update(label for trial in trials
                  for label in range(trial["landing"]["label"], trial["landing"]["label"]+75))
    first = min(labels)
    bank = census(Path(demo["path"]).read_bytes(), {first})["as_of"][str(first)]["AnimAssetData"]["rows"]
    graph, = [row for row in bank if row["key"] == GRAPH]
    context = dict(mapping.context(VERSION), recipe_version=VERSION)
    require(graph_resources(bytes.fromhex(graph["userdata_hex"]))[0] ==
            [mapping.resource_name(i, VERSION) for i in range(context["resource_count"])],
            "Exact logical worldmodel indices required")
    export = out / f".stock-{index}.csv"
    try:
        subprocess.run([str(tools.tool("demo-writer")), "pose", demo["path"], "--entity", str(control["pawn"]),
                        "--from", str(first), "--to", str(max(labels)), "--output", str(export)],
                       capture_output=True, check=True, timeout=120)
        with export.open(newline="") as stream:
            recorded = {int(row["tick"]):row for row in csv.DictReader(stream) if int(row["tick"]) in labels}
    finally:
        if export.exists():
            retire(export, out)
    result = []
    for trial in trials:
        land, held = trial["landing"]["label"], trial["equip"]["held"]
        equip = trial["equip"]["label"]
        rows = []
        by_label = {sample["label"]: sample for sample in trial["window"]}
        for label in range(land-1, land+75):
            row = recorded.get(label)
            previous_recipe = recorded.get(label-1)
            sample = by_label.get(label)
            if row is None or not row["topology_hex"] or row["life_state"] != "0":
                break
            if int(row["active_weapon_handle"]) != held or bool(int(row["flags"]) & 1) != (label >= land):
                break
            if sample:
                require(sample["held"] == held and sample["grounded"] == (label >= land),
                        "Typed stock control and pose coverage disagree")
                current, before = sample["position"][:2], by_label[label-1]["position"][:2]
                eye_yaw = sample["eye"][1]
            else:
                if previous_recipe is None:
                    break
                current, before = ([float(pose[key]) for key in ("body_x", "body_y")]
                                   for pose in (row, previous_recipe))
                eye_yaw = float(row["eye_yaw"])
                if dist(current, before) > 8:
                    break
            topology = row["topology_hex"]
            raw = bytes(int(row["b"+str(i)]) for i in range(int(row["payload_len"])))
            decoded = decode(bytes.fromhex(topology), raw, context)
            fields = {field["name"]: field["raw"] for field in decoded["payload"]["fields"]}
            require(fields["header"] == trial["landing"]["clock"] + label-land,
                    "Stock source clock does not match task clock")
            played, blends = [], []
            for task in decoded["tasks"]:
                index = task["index"]
                prefix = f"task{index}."
                if task["type_id"] == 1:
                    path = mapping.resource_name(fields[prefix+"sample.resource_index"], VERSION)
                    played.append([index, path.split("/")[-1].split(".")[0], fields[prefix+"sample.normalized_time_raw16"]])
                if task["type_id"] in (7,8,10):
                    blends.append([index, task["type_id"], task["dependencies"], fields[prefix+"blend.weight_raw8"]])
            world_yaw = degrees(atan2(current[1]-before[1], current[0]-before[0]))
            direction = (world_yaw - eye_yaw + 180) % 360 - 180
            rows.append(dict(age=label-land, draw_age=label-equip+1, label=label, speed=64*dist(current,before),
                             direction=direction, world_yaw=world_yaw, body_yaw=float(row["body_yaw"]),
                             eye_yaw=eye_yaw, topology=topology, width=len(raw),
                             played=played, blends=blends, fields=fields))
        require(len(rows) >= 18 and rows[0]["age"] == -1 and rows[1]["age"] == 0,
                "Missing planned same-generation grounded follow-through")
        result.append(dict(attempt=trial["attempt"], flight=land-trial["lift"]["label"], rows=rows))
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--control", action="append", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    fresh_directory(args.out)
    args.out.mkdir()
    map_ref, data = document(DEFAULT_PROFILE)
    mapping = ResourceIndexMap(data)
    tools = Toolset()
    documents = [document(path) for path in args.control]
    require(len({doc["demo"]["sha256"] for _, doc in documents}) == len(documents),
            "Independent stock recordings required")
    controls = [dict(control=ref, trials=collect(doc, mapping, tools, args.out, index))
                for index, (ref, doc) in enumerate(documents)]
    tools.check_unchanged()
    require(pin(DEFAULT_PROFILE) == map_ref and all(pin(ref["path"]) == ref for ref, _ in documents),
            "Stock inputs or resource index map changed")
    print(dump(args.out / "stock-grounded-task-audit.json", dict(
        schema="stock-ssg08-grounded-task-audit.v1", producer=pin(__file__), mapping=map_ref,
        controls=controls, frames_saved=0,
    )))


if __name__ == "__main__":
    main()
