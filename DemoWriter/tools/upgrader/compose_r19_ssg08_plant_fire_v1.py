"""Carry r19's grounded SSG 08 through its recorded shot and into the knife equip."""

import argparse
from math import atan2, degrees, hypot
from pathlib import Path

from .animtask_context_codec_2000943_v1 import decode
from .apply_grounded_fade_cohort_v1 import dump
from .build_viewmodel_draw_timing_v1 import f32
from .clip_metadata_stream_v1 import export_batch
from .compose_r19_early_ssg08_body_v1 import KNIFE, RIFLE, source_packets
from .compose_r19_ssg08_continuous_turn_v1 import MAX_ADJACENT_VELOCITY_CHANGE, NO_TRANSIENT_LAYERS
from .compose_r19_ssg08_counterturn_v1 import COUNTER, read_motion
from .compose_r19_ssg08_grounded_body_v1 import SHOOT, VERSION, make_recipe
from .compose_r19_ssg08_reversal_v1 import rifle_weights
from .current_capture_2000938.destination_dockcase_v1 import GAME, SCRATCH, opened, pin, require
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows
from .grounded_gait_phase_v1 import direction_id
from .landing_height_blend_v1 import raw_unit
from .numeric_report_io_v1 import document
from .source_aim_values_v1 import source_angles
from .standing_idle_gait_clock_v1 import StandingIdleGaitClock
from .standing_lateral_turn_v1 import PlantTurnBlend
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap
from .validate_standing_counterturn_v1 import cache_tasks
from .validate_standing_idle_gait_v1 import IDLE, idle_grid, tree
from .validate_standing_lateral_turn_v1 import graph_rules
from .weapon_model_resources_v1 import read_vpk_entry, vpk_entries


SHOT = 3353
KNIFE_EQUIP = 3358
FAST = "planted_e2w_rifle"
SLOW = "planted_slow_e2w_rifle"


def shoot_asset():
    catalog_ref, catalog = document(SCRATCH / "body-clip-event-catalog-2000943-v1/catalog.json")
    vpk = GAME / "csgo/pak01_dir.vpk"
    index, start = vpk_entries(vpk.read_bytes())
    raw, asset = read_vpk_entry(vpk, start, index[SHOOT])
    exporter = Path(catalog["exporter"]["path"])
    library = Path(catalog["libraries"][0]["path"]).parent
    require(pin(exporter) == catalog["exporter"] and
            all(opened(ref["path"], roots=(library,))[0] == ref for ref in catalog["libraries"]),
            "Exact clip exporter required")
    row, = export_batch([(SHOOT, raw)], exporter=exporter, vrf_library=library)
    metadata = row["metadata"]
    seconds = metadata["m_flDuration"]
    require(metadata["m_bIsAdditive"] and seconds > 0
            and metadata["m_skeleton"] == "animation/skeletons/characters/worldmodel.vnmskel",
            "Expected an installed additive worldmodel clip")
    return seconds, dict(clip=SHOOT, seconds=seconds, asset=asset, catalog=catalog_ref)


def shot_phase(age, duration):
    return raw_unit((age + 1) / (64 * duration), 65535)


def gait_phase(value):
    return int(f32(value * 65535) + .5)


def checked_overlay(row, expected_phase):
    """Check both the full-weight weapon layer and the shot's exact named mask."""
    idle, = [i for i, name, at in row["played"] if name == "idle_ssg08" and at == 0]
    shoot, = [i for i, name, at in row["played"] if name == "shoot_ssg08" and at == expected_phase]
    upper, = [index for index, kind, (_, right), weight in row["blends"]
              if kind == 8 and right == idle and weight == 255]
    additive, = [index for index, kind, deps, weight in row["blends"]
                 if kind == 8 and deps == [upper, shoot] and weight == 255]
    for index in (upper, additive):
        fields = row["fields"]
        require([fields[f"task{index}.{key}"] for key in
                 ("blend.has_mask", "mask.count", "mask.op0.kind", "mask.op0.named_index")] == [1, 1, 0, 0],
                "SSG 08 upper-body layers need the installed single named mask")


