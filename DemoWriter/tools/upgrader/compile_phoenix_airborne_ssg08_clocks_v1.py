"""Calibrate the early airborne draw samplers and unmasked blend clocks."""
import argparse
from collections import defaultdict
import csv
from fractions import Fraction
import json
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
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .publish_current_body_timeline_v1 import body_paths
from .restore_movement_render_gate_v1 import audit_resident, frame_positions, reviewed_tools
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap

WINDOW = 14
TRAINING_ATTEMPTS = (3,5)
CLIPS = {"jump_n_knife":"jump", "jump_additive_start":"jump_additive", "draw_ssg08":"draw"}
CONTEXT = 65539


def collect(audit, mapping, attempts, scratch, name):
    demo=audit["demo"]
    require(pin_demo(demo["path"])==demo,"Exact current recording required")
    selected=[t for t in audit["trials"] if t["attempt"] in attempts and "lift" in t]
    require(len(selected)==len(attempts),"Exact selected stock attempts required")
    context=dict(mapping.context(CONTEXT),recipe_version=CONTEXT)
    starts={trial["lift"]["label"]:trial for trial in selected}
    path=Path(demo["path"])
    data = path.read_bytes()
    label=min(starts)
    bank=census(data,{label})["as_of"][str(label)]["AnimAssetData"]["rows"]
    graph,=[r for r in bank if r["key"]==GRAPH]
    require(graph_resources(bytes.fromhex(graph["userdata_hex"]))[0] ==
            [mapping.resource_name(i,CONTEXT) for i in range(context["resource_count"])],
            "Exact logical worldmodel indices required")
    wanted = {tick for start in starts for tick in range(start, start + WINDOW)}
    frames, clocks = frame_positions(demo, wanted, wanted)
    require(clocks.keys() == wanted, "Every control label must have an ordinary packet clock")
    class_id = class_and_packet_index(path)[0]["CCSPlayerPawn"]
    actor = audit["pawn"], class_id, audit["pawn_wire"] >> 14
    positions = {(frames[7, tick], 7, tick, actor) for tick in wanted}
    body = body_paths(data)
    body_layout = {tuple(body["version"]): f"I32({CONTEXT})",
                   tuple(body["algorithm"]): "U32(2)",
                   tuple(body["graph"]): f"U64({int(mapping.document['graph_resource_id_hex'], 16)})"}
    packet = audit_resident(path, reviewed_tools()["resident"], positions, list(body_layout), scratch, name)
    require(all(packet[position, path] == expected for position in positions
                for path, expected in body_layout.items()), "Exact ordinary AG2 metadata required")
    export=scratch/f"temporary-{name}-pose.csv"
    first,last=min(starts)-1,max(starts)+WINDOW-1
    tool=Toolset()
    try:
        subprocess.run([str(tool.tool("demo-writer")),"pose",str(path),"--entity",str(audit["pawn"]),
                        "--from",str(first),"--to",str(last),"--output",str(export)],
                       check=True,capture_output=True,timeout=90)
        with export.open(newline="") as file:
            poses={int(r["tick"]):r for r in csv.DictReader(file)}
    finally:
        if export.exists():
            retire(export,scratch)
    tool.check_unchanged()
    result=[]
    for takeoff,trial in starts.items():
        expected={r["label"]:r for r in trial["window"]}
        equip=trial["equip"]["label"]
        require(equip>takeoff and not trial["equip"]["grounded"],"Draw in the airborne knife history required")
        for label in range(takeoff,takeoff+WINDOW):
            row=poses[label]
            raw=bytes(int(row["b"+str(i)]) for i in range(int(row["payload_len"])))
            topology=bytes.fromhex(row["topology_hex"])
            recipe=decode(topology,raw,context)
            fields={r["name"]:r["raw"] for r in recipe["payload"]["fields"]}
            require(fields["header"]==expected[label]["clock"]==clocks[label] and not expected[label]["grounded"]
                    and int(row["active_weapon_handle"])==expected[label]["held"],
                    "Recipe must bind same recorded packet and held generation")
            tasks=recipe["tasks"]
            samples={}
            for task in tasks:
                if task["type_id"]==1:
                    idx=task["index"]
                    clip=mapping.resource_name(fields[f"task{idx}.sample.resource_index"],CONTEXT)
                    samples[idx]=clip.rsplit("/",1)[1].split(".")[0]
            calibrated=[]
            for task in tasks:
                idx=task["index"]
                deps=task["dependencies"]
                prefix=f"task{idx}."
                if idx in samples:
                    clip=samples[idx]
                    if clip in CLIPS:
                        item=CLIPS[clip]
                        age=label-equip+1 if item=="draw" else label-takeoff+1
                        calibrated.append(dict(field=prefix+"sample.normalized_time_raw16",
                                               role=item,age=age,raw=fields[prefix+"sample.normalized_time_raw16"]))
                    continue
                if task["type_id"] not in (7,8,10):
                    continue
                right=samples.get(deps[1])
                left=samples.get(deps[0])
                role=None
                if left=="run_n_knife" and right=="jump_n_knife":
                    role="jump_weight"
                elif right=="jump_additive_start":
                    role="additive_weight"
                elif left=="idle_default_t" and right=="idle_ssg08":
                    role="weapon_overlay_weight"
                elif right=="draw_ssg08":
                    role="draw_weight"
                if role is not None:
                    age=label-equip+1 if role in ("weapon_overlay_weight","draw_weight") else label-takeoff+1
                    calibrated.append(dict(field=prefix+"blend.weight_raw8",role=role,age=age,raw=fields[prefix+"blend.weight_raw8"]))
            result.append(dict(attempt=trial["attempt"],label=label,jump_offset=label-takeoff,equip_offset=label-equip,
                               topology=topology.hex(),tasks=tasks,clips=samples,clock_fields=calibrated,
                               structured_bits=recipe["payload"]["consumed_bits"],
                               tail_bits=recipe["payload"]["opaque_tail_bits"],byte_count=len(raw)))
    return result


