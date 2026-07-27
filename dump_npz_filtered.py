import argparse
import json
import sys
from pathlib import Path
import numpy as np

# --- Helpers ---------------------------------------------------------------

WEAPON_ID_TO_NAME = {
    1: "deagle", 4: "glock", 7: "ak47", 9: "awp",
    16: "m4a4", 60: "m4a1_silencer", 61: "usp_silencer",
    # Extend as needed
}

UTIL_TYPE_TO_NAME = {
    1: "flashbang",
    2: "hegrenade",
    3: "smokegrenade",
    4: "molotov",
    5: "decoy",
}

def weapon_name_from_id(wid: int) -> str:
    if wid == 0xFFFF or wid < 0:
        return "UNKNOWN"
    return WEAPON_ID_TO_NAME.get(int(wid), str(int(wid)))

def util_name_from_type(t: int) -> str:
    return UTIL_TYPE_TO_NAME.get(int(t), str(int(t)))

def bit(v, b):
    return 1 if (int(v) >> b) & 1 else 0

def fmt_f(x):
    try:
        if np.isnan(x):
            return "nan"
    except Exception:
        pass
    # keep integers without .0 when safe
    if isinstance(x, (int, np.integer)):
        return str(int(x))
    if isinstance(x, (float, np.floating)) and float(x).is_integer():
        return str(int(x))
    return str(x)

# --- Main ------------------------------------------------------------------

