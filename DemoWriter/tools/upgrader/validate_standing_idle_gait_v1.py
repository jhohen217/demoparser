"""Check the standing rifle idle vertex with cold and already-evaluated stock controls."""
import argparse
from dataclasses import replace
from math import dist
from pathlib import Path

from .apply_grounded_fade_cohort_v1 import dump
from .clip_metadata_stream_v1 import export_batch
from .compose_r19_ssg08_grounded_body_v1 import interpolate, stock_xy
from .current_capture_2000938.destination_dockcase_v1 import GAME, SCRATCH, pin, require
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .numeric_report_io_v1 import document
from .standing_gait_velocity_grid_v1 import StandingVelocityGrid
from .standing_idle_gait_clock_v1 import StandingIdleGaitClock, blend_duration_interval
from .validate_grounded_gait_phase_v1 import installed_inputs
from .weapon_model_resources_v1 import read_vpk_entry, vpk_entries

IDLE = "idle_rifle"
IDLE_RESOURCE = "animation/anims/world/rifle/_default_rifle/idle_rifle.vnmclip_c"
MIN_SPEED = 75
MAX_SPEED = 137


def idle_grid(scan):
    graph = scan["graphs"]["rifle"]
    rows = {node["index"]:node for node in graph["rows"]}
    grid = StandingVelocityGrid.from_graph(rows)
    center = rows[rows[236]["definition"]["m_sourceNodeIndices"][0]]["definition"]
    clip = rows[center["m_nChildNodeIdx"]]
    require(grid.coordinates[0] == (0,0) and center["_class"] == "CNmDurationScaleNode::CDefinition"
            and center["m_nInputValueNodeIdx"] == -1 and clip["path"].endswith("/idle_stand")
            and clip["definition"]["_class"] == "CNmClipNode::CDefinition",
            "Expected the installed standing idle duration-scale node")
    return (replace(grid,clips=("idle",*grid.clips[1:])),
            clip["definition"]["m_flSpeedMultiplier"],center["m_flDefaultInputValue"])


def idle_metadata():
    catalog_ref, catalog = document(SCRATCH/"body-clip-event-catalog-2000943-v1/catalog.json")
    vpk = GAME/"csgo/pak01_dir.vpk"
    vpk_ref = pin(vpk)
    entries, start = vpk_entries(vpk.read_bytes())
    raw, asset = read_vpk_entry(vpk,start,entries[IDLE_RESOURCE])
    reader = Path(catalog["exporter"]["path"])
    require(pin(reader) == catalog["exporter"], "Pinned clip metadata reader required")
    row, = export_batch([(IDLE_RESOURCE,raw)],exporter=reader,
                        vrf_library=Path(catalog["libraries"][0]["path"]).parent)
    require(pin(vpk) == vpk_ref and pin(reader) == catalog["exporter"], "Installed idle inputs changed")
    return dict(asset=asset, catalog=catalog_ref, seconds=row["metadata"]["m_flDuration"])


def tree(row, durations):
    """Read one synchronized gait subtree with both weights and duration bounds."""
    nodes = {}
    for index, name, phase in row["played"]:
        if name in durations:
            seconds = durations[name]
            nodes[index] = ({name:1.0},phase,(seconds,seconds))
    for index, kind, (left,right), raw in row["blends"]:
        if kind != 7 or left not in nodes or right not in nodes:
            continue
        a, first, bounds_a = nodes[left]
        b, second, bounds_b = nodes[right]
        require(first == second and not a.keys() & b.keys(), "Expected synchronized standing gait samples")
        weight = raw/255
        nodes[index] = ({**{key:value*(1-weight) for key,value in a.items()},
                         **{key:value*weight for key,value in b.items()}},first,
                        blend_duration_interval(bounds_a,bounds_b,raw))
    if nodes:
        weights, phase, interval = max(nodes.values(),key=lambda node:len(node[0]))
        names = {name for nodeset,_,_ in nodes.values() for name in nodeset}
        if weights.keys() == names and any(name != IDLE for name in weights):
            return weights,phase,interval
    return None


def compatible(step, interval):
    low, high = interval
    # The two 16-bit endpoint readings each round by half a count. The
    # reconstructed difference can add one count across a 65535/65536 wrap.
    return 65535/(64*high)-2 <= step <= 65535/(64*low)+2


