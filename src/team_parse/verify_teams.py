import demoparser2
import pandas as pd

def main():
    parser = demoparser2.DemoParser("D:/test4/1-1b284e17-e8de-4644-bf3d-19c705f5a08b.dem")
    
    player_info = parser.parse_player_info()
    events = parser.parse_events(["player_death", "player_team"])

    steamid_to_team = {}
    for _, row in player_info.iterrows():
        steamid = row["steamid"]
        team_num = row["team_number"]
        if pd.notna(steamid) and pd.notna(team_num):
            team_name = "T" if team_num == 2 else "CT"
            steamid_to_team[int(steamid)] = team_name
    
    player_death_events = pd.DataFrame()
    player_team_events = pd.DataFrame()

    for event_name, event_df in events:
        if event_name == "player_death":
            player_death_events = event_df
        elif event_name == "player_team":
            player_team_events = event_df

    all_events = []
    if not player_death_events.empty:
        player_death_events["event_type"] = "player_death"
        all_events.append(player_death_events)
    if not player_team_events.empty:
        player_team_events["event_type"] = "player_team"
        all_events.append(player_team_events)

    if not all_events:
        print("No player_death or player_team events found.")
        return

    all_events_df = pd.concat(all_events).sort_values(by="tick")

    for _, event in all_events_df.iterrows():
        if event["event_type"] == "player_team" and 'user_steamid' in event and pd.notna(event["user_steamid"]) and pd.notna(event["team"]):
            steamid = int(event["user_steamid"])
            team_name = "T" if int(event["team"]) == 2 else "CT"
            steamid_to_team[steamid] = team_name

        elif event["event_type"] == "player_death":
            tick = event.get("tick")
            v_name = event.get("user_name")
            v_steamid = event.get("user_steamid")
            a_name = event.get("attacker_name")
            a_steamid = event.get("attacker_steamid")

            if pd.notna(v_steamid):
                v_steamid = int(v_steamid)
            if pd.notna(a_steamid):
                a_steamid = int(a_steamid)

            v_team = steamid_to_team.get(v_steamid)
            a_team = steamid_to_team.get(a_steamid)

            if all(pd.notna(x) for x in [tick, v_name, v_team, a_name, a_team]):
                with open("src/team_parse/python_output.txt", "a") as f:
                    f.write(f"Tick {int(tick)}: ({a_team}){a_name} killed ({v_team}){v_name}\n")

if __name__ == "__main__":
    with open("src/team_parse/python_output.txt", "w") as f:
        f.write("")
    main()
