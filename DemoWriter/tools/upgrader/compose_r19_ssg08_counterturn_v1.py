"""Build r19's next two grounded turns up to its first SSG 08 shot."""

import argparse
from math import atan2, degrees, dist, hypot
from pathlib import Path

from .animtask_context_codec_2000943_v1 import decode
from .apply_grounded_fade_cohort_v1 import dump
from .compose_r19_early_ssg08_body_v1 import RIFLE, source_packets
from .compose_r19_ssg08_continuous_turn_v1 import MAX_ADJACENT_VELOCITY_CHANGE, NO_TRANSIENT_LAYERS
from .compose_r19_ssg08_grounded_body_v1 import VERSION, gait_path, interpolate, local_delta, make_recipe
from .compose_r19_ssg08_reversal_v1 import rifle_weights
from .current_capture_2000938.destination_dockcase_v1 import pin, require
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows
from .grounded_gait_phase_v1 import direction_id
from .landing_height_blend_v1 import raw_unit
from .numeric_report_io_v1 import document
from .source_aim_values_v1 import source_angles
from .standing_idle_gait_clock_v1 import StandingIdleGaitClock
from .standing_lateral_turn_v1 import PlantTurnBlend, lateral_turn_clip
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap
from .validate_standing_idle_gait_v1 import IDLE, idle_grid


FIRST = 3319
PLANT = 3320
COUNTER = 3342
LAST = 3352


def active_side(label):
    if PLANT <= label < COUNTER:
        return "w2e",PLANT
    if label >= COUNTER:
        return "e2w",COUNTER
    return None,None


