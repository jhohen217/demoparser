"""Compile r19 settled SSG 08 recipes for the source-driven body experiment.

The captured control calibrates a settled shape and gait cadence. Each body
row uses the original player movement, aim and weapon state. The original gait
phase remains unknown. Airborne draw, firing and other shapes are outside the
admitted scope. Zero-tail and opaque-tail variants allow a paired native check.
"""
import argparse
from bisect import bisect_right
from collections import Counter
from itertools import pairwise
from math import atan2, degrees, dist
from pathlib import Path
import csv
import json
import subprocess

from .animtask_context_codec_2000943_v1 import decode, encode_fields
from .apply_bounded_timing_timeline_v1 import retire
from .apply_grounded_fade_cohort_v1 import dump
from .audit_asset_resource_context_v1 import GRAPH, census, graph_resources
from .current_capture_2000938.destination_dockcase_v1 import SCRATCH, pin, require
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .numeric_report_io_v1 import document
from .restore_movement_render_gate_v1 import frame_positions, audit_resident, reviewed_tools
from .source_aim_values_v1 import source_angles
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap

STOCK = SCRATCH/"stock-phoenix-ssg08-diagonal-2000950-v3"
R19 = SCRATCH/"r19-public-agent-models-2000950-v1"
TOPOLOGY = bytes.fromhex("d31010e25406")
RUN = "animation/anims/world/rifle/_default_rifle/run_ne_rifle.vnmclip_c"
IDLE = "animation/anims/world/rifle/rifle_ssg08/idle_ssg08.vnmclip_c"
PHASE = "task0.sample.normalized_time_raw16"
RECOVERY = "task3.aim.member7c.raw8"
DYNAMIC = {"header", PHASE, RECOVERY}
TARGET = 3217
HANDLE = 8323869
VERSION = 65539


def unwrapped_pair(a,b):
    return (b-a)%65536


