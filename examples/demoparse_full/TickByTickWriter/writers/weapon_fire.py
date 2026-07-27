import pandas as pd
from typing import List, Dict
from interface.utils.logger import get_logger

# Set up logger
logger = get_logger(__file__)

# Weapon ID mapping for validation
WEAPON_ID_MAP = {
    # Pistols
    "glock": "4",
    "usp_silencer": "61",
    "hkp2000": "32",
    "p250": "36",
    "fiveseven": "3",
    "deagle": "1",
    "elite": "2",
    "tec9": "30",
    "cz75a": "63",
    "revolver": "64",
    
    # SMGs
    "mac10": "17",
    "mp9": "34",
    "mp7": "33",
    "ump45": "24",
    "p90": "19",
    "bizon": "26",
    "mp5sd": "23",
    
    # Rifles
    "ak47": "7",
    "m4a1": "16",
    "m4a1_silencer": "60",
    "famas": "10",
    "galilar": "13",
    "aug": "8",
    "sg556": "39",
    
    # Snipers
    "awp": "9",
    "ssg08": "40",
    "g3sg1": "11",
    "scar20": "38",
    
    # Heavy
    "nova": "35",
    "xm1014": "25",
    "sawedoff": "29",
    "mag7": "27",
    "m249": "14",
    "negev": "28",
    
    # Grenades
    "hegrenade": "44",
    "flashbang": "43",
    "smokegrenade": "45",
    "molotov": "46",
    "incgrenade": "48",
    "decoy": "47",
    "inferno": "48",  # Fire from molotov/incendiary
    
    # Knives
    "knife": "42",
    "knife_t": "59",
    "knife_ct": "42",
    "knife_karambit": "507",
    "knife_m9_bayonet": "508",
    "knife_butterfly": "515",
    "knife_flip": "505",
    "knife_gut": "506",
    "knife_tactical": "509",
    "knife_falchion": "512",
    "knife_survival_bowie": "514",
    "knife_push": "516",
    "knife_ursus": "519",
    "knife_gypsy_jackknife": "520",
    "knife_stiletto": "522",
    "knife_widowmaker": "523",
    "knife_css": "503",
    
    # Other
    "taser": "31",
    "planted_c4": "49",
    "world": "0",  # For world/environmental kills
    "healthshot": "57"
}

def get_correct_weapon_id(weapon_name: str, current_id: str) -> str:
    """
    Get the correct weapon ID for a given weapon name.
    If the current ID matches the expected ID, return it.
    Otherwise, return the expected ID from the mapping.
    """
    weapon_name_lower = weapon_name.lower()
    
    # Check if we have a mapping for this weapon
    if weapon_name_lower in WEAPON_ID_MAP:
        expected_id = WEAPON_ID_MAP[weapon_name_lower]
        
        # If current ID matches expected, return it
        if str(current_id) == expected_id:
            return current_id
        
        # Otherwise, return the expected ID
        logger.debug(f"Correcting weapon ID for {weapon_name}: {current_id} -> {expected_id}")
        return expected_id
    
    # If no mapping found, return the current ID
    return current_id

def detect_weapon_switches(df: pd.DataFrame, killer_steamid: str) -> List[int]:
    """
    Detect ticks where the killer switched weapons.
    Only includes switches where the previous weapon was held for at least 8 ticks.
    """
    killer_steamid_str = str(killer_steamid)
    
    if 'steamid' not in df.columns:
        logger.warning(f"'steamid' column not found in DataFrame. Available columns: {df.columns.tolist()}")
        return []
    
    killer_df = df[df['steamid'].astype(str) == killer_steamid_str].copy()
    if killer_df.empty:
        logger.warning(f"No data found for killer with SteamID {killer_steamid_str}")
        return []
    
    killer_df = killer_df.sort_values('Tick')
    
    if len(killer_df) == 0:
        return []
    
    switch_ticks = []
    current_weapon = killer_df.iloc[0]['Weapon']
    weapon_tick_count = 1
    
    for i in range(1, len(killer_df)):
        row = killer_df.iloc[i]
        
        if row['Weapon'] == current_weapon:
            # Same weapon, increment count
            weapon_tick_count += 1
        else:
            # Weapon changed - check if previous weapon was held for at least 8 ticks
            if weapon_tick_count >= 8:
                switch_ticks.append(int(row['Tick']))
            
            # Start tracking new weapon
            current_weapon = row['Weapon']
            weapon_tick_count = 1
    
    return switch_ticks