def stock_checks(inputs, seconds, timing, plant_durations, durations, move_seed):
    results = []
    seen = set()
    for path in inputs:
        ref, report = document(path)
        demo = report["demo"]
        require(report["schema"] == "stock-ssg08-ground-stop-tasks.v1"
                and pin_demo(demo["path"]) == demo and demo["sha256"] not in seen
                and pin(report["producer"]["path"]) == report["producer"], "Independent stock task audit required")
        capture_ref, capture = document(report["recording"]["path"])
        require(capture_ref == report["recording"] and capture["recorded_demo"] == demo
                and capture["state"] == "observations_collected" and capture["owned_process_closed"]
                and capture["recording_kind"] == "sourcetv" and capture["process_exit_code"] == 0,
                "Exact closed native recording required")
        seen.add(demo["sha256"])
        events = {event["tick"] for event in event_rows(Path(demo["path"]))
                  if event["name"] == "weapon_fire" and event["keys"]["weapon"] == "weapon_ssg08"}
        observed = set()
        moving_returns = []
        for trial in report["trials"]:
            rows = {r["label"]: r for r in trial["rows"]}
            fire = next(r["label"] for r in rows.values() if any(n == "shoot_ssg08" for _, n, _ in r["played"]))
            require(fire not in observed, "Stock trials must use distinct shots")
            observed.add(fire)
            first = next(r["label"] for r in rows.values() if any("w2e" in n for _, n, _ in r["played"]))
            second = next(r["label"] for r in rows.values() if any("e2w" in n for _, n, _ in r["played"]))
            clip, = [n for _, n, _ in rows[second]["played"] if "e2w" in n]
            for age in range(KNIFE_EQUIP - SHOT):
                checked_overlay(rows[fire+age], shot_phase(age, seconds))
            if clip not in (FAST, SLOW) or fire-second != SHOT-COUNTER:
                continue
            entry = rows[second+timing.return_age]
            gait = tree(entry, durations)
            if gait is None:
                continue
            require(gait[1] == gait_phase(move_seed), "West Move must enter at the installed E2W phase")
            for label in range(fire, fire+3):
                row = rows[label]
                index, phase = next((i, phase) for i, name, phase in row["played"] if name == clip)
                clocks = timing.at(label-second, plant_durations[clip])
                require(phase == clocks["plant_clock"], "Firing must preserve the active plant sampler clock")
                if label == entry["label"]:
                    (cached, kind, deps, _), = cache_tasks(row)
                    require(kind == 0 and deps == (index,) and any(
                        kind == 7 and left == cached and weight == clocks["exit_weight"]
                        for _,kind,(left,_),weight in row["blends"]), "Expected cached OutSine graft to Move")
                else:
                    require(not cache_tasks(row), "An active shot must not restart the plant cache")
            moving_returns.append(dict(attempt=trial["attempt"],shot=fire,clip=clip,
                                       spacing=second-first,return_speed=entry["speed"]))
        require(events == observed and len(events) == 10, "Every stock shot must be accounted for")
        results.append(dict(audit=ref, demo=demo, overlays=5*len(events), moving_returns=moving_returns))
    require(len(results) == 2 and any(
        r["spacing"] == 22 and r["clip"] == SLOW for r in results[0]["moving_returns"]) and any(
        r["clip"] == FAST for r in results[1]["moving_returns"]), "Need matched slow and independent fast firing controls")
    return results


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ("parent","out"):
        cli.add_argument("--"+name,type=Path,required=True)
    cli.add_argument("--stock",type=Path,nargs=2,required=True)
    args = cli.parse_args(argv)
    fresh_directory(args.out)
    parent_ref, parent = document(args.parent)
    proof_ref, proof = document(parent["proof"]["path"])
    west_ref, west = document(proof["west"]["path"])
    idle_ref, idle = document(west["idle"]["path"])
    graph_ref, scan = document(idle["graph"]["path"])
    reversal_ref, reversal = document(west["graph"]["path"])
    source = parent["source"]
    require((proof_ref,west_ref,idle_ref,graph_ref,reversal_ref) ==
            (parent["proof"],proof["west"],west["idle"],idle["graph"],west["graph"])
            and pin_demo(source["path"]) == source and parent["supported_labels"][-1] == SHOT-1,
            "Exact r19 counterturn, original source and standing proofs required")
    params = west["parameters"]
    timing = PlantTurnBlend(**params["timing"])
    require(graph_rules(reversal)[1] == timing, "Standing turn timings differ from the installed graph")
    move = reversal["nodes"]["611"]["definition"]
    seed_node = reversal["nodes"][str(move["m_timeOffsetOverrideNodeIdx"])]["definition"]
    move_seed = seed_node["m_flValue"]
    require(move["m_blendWeightEasing"] == "OutSine" and move["m_flDuration"] == timing.exit_seconds,
            "Installed E2W return must use the verified OutSine transition")
    move_label = COUNTER + timing.return_age
    require(move_label == SHOT + 2, "Expected the shot to precede the Move return by two ticks")
    seconds, shot_asset = shoot_asset()
    grid, multiplier, target = idle_grid(scan)
    center = StandingIdleGaitClock(IDLE, idle["idle_asset"]["seconds"], multiplier, target)
    clip_seconds = {name:r["seconds"] for name,r in idle["clips"].items()}
    evidence = stock_checks(args.stock, seconds, timing, proof["east_times"],
                            dict(clip_seconds, **{IDLE:target}), move_seed)
    fire, equip = [e for e in event_rows(Path(source["path"])) if SHOT <= e["tick"] <= KNIFE_EQUIP
                   and e["keys"].get("userid") == 8 and e["name"] in ("weapon_fire","item_equip")]
    require(fire == parent["fire"] and equip["tick"] == KNIFE_EQUIP and equip["keys"]["item"] == "knife",
            "Exact original shot and knife transition required")
    map_ref, data = document(DEFAULT_PROFILE)
    require(map_ref == parent["mapping"], "Counterturn and shot resource order differ")
    mapping = ResourceIndexMap(data)
    context = dict(mapping.context(VERSION),recipe_version=VERSION)
    rows = list(parent["rows"])
    prior = rows[-1]
    chosen = parent["selected"]["e2w"]["clip"]
    require(chosen == FAST and prior["turn"]["entry_weight"] is None and prior["turn"]["exit_weight"] is None,
            "Expected the established fast plant before the shot")
    decoded = decode(bytes.fromhex(prior["topology"]),bytes.fromhex(prior["payload_zero_tail"]),context)
    aim = [(f["name"].split(".",1)[1],f["raw"],f["width"])
           for f in decoded["payload"]["fields"] if ".aim." in f["name"]]
    slots = {row["topology"]:row["active_slot"] for row in rows}
    args.out.mkdir()
    original = source_packets(source,range(SHOT-1,KNIFE_EQUIP+1),args.out)
    require(original[KNIFE_EQUIP]["held"] == KNIFE, "The source gear changes to the same original knife")
    phase, previous_weights = move_seed, {}
    for label in range(SHOT,KNIFE_EQUIP):
        before,row,after = (original[t] for t in (label-1,label,label+1))
        require(row["clock"] == before["clock"]+1 == after["clock"]-1 and row["held"] == RIFLE
                and row["ground"] and row["duck"] == 0, "Consecutive, standing source shot updates required")
        turn = timing.at(label-COUNTER, proof["east_times"][chosen])
        turn.update(resource=prior["turn"]["resource"],cache_id=prior["turn"]["cache_id"])
        weights, projected_speed = {}, None
        if label >= move_label:
            weights, _, _ = read_motion(grid,before,row,after,MAX_ADJACENT_VELOCITY_CHANGE)
            projected = grid.point(weights)
            projected_speed = hypot(*projected)
            require(projected_speed > 15 and direction_id(degrees(atan2(projected[1],projected[0]))) == "W",
                    "Source trial needs a sustained, west-directed centered Move estimate")
            if previous_weights:
                phase = center.advance(phase,rifle_weights(previous_weights),clip_seconds)
            previous_weights = weights
        packed_phase = gait_phase(phase) if weights else None
        angles = source_angles(row["eye"],row["body"])
        supplied = {"aim.member74.raw16":angles["member74_raw16"],"aim.member78.raw16":angles["member78_raw16"]}
        sample = shot_phase(label-SHOT,seconds)
        top, payload = make_recipe(mapping, context, row["clock"], "rifle", weights, packed_phase,
                                   NO_TRANSIENT_LAYERS, tuple((supplied.get(k,v),b) for k,v,b in aim),
                                   lateral_turn=turn, shoot_clock=sample)
        rows.append(dict(label=label,server_tick=row["clock"],active_slot=slots.setdefault(top,len(slots)%16),
                         topology=top,payload=payload,payload_zero_tail=payload,recipe_version=VERSION,
                         graph_iteration=1,context_iteration=3,active_weapon=RIFLE,packet_role="ordinary",
                         gait_phase=packed_phase,weights=weights,turn=turn,shoot_clock=sample,
                         projected_speed=projected_speed))
    print(dump(args.out/"generated-source-body.json",dict(
        schema="r19-source-ssg08-plant-fire-trial.v1",producer=pin(__file__),parent=parent_ref,
        source=source,mapping=map_ref,actor=parent["actor"],rows=rows,
        supported_labels=[r["label"] for r in rows],shot_asset=shot_asset,stock_controls=evidence,
        fire=fire,equip=equip,move_return=move_label,trial_stop=KNIFE_EQUIP,
        projected_motion_approximate=True,aim_scalar_carried_from_parent=True,conversion_qualified=False,
    )))


if __name__ == "__main__":
    main()
