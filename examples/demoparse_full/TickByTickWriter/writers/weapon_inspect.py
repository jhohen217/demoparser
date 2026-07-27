import pandas as pd
from typing import List, Dict, Optional, Union
from interface.utils.logger import get_logger

# Set up logger
logger = get_logger(__file__)

def detect_weapon_inspect_sequences(df: pd.DataFrame, killer_steamid: Union[str, int]) -> List[Dict]:
    """
    Detects the start tick of weapon inspection sequences for a specific player.

    Args:
        df (pd.DataFrame): DataFrame containing tick data for all players.
                           Must include 'Tick', 'steamid', 'Inspecting', 'Weapon', 'WeaponID'.
        killer_steamid (Union[str, int]): The SteamID of the player to track inspections for.

    Returns:
        List[Dict]: A list of dictionaries, each representing the start of an inspection sequence.
                    Each dictionary contains 'Tick', 'Weapon', and 'WeaponID'.
                    Returns an empty list if the player is not found or no inspections occur.
    """
    inspect_sequences = []
    
    # Ensure killer_steamid is treated consistently (e.g., as string)
    killer_steamid_str = str(killer_steamid)
    
    # Filter DataFrame for the specific killer, handling potential type mismatches in steamid
    try:
        # Try matching steamid directly or as string
        killer_df = df[df['steamid'].astype(str) == killer_steamid_str].copy()
        if killer_df.empty:
             logger.warning(f"No data found for killer SteamID {killer_steamid_str} in detect_weapon_inspect_sequences.")
             return []
    except KeyError:
        logger.error(f"Column 'steamid' not found in DataFrame for detect_weapon_inspect_sequences.")
        return []
    except Exception as e:
        logger.error(f"Error filtering DataFrame for killer {killer_steamid_str}: {e}")
        return []

    # Ensure required columns exist
    required_cols = ['Tick', 'Inspecting', 'Weapon', 'WeaponID']
    if not all(col in killer_df.columns for col in required_cols):
        missing_cols = [col for col in required_cols if col not in killer_df.columns]
        logger.error(f"Missing required columns in killer_df for inspect detection: {missing_cols}")
        return []

    # Sort by tick to process in chronological order
    killer_df = killer_df.sort_values(by='Tick')

    was_inspecting_prev_tick = False

    for index, row in killer_df.iterrows():
        current_tick = row['Tick']
        is_inspecting_this_tick = bool(row['Inspecting']) # Ensure boolean interpretation

        # Detect transition from not inspecting (0) to inspecting (1)
        if is_inspecting_this_tick and not was_inspecting_prev_tick:
            # Start of a new inspection sequence
            inspect_start_info = {
                'Tick': int(current_tick),
                'Weapon': row['Weapon'],
                'WeaponID': int(row['WeaponID']) if pd.notna(row['WeaponID']) else 0 # Handle potential NaN
            }
            inspect_sequences.append(inspect_start_info)
            logger.debug(f"Detected inspect start at tick {current_tick} for player {killer_steamid_str}")

        # Update state for the next iteration
        was_inspecting_prev_tick = is_inspecting_this_tick

    logger.info(f"Detected {len(inspect_sequences)} weapon inspect sequences for player {killer_steamid_str}")
    return inspect_sequences
