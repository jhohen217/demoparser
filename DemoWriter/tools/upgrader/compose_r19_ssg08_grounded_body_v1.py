"""Compose a bounded r19 standing follow-through from source motion and stock calibration."""

import argparse
from math import cos, dist, radians, sin
from pathlib import Path
from statistics import median

from .animtask_context_codec_2000943_v1 import decode
from .apply_grounded_fade_cohort_v1 import dump
from .compile_crouched_jump_body_v1 import pack
from .compose_r19_early_ssg08_body_v1 import EARLY_STOCK, RIFLE, source_packets
from .compose_r19_ssg08_flight_body_v1 import EQUIP, LANDING
from .current_capture_2000938.destination_dockcase_v1 import SCRATCH, pin, require
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .grounded_gait_phase_v1 import advance_phase
from .landing_height_blend_v1 import raw_unit
from .numeric_report_io_v1 import document
from .source_aim_values_v1 import source_angles
from .standing_gait_velocity_grid_v1 import StandingVelocityGrid
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap
from .validate_grounded_gait_phase_v1 import gait, installed_inputs
from .validate_grounded_landing_followthrough_v1 import RESOURCES
from .weapon_switch_pose_layers_v1 import Blend, Clip, blend_payload


FIRST_GAIT = LANDING + 7
BANK_EDGE = LANDING + 12
LAST = 3217
VERSION = 65539
IDLE = "animation/anims/world/rifle/rifle_ssg08/idle_ssg08.vnmclip_c"
DRAW = "animation/anims/world/rifle/rifle_ssg08/draw_ssg08.vnmclip_c"
SHOOT = "animation/anims/world/rifle/rifle_ssg08/shoot_ssg08.vnmclip_c"
FIT_AGES = (7, 8, 9)
AIM_PREFIX = "aim."


def stock_xy(row, yaw):
    angle = radians(row["world_yaw"]-yaw)
    return row["speed"]*cos(angle), row["speed"]*sin(angle)


def local_delta(previous, end, yaw):
    angle = radians(yaw)
    x, y = (64*(b-a) for a,b in zip(previous[:2], end[:2], strict=True))
    return x*cos(angle)+y*sin(angle), -x*sin(angle)+y*cos(angle)


def interpolate(origin, current, fraction):
    return tuple(a+(b-a)*fraction for a,b in zip(origin, current, strict=True))


def aim_scalar(row):
    sample, = [value for name,value in row["fields"].items() if name.endswith(".aim.member7c.raw8")]
    return sample


def calibration(stock, grids):
    controls = []
    aim_curve = {}
    for control in stock["controls"]:
        selected = []
        for trial in control["trials"]:
            rows = {row["age"]:row for row in trial["rows"]}
            entry = rows[7]
            angle = (entry["world_yaw"]-entry["body_yaw"]+180)%360-180
            if trial["flight"] != 47 or not -26 <= angle <= -22.5:
                continue
            samples = []
            for age in range(7,31):
                row = rows[age]
                observed = gait(row)
                grid = grids[observed["bank"]]
                then = stock_xy(rows[0], row["body_yaw"])
                clipped = grid.point(grid.weights(then))
                following = stock_xy(rows[age+1], row["body_yaw"])
                weights = {name.rsplit("_",1)[0]:value for name,value in observed["weights"].items()}
                position = grid.point(weights)
                samples.append((age, clipped, following, position, grid))
            selected.append(dict(attempt=trial["attempt"], samples=samples, phase=gait(rows[12])["phase"]))
            if not controls:
                for age in range(7,40):
                    value = aim_scalar(rows[age])
                    require(aim_curve.setdefault(age,value) == value, "Training SSG 08 recovery fields differ")
        require(len(selected) >= 2, "Independent near-boundary northeast turning controls required")
        controls.append(selected)
    fractions = {}
    for age in FIT_AGES:
        numerator = denominator = 0.0
        for trial in controls[0]:
            _, contact, following, observed, _ = trial["samples"][age-7]
            direction = tuple(b-a for a,b in zip(contact, following, strict=True))
            numerator += sum(x*(b-a) for x,a,b in zip(direction,contact,observed,strict=True))
            denominator += sum(x*x for x in direction)
        fractions[age] = numerator / denominator
        require(0 < fractions[age] < 1, "Invalid early gait velocity interpolation")
    phase_seed = round(median(trial["phase"] for trial in controls[0]))
    evidence = []
    for split in controls:
        residuals = []
        for trial in split:
            for age, origin, following, actual, grid in trial["samples"]:
                projected = grid.point(grid.weights(interpolate(origin,following,fractions.get(age,1))))
                residuals.append(dist(projected, actual))
        phase_error = max(abs(trial["phase"]-phase_seed) for trial in split)
        require(max(residuals) < 3 and phase_error <= 32, "Bounded turning control did not generalize")
        evidence.append(dict(attempts=[t["attempt"] for t in split], weight_rows=len(residuals),
                             max_velocity_error=max(residuals), max_reset_phase_error=phase_error))
    return fractions, phase_seed, aim_curve, evidence


