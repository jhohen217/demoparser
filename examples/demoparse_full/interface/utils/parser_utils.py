from typing import Dict, List, Tuple
import pandas as pd
from demoparser2 import DemoParser
from .single_filter import filter_single_kill

def get_demo_info(parser: DemoParser, demo_path: str) -> Dict[str, str]:
    """Get basic demo information"""
    header = parser.parse_header()
    # Get month from the parent folder name
    path_parts = demo_path.split('\\')
    demo_name = path_parts[-1]
    # Remove .dem extension if present
    if demo_name.lower().endswith('.dem'):
        demo_name = demo_name[:-4]
    month = path_parts[-2] if len(path_parts) >= 2 else ""  # -2 because path is like .../December/demo.dem
    return {
        "DemoPath": demo_path,
        "DemoName": demo_name,
        "MapName": header["map_name"],
        "Month": month,  # Add Month field
        "TotalTicks": str(parser.parse_event("round_end").iloc[-1]["tick"])
    }

def get_player_info(parser: DemoParser) -> pd.DataFrame:
    """Get player information with steamIDs and names"""
    return parser.parse_player_info()

def get_round_info(parser: DemoParser) -> List[Dict[str, int]]:
    """Get round start, end, and freeze end ticks with improved handling of warmup and round boundaries"""
    # Get round start and end events
    round_starts = parser.parse_event("round_start")
    round_ends = parser.parse_event("round_end")
    
    # Identify and filter out warmup period
    warmup_end_events = parser.parse_event("round_freeze_end", other=["is_warmup_period"])
    warmup_end_events = warmup_end_events[warmup_end_events["is_warmup_period"] == True]
    
    warmup_end_tick = 0
    if not warmup_end_events.empty:
        # Find the last tick where warmup was active
        warmup_end_tick = warmup_end_events['tick'].max()
        
        # Filter out rounds that started during warmup
        round_starts = round_starts[round_starts['tick'] > warmup_end_tick]
        round_ends = round_ends[round_ends['tick'] > warmup_end_tick]
    
    # Extract ticks from events
    start_ticks = round_starts['tick'].tolist()
    end_ticks = round_ends['tick'].tolist()
    
    # Make sure we have the same number of start and end ticks
    min_len = min(len(start_ticks), len(end_ticks))
    
    # Create rounds with non-overlapping tick ranges
    rounds = []
    for i in range(min_len):
        # For the first round, use the start tick as is
        if i == 0:
            start_tick = start_ticks[i]
        # For subsequent rounds, ensure the start tick is after the previous round's end
        # This prevents overlapping rounds
        else:
            start_tick = max(start_ticks[i], end_ticks[i-1] + 1)
        
        # Use the end tick as is
        end_tick = end_ticks[i]
        
        # Only add the round if the start tick is less than the end tick
        # This ensures valid round ranges
        if start_tick < end_tick:
            # Add 450 ticks to StartTick to get the actual round start time
            adjusted_start_tick = start_tick + 450
            
            # Calculate RoundFreezeEnd as adjusted StartTick + 1260
            freeze_end_tick = adjusted_start_tick + 1260
            
            rounds.append({
                "Round": i + 1,  # 1-indexed for display
                "StartTick": adjusted_start_tick,  # Adjusted start tick
                "EndTick": end_tick,
                "RoundFreezeEnd": freeze_end_tick  # Calculated freeze end tick
            })
    
    return rounds

def get_death_events(parser: DemoParser) -> pd.DataFrame:
    """Get death events with player positions and angles, filtering out team-kills and warmup kills"""
    # Get player_death events with team info, weapon info, and warmup flag
    death_events = parser.parse_event(
        "player_death",
        player=["X", "Y", "Z", "pitch", "yaw", "team_num", "active_weapon", "item_def_idx", "team_name", "is_controlling_bot"],
        other=["total_rounds_played", "is_warmup_period"]
    )
    
    # Filter out team-kills: where attacker and victim are on the same team
    death_events = death_events[death_events["attacker_team_num"] != death_events["user_team_num"]]
    
    # Filter out warmup kills: where is_warmup_period is True
    death_events = death_events[death_events["is_warmup_period"] == False]
    
    return death_events

def get_kill_counts(death_events: pd.DataFrame, rounds: List[Dict[str, int]] = None) -> Dict[str, int]:
    """Count ACE, QUAD, TRIPLE, MULTI, DOUBLE, and SINGLE kills using improved round assignment"""
    # If we have the correct_round column, use it
    if "correct_round" in death_events.columns:
        grouped = death_events.dropna(subset=["correct_round"]).groupby(["correct_round", "attacker_steamid"])
    # Otherwise, if rounds are provided, assign kills to rounds based on tick
    elif rounds is not None:
        # Create a dictionary to map each kill to its correct round
        kill_to_round = {}
        for round_info in rounds:
            round_num = round_info["Round"]
            start_tick = round_info["StartTick"]
            end_tick = round_info["EndTick"]
            
            # Find kills that belong to this round based on tick
            round_kills = death_events[
                (death_events["tick"] >= start_tick) & 
                (death_events["tick"] <= end_tick)
            ]
            
            # Assign the correct round number to each kill
            for idx in round_kills.index:
                kill_to_round[idx] = round_num
        
        # Add the round number as a new column to death_events
        death_events_with_round = death_events.copy()
        death_events_with_round["correct_round"] = pd.Series(kill_to_round)
        
        # Group deaths by correct round and killer
        grouped = death_events_with_round.dropna(subset=["correct_round"]).groupby(["correct_round", "attacker_steamid"])
    # Fall back to total_rounds_played if no better option is available
    else:
        grouped = death_events.groupby(["total_rounds_played", "attacker_steamid"])
    
    kill_counts = grouped.size()
    
    ace_count = sum(count == 5 for count in kill_counts)
    quad_count = sum(count == 4 for count in kill_counts)
    triple_count = sum(count == 3 for count in kill_counts)
    
    # For multi kills, we need to check if 3+ kills happened on the same tick
    multi_count = 0
    # For double kills, we need to check if exactly 2 kills happened on the same tick
    double_count = 0
    # For single kills, we need to check if they pass the filter
    single_count = 0
    
    for _, group in grouped:
        # Check for multi-kills (3+ on same tick)
        if len(group) >= 3:
            tick_counts = group["tick"].value_counts()
            if any(count >= 3 for count in tick_counts):
                multi_count += 1
                continue  # Skip to next group
        
        # Check for double-kills (exactly 2 on same tick)
        if len(group) >= 2:
            tick_counts = group["tick"].value_counts()
            if any(count == 2 for count in tick_counts):
                double_count += 1
                continue  # Skip to next group
        
        # Check for single kills that pass the filter
        if len(group) == 1:
            # Create a temporary kill object to check against the filter
            kill_event = group.iloc[0]
            # Check if this kill passes the single filter
            # Note: This is a simplified check - in a real implementation,
            # you would create a proper Kill object and pass it to filter_single_kill
            if filter_single_kill(None):  # Always returns False for now
                single_count += 1
    
    return {
        "AceCount": ace_count,
        "QuadCount": quad_count,
        "MultiCount": multi_count,
        "TripleCount": triple_count,
        "DoubleCount": double_count,
        "SingleCount": single_count
    }