def check_trial(trial, grid, durations, idle, *, cold, release=None):
    values = {**durations,IDLE:idle.target_seconds}
    before_scaled = {**values,IDLE:idle.cold_seconds}
    rows = trial["rows"]
    first_center = next(row["label"] for row in rows if
                        (check:=tree(row,values)) is not None and IDLE in check[0])
    if release is not None:
        require(first_center < release, "Expected a documented warm idle sample during the run-up")
    checks = []
    for a,b in zip(rows,rows[1:]):
        if (release is not None and a["label"] < release or not MIN_SPEED <= a["speed"] <= MAX_SPEED
                or a["speed"] <= b["speed"]
                or any(name.startswith(("planted_","breathing")) for row in (a,b) for _,name,_ in row["played"])):
            continue
        mode = "cold" if cold and a["label"] == first_center else "warm"
        observed = tree(a,before_scaled if mode == "cold" else values)
        future = tree(b,values)
        if observed is None or future is None or IDLE not in observed[0]:
            continue
        weights,phase,interval = observed
        step = (future[1]-phase) % 65536
        require(compatible(step,interval), f"Standing idle cadence mismatch at {a['label']}")
        alternative = tree(a,values if mode == "cold" else before_scaled)
        require(not compatible(step,alternative[2]), "Cold and warm duration must be distinguished")
        actual = grid.point({name.removesuffix("_rifle"):weight for name,weight in weights.items()})
        yaw = a["body_yaw"]
        centered = grid.point(grid.weights(interpolate(stock_xy(a,yaw),stock_xy(b,yaw),.5)))
        checks.append(dict(label=a["label"],speed=a["speed"],mode=mode,step=step,
                           center_weight=weights[IDLE],duration_interval=interval,velocity_error=dist(actual,centered)))
    require(checks and any(row["mode"] == "cold" for row in checks) == cold,
            "Observed cadence coverage must match the planned idle history")
    return dict(attempt=trial["attempt"],first_center=first_center,release=release,rows=checks)


def main(argv=None):
    cli=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for key in ("stock","warm","graph","out"):
        cli.add_argument("--"+key,type=Path,required=True)
    args=cli.parse_args(argv)
    fresh_directory(args.out)
    stock_ref,stock=document(args.stock)
    warm_ref,warm=document(args.warm)
    graph_ref,scan=document(args.graph)
    require(stock["schema"] == "stock-ssg08-grounded-task-audit.v1" and len(stock["controls"]) == 2
            and warm["schema"] == "stock-ssg08-ground-stop-tasks.v1" and len(warm["trials"]) == 10
            and pin_demo(warm["demo"]["path"]) == warm["demo"],"Independent walk-and-idle controls required")
    grid,speed,target=idle_grid(scan)
    metadata=idle_metadata()
    idle=StandingIdleGaitClock(IDLE,metadata["seconds"],speed,target)
    names={name+"_rifle" for name in grid.clips[1:]}
    _,walking,assets=installed_inputs(scan,names)
    durations={name:row["seconds"] for name,row in walking.items()}
    summaries={}
    for split,control in zip(("training","holdout"),stock["controls"],strict=True):
        summaries[split]=[check_trial(trial,grid,durations,idle,cold=True) for trial in control["trials"]]
    summaries["already_initialized"]=[check_trial(trial,grid,durations,idle,cold=False,release=trial["release_label"])
                                      for trial in warm["trials"]]
    summary={split:dict(trials=len(trials),cold=sum(row["mode"]=="cold" for t in trials for row in t["rows"]),
                        warm=sum(row["mode"]=="warm" for t in trials for row in t["rows"]),
                        max_velocity_error=max(row["velocity_error"] for t in trials for row in t["rows"]))
             for split,trials in summaries.items()}
    args.out.mkdir()
    print(dump(args.out/"standing-idle-gait-proof.json",dict(
        schema="standing-idle-gait-proof.v1",producer=pin(__file__),stock=stock_ref,warm=warm_ref,
        graph=graph_ref,assets=assets,idle_asset=metadata,speed_multiplier=speed,target_seconds=target,
        cold_seconds=idle.cold_seconds,clips=walking,summary=summary,trials=summaries,
        speed_range=[MIN_SPEED,MAX_SPEED],move_to_stop_qualified=False,conversion_qualified=False,
    )))
    print(summary)


if __name__=="__main__":
    main()
