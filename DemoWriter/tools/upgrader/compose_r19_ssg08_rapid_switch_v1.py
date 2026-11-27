"""Rebuild r19's rapid SSG 08, T knife and HE sequence from source equips."""

import argparse
from collections import defaultdict
from math import atan2, degrees
from pathlib import Path

from .animtask_context_codec_2000943_v1 import DEPENDENCIES, Reader, decode
from .apply_grounded_fade_cohort_v1 import dump
from .build_viewmodel_draw_timing_v1 import f32
from .clip_metadata_stream_v1 import export_batch
from .compose_r19_early_ssg08_body_v1 import KNIFE, RIFLE, source_packets
from .compose_r19_ssg08_continuous_turn_v1 import MAX_ADJACENT_VELOCITY_CHANGE, NO_TRANSIENT_LAYERS
from .compose_r19_ssg08_counterturn_v1 import COUNTER, read_motion
from .compose_r19_ssg08_grounded_body_v1 import VERSION, make_recipe
from .compose_r19_ssg08_plant_fire_v1 import KNIFE_EQUIP, SHOT, gait_phase
from .compose_r19_ssg08_reversal_v1 import rifle_weights
from .current_capture_2000938.destination_dockcase_v1 import GAME, opened, pin, require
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
from .validate_standing_idle_gait_v1 import IDLE, idle_grid
from .validate_standing_lateral_turn_v1 import graph_rules
from .weapon_model_resources_v1 import read_vpk_entry, vpk_entries
from .weapon_switch_pose_layers_v1 import Blend, HE_DRAW, KNIFE_DRAW, RIFLE_DRAW, blend_payload, ramp, transition_layers


RIFLE_RETURN = 3362
HE_EQUIP = 3374
HE = 14778905
LAST = HE_EQUIP + 13
EXPECTED_GAPS = (5, 4, 12)


def timed_aim(tick, knife, rifle, he, knife_gain):
    age = tick - knife
    if tick >= he:
        latest, incoming, outgoing = he, 4, 3
    elif tick >= rifle:
        latest, incoming, outgoing = rifle, 3, 1
    else:
        latest, incoming, outgoing = knife, 1, 3
    return {
        "aim.member80.raw8":raw_unit(1-(age+1)/(64*f32(.3)),255),
        "aim.member84.raw8":knife_gain,
        "aim.member88.raw8":0,
        "aim.member8c.raw8":raw_unit(1-(age+1)/(64*.1),255),
        "aim.member90.raw8":ramp(tick-latest,.3),
        "aim.member97.raw3":incoming,
        "aim.member95.raw3":outgoing,
    }


def task_tree(row):
    reader = Reader(bytes.fromhex(row["topology"]))
    width = reader.take("width", 4)
    count = reader.take("count", width)
    tasks = []
    for _ in range(count):
        kind = reader.take("kind", 5)
        deps = [reader.take("dependency",width) for _ in range(DEPENDENCIES[kind])]
        tasks.append((kind,deps))
    return tasks


def check_layer_tree(row, expected, mapping, mask_bits, *, expected_snap=0):
    """Verify the full upper-body tree, independently of the lower gait."""
    tasks, fields = task_tree(row), row["fields"]
    root = len(tasks)-1
    require(tasks[root] == (5,[root-1]) and fields[f"task{root}.snap.raw2"] == expected_snap
            and tasks[root-1][0] == 14, "Expected the switch's AimCS and disabled SnapWeapon")
    visited = set()

    def check(index,node):
        if node is None:
            return index
        require(index not in visited, "Stock weapon branches need independent task slots")
        visited.add(index)
        kind,deps = tasks[index]
        prefix = f"task{index}."
        actual = {key[len(prefix):]:value for key,value in fields.items() if key.startswith(prefix)}
        if isinstance(node,Blend):
            wanted = {key:value for key,value,_ in blend_payload(node.weight,node.mask_fades,mask_bits)}
            require(kind == node.kind and actual == wanted, "Stock weapon blend or exact mask differs")
            lower = check(deps[0],node.left)
            check(deps[1],node.right)
            return lower
        require(kind == 1 and actual == {
            "sample.resource_index":mapping.clip_index(node.resource,VERSION),
            "sample.normalized_time_raw16":node.phase}, "Stock weapon sample or clock differs")
        return None

    lower = check(tasks[root-1][1][0],expected)
    require(type(lower) is int and visited == set(range(lower+1,root-1)),
            "Stock upper-body task suffix must be fully explained")


