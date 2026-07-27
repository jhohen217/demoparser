"""
CS2 Weapon Fire Parser - Python Version
Analyzes weapon fire events with hit detection and statistics
Based on ParseGrenades_rust implementation
"""

import demoparser2
import pandas as pd
from datetime import datetime, timezone
from collections import defaultdict
from typing import Optional, Dict, List, Tuple

class WeaponFireEvent:
    """Represents a weapon fire event with hit detection"""
    def __init__(self, tick: int, weapon: str, user_steamid: int, user_name: str,
                 hit_players: List[str] = None, hit_player_steamids: List[int] = None,
                 damages: List[int] = None, kill_flags: List[bool] = None, impact_tick: int = None):
        self.tick = tick  # Weapon fire tick (throw for grenades)
        self.impact_tick = impact_tick  # Actual damage/kill tick (explosion for grenades)
        self.weapon = weapon
        self.user_steamid = user_steamid
        self.user_name = user_name
        self.hit_players = hit_players if hit_players else []
        self.hit_player_steamids = hit_player_steamids if hit_player_steamids else []
        self.damages = damages if damages else []
        self.kill_flags = kill_flags if kill_flags else []
    
    @property
    def is_miss(self) -> bool:
        return len(self.hit_players) == 0
    
    @property
    def total_damage(self) -> int:
        return sum(self.damages)
    
    @property
    def kill_count(self) -> int:
        return sum(1 for k in self.kill_flags if k)

def parse_weapon_fire(demo_path: str, target_steamid: int, tick_start: int, tick_end: int) -> List[WeaponFireEvent]:
    """
    Parse weapon fire events with hit detection
    
    Args:
        demo_path: Path to the demo file
        target_steamid: SteamID of the player to analyze
        tick_start: Starting tick for analysis
        tick_end: Ending tick for analysis
    
    Returns:
        List of WeaponFireEvent objects
    """
    print("=== CS2 Weapon Fire Parser (Python) ===\n")
    print(f"Demo: {demo_path}")
    print(f"Tick Range: {tick_start} to {tick_end}")
    print(f"Target SteamID: {target_steamid}")
    print("=" * 80)
    
    # Convert target_steamid to string for comparison (demoparser2 returns steamids as strings)
    target_steamid_str = str(target_steamid)
    
    # Initialize parser
    parser = demoparser2.DemoParser(demo_path)
    
    # Parse required events
    print("\nParsing events...")
    events = parser.parse_events(
        ["weapon_fire", "player_hurt", "player_death"],
        player=["steamid", "name"]
    )
    
    # Extract individual event dataframes
    weapon_fire_df = None
    player_hurt_df = None
    player_death_df = None
    
    for event_name, df in events:
        if event_name == "weapon_fire":
            weapon_fire_df = df
        elif event_name == "player_hurt":
            player_hurt_df = df
        elif event_name == "player_death":
            player_death_df = df
    
    print(f"Parsed {len(weapon_fire_df) if weapon_fire_df is not None else 0} weapon_fire events")
    print(f"Parsed {len(player_hurt_df) if player_hurt_df is not None else 0} player_hurt events")
    print(f"Parsed {len(player_death_df) if player_death_df is not None else 0} player_death events")
    print("=" * 80)
    
    # Filter and process events
    weapon_fire_events = []
    
    if weapon_fire_df is None or len(weapon_fire_df) == 0:
        print("No weapon fire events found")
        return weapon_fire_events
    
    # Filter weapon_fire events by target steamid and tick range
    wf_filtered = weapon_fire_df[
        (weapon_fire_df['user_steamid'] == target_steamid_str) &
        (weapon_fire_df['tick'] >= tick_start) &
        (weapon_fire_df['tick'] <= tick_end)
    ].copy()
    
    print(f"\nFound {len(wf_filtered)} weapon fire events for target player in tick range")
    
    # Create lookup dictionaries for player_hurt and player_death events
    # Filter by attacker_steamid matching target
    hurt_events = defaultdict(list)
    if player_hurt_df is not None and len(player_hurt_df) > 0:
        ph_filtered = player_hurt_df[player_hurt_df['attacker_steamid'] == target_steamid_str]
        for _, row in ph_filtered.iterrows():
            # Store hurt events by tick with victim info
            hurt_events[row['tick']].append({
                'victim_name': row['user_name'],
                'victim_steamid': row['user_steamid'],
                'damage': row['dmg_health']
            })
    
    death_events = defaultdict(list)
    if player_death_df is not None and len(player_death_df) > 0:
        pd_filtered = player_death_df[player_death_df['attacker_steamid'] == target_steamid_str]
        for _, row in pd_filtered.iterrows():
            # Store death events by tick with victim steamid
            death_events[row['tick']].append({
                'victim_name': row['user_name'],
                'victim_steamid': row['user_steamid']
            })
    
    print(f"Found {sum(len(v) for v in hurt_events.values())} player_hurt events from target player")
    print(f"Found {sum(len(v) for v in death_events.values())} player_death events from target player")
    print("=" * 80)
    
    # Track which hurt events have been used to prevent double-counting
    used_hurt_events = set()  # Store as (tick, index) tuples
    
    # Process each weapon fire event
    for _, wf_row in wf_filtered.iterrows():
        tick = wf_row['tick']
        weapon = wf_row['weapon']
        user_steamid = wf_row['user_steamid']
        user_name = wf_row['user_name']
        
        # Collect ALL hits/kills from this weapon fire (within tick window)
        # This is important for grenades that can hit/kill multiple people
        victims = []  # List of (hit_player, hit_player_steamid, damage, is_kill) tuples
        
        # Determine search window based on weapon type
        # Grenades have delay between throw and explosion (up to ~200 ticks)
        # Bullets/other weapons have near-instant impact (2-3 ticks)
        is_grenade = 'grenade' in weapon.lower()
        max_offset = 200 if is_grenade else 3
        
        # Look for ALL hurt events within the tick window
        for offset in range(max_offset):
            check_tick = tick + offset
            if check_tick in hurt_events:
                for idx, hurt in enumerate(hurt_events[check_tick]):
                    if (check_tick, idx) not in used_hurt_events:
                        # Check if this hurt resulted in a kill
                        is_kill = False
                        if check_tick in death_events:
                            for death in death_events[check_tick]:
                                if death['victim_steamid'] == hurt['victim_steamid']:
                                    is_kill = True
                                    break
                        
                        victims.append({
                            'hit_player': hurt['victim_name'],
                            'hit_player_steamid': hurt['victim_steamid'],
                            'damage': hurt['damage'],
                            'is_kill': is_kill,
                            'check_tick': check_tick,
                            'idx': idx
                        })
        
        # Create ONE entry with ALL victims grouped together
        if victims:
            # Sort victims: kills first, then by damage (highest first)
            victims.sort(key=lambda v: (not v['is_kill'], -v['damage']))
            
            # Mark all hurt events as used
            for victim in victims:
                used_hurt_events.add((victim['check_tick'], victim['idx']))
            
            # Impact tick is the actual tick where damage occurred (important for grenades)
            # For bullets this will be very close to fire tick, for grenades it's the explosion tick
            impact_tick = victims[0]['check_tick'] if victims else None
            
            # Create single entry with all victims as collections
            weapon_fire_events.append(WeaponFireEvent(
                tick=tick,
                weapon=weapon,
                user_steamid=user_steamid,
                user_name=user_name,
                hit_players=[v['hit_player'] for v in victims],
                hit_player_steamids=[v['hit_player_steamid'] for v in victims],
                damages=[v['damage'] for v in victims],
                kill_flags=[v['is_kill'] for v in victims],
                impact_tick=impact_tick
            ))
        else:
            # No hits - create a MISS entry
            weapon_fire_events.append(WeaponFireEvent(
                tick=tick,
                weapon=weapon,
                user_steamid=user_steamid,
                user_name=user_name,
                hit_players=[],
                hit_player_steamids=[],
                damages=[],
                kill_flags=[],
                impact_tick=None
            ))
    
    # Sort by tick
    weapon_fire_events.sort(key=lambda e: e.tick)
    
    return weapon_fire_events

