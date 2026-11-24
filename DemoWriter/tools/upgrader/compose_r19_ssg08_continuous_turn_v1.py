"""Continue r19's standing SSG 08 turn through the idle vertex of the Move grid."""

import argparse
from math import dist
from pathlib import Path
from statistics import median

from .animtask_context_codec_2000943_v1 import decode
from .apply_grounded_fade_cohort_v1 import dump
from .compose_r19_early_ssg08_body_v1 import RIFLE, source_packets
from .compose_r19_ssg08_grounded_body_v1 import VERSION, interpolate, local_delta, make_recipe, stock_xy
from .current_capture_2000938.destination_dockcase_v1 import pin, require
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .landing_height_blend_v1 import raw_unit
from .numeric_report_io_v1 import document
from .source_aim_values_v1 import source_angles
from .standing_idle_gait_clock_v1 import StandingIdleGaitClock
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap
from .validate_standing_idle_gait_v1 import IDLE, idle_grid, tree

FIRST = 3218
LAST = 3242
MAX_ADJACENT_VELOCITY_CHANGE = 35
MAX_CONTROL_ERROR = 4.5
NO_TRANSIENT_LAYERS = dict(plant=None,draw_clock=None,knife_additive_clock=None,rifle_additive_clock=None,
                           rifle_additive_weight=None)


def control_check(control, grid, durations):
    errors = []
    refused = []
    center = 0
    for trial in control["trials"]:
        count = 0
        for row,following in zip(trial["rows"],trial["rows"][1:]):
            if not 1 <= row["age"] <= 24:
                continue
            actual = tree(row,durations)
            require(actual is not None, "Stock moving steer left the standing gait state")
            before = stock_xy(row,row["body_yaw"])
            after = stock_xy(following,row["body_yaw"])
            if dist(before,after) > MAX_ADJACENT_VELOCITY_CHANGE:
                refused.append(dict(attempt=trial["attempt"],label=row["label"],change=dist(before,after)))
                continue
            centered = grid.point(grid.weights(interpolate(before,after,.5)))
            weights = {name.removesuffix("_rifle"):weight for name,weight in actual[0].items()}
            errors.append(dist(centered,grid.point(weights)))
            center += int("idle" in weights)
            count += 1
        require(count >= 18,"Expected at least 18 smooth standing turn pairs in each stock run")
    require(errors and max(errors) <= MAX_CONTROL_ERROR and center > 0,
            "Centered motion did not predict the standing turn and idle mix on stock")
    return dict(pairs=len(errors),center_visits=center,p50_velocity_error=median(errors),
                max_velocity_error=max(errors),refused=refused)


