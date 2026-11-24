"""Validate the standing SSG 08 gait entry and cadence on separate stock demos."""

import argparse
from collections import Counter
from pathlib import Path

from .apply_grounded_fade_cohort_v1 import dump
from .clip_metadata_stream_v1 import export_batch
from .current_capture_2000938.destination_dockcase_v1 import GAME, SCRATCH, opened, pin, require
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .grounded_gait_phase_v1 import cycle_advance, entry_phase
from .numeric_report_io_v1 import document
from .weapon_model_resources_v1 import read_vpk_entry, vpk_entries


GAIT_BANKS = ("knife", "rifle")
STANDING_MOVE_MIN_SPEED = 150


def installed_inputs(scan, clip_names):
    catalog_ref, catalog = document(SCRATCH / "body-clip-event-catalog-2000943-v1/catalog.json")
    exporter = Path(catalog["exporter"]["path"])
    library = Path(catalog["libraries"][0]["path"]).parent
    require(pin(exporter) == catalog["exporter"] and all(
        opened(ref["path"], roots=(library,))[0] == ref for ref in catalog["libraries"]
    ), "Pinned clip metadata reader required")
    vpk = GAME / "csgo/pak01_dir.vpk"
    vpk_ref = pin(vpk)
    entries, start = vpk_entries(vpk.read_bytes())
    offsets = {}
    for category in GAIT_BANKS:
        graph = scan["graphs"][category]
        _, asset = read_vpk_entry(vpk, start, entries[graph["logical_name"]])
        require(asset == graph["asset"], "Standing locomotion graph changed")
        nodes = {row["index"]: row["definition"] for row in graph["rows"]}
        transition = nodes[585]
        entry = nodes[transition["m_timeOffsetOverrideNodeIdx"]]
        require(transition["_class"] == "CNmTransitionNode::CDefinition"
                and transition["m_nTargetStateNodeIdx"] == 234
                and entry["_class"] == "CNmIDToFloatNode::CDefinition"
                and nodes[entry["m_nInputValueNodeIdx"]]["_class"] == "CNmControlParameterIDNode::CDefinition"
                and graph["params"][entry["m_nInputValueNodeIdx"]] == "move_direction_id",
                "Expected the installed Move transition direction-to-phase table")
        offsets[category] = dict(zip(entry["m_IDs"], entry["m_values"], strict=True))

    names = {}
    inputs = []
    for name in sorted(clip_names):
        base, category = name.rsplit("_", 1)
        require(base.startswith(("walk_", "run_")) and category in GAIT_BANKS,
                "Only standing knife and rifle gait clips are admitted")
        path = f"animation/anims/world/{category}/_default_{category}/{name}.vnmclip_c"
        raw, asset = read_vpk_entry(vpk, start, entries[path])
        names[path] = (name, asset)
        inputs.append((path, raw))
    metadata = export_batch(inputs, exporter=exporter, vrf_library=library)
    assets = {}
    for row in metadata:
        name, asset = names[row["name"]]
        data = row["metadata"]
        sync, = data["m_syncTrack"]["m_syncEvents"]
        require(sync["m_startTime"]["m_flValue"] == 0 and sync["m_duration"]["m_flValue"] == 1
                and not data["m_bIsAdditive"], "Expected a single normalized gait sync event")
        assets[name] = dict(asset=asset, seconds=data["m_flDuration"])
    require(pin(vpk) == vpk_ref, "Installed VPK index changed")
    return offsets, assets, dict(vpk=vpk_ref, metadata_catalog=catalog_ref)


def gait(row):
    branches = {}
    for index, name, phase in row["played"]:
        if name.startswith(("walk_", "run_")):
            branches[index] = ({name: 1.0}, phase)
    for index, kind, (left, right), raw in row["blends"]:
        if kind != 7 or left not in branches or right not in branches:
            continue
        a, first_phase = branches[left]
        b, second_phase = branches[right]
        require(not a.keys() & b.keys() and first_phase == second_phase,
                "Gait clip phases must be synchronized across a single tree")
        weight = raw / 255
        branches[index] = ({**{name: value * (1 - weight) for name, value in a.items()},
                            **{name: value * weight for name, value in b.items()}}, first_phase)
    if not branches:
        return None
    weights, phase = max(branches.values(), key=lambda branch: len(branch[0]))
    unique = {name for branch, _ in branches.values() for name in branch}
    require(unique == weights.keys(), "All observed gait clips must be in one tree")
    bank, = {name.rsplit("_", 1)[-1] for name in weights}
    return dict(weights=weights, phase=phase, bank=bank)


def relative(sample, basis):
    return (sample["world_yaw"] - basis["body_yaw"] + 180) % 360 - 180