def display_summary(events: List[WeaponFireEvent]) -> None:
    """Display weapon fire summary to console"""
    print("\nWEAPON FIRE SUMMARY:")
    print("-" * 160)
    print(f"{'Fire Tick':<12} {'Impact':<10} {'Weapon':<20} {'User':<20} {'Hit Players':<40} {'Damages':<20} {'Kills':<10}")
    print("-" * 160)
    
    for i, event in enumerate(events[:20]):  # Show first 20
        if event.is_miss:
            hit_info = "MISS"
            damage_info = "-"
            kill_info = "-"
            impact_display = "-"
        else:
            # Format: [player1;player2;player3]
            hit_info = "[" + ";".join(event.hit_players) + "]"
            damage_info = "[" + ";".join(str(d) for d in event.damages) + "]"
            kill_info = str(event.kill_count)
            impact_display = str(event.impact_tick) if event.impact_tick else "-"
        
        print(f"{event.tick:<12} {impact_display:<10} {event.weapon:<20} {event.user_name[:20]:<20} {hit_info:<40} {damage_info:<20} {kill_info:<10}")
    
    if len(events) > 20:
        print(f"... ({len(events) - 20} more events)")
    
    print("-" * 140)
    
    # Calculate statistics
    total_shots = len(events)
    hits = sum(1 for e in events if not e.is_miss)
    total_hit_count = sum(len(e.hit_players) for e in events)
    kills = sum(e.kill_count for e in events)
    total_damage = sum(e.total_damage for e in events)
    
    print("\nAccuracy Statistics:")
    print("-" * 50)
    print(f"  Total Shots:  {total_shots}")
    print(f"  Shots that Hit:  {hits}")
    print(f"  Total Hits:   {total_hit_count}")
    print(f"  Total Kills:  {kills}")
    print(f"  Misses:       {total_shots - hits}")
    print(f"  Hit Rate:     {(hits / total_shots * 100) if total_shots > 0 else 0:.1f}%")
    print(f"  Kill Rate:    {(kills / total_shots * 100) if total_shots > 0 else 0:.1f}%")
    print(f"  Total Damage: {total_damage}")
    print("-" * 50)
    
    # Weapon usage statistics
    weapon_counts = defaultdict(int)
    for event in events:
        weapon_counts[event.weapon] += 1
    
    print("\nWeapon Usage Statistics:")
    print("-" * 50)
    for weapon, count in sorted(weapon_counts.items(), key=lambda x: x[1], reverse=True):
        print(f"  {weapon:<30} {count}")
    print("-" * 50)

