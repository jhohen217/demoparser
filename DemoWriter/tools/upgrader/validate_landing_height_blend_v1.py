"""Score the height-driven landing evaluator against stock SourceTV."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import subprocess

from .animtask_context_codec_2000943_v1 import decode
from .apply_bounded_timing_timeline_v1 import retire
from .apply_grounded_fade_cohort_v1 import dump
from .current_capture_2000938.destination_dockcase_v1 import GAME, pin, require
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .landing_height_blend_v1 import StandingLandingBlend
from .numeric_report_io_v1 import document
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap
from .weapon_model_resources_v1 import read_vpk_entry, vpk_entries

CLIP = "animation/anims/world/knife/_default_knife/inair_n_knife.vnmclip_c"
GRAPH = "animation/graphs/worldmodel/worldmodel_locomotion.vnmgraph+knife.vnmgraph_c"
CONTEXT = 65539
START = 25
FLOOR_CLEARANCE = 1 / 32


def clip_duration(catalog, graph):
    index = GAME / "csgo/pak01_dir.vpk"
    entries, data_start = vpk_entries(index.read_bytes())
    _, clip_source = read_vpk_entry(index, data_start, entries[CLIP])
    _, graph_source = read_vpk_entry(index, data_start, entries[GRAPH])
    entry, = [row for row in catalog["clips"] if row["name"] == CLIP]
    require(entry["source"] == clip_source and graph_source == graph["source"],
            "Landing curve and sampler require the exact installed assets")
    nodes = {int(key): row["definition"] for key, row in graph["nodes"].items()}
    spring, weight, pose, playing = (nodes[index] for index in (690, 689, 695, 710))
    require(graph["control_ids"][3] == "air_height_above_ground" and
            spring["m_flStartValue"] == 50 and spring["m_flHertz"] == 5 and spring["m_flDampingRatio"] == 1 and
            weight["m_parameterization"]["m_parameterRange"] == dict(m_flMin=10, m_flMax=50) and
            pose["m_nInputValueNodeIdx"] == 3 and playing["m_flSpeedMultiplier"] == .5 and
            [(k["x"], k["y"]) for k in nodes[691]["m_curve"]["m_spline"]] == [(10, 0), (40, 50)] and
            [(k["x"], k["y"]) for k in pose["m_curve"]["m_spline"]] == [(0, 1), (5.8129496574401855, 1), (50, 0)],
            "Installed height spring and pose curves changed")
    return entry["metadata"]["m_flDuration"]


def sample_roles(row, context, mapping):
    payload = bytes(int(row["b" + str(i)]) for i in range(int(row["payload_len"])))
    body = decode(bytes.fromhex(row["topology_hex"]), payload, context)
    fields = {item["name"]: item["raw"] for item in body["payload"]["fields"]}
    samplers = []
    for task in body["tasks"]:
        prefix = f"task{task['index']}.sample."
        index = fields.get(prefix + "resource_index")
        if index is not None and mapping.resource_name(index, CONTEXT) == CLIP:
            samplers.append((task["index"], fields[prefix + "normalized_time_raw16"]))
    if len(samplers) == 1:
        return dict(playing_phase=samplers[0][1], playing_weight=255, weighted=False, header=fields["header"])
    if not samplers and any(mapping.resource_name(value, CONTEXT).endswith("/jump_additive_land_rifle.vnmclip_c")
                            for name, value in fields.items() if name.endswith(".sample.resource_index")):
        return dict(ground_only=True, header=fields["header"])
    require(len(samplers) == 2, "Expected one playing clip or the paired height/playing blend")
    left, right = samplers
    blend, = [task for task in body["tasks"] if task["type_id"] == 7 and
              task["dependencies"] == [left[0], right[0]]]
    return dict(height_pose=left[1], playing_phase=right[1],
                playing_weight=fields[f"task{blend['index']}.blend.weight_raw8"],
                weighted=True, header=fields["header"])


def audit(stock, trials, duration, mapping, scratch, stem):
    demo = stock["demo"]
    require(pin_demo(demo["path"]) == demo, "Exact SourceTV demo input required")
    starts = [row["lift"]["label"] + START for row in trials]
    ends = [row["landing"]["label"] for row in trials]
    export = scratch / f"temporary-{stem}.csv"
    toolset = Toolset()
    try:
        subprocess.run([str(toolset.tool("demo-writer")), "pose", demo["path"], "--entity", str(stock["pawn"]),
                        "--from", str(min(starts)), "--to", str(max(ends)), "--output", str(export)],
                       check=True, capture_output=True, timeout=90)
        with export.open(newline="") as stream:
            body = {int(row["tick"]): row for row in csv.DictReader(stream)}
    finally:
        if export.exists():
            retire(export, scratch)
    toolset.check_unchanged()
    context = dict(mapping.context(CONTEXT), recipe_version=CONTEXT)
    result = []
    for trial, start, end in zip(trials, starts, ends, strict=True):
        physical = {row["label"]: row for row in trial["window"]}
        floor = physical[trial["lift"]["label"] - 1]["position"][2]
        require(physical[end + 1]["grounded"] and physical[end + 1]["position"][2] == floor
                and abs(trial["landing"]["position"][2] - floor) <= FLOOR_CLEARANCE,
                "The takeoff and settled landing need the same standing floor height")
        model = StandingLandingBlend(duration)
        rows = []
        for label in range(start, end + 1):
            packet = physical[label]
            height = packet["position"][2] - floor
            expected = sample_roles(body[label], context, mapping)
            require(expected.pop("header") == packet["clock"], "Typed recipe and motion clocks differ")
            predicted = model.advance(height)
            if expected.get("ground_only"):
                require(label == end and packet["grounded"], "In-air subtree is absent before landing")
                rows.append(dict(label=label, height=height, expected=expected, predicted=predicted,
                                 errors={}, same_branch=True))
                continue
            error = {name: abs(predicted[name] - expected[name]) for name in expected if name != "weighted"}
            rows.append(dict(label=label, height=height, expected=expected, predicted=predicted, errors=error,
                             same_branch=predicted["weighted"] == expected["weighted"]))
        result.append(dict(attempt=trial["attempt"], flight=trial["flight"], equip_delay=trial["equip_delay"],
                           landing_label=end, rows=rows))
    return result


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("training", "holdout", "clip-metadata", "landing-graph", "source-motion", "out"):
        cli.add_argument("--" + name, type=Path, required=True)
    args = cli.parse_args(argv)
    fresh_directory(args.out)
    training_ref, training = document(args.training)
    holdout_ref, holdout = document(args.holdout)
    catalog_ref, catalog = document(args.clip_metadata)
    graph_ref, graph = document(args.landing_graph)
    motion_ref, motion = document(args.source_motion)
    require(training["demo"] != holdout["demo"], "Independent flight-length holdouts required")
    require(pin_demo(motion["source"]["path"]) == motion["source"], "Original r19 changed")
    train_trials = [training["trials"][index] for index in training["accepted"]]
    holdout_trials = [row for row in holdout["trials"] if row.get("flight") in (39, 47, 59) and
                      row.get("equip_delay") == 2]
    require({row["flight"] for row in holdout_trials} == {39, 47, 59},
            "Holdouts must cover all three flight lengths and a two-tick equip")
    duration = clip_duration(catalog, graph)
    map_ref, map_data = document(DEFAULT_PROFILE)
    mapping = ResourceIndexMap(map_data)
    args.out.mkdir()
    bands = dict(training=audit(training, train_trials, duration, mapping, args.out, "train"),
                 holdout=audit(holdout, holdout_trials, duration, mapping, args.out, "holdout"))
    summary = {}
    for kind, samples in bands.items():
        worst = Counter()
        counts = Counter()
        branch_errors = 0
        for trial in samples:
            for row in trial["rows"]:
                branch_errors += not row["same_branch"]
                for name, error in row["errors"].items():
                    worst[name] = max(worst[name], error)
                    counts[name] += 1
        summary[kind] = dict(max_error=dict(worst), counts=dict(counts), branch_errors=branch_errors)
    source = {row["label"]: row for row in motion["rows"]}
    launch, landing = 3083, 3130
    require(source[launch-1]["grounded"] and not source[launch]["grounded"] and
            not source[landing-1]["grounded"] and source[landing]["grounded"] and
            source[launch-1]["origin"][2] == source[landing]["origin"][2],
            "The original r19 flight must land on its launch plane")
    floor = source[landing]["origin"][2]
    model = StandingLandingBlend(duration)
    source_projection = []
    for label in range(launch + START, landing + 1):
        height = source[label]["origin"][2] - floor
        source_projection.append(dict(label=label, height=height, **model.advance(height)))
    print(dump(args.out / "flight-height-blend-proof.json", dict(
        schema="stock-standing-flight-height-blend.v1", producer=pin(__file__), training=training_ref,
        holdout=holdout_ref, clip_metadata=catalog_ref, graph=graph_ref, source=motion_ref, resource_map=map_ref,
        summary=summary, rows=bands, source_projection=source_projection, conversion_qualified=False,
    )))
    print(json.dumps(summary))
    return 0 if all(not s["branch_errors"] and max(s["max_error"].values()) <= 1 for s in summary.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
