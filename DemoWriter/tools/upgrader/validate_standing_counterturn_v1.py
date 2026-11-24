"""Verify the same-cache continuation of an interrupted standing plant."""

import argparse
from collections import Counter
from math import hypot
from pathlib import Path

from .animtask_context_codec_2000943_v1 import DEPENDENCIES, Reader
from .apply_grounded_fade_cohort_v1 import dump
from .current_capture_2000938.destination_dockcase_v1 import pin, require
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .numeric_report_io_v1 import document
from .standing_lateral_turn_v1 import PlantTurnBlend, lateral_turn_clip
from .validate_standing_idle_gait_v1 import IDLE, compatible, idle_grid, tree
from .validate_standing_lateral_turn_v1 import clip_metadata


def cache_tasks(row):
    topology = Reader(bytes.fromhex(row["topology"]))
    width = topology.take("count_bits",4)
    count = topology.take("task_count",width)
    result = []
    for i in range(count):
        kind = topology.take("kind",5)
        deps = tuple(topology.take("dependency",width) for _ in range(DEPENDENCIES[kind]))
        if kind in (0,6):
            result.append((i,kind,deps,row["fields"][f"task{i}.cached_pose.cache_id_raw6"]))
    return result


def verify_trial(trial,grid,durations,west,east,events,limits,timing):
    rows = trial["rows"]
    index = next(index for index,row in enumerate(rows) if any("e2w" in n for _,n,_ in row["played"]))
    old_index = next(index for index,row in enumerate(rows) if any("w2e" in n for _,n,_ in row["played"]))
    old, = [n for _,n,_ in rows[old_index]["played"] if "w2e" in n]
    delay = index-old_index
    previous = tree(rows[index-1],durations)
    require(previous is not None,"Prior synchronized east gait required")
    v = grid.point({n.removesuffix("_rifle"):weight for n,weight in previous[0].items()})
    selected = lateral_turn_clip("e2w",hypot(*v),previous[1]/65535,previous[0],events,**limits)
    summary = Counter()
    cache_id = None
    frozen = None
    require(len(rows[index:index+13]) == 13,"Stock pair must cover its complete second entry")
    for age,row in enumerate(rows[index:index+13]):
        state = timing.at(age,east[selected])
        new_index,actual,clock = next((i,n,clock) for i,n,clock in row["played"] if "e2w" in n)
        require((actual,clock)==(selected,state["plant_clock"]),
                f"Trial {trial['attempt']} second plant selector or clock differs at age {age}, "
                f"expected {selected} and {state['plant_clock']} got {actual} and {clock}")
        summary["plant_ticks"] += 1
        transition = timing.interrupted_exit(delay,age,west[old])
        cache = cache_tasks(row)
        if state["entry_weight"] is not None:
            _,(outgoing,_),weight = next((i,dep,w) for i,k,dep,w in row["blends"] if k==7 and dep[1]==new_index)
            require(weight==state["entry_weight"],"The second plant entry weight differs")
            gait = tree(row,durations)
            require(gait is not None and compatible((gait[1]-previous[1])%65536,previous[2]),
                    "The counter-turn must advance a continuing gait clock")
            frozen = gait[0] if frozen is None else frozen
            require(gait[0]==frozen,"The outgoing counter-turn gait did not freeze its mix")
            previous = gait
            summary["entry_weights"] += 1
        if transition is None:
            require(not cache,"Unexpected cache past the old plant's expiry")
            continue
        (cached_index,kind,deps,unique_id), = cache
        _,_,old_weight = next((i,dep,w) for i,k,dep,w in row["blends"] if i==outgoing and k==7 and dep[0]==cached_index)
        if age==0:
            old_index,row_clip,clock = next((i,n,clock) for i,n,clock in row["played"] if "w2e" in n)
            require((kind,deps,row_clip,clock)==(0,(old_index,),old,transition["plant_clock"])
                    and {i for _,k,_,i in cache_tasks(rows[index-1]) if k==0} == {unique_id},
                    "The overlap must refresh the existing cache with the prior plant")
            cache_id=unique_id
            summary["writes"] += 1
        else:
            require(kind==6 and deps==() and cache_id==unique_id,"Counter-turn used the wrong cache read")
            summary["reads"] += 1
        require(old_weight==transition["weight"],"Interrupted exit must keep its original sine weight")
        summary["cached_weights"] += 1
    return dict(attempt=trial["attempt"],delay=delay,index=rows[index]["label"],old_clip=old,new_clip=selected,
                prior_speed=hypot(*v),prior_phase=previous[1],counts=dict(summary))


def main(argv=None):
    cli=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for item in ("previous","short","west-proof","east-assets","out"):
        cli.add_argument("--"+item,type=Path,required=True)
    args=cli.parse_args(argv)
    fresh_directory(args.out)
    west_ref,west=document(args.west_proof)
    east_ref,east=document(args.east_assets)
    idle_ref,idle=document(west["idle"]["path"])
    grid_ref,grid_data=document(idle["graph"]["path"])
    require(idle_ref==west["idle"] and grid_ref==idle["graph"],"Qualified standing input grid required")
    grid,_,target=idle_grid(grid_data)
    durations={**{n:x["seconds"] for n,x in idle["clips"].items()},IDLE:target}
    east_times,events=clip_metadata(east,("walk_e_rifle","run_e_rifle"))
    params=west["parameters"]
    timing=PlantTurnBlend(**params["timing"])
    refs=[]
    splits={}
    for split,key in (("previous",args.previous),("short",args.short)):
        ref,stock=document(key)
        require(stock["schema"]=="stock-ssg08-ground-stop-tasks.v1"
                and pin(stock["producer"]["path"])==stock["producer"]
                and pin_demo(stock["demo"]["path"])==stock["demo"],"Exact counter-turn stock report required")
        rows=[verify_trial(trial,grid,durations,params["durations"],east_times,events,params["speeds"],timing)
              for trial in stock["trials"]]
        splits[split]=dict(stock=ref,trials=rows,delays=dict(Counter(row["delay"] for row in rows)),
                          counts=dict(sum((Counter(row["counts"]) for row in rows),Counter())))
        refs.append(stock["demo"])
    require(refs[0]!=refs[1] and splits["short"]["delays"].get(22,0)>=3,"Independent exact 22-tick support required")
    args.out.mkdir()
    print(dump(args.out/"standing-counterturn-proof.json",dict(
        schema="standing-counterturn-proof.v1",producer=pin(__file__),west=west_ref,east_assets=east_ref,
        splits=splits,east_times=east_times,east_foot_events=events,conversion_qualified=False,
    )))
    print({split:(row["delays"],row["counts"]) for split,row in splits.items()})


if __name__=="__main__":
    main()