def detect_weapon_fire_sequences(df: pd.DataFrame, killer_steamid: str, kill_ticks: List[int], collection: Dict) -> tuple[List[Dict], set]:
    """
    Detect weapon fire sequences (sprays) for the killer.
    Also collects unique weapon skins used for kills during these sequences.
    Returns a tuple containing:
      - List of fire sequence dicts (keys: start, end, weapon, weapon_id, bullets_used, kill, victims)
      - Set of unique weapon skin strings
    """
    killer_steamid_str = str(killer_steamid)
    collection_num_for_logging = collection.get('CollectionNum', 'N/A')
    unique_weapon_skins = set()

    if 'steamid' not in df.columns:
        logger.warning(f"C{collection_num_for_logging}: 'steamid' column not found in DataFrame. Available columns: {df.columns.tolist()}")
        return [], unique_weapon_skins
    
    killer_df = df[df['steamid'].astype(str) == killer_steamid_str].copy()
    if killer_df.empty:
        logger.warning(f"C{collection_num_for_logging}: No data found for killer with SteamID {killer_steamid_str}")
        return [], unique_weapon_skins
    
    # Ensure kill_ticks are integers
    try:
        kill_ticks = [int(tick) for tick in kill_ticks]
    except (ValueError, TypeError) as e:
        logger.warning(f"Error converting kill_ticks to integers: {e}")
        logger.warning(f"Raw kill_ticks: {kill_ticks}")
        kill_ticks = []
        
    killer_df = killer_df.sort_values('Tick')
    
    # Detect ammo decreases (used as a proxy for bullets fired)
    killer_df['prev_ammo'] = killer_df['Ammo'].shift(1)
    killer_df['prev_weapon'] = killer_df['Weapon'].shift(1)
    ammo_decreased_mask = (
        (killer_df['Weapon'] == killer_df['prev_weapon']) &
        (killer_df['Ammo'] < killer_df['prev_ammo']) &
        (~killer_df['prev_ammo'].isna())
    )
    killer_df['ammo_decreased'] = ammo_decreased_mask
    
    fire_sequences = []
    
    def process_firing_group(group):
        if group.empty:
            return
            
        weapon = group['Weapon'].iloc[0]
        start_tick = int(group['Tick'].iloc[0])
        end_tick = int(group['Tick'].iloc[-1])
        bullets_used = group['ammo_decreased'].sum()
        if bullets_used == 0:
            bullets_used = 1  # At least one bullet used
            
        # Initially detect a kill if any kill tick falls near the spray (to be refined)
        kill_indices = [i for i, kt in enumerate(kill_ticks) if (start_tick - 2) <= kt <= (end_tick + 2)]
        kill_during_spray = len(kill_indices) > 0

        # For a single bullet fire, force start and end to be the same
        if bullets_used == 1:
            end_tick = start_tick

        # Get the weapon name
        weapon = group['Weapon'].iloc[0]
        
        # Get the weapon ID directly from the start tick, which is the most reliable
        weapon_id = ""
        
        if 'WeaponID' in group.columns:
            # Get ID from first row (start tick)
            weapon_id = group['WeaponID'].iloc[0]
            if pd.notna(weapon_id) and isinstance(weapon_id, (int, float)):
                weapon_id = int(weapon_id)
        
        # Log the weapon ID from the start tick
        logger.debug(f"Weapon: {weapon}, Start Tick ID: {weapon_id}")
        
        # IMPORTANT: Do NOT override with collection's weapon ID
        # This was causing the issue where MAC-10 (ID 17) was being incorrectly assigned ID 44
        sequence_weapon_id = weapon_id
        
        # Log if there are kills during the spray, but don't use their weapon IDs
        if kill_during_spray and hasattr(df, 'collection_weapons_id') and df.collection_weapons_id:
            for idx in kill_indices:
                if idx < len(df.collection_weapons_id):
                    collection_weapon_id = df.collection_weapons_id[idx]
                    logger.debug(f"Ignoring collection weapon ID: {collection_weapon_id} for {weapon}")

        fire_sequences.append({
            'start': start_tick,
            'end': end_tick,
            'weapon': weapon,
            'weapon_id': sequence_weapon_id,
            'bullets_used': int(bullets_used),
            'kill': 1 if kill_during_spray else 0,
            'victims': []  # To be filled in the next step
        })
    
    # Group by consecutive FIRE state changes
    killer_df['fire_changed'] = killer_df['FIRE'].diff().fillna(0) != 0
    killer_df['fire_group'] = killer_df['fire_changed'].cumsum()
    
    for _, group in killer_df[killer_df['FIRE'] == 1].groupby('fire_group'):
        process_firing_group(group)
    
    # Assign victims using CSV arrays and refined matching logic.
    # This will also populate unique_weapon_skins
    fire_sequences = assign_victims(fire_sequences, df, killer_steamid_str, unique_weapon_skins, collection_num_for_logging)
    
    return fire_sequences, unique_weapon_skins

