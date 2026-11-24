"""Continue r19's SSG 08 body through its first west-to-east planted turn."""

import argparse
from math import atan2, degrees, dist, hypot
from pathlib import Path

from .animtask_context_codec_2000943_v1 import decode
from .apply_grounded_fade_cohort_v1 import dump
from .compose_r19_early_ssg08_body_v1 import RIFLE, source_packets
from .compose_r19_ssg08_continuous_turn_v1 import MAX_ADJACENT_VELOCITY_CHANGE, NO_TRANSIENT_LAYERS
from .compose_r19_ssg08_grounded_body_v1 import VERSION, gait_path, interpolate, local_delta, make_recipe
from .current_capture_2000938.destination_dockcase_v1 import pin, require
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .grounded_gait_phase_v1 import direction_id
from .landing_height_blend_v1 import raw_unit
from .numeric_report_io_v1 import document
from .source_aim_values_v1 import source_angles
from .standing_idle_gait_clock_v1 import StandingIdleGaitClock
from .standing_lateral_turn_v1 import PlantTurnBlend, west_to_east_clip
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap
from .validate_standing_idle_gait_v1 import IDLE, idle_grid


FIRST = 3243
PLANT = 3245
LAST = 3318


def motion_grid(grid, before, row, after):
    yaw=row["body"][1]
    incoming=local_delta(before["position"],row["position"],yaw)
    outgoing=local_delta(row["position"],after["position"],yaw)
    require(dist(incoming,outgoing) <= MAX_ADJACENT_VELOCITY_CHANGE,
            "Source displacement exceeds the verified standing grid envelope")
    return grid.weights(interpolate(incoming,outgoing,.5)),incoming


def rifle_weights(weights):
    return {name+"_rifle":value for name,value in weights.items()}