def check_draw_assets(catalog_reference):
    ref,catalog = document(catalog_reference["path"])
    require(ref == catalog_reference, "Exact clip metadata catalog required")
    exporter = Path(catalog["exporter"]["path"])
    libraries = Path(catalog["libraries"][0]["path"]).parent
    require(pin(exporter) == catalog["exporter"] and all(
        opened(row["path"],roots=(libraries,))[0] == row for row in catalog["libraries"]),
        "Exact clip tools required")
    vpk = GAME/"csgo/pak01_dir.vpk"
    index,start = vpk_entries(vpk.read_bytes())
    inputs, assets = [], {}
    for name in (RIFLE_DRAW,KNIFE_DRAW,HE_DRAW):
        raw,asset = read_vpk_entry(vpk,start,index[name])
        inputs.append((name,raw))
        assets[name] = asset
    for row in export_batch(inputs,exporter=exporter,vrf_library=libraries):
        metadata = row["metadata"]
        require(metadata["m_flDuration"] == 1 and not metadata["m_bIsAdditive"]
                and metadata["m_skeleton"] == "animation/skeletons/characters/worldmodel.vnmskel",
                "Expected installed one-second worldmodel draw clips")
    return assets


def validate_controls(paths, mapping, mask_bits, shot_seconds):
    """Fit only the unresolved knife aim gain, and hold out the second demo."""
    learned = defaultdict(set)
    references, seen = [], set()
    for split,path in enumerate(paths):
        reference,audit = document(path)
        demo = audit["demo"]
        capture_ref,capture = document(audit["recording"]["path"])
        require(audit["schema"] == "stock-ssg08-rapid-switch-tasks.v1"
                and pin_demo(demo["path"]) == demo and demo["sha256"] not in seen
                and pin(audit["producer"]["path"]) == audit["producer"]
                and capture_ref == audit["recording"] and capture["recorded_demo"] == demo
                and capture["recording_kind"] == "sourcetv" and capture["state"] == "observations_collected"
                and capture["owned_process_closed"] and capture["process_exit_code"] == 0,
                "Independent closed stock recordings required")
        seen.add(demo["sha256"])
        events = event_rows(Path(demo["path"]))
        rows_checked, aim_checked, exact, fast = 0, 0, [], 0
        for trial in audit["trials"]:
            shot = trial["fire"]["tick"]
            knife,rifle,he = [e["tick"] for e in trial["switches"]]
            require(all(e in events for e in (trial["fire"],*trial["switches"])),
                    "Stock task windows must match actual recorded events")
            gaps = (knife-shot,rifle-knife,he-rifle)
            if gaps == EXPECTED_GAPS:
                exact.append(trial["attempt"])
                fast += any(n == "planted_e2w_rifle" for row in trial["rows"] for _,n,_ in row["played"])
            for row in trial["rows"]:
                tick = row["label"]
                if not knife <= tick <= he+13:
                    continue
                observed = {key.split(".",1)[1]:value for key,value in row["fields"].items() if ".aim." in key}
                age = tick-knife
                gain = observed["aim.member84.raw8"]
                if split == 0:
                    learned[age].add(gain)
                else:
                    require(learned[age] == {gain}, "Held-out knife aim gain differs")
                predicted = timed_aim(tick,knife,rifle,he,gain)
                require(all(observed[key] == value for key,value in predicted.items()),
                        "Stock weapon AimCS crossfade weights differ")
                aim_checked += 1
                # At a six-tick ownership return the graph visits two rifle entries.
                # The original returns earlier, while the first draw is still running.
                if rifle-knife < 6 and he > knife+12:
                    expected = transition_layers(tick,shot=shot,knife=knife,rifle=rifle,he=he,
                                                 shot_seconds=shot_seconds)
                    check_layer_tree(row,expected,mapping,mask_bits)
                    rows_checked += 1
        require(len(audit["trials"]) == 10 and rows_checked > 200 and aim_checked >= 290,
                "Every stock attempt and both switch phases need substantial observations")
        references.append(dict(audit=reference,demo=demo,aim_rows=aim_checked,layer_rows=rows_checked,
                               exact_attempts=exact,exact_fast_controls=fast))
    require(len(references) == 2 and len(references[1]["exact_attempts"]) >= 2
            and references[1]["exact_fast_controls"] >= 1
            and all(len(gains) == 1 for gains in learned.values()),
            "Independent exact timing and a fast-plant control required")
    return {age:next(iter(gains)) for age,gains in learned.items()},references


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for key in ("parent","commands","out"):
        cli.add_argument("--"+key,type=Path,required=True)
    cli.add_argument("--stock",type=Path,nargs=2,required=True)
    args = cli.parse_args(argv)
    fresh_directory(args.out)
    parent_ref,parent = document(args.parent)
    ancestor_ref,ancestor = document(parent["parent"]["path"])
    proof_ref,proof = document(ancestor["proof"]["path"])
    west_ref,west = document(proof["west"]["path"])
    idle_ref,idle = document(west["idle"]["path"])
    graph_ref,scan = document(idle["graph"]["path"])
    reversal_ref,reversal = document(west["graph"]["path"])
    source = parent["source"]
    require((ancestor_ref,proof_ref,west_ref,idle_ref,graph_ref,reversal_ref) ==
            (parent["parent"],ancestor["proof"],proof["west"],west["idle"],idle["graph"],west["graph"])
            and pin_demo(source["path"]) == source and parent["supported_labels"][-1] == KNIFE_EQUIP-1,
            "Exact shot and standing-turn predecessors required")
    command_ref, commands = document(args.commands)
    by_label = {row["label"]:row for row in commands["commands"]}
    require(commands["source"] == source and pin(commands["exporter"]["path"]) == commands["exporter"]
            and commands["pawn"] == parent["actor"][0]
            and commands["pawn_wire"] == (parent["actor"][0] | (parent["actor"][2] << 14))
            and all(by_label[t]["buttons"] & 1 for t in range(SHOT,HE_EQUIP))
            and not by_label[HE_EQUIP]["buttons"] & 1
            and [by_label[t]["weaponselect"] for t in (KNIFE_EQUIP,RIFLE_RETURN,HE_EQUIP)] == [782,797,537],
            "Original holds and switch commands required")
    fire,knife,rifle,he = [e for e in event_rows(Path(source["path"])) if SHOT <= e["tick"] <= LAST
                         and e["keys"].get("userid") == 8 and e["name"] in ("weapon_fire","item_equip")]
    require(fire == parent["fire"] and knife == parent["equip"] and
            [(e["tick"],e["keys"]["item"]) for e in (rifle,he)] == [(RIFLE_RETURN,"ssg08"),(HE_EQUIP,"hegrenade")],
            "Exact source fire and equip events required")
    timing = PlantTurnBlend(**west["parameters"]["timing"])
    require(graph_rules(reversal)[1] == timing, "Standing turn timings differ from the installed graph")
    map_ref,data = document(DEFAULT_PROFILE)
    require(map_ref == parent["mapping"], "Preserve the exact recipe resource order")
    mapping = ResourceIndexMap(data)
    context = dict(mapping.context(VERSION),recipe_version=VERSION)
    seconds = parent["shot_asset"]["seconds"]
    assets = check_draw_assets(parent["shot_asset"]["catalog"])
    gain, stock = validate_controls(args.stock,mapping,context["mask_index_bits"],seconds)
    grid,multiplier,target = idle_grid(scan)
    center = StandingIdleGaitClock(IDLE,idle["idle_asset"]["seconds"],multiplier,target,initialized=True)
    clip_seconds = {name:row["seconds"] for name,row in idle["clips"].items()}
    rows = list(parent["rows"])
    prior = rows[-1]
    phase,previous_weights = prior["gait_phase"]/65535,prior["weights"]
    chosen = ancestor["selected"]["e2w"]["clip"]
    plant_seconds = proof["east_times"][chosen]
    decoded = decode(bytes.fromhex(prior["topology"]),bytes.fromhex(prior["payload_zero_tail"]),context)
    aim = [(f["name"].split(".",1)[1],f["raw"],f["width"])
           for f in decoded["payload"]["fields"] if ".aim." in f["name"]]
    slots = {row["topology"]:row["active_slot"] for row in rows}
    args.out.mkdir()
    original = source_packets(source,range(KNIFE_EQUIP-1,LAST+2),args.out)
    for label in range(KNIFE_EQUIP,LAST+1):
        before,row,after = (original[t] for t in (label-1,label,label+1))
        held = KNIFE if label < RIFLE_RETURN else RIFLE if label < HE_EQUIP else HE
        require(row["clock"] == before["clock"]+1 == after["clock"]-1 and row["held"] == held
                and row["ground"] and row["duck"] == 0, "Consecutive standing source switch updates required")
        turn = timing.at(label-COUNTER,plant_seconds)
        if turn["plant_clock"] is not None:
            turn.update(resource=prior["turn"]["resource"],cache_id=prior["turn"]["cache_id"])
        else:
            turn = None
        weights,_,change = read_motion(grid,before,row,after,MAX_ADJACENT_VELOCITY_CHANGE)
        x,y = grid.point(weights)
        require(direction_id(degrees(atan2(y,x))) == "W", "Source switch trial must stay west-directed")
        phase = center.advance(phase,rifle_weights(previous_weights),clip_seconds)
        previous_weights = weights
        packed_phase = gait_phase(phase)
        angles = source_angles(row["eye"],row["body"])
        supplied = timed_aim(label,KNIFE_EQUIP,RIFLE_RETURN,HE_EQUIP,gain[label-KNIFE_EQUIP])
        supplied.update({"aim.member74.raw16":angles["member74_raw16"],"aim.member78.raw16":angles["member78_raw16"]})
        weapon = transition_layers(label,shot=SHOT,knife=KNIFE_EQUIP,rifle=RIFLE_RETURN,he=HE_EQUIP,shot_seconds=seconds)
        top,payload = make_recipe(mapping,context,row["clock"],"rifle",weights,packed_phase,NO_TRANSIENT_LAYERS,
                                  tuple((supplied.get(k,v),b) for k,v,b in aim),lateral_turn=turn,switch_layers=weapon)
        rows.append(dict(label=label,server_tick=row["clock"],active_slot=slots.setdefault(top,len(slots)%16),
                         topology=top,payload=payload,payload_zero_tail=payload,recipe_version=VERSION,
                         graph_iteration=1,context_iteration=3,active_weapon=held,packet_role="ordinary",
                         gait_phase=packed_phase,weights=weights,turn=turn,velocity_change=change))
    print(dump(args.out/"generated-source-body.json",dict(
        schema="r19-source-ssg08-rapid-switch-trial.v1",producer=pin(__file__),parent=parent_ref,source=source,
        mapping=map_ref,actor=parent["actor"],rows=rows,supported_labels=[r["label"] for r in rows],
        source_commands=command_ref,original_events=[fire,knife,rifle,he],draw_assets=assets,stock_controls=stock,
        learned_knife_aim_gain=gain,rule_source=pin(transition_layers.__code__.co_filename),trial_stop=LAST+1,
        projected_motion_approximate=True,aim_scalar_carried_from_parent=True,conversion_qualified=False,
    )))


if __name__ == "__main__":
    main()