def score(trial, offsets, durations):
    rows = trial["rows"]
    frames = {row["age"]: (row, gait(row) if row["speed"] >= STANDING_MOVE_MIN_SPEED else None) for row in rows}
    first = min(age for age, (_, value) in frames.items() if value is not None)
    require(first == 7, "The reviewed standing plant exit starts on contact age seven")
    row, observed = frames[first]
    predictions = {}
    for label, age in (("previous", first - 1), ("current", first), ("following", first + 1)):
        movement, _ = frames[age]
        degrees = relative(movement, row)
        direction, _, phase = entry_phase(degrees, offsets[observed["bank"]])
        predictions[label] = dict(direction=direction, degrees=degrees, phase=phase, matched=phase == observed["phase"])
    require(predictions["current"]["matched"], "Stock entry seed did not match the current movement direction")

    errors = []
    bank_changes = []
    for age in range(first+1, max(frames)+1):
        previous, previous_gait = frames[age-1]
        current, current_gait = frames[age]
        if previous_gait is None or current_gait is None:
            continue
        if previous_gait["bank"] != current_gait["bank"]:
            bank_changes.append(dict(age=age, previous=previous_gait["phase"], current=current_gait["phase"]))
            continue
        measured = (current_gait["phase"] - previous_gait["phase"]) % 65536
        preceding = 65535 * cycle_advance(previous_gait["weights"], durations)
        concurrent = 65535 * cycle_advance(current_gait["weights"], durations)
        errors.append(dict(age=age, preceding=abs(preceding-measured), concurrent=abs(concurrent-measured)))
    require(errors and max(row["preceding"] for row in errors) <= 3, "Standing gait cadence exceeds packed tolerance")
    return dict(attempt=trial["attempt"], entry_label=row["label"], observed_phase=observed["phase"],
                entry_predictions=predictions, cadence=errors, bank_changes=bank_changes)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("stock", "graph", "source", "out"):
        cli.add_argument("--" + name, type=Path, required=True)
    args = cli.parse_args(argv)
    fresh_directory(args.out)
    stock_ref, stock = document(args.stock)
    graph_ref, scan = document(args.graph)
    source_ref, source = document(args.source)
    require(stock["schema"] == "stock-ssg08-grounded-task-audit.v1" and len(stock["controls"]) == 2
            and pin(stock["producer"]["path"]) == stock["producer"]
            and pin_demo(source["source"]["path"]) == source["source"],
            "Exact stock task audits and original source evidence required")
    names = {name for control in stock["controls"] for trial in control["trials"] for row in trial["rows"]
             for _, name, _ in row["played"] if name.startswith(("walk_", "run_"))}
    offsets, assets, dependencies = installed_inputs(scan, names)
    durations = {name: asset["seconds"] for name, asset in assets.items()}
    scores = {}
    demos = []
    for split, control in zip(("training", "holdout"), stock["controls"], strict=True):
        ref, original = document(control["control"]["path"])
        require(ref == control["control"] and original["demo"] == pin_demo(original["demo"]["path"]),
                "Independent original control recording changed")
        demos.append(original["demo"])
        trials = [score(trial, offsets, durations) for trial in control["trials"]]
        directions = Counter(trial["entry_predictions"]["current"]["direction"] for trial in trials)
        require(set(directions) == {"N", "NE", "NW"} and all(t["bank_changes"] for t in trials),
                "Each split needs all three entry directions and sampled knife-to-rifle bank changes")
        scores[split] = dict(trials=trials, directions=dict(directions),
                             cadence_pairs=sum(len(t["cadence"]) for t in trials),
                             maximum_error=max(r["preceding"] for t in trials for r in t["cadence"]))
    require(demos[0] != demos[1], "Training and holdout must be independent")
    rows = {row["label"]: row for row in source["rows"]}
    previous, entry = rows[3136], rows[3137]
    direction, phase, packed = entry_phase(entry["body_relative"], offsets["knife"])
    require(direction == "NE" and entry_phase(previous["body_relative"], offsets["knife"])[0] == "N"
            and entry["clock"] == previous["clock"]+1, "Original forward-to-diagonal move entry required")
    args.out.mkdir()
    print(dump(args.out/"grounded-gait-phase-proof.json", dict(
        schema="grounded-gait-phase-proof.v1", producer=pin(__file__), stock=stock_ref, graph=graph_ref,
        inputs=dependencies, clips=assets, offsets=offsets, scores=scores, source=source_ref,
        source_entry=dict(label=entry["label"], clock=entry["clock"], angle=entry["body_relative"],
                          previous_angle=previous["body_relative"], phase=phase, packed_phase=packed,
                          direction=direction),
        velocity_blend_qualified=False, category_bank_reset_qualified=False, conversion_qualified=False,
    )))
    print({name:{k:v for k,v in row.items() if k != "trials"} for name,row in scores.items()})


if __name__ == "__main__":
    main()
