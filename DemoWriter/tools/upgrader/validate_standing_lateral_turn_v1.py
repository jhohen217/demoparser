"""Validate west-to-east plant selection and clocks on independent recordings."""

import argparse
from collections import Counter
from math import hypot
from pathlib import Path

from .apply_grounded_fade_cohort_v1 import dump
from .current_capture_2000938.destination_dockcase_v1 import GAME, pin, require
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .grounded_gait_phase_v1 import direction_id
from .landing_height_blend_v1 import raw_unit
from .numeric_report_io_v1 import document
from .standing_lateral_turn_v1 import PlantTurnBlend, west_to_east_clip
from .validate_standing_idle_gait_v1 import IDLE, compatible, idle_grid, tree
from .weapon_model_resources_v1 import read_vpk_entry, vpk_entries


def clip_metadata(assets, event_clips=("walk_w_rifle","run_w_rifle")):
    vpk=GAME/"csgo/pak01_dir.vpk"
    entries,start=vpk_entries(vpk.read_bytes())
    durations,events={},{}
    for row in assets["clips"]:
        name=row["name"]
        _,actual=read_vpk_entry(vpk,start,entries[name])
        require(actual == row["source"],"Installed reversal clip changed")
        leaf=Path(name).stem
        durations[leaf]=row["metadata"]["m_flDuration"]
        windows=[(event["m_flStartTime"]["m_flValue"],
                  event["m_flStartTime"]["m_flValue"]+event["m_flDuration"]["m_flValue"])
                 for event in row["metadata"]["m_events"] if event.get("m_ID") == "USE_CROSSLEG"]
        if windows:
            events[leaf]=windows
    require(set(events) == set(event_clips),"Expected the installed lateral gait foot indicators")
    return durations,events


def graph_rules(graph):
    vpk=GAME/"csgo/pak01_dir.vpk"
    index,start=vpk_entries(vpk.read_bytes())
    name="animation/graphs/worldmodel/worldmodel_locomotion.vnmgraph+rifle.vnmgraph_c"
    _,asset=read_vpk_entry(vpk,start,index[name])
    require(asset == graph["asset"] and pin(vpk) == graph["vpk"],"Installed reversal graph differs")
    nodes={int(i):row["definition"] for i,row in graph["nodes"].items()}
    slow=nodes[18]
    selector=nodes[46]
    require(slow["m_nInputValueNodeIdx"] == nodes[20]["m_nInputValueNodeIdx"] == 15
            and selector["m_optionNodeIndices"] == [47,49,53,55,57]
            and nodes[588]["m_blendWeightEasing"] == "Linear"
            and nodes[607]["m_blendWeightEasing"] == "OutSine",
            "Expected installed velocity-band and transition nodes")
    ids=nodes[586]
    offsets=dict(zip(ids["m_IDs"],ids["m_values"],strict=True))
    east=nodes[nodes[607]["m_timeOffsetOverrideNodeIdx"]]["m_flValue"]
    return (dict(slow_min=slow["m_range"]["m_flMin"],fast_min=slow["m_range"]["m_flMax"]),
            PlantTurnBlend(nodes[588]["m_flDuration"],nodes[607]["m_flDuration"],13),dict(NE=offsets["NE"],E=east))