def main(argv=None):
    cli=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ("parent","plant-proof","commands","out"):
        cli.add_argument("--"+name,type=Path,required=True)
    args=cli.parse_args(argv)
    fresh_directory(args.out)
    parent_ref,parent=document(args.parent)
    proof_ref,proof=document(args.plant_proof)
    command_ref,commands=document(args.commands)
    idle_ref,idle=document(proof["idle"]["path"])
    scan_ref,scan=document(idle["graph"]["path"])
    source=parent["source"]
    require(source==commands["source"]==pin_demo(source["path"])
            and pin(commands["exporter"]["path"])==commands["exporter"] and idle_ref==proof["idle"]
            and scan_ref==idle["graph"] and parent["supported_labels"][-1]==FIRST-1,
            "Exact source, standing turn predecessor, and stock rules required")
    rows_by_label={r["label"]:r for r in commands["rows"]}
    require(list(rows_by_label)==list(range(FIRST-1,3359)) and
            [rows_by_label[t]["movement"] for t in range(FIRST-1,PLANT+1)] ==
            [[None,1.0],[None,None],[None,None],[None,-1.0]] and
            rows_by_label[LAST]["movement"]==[None,1.0] and rows_by_label[LAST+1]["movement"]==[None,.25]
            and all(any(rows_by_label[t]["movement"]) for t in range(PLANT,LAST+1)),
            "Expected a two-tick input cancellation, then the first exclusive right command and later reversal")
    parameters=proof["parameters"]
    layer=PlantTurnBlend(**parameters["timing"])
    return_tick=PLANT+layer.return_age
    require(rows_by_label[return_tick]["movement"]==[1.0,-1.0],"The first return must have diagonal intent")
    grid,speed,target=idle_grid(scan)
    center=StandingIdleGaitClock(IDLE,idle["idle_asset"]["seconds"],speed,target,initialized=True)
    durations={label:clip["seconds"] for label,clip in idle["clips"].items()}
    mapping_ref,mapping_data=document(DEFAULT_PROFILE)
    mapping=ResourceIndexMap(mapping_data)
    context=dict(mapping.context(VERSION),recipe_version=VERSION)
    records=list(parent["rows"])
    previous=records[-1]
    previous_weights=previous["weights"]
    current_phase=previous["gait_phase"]/65535
    slots={row["topology"]:row["active_slot"] for row in records}
    used_cache=set()
    for row in records:
        earlier=decode(bytes.fromhex(row["topology"]),bytes.fromhex(row["payload_zero_tail"]),context)["payload"]
        used_cache.update(field["raw"] for field in earlier["fields"] if ".cached_pose.cache_id" in field["name"])
    cache_id=next(i for i in range(1,64) if i not in used_cache)
    require(earlier["fields"][0]["raw"]==previous["server_tick"],"Exact handoff header required")
    aim=[(f["name"].split(".",1)[1],f["raw"],f["width"]) for f in earlier["fields"] if ".aim." in f["name"]]
    require(len(aim)==14 and any("idle" in row.get("weights",{}) for row in records),
            "Previous rifle state needs exact aim layout and initialized idle evidence")

    args.out.mkdir()
    observed=source_packets(source,range(FIRST-1,LAST+2),args.out)
    plant_clip=None
    choice=None
    source_seed=None
    for label in range(FIRST,LAST+1):
        before,row,after=(observed[t] for t in (label-1,label,label+1))
        require(row["clock"]==before["clock"]+1==after["clock"]-1
                and row["held"]==RIFLE and row["ground"] and row["duck"]==0,
                "Source left an uninterrupted standing rifle lifetime")
        age=label-PLANT
        turn=None
        if label==PLANT:
            prior_speed=hypot(*grid.point(previous_weights))
            plant_clip=west_to_east_clip(prior_speed,current_phase,rifle_weights(previous_weights),
                                        parameters["foot_events"],**parameters["speeds"])
            choice=dict(speed=prior_speed,phase=raw_unit(current_phase,65535),clip=plant_clip,label=label)
        if age>=0:
            turn=layer.at(age,parameters["durations"][plant_clip])
            turn.update(resource=gait_path(plant_clip.removesuffix("_rifle"),"rifle"),cache_id=cache_id)
            if turn["plant_clock"] is None:
                turn=None
        if age<0 or label>=return_tick or label==PLANT:
            weights,incoming=motion_grid(grid,before,row,after)
        elif turn["entry_weight"] is not None:
            weights=previous_weights
        else:
            weights={}
        if label==return_tick:
            direction=direction_id(degrees(atan2(incoming[1],incoming[0])))
            current_phase=parameters["incoming_seeds"][direction]
            source_seed=dict(label=label,direction=direction,phase=raw_unit(current_phase,65535))
            center.initialized=False
        elif weights:
            current_phase=center.advance(current_phase,rifle_weights(previous_weights),durations)
        previous_weights=weights
        at=raw_unit(current_phase,65535)
        angles=source_angles(row["eye"],row["body"])
        supplied={"aim.member74.raw16":angles["member74_raw16"],"aim.member78.raw16":angles["member78_raw16"]}
        top,payload=make_recipe(mapping,context,row["clock"],"rifle",weights,at,NO_TRANSIENT_LAYERS,
                                tuple((supplied.get(name,value),width) for name,value,width in aim),lateral_turn=turn)
        slot=slots.setdefault(top,len(slots)%16)
        records.append(dict(label=label,server_tick=row["clock"],active_slot=slot,topology=top,payload=payload,
                            payload_zero_tail=payload,recipe_version=VERSION,graph_iteration=1,context_iteration=3,
                            active_weapon=RIFLE,packet_role="ordinary",gait_phase=at if weights else None,
                            weights=weights,turn=turn))
    print(dump(args.out/"generated-source-body.json",dict(
        schema="r19-source-ssg08-reversal-trial.v1",producer=pin(__file__),parent=parent_ref,plant_proof=proof_ref,
        commands=command_ref,mapping=mapping_ref,source=source,actor=parent["actor"],
        supported_labels=[row["label"] for row in records],rows=records,plant=choice,return_gait=source_seed,
        trial_stop=LAST+1,plant_entry_assumes_first_exclusive_input=True,
        projected_motion_approximate=True,aim_scalar_carried_from_parent=True,conversion_qualified=False,
    )))


if __name__=="__main__":
    main()