def main(argv=None):
    cli=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ("parent","idle-proof","commands","stock-turn","out"):
        cli.add_argument("--"+name,type=Path,required=True)
    args=cli.parse_args(argv)
    fresh_directory(args.out)
    parent_ref,parent=document(args.parent)
    idle_ref,proof=document(args.idle_proof)
    command_ref,commands=document(args.commands)
    stock_ref,stock=document(args.stock_turn)
    graph_ref,scan=document(proof["graph"]["path"])
    source=parent["source"]
    require(source == commands["source"] == pin_demo(source["path"])
            and pin(commands["exporter"]["path"]) == commands["exporter"]
            and pin_demo(stock["demo"]["path"]) == stock["demo"]
            and graph_ref == proof["graph"] and parent["supported_labels"][-1] == FIRST-1
            and commands["summary"] == dict(missing_ticks=[],duplicate_ticks=[],
                unbased_commands_before_or_within_window=0,decode_failures_before_or_within_window=0,
                selected_command_count=51,pawn_handle=13877391),
            "Exact parent, independent stock and complete original source commands required")
    command={row["label"]:row["movement"] for row in commands["rows"]}
    require(command[3221] == [1.0,1.0] and command[3227] == [None,1.0]
            and command[LAST] == [None,1.0] and command[LAST+1] == [None,None]
            and all(any(command[label]) for label in range(FIRST,LAST+1)),
            "The reviewed source move-to-stop boundary changed")
    grid,speed,target=idle_grid(scan)
    idle=StandingIdleGaitClock(IDLE,proof["idle_asset"]["seconds"],speed,target)
    require(idle.cold_seconds == proof["cold_seconds"] and target == proof["target_seconds"],
            "Checked installed idle timing differs")
    durations={name:clip["seconds"] for name,clip in proof["clips"].items()}
    control = control_check(stock,grid,{**durations,IDLE:target})
    map_ref,data=document(DEFAULT_PROFILE)
    mapping=ResourceIndexMap(data)
    context=dict(mapping.context(VERSION),recipe_version=VERSION)
    rows=list(parent["rows"])
    prior=rows[-1]
    phases=prior["gait_phase"]/65535
    weights={name+"_rifle":value for name,value in prior["weights"].items()}
    require(IDLE not in weights and not any("idle" in row.get("weights",{}) for row in rows),
            "This continuation starts before the first evaluated idle vertex")
    decoded=decode(bytes.fromhex(prior["topology"]),bytes.fromhex(prior["payload_zero_tail"]),context)["payload"]
    aim=[(field["name"].split(".",1)[1],field["raw"],field["width"]) for field in decoded["fields"] if ".aim." in field["name"]]
    require(len(aim) == 14, "Expected the installed AimCS field layout")
    slots={row["topology"]:row["active_slot"] for row in rows}
    args.out.mkdir()
    observed=source_packets(source,range(FIRST-1,LAST+2),args.out)
    require(observed[FIRST-1]["clock"] == prior["server_tick"], "Exact source Move phase handoff required")
    for label in range(FIRST,LAST+1):
        previous,cur,following = (observed[t] for t in (label-1,label,label+1))
        require(previous["clock"]+1 == cur["clock"] == following["clock"]-1 and cur["held"] == RIFLE
                and cur["ground"] and cur["duck"] == 0,"Original source leaves the standing move branch")
        yaw=cur["body"][1]
        earlier=local_delta(previous["position"],cur["position"],yaw)
        later=local_delta(cur["position"],following["position"],yaw)
        require(dist(earlier,later) <= MAX_ADJACENT_VELOCITY_CHANGE,"Original displacement leaves verified steer limit")
        blend=grid.weights(interpolate(earlier,later,.5))
        phases=idle.advance(phases,weights,durations)
        weights={name+"_rifle":value for name,value in blend.items()}
        angles=source_angles(cur["eye"],cur["body"])
        supplied={"aim.member74.raw16":angles["member74_raw16"],"aim.member78.raw16":angles["member78_raw16"]}
        at=raw_unit(phases,65535)
        topology, payload=make_recipe(mapping,context,cur["clock"],"rifle",blend,at,NO_TRANSIENT_LAYERS,
            tuple((supplied.get(name,value),width) for name,value,width in aim))
        slot=slots.setdefault(topology,len(slots)%16)
        rows.append(dict(label=label,server_tick=cur["clock"],active_slot=slot,topology=topology,payload=payload,
                         payload_zero_tail=payload,recipe_version=VERSION,graph_iteration=1,context_iteration=3,
                         active_weapon=RIFLE,packet_role="ordinary",gait_phase=at,weights=blend))
    print(dump(args.out/"generated-source-body.json",dict(
        schema="r19-source-ssg08-continuous-turn-trial.v1",producer=pin(__file__),parent=parent_ref,
        commands=command_ref,stock_turn=stock_ref,stock_comparison=control,idle_proof=idle_ref,
        mapping=map_ref,source=source,actor=parent["actor"],supported_labels=[row["label"] for row in rows],
        rows=rows,trial_stop=LAST+1,opaque_suffix_zero=True,
        phase_seed_quantized=True,aim_scalar_carried_from_parent=True,conversion_qualified=False,
    )))


if __name__=="__main__":
    main()