def run(input_npz: Path, output_txt: Path):
    print(f"Processing {input_npz.name}...")
    try:
        z = np.load(input_npz, allow_pickle=False)
    except Exception as e:
        print(f"Error loading NPZ file: {e}")
        return

    out_lines = []

    # Parse meta (optional)
    players = []
    players_by_idx = {}
    players_by_steam = {}

    if "meta" in z:
        try:
            meta = json.loads(bytes(z["meta"]).decode("utf-8"))
        except Exception:
            meta = {}
        # KILL_COLLECTION (optional)
        kc = meta.get("kill_collection") or meta.get("KILL_COLLECTION")
        if kc:
            out_lines.append("[KILL_COLLECTION]")
            # write flat key/values; lists as bracketed semicolon lists
            for k in [
                "collection_type","collection_num","map_name","game_version",
                "killer_index","killer_team","start_tick","end_tick",
                "killer_name","killer_steamid","demo_name","folder",
                "killer_radius","victims_radius","killer_move_distance",
                "victim_team","round_start_tick","round_end_tick","round_freeze_end",
                "round","weapons","weapons_id","kill_ticks","victims_index",
                "weapon_switch_ticks","padding","ticks_tracked","game_start_offset",
                "parsed","hits","misses","hit_rate","util_thrown","util_thrown_ticks","util_land_ticks",
                "weapons_damaged","weapons_damaged_num_hits"
            ]:
                if k in kc:
                    v = kc[k]
                    if isinstance(v, list):
                        v = "[" + ";".join(str(x) for x in v) + "]"
                    out_lines.append(f"{k},{v}")
            out_lines.append("")

        # PLAYERS
        pls = meta.get("players") or []
        if pls:
            out_lines.append("[PLAYERS]")
            out_lines.append("PlayerName,SteamID,KillerIndex,Team")
            for p in pls:
                name = p.get("name","")
                steamid = p.get("steamid","")
                index = p.get("index", -1)
                team = p.get("team","")
                out_lines.append(f"{name},{steamid},{index},{team}")
                players.append({"name": name, "steamid": str(steamid), "index": int(index), "team": team})
                players_by_idx[int(index)] = players[-1]
                players_by_steam[str(steamid)] = players[-1]
            out_lines.append("")

    # WEAPON_FIRE (if present)
    have_wf = all(k in z for k in ["wf_tick","wf_weapon_id","wf_offsets"])
    if have_wf:
        out_lines.append("[WEAPON_FIRE]")
        out_lines.append("tick,impact_tick,weapon,HitPlayers,VictimSteamIDs,Damages,Kills")
        ticks = z["wf_tick"]
        impact = z.get("wf_impact_tick", np.full_like(ticks, -1))
        wid = z["wf_weapon_id"]
        offsets = z["wf_offsets"]
        v_idx = z.get("wf_victim_idx", np.zeros((0,), dtype=np.uint8))
        v_dmg = z.get("wf_damage", np.zeros((0,), dtype=np.uint16))
        v_kill = z.get("wf_kill", np.zeros((0,), dtype=np.uint8))

        for i in range(len(ticks)):
            s, e = int(offsets[i]), int(offsets[i+1])
            weap = weapon_name_from_id(int(wid[i]))
            t = int(ticks[i])
            it = int(impact[i]) if i < len(impact) else -1
            if e > s:
                names = []
                sids = []
                dmgs = []
                kills = []
                for j in range(s, e):
                    idx = int(v_idx[j])
                    name = players_by_idx.get(idx, {}).get("name", str(idx)) if idx != 255 else "UNKNOWN"
                    steam = players_by_idx.get(idx, {}).get("steamid", "") if idx != 255 else ""
                    names.append(name)
                    sids.append(steam)
                    dmgs.append(str(int(v_dmg[j])))
                    kills.append(str(int(v_kill[j])))
                out_lines.append("{},{},{},[{}],[{}],[{}],{}".format(
                    t, (it if it!=-1 else "-"), weap,
                    ";".join(names), ";".join(sids), ";".join(dmgs),
                    sum(int(x) for x in kills)
                ))
            else:
                out_lines.append(f"{t},{(it if it!=-1 else '-')},{weap},MISS,-,-,0")
        out_lines.append("")

    # UTILITY_THROWN
    have_ut = all(k in z for k in ["ut_throw_tick","ut_land_tick","ut_thrower","ut_type","ut_id","ut_pos_land"])
    if have_ut:
        out_lines.append("[UTILITY_THROWN]")
        out_lines.append("TickThrow,TickLand,weapon,UtilID,UtilPosX,UtilPosY,UtilPosZ")
        tt = z["ut_throw_tick"]; tl = z["ut_land_tick"]
        th = z["ut_thrower"]; ty = z["ut_type"]; uid = z["ut_id"]; pos = z["ut_pos_land"]
        for i in range(len(tt)):
            name = util_name_from_type(int(ty[i]))
            x,y,zp = pos[i,0], pos[i,1], pos[i,2]
            out_lines.append(f"{int(tt[i])},{int(tl[i])},{name},{int(uid[i])},{fmt_f(x)},{fmt_f(y)},{fmt_f(zp)}")
        out_lines.append("")

    # NOTE: Grenade Trajectories (GT) AND Dense Player Data sections have been removed as requested.

    # Fallback if nothing recognized
    if not out_lines:
        out_lines.append("# No recognized arrays in NPZ or 'meta' missing")

    # Write output
    try:
        output_txt.parent.mkdir(parents=True, exist_ok=True)
        output_txt.write_text("\n".join(out_lines), encoding="utf-8")
        print(f"Successfully wrote output to:\n{output_txt}")
    except Exception as e:
        print(f"Error writing output file: {e}")

def main():
    parser = argparse.ArgumentParser(description="Dump NPZ content to text (filtered).")
    parser.add_argument("npz", type=Path, help="Input .npz path")
    parser.add_argument("-o","--out", type=Path, default=None,
                    help="Output text path (default: same folder as script)")
    
    # If run via double-click or drag-and-drop without args (unlikely for drag-and-drop, but good safety)
    if len(sys.argv) < 2:
        print("Usage: Drag and drop an .npz file onto this script.")
        input("Press Enter to exit...")
        return

    args = parser.parse_args()

    # Output to the same folder as this script
    script_dir = Path(__file__).resolve().parent
    
    # Name the output file based on input file name but with _filtered_dump.txt suffix
    out_filename = args.npz.stem + "_filtered_dump.txt"
    out_path = args.out or (script_dir / out_filename)

    try:
        run(args.npz, out_path)
    except Exception as e:
        print(f"An unexpected error occurred: {e}")
    
    # Keep window open briefly to see result
    print("\nDone.")
    try:
        # Wait for input if running interactively to show the message
        # but use a timeout or just a simple input if simple drag/drop
        input("Press Enter to close...")
    except EOFError:
        pass

if __name__ == "__main__":
    main()
