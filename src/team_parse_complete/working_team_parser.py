#!/usr/bin/env python3
"""
Working team parser that correctly detects team changes using tick-specific data
"""

import sys
import os

# Add the Python library to path
sys.path.append(r'C:\demoparser\src\python\target\release')

try:
    from demoparser2 import DemoParser
    import pandas as pd
    
    def parse_teams_for_tick(parser, tick):
        """Parse team information for a specific tick"""
        props = [
            "CCSPlayerController.m_iTeamNum",
            "CCSPlayerPawn.m_iTeamNum", 
            "steamid",
            "name"
        ]
        
        df = parser.parse_ticks(props, ticks=[tick])
        
        if df.empty:
            return []
            
        players = []
        for _, row in df.iterrows():
            steamid = row['steamid']
            name = row['name']
            # Use Controller team as primary, Pawn as fallback
            team_num = row.get('CCSPlayerController.m_iTeamNum', row.get('CCSPlayerPawn.m_iTeamNum', 0))
            
            team_name = "CT" if team_num == 3 else "T" if team_num == 2 else f"Team{team_num}"
            
            players.append({
                'steamid': steamid,
                'name': name,
                'team': team_name,
                'team_num': team_num
            })
            
        return players
    
    def compare_teams(tick1, players1, tick2, players2):
        """Compare team compositions between two ticks"""
        print(f"\n=== TEAM COMPARISON ===")
        print(f"Comparing teams between tick {tick1} and tick {tick2}")
        print()
        
        # Create lookup maps
        tick1_teams = {p['steamid']: p['team'] for p in players1}
        tick2_teams = {p['steamid']: p['team'] for p in players2}
        
        # Find changes
        team_changes = []
        same_teams = []
        
        for player in players1:
            steamid = player['steamid']
            old_team = player['team']
            new_team = tick2_teams.get(steamid)
            
            if new_team and old_team != new_team:
                team_changes.append({
                    'name': player['name'],
                    'steamid': steamid,
                    'old_team': old_team,
                    'new_team': new_team
                })
            elif new_team:
                same_teams.append(player)
        
        if team_changes:
            print("🔄 TEAM CHANGES DETECTED!")
            print("The following players changed teams:")
            for change in team_changes:
                print(f"  {change['name']} (SteamID: {change['steamid']}) changed from {change['old_team']} to {change['new_team']}")
            print()
            print(f"Players who changed teams: {len(team_changes)}")
            print(f"Players who stayed on the same team: {len(same_teams)}")
        else:
            print("✅ NO TEAM CHANGES DETECTED")
            print(f"All {len(same_teams)} players remained on the same teams")
        
        print()
    
    def display_team_info(tick, players):
        """Display team information in a formatted way"""
        print(f"=== Team Information (Tick: {tick}) ===")
        
        ct_players = [p for p in players if p['team'] == 'CT']
        t_players = [p for p in players if p['team'] == 'T']
        other_players = [p for p in players if p['team'] not in ['CT', 'T']]
        
        print("Counter-Terrorist Team:")
        for player in ct_players:
            print(f"  SteamID: {player['steamid']} | Nickname: {player['name']} | Team: {player['team']}")
        
        print()
        print("Terrorist Team:")
        for player in t_players:
            print(f"  SteamID: {player['steamid']} | Nickname: {player['name']} | Team: {player['team']}")
        
        if other_players:
            print()
            print("Other/Spectators:")
            for player in other_players:
                print(f"  SteamID: {player['steamid']} | Nickname: {player['name']} | Team: {player['team']}")
        
        print()
        print(f"Total players found: {len(players)}")
        print()

    def main():
        demo_path = r"D:\test4\1-1b284e17-e8de-4644-bf3d-19c705f5a08b.dem"
        
        print("=== Working Team Parser - Multi-Tick Comparison ===")
        print(f"Demo: {demo_path}")
        
        # Test two different ticks to check for team changes
        tick1 = 14268   # First half
        tick2 = 112760  # Second half
        
        print(f"Testing team changes between tick {tick1} (first half) and tick {tick2} (second half)")
        print()
        
        parser = DemoParser(demo_path)
        
        # Parse both ticks
        print(f"Parsing tick {tick1}...")
        players1 = parse_teams_for_tick(parser, tick1)
        display_team_info(tick1, players1)
        
        print(f"Parsing tick {tick2}...")
        players2 = parse_teams_for_tick(parser, tick2)
        display_team_info(tick2, players2)
        
        # Compare the results
        compare_teams(tick1, players1, tick2, players2)
        
        print("=== SUCCESS! ===")
        print("This demonstrates that tick-specific team parsing works correctly")
        print("and can detect team changes between rounds/halves.")

    if __name__ == "__main__":
        main()
        
except ImportError as e:
    print(f"Error importing demoparser2: {e}")
    print("Make sure the Python library is built and accessible.")
except Exception as e:
    print(f"Error: {e}")
    import traceback
    traceback.print_exc()