def calibration(plan, mapping, context, out):
    labels = {(row["label"]):row for group in plan["groups"] if group["first"] in (969,1314,1678) for row in group["rows"]}
    require(len(labels)==126, "Complete stock settled run samples required")
    export=out/"temporary-stock-pose.csv"
    path=Path(plan["demo"]["path"])
    state=census(path.read_bytes(),{974})["as_of"]["974"]["AnimAssetData"]["rows"]
    graph,=[row for row in state if row["key"]==GRAPH]
    require(graph_resources(bytes.fromhex(graph["userdata_hex"]))[0] ==
            [mapping.resource_name(i,VERSION) for i in range(context["resource_count"])],
            "Installed resource index order differs")
    try:
        subprocess.run([str(Toolset().tool("demo-writer")),"pose",str(path),"--entity","421","--from",str(min(labels)),
                        "--to",str(max(labels)),"--output",str(export)],check=True,timeout=120,capture_output=True)
        with export.open(newline="") as stream:
            poses={int(row["tick"]):row for row in csv.DictReader(stream) if int(row["tick"]) in labels}
    finally:
        if export.exists():
            retire(export,out)
    require(poses.keys()==labels.keys(), "Every selected calibration row needs a recipe")
    streams=[]
    for label,row in poses.items():
        raw=bytes(int(row["b"+str(i)]) for i in range(int(row["payload_len"])))
        require(bytes.fromhex(row["topology_hex"])==TOPOLOGY and int(row["active_weapon_handle"])==plan["held"],
                "Settled clip-shape or weapon changed")
        stream=decode(TOPOLOGY,raw,context)["payload"]
        fields={field["name"]:field["raw"] for field in stream["fields"]}
        require(fields["header"]==labels[label]["clock"],"Calibration recipe and motion clocks differ")
        streams.append((label,stream,fields))
    stream=streams[0][1]
    field_layout=[(field["name"],field["offset"],field["width"]) for field in stream["fields"]]
    constant={k:v for k,v in streams[0][2].items() if k not in DYNAMIC}
    for _,body,fields in streams:
        require([(f["name"],f["offset"],f["width"]) for f in body["fields"]]==field_layout
                and (body["byte_count"],body["opaque_tail_bits"])==
                (stream["byte_count"],stream["opaque_tail_bits"])
                and {k:v for k,v in fields.items() if k not in DYNAMIC}==constant,
                "Settle template has varying fields outside the calibrated model")
    require(constant["task0.sample.resource_index"]==mapping.clip_index(RUN,VERSION)
            and constant["task1.sample.resource_index"]==mapping.clip_index(IDLE,VERSION),
            "Exact compiled locomotion and overlay assets required")
    equilibrium=Counter(f[RECOVERY] for _,_,f in streams).most_common(1)[0][0]
    # Fit the cadence on the first run after it reaches ±0.5 units/sec of the
    # source plateau; the other two starts are held out within this recording.
    fit=[]
    phase_by_label={t:f[PHASE] for t,_,f in streams}
    for a,b in pairwise(sorted(labels)):
        if b==a+1 and abs(labels[b]["speed"]-230)<=.5 and abs(labels[a]["speed"]-230)<=.5:
            fit.append((a,b,dist(labels[a]["position"][:2],labels[b]["position"][:2]),unwrapped_pair(phase_by_label[a],phase_by_label[b])))
    train=[x for x in fit if x[0]<999]
    hold=[x for x in fit if x[0]>999]
    require(train and hold,"Both cadence splits required")
    stride=65536*sum(x[2] for x in train)/sum(x[3] for x in train)
    errors=[abs(round(65536*x[2]/stride)-x[3]) for x in hold]
    require(max(errors)<=2,"Distance-based cadence failed held-out stock starts")
    return stream,equilibrium,stride,dict(stocks=len(poses),train=len(train),holdout=len(hold),
        heldout_max_rate_error=max(errors),eq=equilibrium,stride_units=stride,tail_bits=stream["opaque_tail_bits"],
        observed_tail_count=len({body["opaque_tail_raw"] for _,body,_ in streams}),
        observed_reference_tail=hex(stream["opaque_tail_raw"]))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--out', type=Path, required=True)
    out = parser.parse_args(argv).out
    fresh_directory(out)
    source_ref,source=document(R19/"ssg08-original-motion-entry.json")
    plan_ref,plan=document(STOCK/"source-motion-plan.json")
    require(pin_demo(plan["demo"]["path"])==plan["demo"] and pin_demo(source["source"]["path"])==source["source"],
            "Calibration and source must be exact")
    pose_ref,pose_stock=document(STOCK/"native-chase/result.json")
    require(pose_stock["demo"]==plan["demo"] and pose_stock["state"]=="observations_collected" and
            pose_stock["owned_process_closed"], "Current settled calibration must have native chase evidence")
    map_ref,map_data=document(DEFAULT_PROFILE)
    mapping=ResourceIndexMap(map_data)
    context=dict(mapping.context(VERSION),recipe_version=VERSION)
    out.mkdir()
    stream,recovery,stride,evidence=calibration(plan,mapping,context,out)
    phases_ref,phases=document(SCRATCH/"r19-current-first-timing-trace-2000950-v14/143-847.json")
    timing={row["tick"]:row for row in phases["recipes"]}
    timing_labels=sorted(timing)
    ordered={row["label"]:row for row in source["rows"]}
    require(ordered[3084]["held"]!=HANDLE and ordered[3085]["held"]==HANDLE and not ordered[3085]["grounded"],"Airborne equip must remain separate")
    landing=max(t for t,row in ordered.items() if t<TARGET and row["grounded"] and not ordered.get(t-1,{}).get("grounded",True))
    selected=[]
    for t in range(TARGET,landing,-1):
        row=ordered[t]
        last_timing=timing[timing_labels[bisect_right(timing_labels,t)-1]]
        require(any(span["start"]<=t<=span["end"] and span["status"]=="built_pending_native" for span in phases["spans"]),
                "Timing trace gap at the source row")
        if not (row["held"]==HANDLE and row["grounded"] and row["duck"]==0 and row["scoped"] is False
                and 227<=row["speed"]<=233 and -49<=row["local_direction"]<=-42 and abs(row["eye"][0])<=1
                and last_timing["handle"]==HANDLE and last_timing["state"]==50):
            break
        selected.append(t)
    labels=sorted(selected)
    require(set(range(3213,3218))<=set(labels),"Published range must cover the complete native test")
    source_demo=source["source"]
    frame_rows,_=frame_positions(source_demo,set(labels),set(labels))
    actor=tuple(source["actor"])
    cells={(frame_rows[(7,t)],7,t,actor) for t in labels}
    tools=reviewed_tools()
    path_matches=[]
    for line in subprocess.check_output([tools["schema"]["path"],"class-paths","--class","CCSPlayerPawn",
                                       source_demo["path"]],timeout=45).decode().splitlines():
        name,value=line.split("\t")
        if name=="CCSPlayerPawn.CBodyComponentBaseAnimGraph.m_angRotation":
            path_matches.append(tuple(json.loads(value)))
    rotation,=path_matches
    positions=audit_resident(source_demo["path"],tools["resident"],cells,[rotation],out,"source-body-angles")
    rotation_by_label={cell[2]:json.loads(positions[cell,rotation].removeprefix("VecXYZ(").removesuffix(")")) for cell in cells}
    phase=0.0
    output=[]
    for t in range(landing+1,TARGET+1):
        row=ordered[t]
        require(row["held"]==HANDLE and row["grounded"], "A phase seed cannot cross weapon or ground history")
        phase=(phase+65536*row["distance"]/stride)%65536
        if t not in rotation_by_label:
            continue
        aim=source_angles(row["eye"],rotation_by_label[t])
        change={"header":row["clock"],PHASE:round(phase)%65536,RECOVERY:recovery,
                "task3.aim.member74.raw16":aim["member74_raw16"],"task3.aim.member78.raw16":aim["member78_raw16"]}
        draft=dict(stream,fields=[dict(f,raw=change.get(f["name"],f["raw"])) for f in stream["fields"]])
        payload=encode_fields(draft)
        zero_tail=dict(draft,opaque_tail_raw=0)
        cleared=encode_fields(zero_tail)
        require(decode(TOPOLOGY,cleared,context)["payload"]==zero_tail,"Zero-tail isolation failed roundtrip")
        require(decode(TOPOLOGY,payload,context)["payload"]==draft,"Full generated vector failed roundtrip")
        output.append(dict(label=t,server_tick=row["clock"],active_slot=0,topology=TOPOLOGY.hex(),
                           payload=payload.hex(),payload_zero_tail=cleared.hex(),recipe_version=VERSION,graph_iteration=1,context_iteration=3,
                           active_weapon=HANDLE,packet_role="ordinary",phase=change[PHASE],aim=aim))
    result=dict(schema="r19-source-settled-ssg08-body.v1",producer=pin(__file__),source=source_ref,plan=plan_ref,
                pose_stock=pose_ref,resource_map=map_ref,weapon_timing=phases_ref,actor=source["actor"],
                supported_labels=labels,source_airborne_equip=3085,source_landing=landing,
                phase_seed_policy="zero at the observed landing packet; original loop phase remains unknown",
                calibration=evidence,per_tick_donor_payloads_used=False,uninterpreted_tail_has_paired_zero_test=True,rows=output,conversion_qualified=False)
    print(dump(out/"generated-source-body.json",result))
    print("labels",labels,"landing",landing,"cadence",evidence)


if __name__=="__main__":
    main()