def checked_trial(trial,grid,gait_durations,plant_durations,flags,blend,events,seeds,idle_cold):
    rows=trial["rows"]
    start=next(i for i,row in enumerate(rows) if any("w2e" in name for _,name,_ in row["played"]))
    before=tree(rows[start-1],gait_durations)
    incoming_row=rows[start+blend.return_age]
    incoming=tree(incoming_row,gait_durations)
    entry_direction=direction_id((incoming_row["world_yaw"]-incoming_row["body_yaw"]+180)%360-180)
    require(before is not None and incoming is not None and entry_direction in seeds
            and incoming[1] == raw_unit(seeds[entry_direction],65535),
            "Prior standing gait and admitted E or NE return phase required")
    velocity=grid.point({name.removesuffix("_rifle"):value for name,value in before[0].items()})
    speed=hypot(*velocity)
    selected=west_to_east_clip(speed,before[1]/65535,before[0],events,**flags)
    cache_id=None
    identities=None
    checked=Counter()
    previous=before
    for age,row in enumerate(rows[start:start+26]):
        expected=blend.at(age,plant_durations[selected])
        samples=[(index,name,time) for index,name,time in row["played"] if "w2e" in name]
        if expected["plant_clock"] is None:
            require(age==25 and not samples,"Plant retained after the exit fade")
            continue
        root_index,actual,clock=samples[0]
        require(len(samples) == 1 and actual == selected and clock == expected["plant_clock"],
                f"Stock {trial['attempt']} label {row['label']} expected {selected} and clock {expected['plant_clock']}, "
                f"got {actual} and {clock}")
        checked["plant_samples"]+=1
        gait=tree(row,gait_durations)
        cache=[(int(name.split(".")[0][4:]),value) for name,value in row["fields"].items()
               if ".cached_pose.cache_id_raw6" in name]
        if expected["entry_weight"] is not None:
            weight,=[value for _,kind,(_,right),value in row["blends"] if kind==7 and right==root_index]
            require(weight == expected["entry_weight"] and not cache and gait is not None,
                    "Linear Move-to-plant entry differed")
            if identities is None:
                identities=gait[0]
            require(identities == gait[0] and compatible((gait[1]-previous[1])%65536,previous[2]),
                    "Outgoing locomotion must freeze weights and continue its clock")
            previous=gait
            checked["entry_blends"]+=1
        elif expected["exit_weight"] is not None:
            (cached,ident),=cache
            cache_id=ident if cache_id is None else cache_id
            weight,=[value for _,kind,(left,_),value in row["blends"] if kind==7 and left==cached]
            require(ident == cache_id and weight == expected["exit_weight"] and gait is not None,
                    "Sine plant-to-Move exit or stable cache reference differed")
            if age == blend.return_age:
                previous=tree(row,{**gait_durations,IDLE:idle_cold})
                require(previous is not None and IDLE in previous[0],"Expected a freshly evaluated idle vertex")
            else:
                require(compatible((gait[1]-previous[1])%65536,previous[2]),
                        "Returning locomotion clock does not match the previous synchronized blend")
                previous=gait
            checked["exit_blends"]+=1
        else:
            require(gait is None and not cache,"Only the plant body may remain between fades")
            checked["plant_only"]+=1
    require(checked == dict(plant_samples=25,entry_blends=6,plant_only=7,exit_blends=12),
            "Complete held-out plant duration required")
    return dict(attempt=trial["attempt"],onset=rows[start]["label"],prior_speed=speed,prior_phase=before[1],
                clip=selected,cache_id=cache_id,return_direction=entry_direction,first_gait=incoming[1],checks=dict(checked))


def main(argv=None):
    cli=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for item in ("train","holdout","graph","assets","idle","out"):
        cli.add_argument("--"+item,type=Path,required=True)
    args=cli.parse_args(argv)
    fresh_directory(args.out)
    graph_ref,graph=document(args.graph)
    assets_ref,assets=document(args.assets)
    idle_ref,idle=document(args.idle)
    grid_ref,scan=document(idle["graph"]["path"])
    require(grid_ref==idle["graph"] and scan["graphs"]["rifle"]["asset"] == graph["asset"],
            "The plant and gait must use the same installed graph")
    grid,_,_=idle_grid(scan)
    speeds,blend,seeds=graph_rules(graph)
    durations,events=clip_metadata(assets)
    gait={**{name:row["seconds"] for name,row in idle["clips"].items()},IDLE:idle["target_seconds"]}
    reports=[document(path) for path in (args.train,args.holdout)]
    require(reports[0][1]["demo"] != reports[1][1]["demo"],"Different stock recordings required")
    results={}
    for split,(ref,recording) in zip(("training","holdout"),reports,strict=True):
        require(recording["schema"]=="stock-ssg08-ground-stop-tasks.v1" and
                pin_demo(recording["demo"]["path"])==recording["demo"],"Exact stock reversal task report required")
        checked=[checked_trial(trial,grid,gait,durations,speeds,blend,events,seeds,idle["cold_seconds"])
                 for trial in recording["trials"]]
        results[split]=dict(stock=ref,trials=checked,counts=dict(Counter(trial["clip"] for trial in checked)))
    args.out.mkdir()
    print(dump(args.out/"standing-lateral-turn-proof.json",dict(
        schema="standing-lateral-turn-proof.v1",producer=pin(__file__),graph=graph_ref,assets=assets_ref,idle=idle_ref,
        parameters=dict(speeds=speeds,timing=blend.__dict__,durations=durations,foot_events=events,incoming_seeds=seeds),
        splits=results,exact_source_plant_phase_qualified=False,conversion_qualified=False,
    )))
    print({split:row["counts"] for split,row in results.items()})


if __name__=="__main__":
    main()