def assign_victims(fire_sequences: List[Dict], df: pd.DataFrame, killer_steamid_str: str, unique_weapon_skins: set, collection_num_for_logging: any) -> List[Dict]:
    """
    For each detected fire sequence, assign a list of victim indices based on CSV arrays.
    Also populates the unique_weapon_skins set for kills.
    
    For grenade events (weapon ID in grenade_weapon_ids):
      - Find CSV entries with a matching weapon ID whose kill tick is greater than the fire event's end.
      - Choose the nearest kill tick (i.e. the minimum kill tick among candidates) and assign all CSV entries with that kill tick.
    
    For gun events:
      - Use the event's start and end ticks to find CSV entries with matching weapon ID.
      - If no matches found by ID, fallback to matching by weapon name.
    """
    if not (hasattr(df, 'collection_weapons_id') and
            hasattr(df, 'collection_kill_ticks') and
            hasattr(df, 'collection_victims_index')):
        logger.warning(f"C{collection_num_for_logging}: Missing collection arrays on DataFrame. Cannot assign victims or skins.")
        return fire_sequences  # No CSV extra data available.

    # Get collection arrays and ensure they're lists of the correct type
    try:
        # Convert all elements to appropriate types
        csv_weapons = [int(w) if isinstance(w, (int, float)) or (isinstance(w, str) and w.isdigit()) else str(w) 
                      for w in df.collection_weapons_id]
        csv_kill_ticks = [int(kt) for kt in df.collection_kill_ticks]
        csv_victims = [int(v) for v in df.collection_victims_index]
        
        logger.debug(f"Collection arrays: weapons={csv_weapons}, kill_ticks={csv_kill_ticks}, victims={csv_victims}")
    except Exception as e:
        logger.error(f"C{collection_num_for_logging}: Error converting collection arrays: {e}")
        logger.error(f"C{collection_num_for_logging}: Raw arrays: weapons={df.collection_weapons_id}, kill_ticks={df.collection_kill_ticks}, victims={df.collection_victims_index}")
        return fire_sequences
    
    used_csv_indices = set()
    
    # Define grenade weapon IDs (adjust as needed)
    # 44 = High Explosive Grenade
    # 46 = Molotov
    # 48 = Incendiary Grenade
    grenade_weapon_ids = {44, "44", 46, "46", 48, "48"}  # Include both int and string versions
    
    for event in fire_sequences:
        event['victims'] = []  # Reset victims list.
        wid = event['weapon_id']
        logger.debug(f"Processing event: start={event['start']}, end={event['end']}, weapon={event['weapon']}, weapon_id={wid}, type={type(wid)}")
        
        # Ensure start and end are integers
        start_tick = int(event['start'])
        end_tick = int(event['end'])
        
        # Convert weapon ID to both string and int forms for comparison
        wid_str = str(wid) if wid != "" else ""
        wid_int = int(wid) if wid_str.isdigit() else None
        
        # Validate the weapon ID against our mapping
        event_weapon_name = event['weapon'].lower() if 'weapon' in event else ""
        if event_weapon_name:
            wid = get_correct_weapon_id(event_weapon_name, wid)
            wid_str = str(wid) if wid != "" else ""
            wid_int = int(wid) if wid_str.isdigit() else None
            logger.debug(f"Validated weapon ID for {event_weapon_name}: {wid}")
        
        # Check if this is a grenade or a single shot (where start == end)
        is_grenade = wid in grenade_weapon_ids or wid_str in grenade_weapon_ids or wid_int in grenade_weapon_ids
        is_single_shot = start_tick == end_tick
        
        # Use special logic for grenades or single shots
        if is_grenade or is_single_shot:
            weapon_type = "Grenade" if is_grenade else "Single-fire"
            logger.debug(f"{weapon_type} event detected with ID {wid}")
            
            # For grenades, look for kills AFTER the event
            # For single-fire weapons, look for kills very close to the event (before or after)
            candidates = []
            for idx, (w_id, kt, victim) in enumerate(zip(csv_weapons, csv_kill_ticks, csv_victims)):
                if idx in used_csv_indices:
                    continue
                
                # Convert CSV weapon ID for comparison
                w_id_str = str(w_id)
                w_id_int = int(w_id) if isinstance(w_id, (int, float)) or (isinstance(w_id, str) and w_id.isdigit()) else None
                
                # Check if weapon IDs match (using multiple formats for robust comparison)
                weapons_match = (wid == w_id or 
                                wid_str == w_id_str or 
                                (wid_int is not None and w_id_int is not None and wid_int == w_id_int))
                
                # If we have collection weapon names, also check if names match when IDs don't
                if not weapons_match and hasattr(df, 'collection_weapons') and df.collection_weapons:
                    try:
                        event_weapon_name = event['weapon'].lower() if 'weapon' in event else ""
                        csv_weapon_name = df.collection_weapons[idx].lower() if idx < len(df.collection_weapons) else ""
                        
                        # Check if weapon names match (case insensitive)
                        if event_weapon_name and csv_weapon_name and event_weapon_name == csv_weapon_name:
                            logger.debug(f"Weapon names match despite ID mismatch: {event_weapon_name} (ID: {wid}) vs {csv_weapon_name} (ID: {w_id})")
                            weapons_match = True
                    except (IndexError, AttributeError) as e:
                        logger.warning(f"Error comparing weapon names: {e}")
                
                # Ensure kill tick is an integer for comparison
                kt_int = int(kt)
                
                # Different matching criteria based on weapon type
                if is_grenade:
                    # For grenades, only consider kills after the throw
                    if weapons_match and kt_int > end_tick:
                        logger.debug(f"Found candidate grenade kill: idx={idx}, weapon_id={w_id}, kill_tick={kt_int}, victim={victim}")
                        candidates.append((idx, kt_int, victim))
                else:
                    # For single-fire weapons, consider kills very close to the shot (within 5 ticks)
                    tick_diff = abs(kt_int - start_tick)
                    if weapons_match and tick_diff <= 5:
                        logger.debug(f"Found candidate single-fire kill: idx={idx}, weapon_id={w_id}, kill_tick={kt_int}, diff={tick_diff}, victim={victim}")
                        candidates.append((idx, tick_diff, victim, kt_int))  # Store tick_diff for sorting
            
            if candidates:
                if is_grenade:
                    # For grenades, find the earliest kill after the throw
                    min_kt = min(c[1] for c in candidates)
                    logger.debug(f"Selected nearest kill tick: {min_kt}")
                    # Assign all CSV entries that share this nearest kill tick
                    for idx, kt, victim in candidates:
                        if kt == min_kt:
                            event['victims'].append(victim)
                            used_csv_indices.add(idx)
                            logger.debug(f"Assigned victim {victim} to grenade event")
                else:
                    # For single-fire weapons, find the kills closest in time to the shot
                    # Sort by tick difference (closest first)
                    candidates.sort(key=lambda x: x[1])
                    
                    # Group by kill tick to handle multi-kills
                    kill_ticks = {}
                    for idx, _, victim, kt_int in candidates:
                        if kt_int not in kill_ticks:
                            kill_ticks[kt_int] = []
                        kill_ticks[kt_int].append((idx, victim))
                    
                    # Take the closest kill tick and assign all victims from that tick
                    if kill_ticks:
                        closest_kt = min(kill_ticks.keys(), key=lambda kt: abs(kt - start_tick))
                        logger.debug(f"Selected closest kill tick: {closest_kt} (diff: {abs(closest_kt - start_tick)})")
                        
                        for idx, victim in kill_ticks[closest_kt]:
                            event['victims'].append(victim)
                            used_csv_indices.add(idx)
                            logger.debug(f"Assigned victim {victim} to single-fire event")
        else:
            logger.debug(f"Regular gun event detected with ID {wid}")
            # For regular gun events, assign CSV entries with matching weapon id where the kill tick lies between start and end
            matched_by_id = False
            for idx, (w_id, kt, victim) in enumerate(zip(csv_weapons, csv_kill_ticks, csv_victims)):
                if idx in used_csv_indices:
                    continue
                
                # Convert CSV weapon ID for comparison
                w_id_str = str(w_id)
                w_id_int = int(w_id) if isinstance(w_id, (int, float)) or (isinstance(w_id, str) and w_id.isdigit()) else None
                
                # Check if weapon IDs match (using multiple formats for robust comparison)
                weapons_match = (wid == w_id or 
                                wid_str == w_id_str or 
                                (wid_int is not None and w_id_int is not None and wid_int == w_id_int))
                
                # Ensure kill tick is an integer for comparison
                kt_int = int(kt)
                
                # Check if kill tick is within the range OR one tick before the start
                if weapons_match and ((start_tick <= kt_int <= end_tick) or (kt_int == start_tick - 1)):
                    logger.debug(f"Assigned victim {victim} to gun event at tick {kt_int} (start_tick: {start_tick})")
                    event['victims'].append(victim)
                    used_csv_indices.add(idx)
                    matched_by_id = True
            
            # If no matches found by ID, try matching by weapon name
            if not matched_by_id and hasattr(df, 'collection_weapons') and df.collection_weapons:
                event_weapon_name = event['weapon'].lower() if 'weapon' in event else ""
                
                if event_weapon_name:
                    logger.debug(f"No matches by ID for {event_weapon_name}, trying to match by name")
                    
                    for idx, (w_id, kt, victim) in enumerate(zip(csv_weapons, csv_kill_ticks, csv_victims)):
                        if idx in used_csv_indices:
                            continue
                            
                        # Ensure kill tick is an integer for comparison
                        kt_int = int(kt)
                        
                        # Check if kill tick is within the fire event time window or one tick before
                        if (start_tick <= kt_int <= end_tick) or (kt_int == start_tick - 1):
                            # Check if weapon names match
                            if hasattr(df, 'collection_weapons') and idx < len(df.collection_weapons):
                                csv_weapon_name = df.collection_weapons[idx].lower()
                                
                                if event_weapon_name == csv_weapon_name:
                                    logger.debug(f"Matched by name: {event_weapon_name} at tick {kt_int}")
                                    event['victims'].append(victim)
                                    used_csv_indices.add(idx)
        
        # Update the kill flag based on whether any victims were assigned.
        event['kill'] = 1 if event['victims'] else 0
        logger.debug(f"C{collection_num_for_logging}: Final event: kill={event['kill']}, victims={event['victims']}")

        # If this event resulted in a kill, try to get skin info
        if event['kill'] == 1:
            # Iterate through the CSV kill entries that were matched to this event
            # This requires knowing which csv_kill_ticks were used.
            # We can iterate through used_csv_indices that were added *for this event*.
            # This is tricky because used_csv_indices is global for the assign_victims call.
            # A simpler way: if event['victims'] is populated, it means kills happened.
            # We need the specific kill_tick(s) for *these* victims.
            # The `csv_kill_ticks` and `csv_victims` are aligned.
            # We need to find the `csv_kill_ticks` for the `event['victims']`.

            for victim_index in event['victims']:
                try:
                    # Find the original CSV index for this victim to get the corresponding kill_tick
                    original_csv_idx_for_victim = -1
                    for i, v_csv_idx in enumerate(csv_victims):
                        if v_csv_idx == victim_index:
                            # Check if this csv_entry (i) was used for *this* event.
                            # This is still tricky. Let's assume any kill tick within the event's timeframe
                            # for the event's weapon is a candidate.
                            # The most reliable kill_tick is from the matched csv_kill_ticks.
                            # We need to iterate through the csv_kill_ticks that were *just now* associated with this event.

                            # Simplification: If a kill happened, use the event's start_tick for skin lookup,
                            # assuming the weapon at start_tick is the one that got the kill.
                            # This might not be 100% accurate if weapon switch happened mid-spray AND kill.
                            # A more robust way is to iterate through the kill_ticks that contributed to event['victims']
                            
                            # Let's find the kill_tick from csv_kill_ticks that corresponds to this victim_index
                            # and was part of this event.
                            # This requires a bit of reverse engineering from how victims were added.

                            # Iterate through all csv entries to find the one that added this victim_index
                            # This is inefficient. Let's refine.
                            # When a victim is added, we have `idx`. `csv_kill_ticks[idx]` is the kill tick.
                            
                            # The current structure adds victims to event['victims'] without storing the idx.
                            # We need to modify how victims are added or re-iterate.

                            # For now, let's assume the skin at the start of the fire sequence is representative
                            # if a kill occurred during it. This is an approximation.
                            # A better approach would be to get the skin at the *actual* kill_tick.

                            # Let's try to get the skin at the kill_tick from the CSV data that was matched.
                            # This means when `used_csv_indices.add(idx)` happens, `csv_kill_ticks[idx]` is the kill tick.
                            
                            # The logic for adding victims needs to be augmented to also collect skins at that point.
                            # This means passing `unique_weapon_skins` and `killer_steamid_str` deeper or doing it here.

                            # Let's do it here, after victims are assigned.
                            # We need to find which `csv_kill_ticks` correspond to `event['victims']`.
                            
                            # Create a list of (csv_kill_tick, csv_victim_index)
                            kill_tick_victim_pairs = []
                            for i_csv, v_csv in enumerate(csv_victims):
                                if v_csv in event['victims']: # if this victim from CSV is in our event's victims
                                    # and this csv entry was used (important to avoid re-processing)
                                    # This check is hard without knowing which idx was used for which victim in event['victims']
                                    # Let's assume if a victim is in event['victims'], a kill happened.
                                    kill_tick_for_skin = csv_kill_ticks[i_csv] # Get the kill tick for this victim

                                    killer_data_at_kill = df[
                                        (df['steamid'].astype(str) == killer_steamid_str) &
                                        (df['Tick'] == int(kill_tick_for_skin)) &
                                        (df['Alive'] == 1) # Ensure killer is alive
                                    ]

                                    if not killer_data_at_kill.empty:
                                        # Use original column names as fetched by the parser
                                        skin_name = killer_data_at_kill.iloc[0].get('active_weapon_skin')
                                        # stickers_list is expected to be a list of dictionaries
                                        stickers_data = killer_data_at_kill.iloc[0].get('weapon_stickers', []) 

                                        if skin_name and isinstance(skin_name, str) and skin_name.strip():
                                            valid_sticker_names = []
                                            seen_sticker_names_lower = set()
                                            
                                            if isinstance(stickers_data, list):
                                                for sticker_dict in stickers_data:
                                                    if isinstance(sticker_dict, dict):
                                                        sticker_name_raw = sticker_dict.get('name')
                                                        if sticker_name_raw and isinstance(sticker_name_raw, str):
                                                            sticker_name_stripped = sticker_name_raw.strip()
                                                            sticker_name_lower = sticker_name_stripped.lower()
                                                            
                                                            if sticker_name_lower and sticker_name_lower != "unknown" and \
                                                               sticker_name_lower not in seen_sticker_names_lower:
                                                                valid_sticker_names.append(sticker_name_stripped)
                                                                seen_sticker_names_lower.add(sticker_name_lower)
                                                            elif sticker_name_lower == "unknown":
                                                                logger.debug(f"C{collection_num_for_logging}: Ignored 'unknown' sticker for skin '{skin_name}'")
                                                            elif sticker_name_lower in seen_sticker_names_lower:
                                                                logger.debug(f"C{collection_num_for_logging}: Ignored duplicate sticker '{sticker_name_stripped}' for skin '{skin_name}'")
                                                        else:
                                                            logger.debug(f"C{collection_num_for_logging}: Sticker entry 'name' is missing or not a string: {sticker_dict}")
                                                    else:
                                                        logger.debug(f"C{collection_num_for_logging}: Sticker entry is not a dictionary: {sticker_dict}")
                                            else:
                                                logger.debug(f"C{collection_num_for_logging}: 'weapon_stickers' data is not a list for skin '{skin_name}': {stickers_data}")

                                            skin_entry_parts = [skin_name.strip()] + sorted(valid_sticker_names)
                                            skin_entry = ";".join(skin_entry_parts)
                                            
                                            if skin_entry not in unique_weapon_skins:
                                                unique_weapon_skins.add(skin_entry)
                                                logger.debug(f"C{collection_num_for_logging}: Added skin entry: {skin_entry} from kill_tick {kill_tick_for_skin}")
                                        elif skin_name: # Log if skin_name exists but is invalid (e.g. whitespace only)
                                            logger.debug(f"C{collection_num_for_logging}: Skipping skin entry for kill_tick {kill_tick_for_skin} due to invalid skin_name (e.g. whitespace only): '{skin_name}'")
                                    else:
                                        logger.debug(f"C{collection_num_for_logging}: No killer data or killer not alive at kill_tick {kill_tick_for_skin} for skin processing.")
                                    # Only process skin for the first time we identify this victim's kill tick in this event
                                    # This break ensures we don't re-process if the same victim_index appears multiple times in csv_victims
                                    # for different reasons but gets matched to the same event.
                                    break 
                except Exception as e_skin:
                    logger.error(f"C{collection_num_for_logging}: Error processing skin for victim {victim_index} at kill_tick {kill_tick_for_skin if 'kill_tick_for_skin' in locals() else 'unknown'}: {e_skin}")

    return fire_sequences