def fit(sample,limit):
    observed=[v for v in sample if 0<v["raw"]<limit]
    require(observed,"Unclamped calibration observations required")
    low=max(Fraction(2*v["raw"]-1,2*v["age"]) for v in observed)
    high=min(Fraction(2*v["raw"]+1,2*v["age"]) for v in observed)
    require(low<high,"No shared linear unit clock covers these samples")
    return (low+high)/2


def rounded(rate,age,limit):
    return min(limit,max(0,int(rate*age+Fraction(1,2))))


def main(argv=None):
    cli=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for argument in ("training-audit", "holdout-audit", "source", "out"):
        cli.add_argument("--" + argument, type=Path, required=True)
    args = cli.parse_args(argv)
    fresh_directory(args.out)
    training_ref, training = document(args.training_audit)
    hold_ref, holdout = document(args.holdout_audit)
    source_ref, source = document(args.source)
    schema = "phoenix-ssg08-airborne-equip-controls.2000950.v1"
    require(training["schema"] == holdout["schema"] == schema and
            training["source"] == holdout["source"] == source_ref and
            pin_demo(source["source"]["path"]) == source["source"],
            "Control audits must bind the exact original airborne equip")
    require(training["demo"] != holdout["demo"] and holdout["accepted"],
            "Independent tick-matched holdout required")
    map_ref, data = document(DEFAULT_PROFILE)
    mapping = ResourceIndexMap(data)
    out = args.out
    out.mkdir()
    train=collect(training,mapping,TRAINING_ATTEMPTS,out,"training")
    validation=collect(holdout,mapping,holdout["accepted"],out,"holdout")
    groups=defaultdict(list)
    for row in train:
        for f in row["clock_fields"]:
            groups[f["role"]].append(f)
    require(set(groups)=={"jump","jump_additive","draw","jump_weight","additive_weight","weapon_overlay_weight","draw_weight"},
            "Complete early airborne clock roles required")
    limit={k:65535 if k in CLIPS.values() else 255 for k in groups}
    rates={k:fit(v,limit[k]) for k,v in groups.items()}
    errors=defaultdict(list)
    for row in validation:
        for f in row["clock_fields"]:
            role=f["role"]
            count=rounded(rates[role],Fraction(f["age"]),limit[role])
            errors[role].append(abs(count-f["raw"]))
    require(all(k in errors and max(errors[k])<=1 for k in groups),"Held-out early airborne clock model misses")
    press,=[row for row in holdout["source_commands"] if row["jump_press"]]
    fraction=Fraction(press["jump_press"][0])
    rows=[]
    for offset in range(WINDOW):
        events={"jump":source["takeoff"],"draw":source["equip"],"landing":source["landing"]}
        label=events["jump"]+offset
        numbers={}
        for k,value in rates.items():
            jump_clock=k in ("jump","jump_additive","jump_weight","additive_weight")
            age=Fraction(label-(events["jump"] if jump_clock else events["draw"])+1)
            if jump_clock:
                age-=fraction
            numbers[k]=rounded(value,max(Fraction(0),age),limit[k])
        rows.append(dict(label=label,takeoff_offset=offset,equip_offset=label-events["draw"],values=numbers))
    result=dict(schema="source-airborne-ssg08-clock-rules.2000950.v1",producer=pin(__file__),
                training=training_ref,holdout=hold_ref,source=source_ref,graph_map=map_ref,
                rates={k:str(v) for k,v in rates.items()},holdout_errors={k:dict(rows=len(v),max=max(v)) for k,v in errors.items()},
                observed_holdout_shapes=validation,source_event_clocks=rows,source_jump_press=str(fraction),
                clip_and_blend_inputs_derived=True,source_fraction_native_qualified=False,
                full_payload_generated=False,conversion_qualified=False,frames_saved=0)
    print(dump(out/"early-source-airborne-clock-rules.json",result))
    print(result["holdout_errors"],"matched",holdout["accepted"])


if __name__=="__main__":
    main()