def read_motion(grid,before,row,after,limit):
    yaw = row["body"][1]
    incoming = local_delta(before["position"],row["position"],yaw)
    next_interval = local_delta(row["position"],after["position"],yaw)
    change = dist(incoming,next_interval)
    require(change <= limit,f"Source turn displacement changes by {change}, above {limit}")
    return grid.weights(interpolate(incoming,next_interval,.5)),incoming,change


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for item in ("parent","proof","commands","out"):
        cli.add_argument("--"+item,type=Path,required=True)
    args = cli.parse_args(argv)
    fresh_directory(args.out)
    parent_ref,parent = document(args.parent)
    proof_ref,proof = document(args.proof)
    west_ref,west = document(proof["west"]["path"])
    idle_ref,idle = document(west["idle"]["path"])
    scan_ref,scan = document(idle["graph"]["path"])
    command_ref,commands = document(args.commands)
    source = parent["source"]
    require(source==commands["source"]==pin_demo(source["path"])
            and pin(commands["exporter"]["path"])==commands["exporter"]
            and west_ref==proof["west"] and idle_ref==west["idle"] and scan_ref==idle["graph"]
            and parent["supported_labels"][-1]==FIRST-1 and proof["splits"]["short"]["delays"]["22"]>=3,
            "Exact source, predecessor and independently measured counter-turn required")
    by_label = {row["label"]:row["movement"] for row in commands["rows"]}
    require(by_label[FIRST-1]==[None,1.0] and by_label[FIRST]==[None,.25] and by_label[PLANT]==[None,-.75]
            and by_label[COUNTER]==[None,1.0] and all(by_label[t]==[None,-1.0] for t in range(PLANT+1,COUNTER))
            and all(by_label[t]==[None,1.0] for t in range(COUNTER+1,3351)),
            "Original direct lateral counter-turn commands differ")
    fire, = [event for event in event_rows(Path(source["path"]))
             if event["tick"]==LAST+1 and event["name"]=="weapon_fire"
             and event["keys"]["weapon"]=="weapon_ssg08" and event["keys"]["userid"]==8]
    params = west["parameters"]
    timing = PlantTurnBlend(**params["timing"])
    return_tick = PLANT + timing.return_age
    delay = COUNTER-PLANT
    selected = {}
    recorded = list(parent["rows"])
    last = recorded[-1]
    source_phase = last["gait_phase"]/65535
    previous_weights = last["weights"]
    mapping_ref,mapping_data = document(DEFAULT_PROFILE)
    mapping = ResourceIndexMap(mapping_data)
    context = dict(mapping.context(VERSION),recipe_version=VERSION)
    slots = {row["topology"]:row["active_slot"] for row in recorded}
    decoded = decode(bytes.fromhex(last["topology"]),bytes.fromhex(last["payload_zero_tail"]),context)
    aim = [(f["name"].split(".",1)[1],f["raw"],f["width"])
           for f in decoded["payload"]["fields"] if ".aim." in f["name"]]
    require(len(aim)==14,"Exact AimCS task layout required")
    used = {row["turn"]["cache_id"] for row in recorded if row.get("turn")}
    available = (index for index in range(1,64) if index not in used)
    caches = {"w2e":next(available),"e2w":next(available)}
    grid,multiplier,target = idle_grid(scan)
    center = StandingIdleGaitClock(IDLE,idle["idle_asset"]["seconds"],multiplier,target,initialized=True)
    durations = {k:v["seconds"] for k,v in idle["clips"].items()}
    times = {"w2e":params["durations"],"e2w":proof["east_times"]}
    events = {"w2e":params["foot_events"],"e2w":proof["east_foot_events"]}
    args.out.mkdir()
    observed = source_packets(source,range(FIRST-1,LAST+2),args.out)
    for label in range(FIRST,LAST+1):
        before,row,after = (observed[t] for t in (label-1,label,label+1))
        require(row["clock"]==before["clock"]+1==after["clock"]-1 and row["held"]==RIFLE
                and row["ground"] and row["duck"]==0,"Standing original SSG 08 lifetime changed")
        side,start = active_side(label)
        turn = None
        change = None
        if label in (PLANT,COUNTER):
            prior_speed = hypot(*grid.point(previous_weights))
            clip = lateral_turn_clip(side,prior_speed,source_phase,rifle_weights(previous_weights),
                                     events[side],**params["speeds"])
            choice = dict(label=label,clip=clip,speed=prior_speed,prior_phase=raw_unit(source_phase,65535))
            selected[side] = choice
        if side is not None:
            clip = selected[side]["clip"]
            age = label-start
            turn = timing.at(age,times[side][clip])
            turn.update(resource=gait_path(clip.removesuffix("_rifle"),"rifle"),cache_id=caches[side])
            if side=="e2w":
                old_clip = selected["w2e"]["clip"]
                prior = timing.interrupted_exit(delay,age,times["w2e"][old_clip])
                if prior is not None:
                    turn["previous_exit"] = dict(prior,resource=gait_path(old_clip.removesuffix("_rifle"),"rifle"),
                                                 cache_id=caches["w2e"])
        if label in (FIRST,PLANT,COUNTER) or return_tick<=label<COUNTER:
            limit = 36 if label==COUNTER-1 else MAX_ADJACENT_VELOCITY_CHANGE
            weights,incoming,change = read_motion(grid,before,row,after,limit)
        elif turn["entry_weight"] is not None:
            weights = previous_weights
        else:
            weights = {}
        if label==return_tick:
            direction = direction_id(degrees(atan2(incoming[1],incoming[0])))
            require(direction=="E","Source return must use admitted cardinal east gait")
            source_phase = params["incoming_seeds"][direction]
            center.initialized = False
        elif weights:
            source_phase = center.advance(source_phase,rifle_weights(previous_weights),durations)
        previous_weights = weights
        phase = raw_unit(source_phase,65535)
        angles = source_angles(row["eye"],row["body"])
        supplied = {"aim.member74.raw16":angles["member74_raw16"],"aim.member78.raw16":angles["member78_raw16"]}
        top,payload = make_recipe(mapping,context,row["clock"],"rifle",weights,phase,NO_TRANSIENT_LAYERS,
                                  tuple((supplied.get(name,value),width) for name,value,width in aim),lateral_turn=turn)
        recorded.append(dict(label=label,server_tick=row["clock"],active_slot=slots.setdefault(top,len(slots)%16),
                             topology=top,payload=payload,payload_zero_tail=payload,
                             recipe_version=VERSION,graph_iteration=1,context_iteration=3,active_weapon=RIFLE,
                             packet_role="ordinary",gait_phase=phase if weights else None,weights=weights,turn=turn,
                             velocity_change=change))
    print(dump(args.out/"generated-source-body.json",dict(
        schema="r19-source-ssg08-counterturn-trial.v1",producer=pin(__file__),parent=parent_ref,proof=proof_ref,
        commands=command_ref,mapping=mapping_ref,source=source,actor=parent["actor"],rows=recorded,
        supported_labels=[row["label"] for row in recorded],selected=selected,fire=fire,
        counter_delay=delay,return_tick=return_tick,trial_stop=LAST+1,
        projected_motion_approximate=True,plant_entry_assumes_first_exclusive_input=True,
        aim_scalar_carried_from_parent=True,conversion_qualified=False,
    )))


if __name__=="__main__":
    main()
