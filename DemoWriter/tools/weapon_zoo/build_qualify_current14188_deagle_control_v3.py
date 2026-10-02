"""Create-new V3: sparse timeline intervals, actual three-tick pose/readback proof."""
import hashlib
from pathlib import Path
HERE=Path(__file__).resolve().parent
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest().upper()
def main():
    p=HERE/'qualify_current14188_deagle_control_v2.py';assert sha(p)=='EFB7D88669E98C62ED7B0E3ACD1BE4C996D1128FF968681A880C413A7BF0E80F'
    t=p.read_text();start=t.index('def find_three_tick_run(');end=t.index('def validate_asset_proof(',start)
    t=t[:start]+'''def find_three_tick_run(rows: list[dict[str, str]], pawn: int) -> list[dict[str, str]]:
    """Request three ticks within a sparse active interval; pose proves existence.

    weapon-timeline emits changes. Returned rows are a requested schedule, not
    fictitious dense CSV observations. Later pose and exact resident reads must
    independently establish all three actual ticks and full active identities.
    """
    grouped = {}
    for row in rows:
        if int(row["pawn_entity"]) != pawn:
            continue
        key = (int(row["handle"]), int(row["weapon_entity"]), row["weapon_class"],
               int(row["subclass_id"]), row.get("item_def_index", ""))
        grouped.setdefault(int(row["tick"]), {})[key] = row
    require(grouped and all(len(values) == 1 for values in grouped.values()),
            "ambiguous same-tick active timeline identities")
    changes = []
    for tick, values in sorted(grouped.items()):
        key, row = next(iter(values.items()))
        if not changes or changes[-1][1] != key:
            changes.append((tick, key, row))
    candidates = []
    for i, (start, key, row) in enumerate(changes):
        next_tick = changes[i+1][0] if i+1 < len(changes) else None
        if key[2] == EXPECTED_DEAGLE_CLASS and key[3] == EXPECTED_DEAGLE_SUBCLASS and (next_tick is None or next_tick > start+2):
            candidates.append([dict(row, tick=str(t), source_change_tick=str(start)) for t in range(start,start+3)])
    require(len(candidates) == 1,
            f"expected one unique sparse CDEagle interval covering three requested ticks, found {len(candidates)}")
    return candidates[0]


'''+t[end:]
    t=t.replace('"roster_admission": "three_actual_active_control_ticks_exact_controller_reciprocals",','"roster_admission": "three_actual_active_control_ticks_exact_controller_reciprocals",\n        "timeline_semantics": "sparse change interval; all three requested ticks independently verified by pose and resident fields",',1)
    target=HERE/'qualify_current14188_deagle_control_v3.py'
    with target.open('x') as f:f.write(t)
    print(str(target),sha(target))
if __name__=='__main__':main()
