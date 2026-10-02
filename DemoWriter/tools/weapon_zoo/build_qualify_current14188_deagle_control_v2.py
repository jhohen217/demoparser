"""Create-new offline qualifier replacing only the tick-one roster premise."""
import hashlib
from pathlib import Path
HERE=Path(__file__).resolve().parent
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest().upper()
def main():
    old=HERE/'qualify_current14188_deagle_control.py'
    assert sha(old)=='DDC56097F3FF668116860E6AF9B9F8E096F351EC8E4B96617010FDB06634C38C'
    t=old.read_text();start=t.index('    # Exact actor roster/name is resolved');end=t.index('    ticks = [int(r["tick"]) for r in selected]',start)
    t=t[:start]+'''    # A newly given control weapon can first become active after tick one.
    # Resolve exact controller reciprocals at the three actual control ticks.
    def roster_read(entity, label, last):
        text = command_text(writer, ["fields", str(demo), "--entity", str(entity),
            "--from", "0", "--to", str(last), "--raw"], receipts=exporter_receipts)
        write_new(evidence / f"roster-{label}-{entity}-fields.txt", text)
        return parse_field_writes(text)
    pawn, controller, controller_full, pawn_full, actor_name, selected = resolve_actor_window(
        timeline_rows, args.actor_name, roster_read)
'''+t[end:]
    helper='''def resolve_actor_window(timeline_rows, actor_name, read_fields):
    """Pure roster join; never assumes tick-one equipment or native handles."""
    candidates = sorted({int(r["pawn_entity"]) for r in timeline_rows
                         if r.get("weapon_class") == EXPECTED_DEAGLE_CLASS
                         and int(r.get("subclass_id", "-1")) == EXPECTED_DEAGLE_SUBCLASS})
    require(candidates, "timeline contains no CDEagle control actors")
    matches = []
    for pawn in candidates:
        selected = find_three_tick_run(timeline_rows, pawn)
        ticks = [int(r["tick"]) for r in selected]
        pwrites = read_fields(pawn, "pawn", ticks[-1])
        links = [scalar(state_at(pwrites, "m_hController", t), "U32") for t in ticks]
        require(len(set(links)) == 1 and links[0] not in (0, 0xffffffff),
                "sampled pawn controller generation changes or is invalid")
        controller_full = links[0]
        controller = controller_full & HANDLE_INDEX_MASK
        require(controller > 0, "sampled controller entity index is invalid")
        cwrites = read_fields(controller, "controller", ticks[-1])
        names = [string_value(state_at(cwrites, "m_iszPlayerName", t)) for t in ticks]
        if actor_name not in names:
            continue
        require(names == [actor_name] * 3, "named actor changes inside selected control window")
        ph = [scalar(state_at(cwrites, "m_hPlayerPawn", t), "U32") for t in ticks]
        backlinks = [scalar(state_at(cwrites, "m_hPawn", t), "U32") for t in ticks]
        require(len(set(ph)) == 1 and ph == backlinks and ph[0] not in (0, 0xffffffff)
                and (ph[0] & HANDLE_INDEX_MASK) == pawn,
                "sampled controller does not reciprocally identify exact pawn generation")
        matches.append((pawn, controller, controller_full, ph[0], names[0], selected))
    require(len(matches) == 1, f"expected one exact controller name {actor_name!r}, found {len(matches)}")
    return matches[0]


'''
    t=t.replace('def qualify(args:',helper+'def qualify(args:',1)
    t=t.replace('"status": "recorded_control_qualified_pending_live_playback",','"status": "recorded_control_qualified_pending_live_playback",\n        "roster_admission": "three_actual_active_control_ticks_exact_controller_reciprocals",',1)
    target=HERE/'qualify_current14188_deagle_control_v2.py'
    with target.open('x') as f:f.write(t)
    print(str(target),sha(target))
if __name__=='__main__':main()
