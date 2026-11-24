"""Verify grounded SSG 08 landing layers against independent stock recordings."""

import argparse
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from .apply_grounded_fade_cohort_v1 import dump
from .clip_metadata_stream_v1 import export_batch
from .current_capture_2000938.destination_dockcase_v1 import GAME, SCRATCH, opened, pin, require
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .grounded_landing_followthrough_v1 import grounded_landing
from .numeric_report_io_v1 import document
from .weapon_model_resources_v1 import read_vpk_entry, vpk_entries


RESOURCES = {
    "planted_start_n": "animation/anims/world/knife/_default_knife/planted_start_n.vnmclip_c",
    "planted_start_n_rifle": "animation/anims/world/rifle/_default_rifle/planted_start_n_rifle.vnmclip_c",
    "jump_additive_land": "animation/anims/world/shared/jump_additive_land.vnmclip_c",
    "jump_additive_land_rifle": "animation/anims/world/shared/jump_additive_land_rifle.vnmclip_c",
}


def installed_clips():
    catalog_ref, catalog = document(SCRATCH / "body-clip-event-catalog-2000943-v1/catalog.json")
    exporter = Path(catalog["exporter"]["path"])
    library = Path(catalog["libraries"][0]["path"]).parent
    require(pin(exporter) == catalog["exporter"] and all(
        opened(library / Path(ref["path"]).name, roots=(library,))[0] == ref for ref in catalog["libraries"]
    ), "Pinned installed-clip metadata reader required")
    vpk = GAME / "csgo/pak01_dir.vpk"
    vpk_ref = pin(vpk)
    entries, start = vpk_entries(vpk.read_bytes())
    names = list(RESOURCES)
    installed = [read_vpk_entry(vpk, start, entries[RESOURCES[name]]) for name in names]
    rows = export_batch([(RESOURCES[name], raw) for name, (raw, _) in zip(names, installed, strict=True)],
                        exporter=exporter, vrf_library=library)
    require(pin(vpk) == vpk_ref and pin(exporter) == catalog["exporter"] and all(
        opened(library / Path(ref["path"]).name, roots=(library,))[0] == ref for ref in catalog["libraries"]
    ),
            "Installed resource directory or metadata tools changed")
    return dict(vpk=vpk_ref, metadata_catalog=catalog_ref, clips={
        name: dict(proof=proof, duration=row["metadata"]["m_flDuration"])
        for name, row, (_, proof) in zip(names, rows, installed, strict=True)
    })


def predict(age, draw_age, clips):
    contact = "planted_start_n_rifle" if draw_age - age >= 58 else "planted_start_n"
    return grounded_landing(age, draw_age, plant_duration=clips[contact]["duration"],
                            knife_duration=clips["jump_additive_land"]["duration"],
                            rifle_duration=clips["jump_additive_land_rifle"]["duration"])


def check_row(row, prediction):
    by_name = {name: (index, clock) for index, name, clock in row["played"]}
    clocks = {
        "planted_start_n": prediction.plant_clock if prediction.plant == "planted_start_n" else None,
        "planted_start_n_rifle": prediction.plant_clock if prediction.plant == "planted_start_n_rifle" else None,
        "draw_ssg08": prediction.draw_clock,
        "jump_additive_land": prediction.knife_additive_clock,
        "jump_additive_land_rifle": prediction.rifle_additive_clock,
    }
    for name, clock in clocks.items():
        require(by_name.get(name, (None, None))[1] == clock,
                f"Stock label {row['label']} has unexpected {name} presence or clock: "
                f"{by_name.get(name)} vs {clock}")

    if prediction.gait_weight is not None and prediction.gait_weight != 0:
        plant_index, _ = by_name[prediction.plant]
        weight, = [value for _, kind, (left, _), value in row["blends"] if kind == 7 and left == plant_index]
        require(weight == prediction.gait_weight, f"Stock label {row['label']} has unexpected plant exit weight")
    if prediction.rifle_additive_weight is not None:
        outgoing, _ = by_name["jump_additive_land"]
        incoming, _ = by_name["jump_additive_land_rifle"]
        weight, = [value for _, kind, deps, value in row["blends"] if kind == 7 and deps == [outgoing, incoming]]
        require(weight == prediction.rifle_additive_weight,
                f"Stock label {row['label']} has unexpected rifle additive weight")
    return Counter(
        presence=len(clocks),
        clocks=sum(value is not None for value in clocks.values()),
        plant_exit=int(bool(prediction.gait_weight)),
        additive_fade=int(prediction.rifle_additive_weight is not None),
    )


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("stock", "source", "out"):
        cli.add_argument(f"--{name}", type=Path, required=True)
    args = cli.parse_args(argv)
    fresh_directory(args.out)
    stock_ref, stock = document(args.stock)
    source_ref, source = document(args.source)
    require(stock["schema"] == "stock-ssg08-grounded-task-audit.v1" and len(stock["controls"]) == 2
            and pin(stock["producer"]["path"]) == stock["producer"],
            "Stock task audits from two independent recordings required")
    require(source["actor"] == [143, 41, 847] and pin_demo(source["source"]["path"]) == source["source"],
            "Exact r19 source pawn required")
    assets = installed_clips()
    clips = assets["clips"]
    demos = []
    splits = {}
    for split, control in zip(("training", "holdout"), stock["controls"], strict=True):
        ref, report = document(control["control"]["path"])
        require(ref == control["control"] and pin_demo(report["demo"]["path"]) == report["demo"],
                "Stock audit no longer binds its original recording")
        demos.append(report["demo"])
        summary = Counter()
        for trial in control["trials"]:
            for row in trial["rows"]:
                if row["age"] < 0:
                    continue
                summary.update(check_row(row, predict(row["age"], row["draw_age"], clips)))
        require(all(summary[key] for key in ("clocks", "plant_exit", "additive_fade")),
                "Both splits must observe the relevant plant and additive overlaps")
        splits[split] = dict(counts=dict(summary), flights=[trial["flight"] for trial in control["trials"]])
    require(demos[0] != demos[1] and set(splits["holdout"]["flights"]) == {39, 47, 59},
            "Independent short, matched and long flight holdouts required")
    scope = {row["label"]: row for row in source["rows"]}
    equip, contact, last = 3085, 3130, 3217
    require(scope[equip-1]["held"] != scope[equip]["held"] and not scope[equip]["grounded"]
            and not scope[contact-1]["grounded"], "Original in-flight draw and landing required")
    rows = []
    for label in range(contact, last+1):
        row = scope[label]
        require(row["grounded"] and row["duck"] == 0 and row["scoped"] is False and
                row["held"] == scope[equip]["held"], "Original standing SSG 08 follow-through changed")
        rows.append(dict(label=label, source_clock=row["clock"], speed=row["speed"],
                         direction=row["local_direction"],
                         layers=asdict(predict(label-contact, label-equip+1, clips))))
    args.out.mkdir()
    print(dump(args.out / "grounded-layer-proof.json", dict(
        schema="ssg08-grounded-landing-layer-proof.v1", producer=pin(__file__), stock=stock_ref,
        source=source_ref, assets=assets, stock_validation=splits, source_rows=rows,
        native_gait_phase_qualified=False, conversion_qualified=False,
    )))
    print(splits)


if __name__ == "__main__":
    main()