def gait_path(name, category):
    return f"animation/anims/world/{category}/_default_{category}/{name}_{category}.vnmclip_c"


def make_recipe(mapping, context, clock, bank, weight_by_clip, phase, layers, aim, *,
                lateral_turn=None, shoot_clock=None, switch_layers=None, switch_snap=0):
    """Build sample, blend, AimCS and weapon snap tasks in dependency order."""
    tasks = []

    def add(kind, deps, fields):
        tasks.append((kind,deps,fields))
        return len(tasks)-1

    def sample(clip, at):
        return add(1, (), ((mapping.clip_index(clip, VERSION), context["resource_index_bits"]), (at,16)))

    def blend(kind, left, right, weight, *, upper_mask=False, mask_fades=None):
        if upper_mask:
            mask_fades = ()
        fields = tuple((value, width) for _, value, width in
                       blend_payload(weight, mask_fades, context["mask_index_bits"]))
        return add(kind,(left,right),fields)

    def emit(node, body):
        if node is None:
            return body
        if isinstance(node, Clip):
            return sample(node.resource, node.phase)
        require(isinstance(node, Blend), "Explicit weapon blend or sampler required")
        return blend(node.kind, emit(node.left,body), emit(node.right,body), node.weight,
                     mask_fades=node.mask_fades)

    def standing_gait():
        ordered = sorted(weight_by_clip.items(), key=lambda item: (item[1],item[0]))
        require(1 <= len(ordered) <= 3 and all(name == "idle" or name.startswith(("walk_", "run_"))
                                               for name,_ in ordered),
                "Only standing gait directions participate in this recipe")
        first, total = ordered[0]
        root = sample(gait_path(first, bank), phase)
        # Serial blend weights reconstruct the projected triangle's barycentric weights.
        for name, weight in ordered[1:]:
            root = blend(7, root, sample(gait_path(name, bank), phase), raw_unit(weight/(total+weight),255))
            total += weight
        return root

    if lateral_turn is not None:
        require(layers["plant"] is None and
                (bank == "rifle" or (bank == "knife" and switch_layers is not None)),
                "A standing plant needs an exclusive locomotion branch")
        entry, exit_weight = lateral_turn["entry_weight"], lateral_turn["exit_weight"]
        if entry is not None:
            prior = lateral_turn.get("previous_exit")
            if prior is None:
                moving = standing_gait()
            else:
                cache_bits = ((prior["cache_id"],6),)
                if prior["plant_clock"] is None:
                    cached = add(6,(),cache_bits)
                else:
                    cached = add(0,(sample(prior["resource"],prior["plant_clock"]),),cache_bits)
                moving = blend(7,cached,standing_gait(),prior["weight"])
        body = sample(lateral_turn["resource"],lateral_turn["plant_clock"])
        if entry is not None:
            body = blend(7,moving,body,entry)
        if exit_weight is not None:
            cached = add(0,(body,),((lateral_turn["cache_id"],6),))
            body = blend(7,cached,standing_gait(),exit_weight)
    elif layers["plant"] is not None:
        planted = sample(RESOURCES[layers["plant"]], layers["plant_clock"])
        body = blend(7, planted, standing_gait(), layers["gait_weight"])
    else:
        body = standing_gait()

    if switch_layers is not None:
        require(shoot_clock is None and all(layers[key] is None for key in
                ("draw_clock","knife_additive_clock","rifle_additive_clock")),
                "Explicit switch layers already include carried actions")
        upper = emit(switch_layers,body)
    else:
        upper = blend(8, body, sample(IDLE,0), 255, upper_mask=True)
        knife = layers["knife_additive_clock"]
        rifle = layers["rifle_additive_clock"]
        fade = layers["rifle_additive_weight"]
        if layers["draw_clock"] is not None:
            upper = blend(10, upper, sample(DRAW,layers["draw_clock"]), 255-(fade or 0), upper_mask=True)
        if knife is not None and rifle is not None:
            additive = blend(7, sample(RESOURCES["jump_additive_land"],knife),
                             sample(RESOURCES["jump_additive_land_rifle"],rifle),fade)
        elif knife is not None:
            additive = sample(RESOURCES["jump_additive_land"],knife)
        elif rifle is not None:
            additive = sample(RESOURCES["jump_additive_land_rifle"],rifle)
        else:
            additive = None
        if additive is not None:
            upper = blend(8,upper,additive,255)
        if shoot_clock is not None:
            require(lateral_turn is not None and additive is None and layers["draw_clock"] is None,
                    "The validated SSG 08 shot needs a lateral plant without another action layer")
            upper = blend(8,upper,sample(SHOOT,shoot_clock),255,upper_mask=True)
    attached = add(14,(upper,),aim)
    add(5,(attached,),((1 if switch_layers is None else switch_snap,2),))
    count_bits = len(tasks).bit_length()
    topology = [(count_bits,4),(len(tasks),count_bits)]
    payload = [(clock,32)]
    for kind, deps, values in tasks:
        topology.extend(((kind,5),*((index,count_bits) for index in deps)))
        payload.extend(values)
    top = pack(topology)
    data = pack(payload)
    require(len(data) <= 96, "Generated body recipe exceeds the observed vector width")
    data = data.ljust(96,b"\0")
    checked = decode(top,data,context)
    require([(t["type_id"],tuple(t["dependencies"])) for t in checked["tasks"]] ==
            [(kind,deps) for kind,deps,_ in tasks] and checked["payload"]["opaque_tail_raw"] == 0,
            "Generated standing tree did not round-trip")
    return top.hex(),data.hex()


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("flight","layers","gait-proof","out"):
        cli.add_argument("--"+name, type=Path, required=True)
    args = cli.parse_args(argv)
    fresh_directory(args.out)
    flight_ref, flight = document(args.flight)
    layers_ref, layers = document(args.layers)
    proof_ref, proof = document(args.gait_proof)
    graph_ref, graph = document(proof["graph"]["path"])
    stock_ref, stock = document(proof["stock"]["path"])
    _, angles = document(proof["source"]["path"])
    _, original = document(layers["source"]["path"])
    source = original["source"]
    require(pin_demo(source["path"]) == source == angles["source"] and graph_ref == proof["graph"]
            and stock_ref == proof["stock"] and flight["supported_labels"][-1] == FIRST_GAIT-1,
            "Exact source, stock, and flight continuity inputs required")
    map_ref, data = document(DEFAULT_PROFILE)
    mapping = ResourceIndexMap(data)
    context = dict(mapping.context(VERSION), recipe_version=VERSION)
    grids = {name:StandingVelocityGrid.from_graph({r["index"]:r for r in g["rows"]})
             for name,g in graph["graphs"].items()}
    carry, reset, recovery, limits = calibration(stock,grids)
    names = {clip+"_"+category for category,grid in grids.items() for clip in grid.clips
             if clip.startswith(("walk_","run_"))}
    offsets, clips, assets = installed_inputs(graph,names)
    require(offsets == proof["offsets"] and all(clips[name] == clip for name,clip in proof["clips"].items()),
            "Installed gait clip metadata or offset inputs changed")
    durations = {name:row["seconds"] for name,row in clips.items()}
    previous = flight["rows"][-1]
    tail = decode(bytes.fromhex(previous["topology"]),bytes.fromhex(previous["payload_zero_tail"]),context)["payload"]
    aim_fields = [(field["name"].split(".",1)[1],field["raw"],field["width"])
                  for field in tail["fields"] if ".aim." in field["name"]]
    require(len(aim_fields) == 14, "Expected the current typed AimCS tail")
    args.out.mkdir()
    native = source_packets(source,range(LANDING-1,LAST+2),args.out)
    projection = {row["label"]:row for row in layers["source_rows"]}
    records = list(flight["rows"])
    slots = {row["topology"]:row["active_slot"] for row in records}
    phase = proof["source_entry"]["phase"]
    require(proof["source_entry"]["label"] == FIRST_GAIT, "Expected the source-matched entry")
    previous_weights = None
    for label in range(FIRST_GAIT,LAST+1):
        row = native[label]
        layer = projection[label]
        require(row["clock"] == layer["source_clock"] and row["held"] == RIFLE and row["ground"] and row["duck"] == 0,
                "Original r19 body leaves the supported standing ground scope")
        age = label-LANDING
        bank = "knife" if label < BANK_EDGE else "rifle"
        grid = grids[bank]
        yaw = row["body"][1]
        contact = local_delta(native[LANDING-1]["position"],native[LANDING]["position"],yaw)
        contact = grid.point(grid.weights(contact))
        moving = local_delta(row["position"],native[label+1]["position"],yaw)
        weights = grid.weights(interpolate(contact,moving,carry.get(age,1)))
        if label == BANK_EDGE:
            phase = reset/65535
        elif previous_weights is not None:
            phase = advance_phase(phase,previous_weights,durations)
        previous_weights = {name+"_"+bank:weight for name,weight in weights.items()}
        angle = source_angles(row["eye"],row["body"])
        replaced = {AIM_PREFIX+"member74.raw16":angle["member74_raw16"],
                    AIM_PREFIX+"member78.raw16":angle["member78_raw16"],
                    AIM_PREFIX+"member7c.raw8":recovery.get(age,recovery[39])}
        at = raw_unit(phase,65535)
        top, payload = make_recipe(mapping,context,row["clock"],bank,weights,at,layer["layers"],
                                   tuple((replaced.get(name,value),width) for name,value,width in aim_fields))
        if top not in slots:
            # Topology slots are rewritten by actor_writes whenever their bytes change.
            slots[top] = len(slots) % 16
        records.append(dict(label=label, server_tick=row["clock"], active_slot=slots[top], topology=top,
                            payload=payload, payload_zero_tail=payload, recipe_version=VERSION,
                            graph_iteration=1, context_iteration=3, active_weapon=RIFLE,
                            packet_role="ordinary", gait_phase=at, weights=weights))
    print(dump(args.out/"generated-source-body.json",dict(
        schema="r19-source-ssg08-grounded-body-trial.v1", producer=pin(__file__), flight=flight_ref, layers=layers_ref,
        gait_proof=proof_ref, mapping=map_ref, source=source, actor=flight["actor"], gait_assets=assets,
        supported_labels=[row["label"] for row in records], rows=records, first_gait=FIRST_GAIT, settled_end=LAST,
        training_velocity_fractions=carry, estimated_bank_reset=reset, training_and_holdout=limits,
        unidentified_aim_scalar_uses_stock_curve=True, banks_and_velocity_approximate=True,
        conversion_qualified=False, frames_saved=0,
    )))


if __name__ == "__main__":
    main()