def write_output(events: List[WeaponFireEvent], output_path: str = "weapon_fire.txt") -> None:
    """Write weapon fire events to output file"""
    with open(output_path, 'w') as f:
        f.write("=== CS2 Weapon Fire Events with Hit Detection ===\n")
        f.write(f"Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}\n")
        f.write("Note: Hit detection based on player_hurt events within 2 ticks of weapon_fire\n")
        f.write("Note: Multiple victims per shot shown in collections [victim1;victim2;...]\n")
        f.write("Note: Fire Tick = weapon fired/thrown, Impact Tick = damage occurred\n")
        f.write(f"Total weapon fire events: {len(events)}\n")
        f.write("\n")
        f.write("=" * 180 + "\n")
        f.write(f"{'Fire Tick':<12} {'Impact':<10} {'Weapon':<25} {'User':<20} {'Hit Players':<40} {'Victim SteamIDs':<30} {'Damages':<15} {'Kills':<10}\n")
        f.write("=" * 180 + "\n")
        
        for event in events:
            if event.is_miss:
                hit_info = "MISS"
                victim_steamids = "-"
                damage_str = "-"
                kill_str = "-"
                impact_display = "-"
            else:
                # Format as [player1;player2;player3]
                hit_info = "[" + ";".join(event.hit_players) + "]"
                victim_steamids = "[" + ";".join(str(sid) for sid in event.hit_player_steamids) + "]"
                damage_str = "[" + ";".join(str(d) for d in event.damages) + "]"
                kill_str = str(event.kill_count)
                impact_display = str(event.impact_tick) if event.impact_tick else "-"
            
            f.write(f"{event.tick:<12} {impact_display:<10} {event.weapon:<25} {event.user_name:<20} {hit_info:<40} "
                   f"{victim_steamids:<30} {damage_str:<15} {kill_str:<10}\n")
        
        f.write("=" * 160 + "\n\n")
        
        # Statistics
        total_shots = len(events)
        hits = sum(1 for e in events if not e.is_miss)
        total_hit_count = sum(len(e.hit_players) for e in events)
        kills = sum(e.kill_count for e in events)
        total_damage = sum(e.total_damage for e in events)
        
        f.write("ACCURACY STATISTICS:\n")
        f.write("-" * 60 + "\n")
        f.write(f"Total Shots:      {total_shots}\n")
        f.write(f"Shots that Hit:   {hits}\n")
        f.write(f"Total Hits:       {total_hit_count}\n")
        f.write(f"Total Kills:      {kills}\n")
        f.write(f"Misses:           {total_shots - hits}\n")
        f.write(f"Hit Rate:         {(hits / total_shots * 100) if total_shots > 0 else 0:.1f}%\n")
        f.write(f"Kill Rate:        {(kills / total_shots * 100) if total_shots > 0 else 0:.1f}%\n")
        f.write(f"Total Damage:     {total_damage}\n")
        f.write("-" * 60 + "\n\n")
        
        # Weapon usage
        weapon_counts = defaultdict(int)
        for event in events:
            weapon_counts[event.weapon] += 1
        
        f.write("WEAPON USAGE STATISTICS:\n")
        f.write("-" * 60 + "\n")
        for weapon, count in sorted(weapon_counts.items(), key=lambda x: x[1], reverse=True):
            f.write(f"{weapon:<40} {count:>5} shots\n")
        f.write("-" * 60 + "\n")
    
    print(f"\nWeapon fire data written to: {output_path}")
    print("=" * 80)

def main():
    """Main function - configure and run the parser"""
    # Configuration
    demo_path = r"D:\test3\1-1b284e17-e8de-4644-bf3d-19c705f5a08b.dem"
    tick_start = 9647
    tick_end = 12657
    target_steamid = 76561198289443045
    
    # Parse weapon fire events
    events = parse_weapon_fire(demo_path, target_steamid, tick_start, tick_end)
    
    # Display summary
    display_summary(events)
    
    # Write output file
    write_output(events, "weapon_fire.txt")

if __name__ == "__main__":
    main()
