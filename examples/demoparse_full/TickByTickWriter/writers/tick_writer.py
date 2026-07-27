import demoparser2
import pandas as pd
from typing import List, Dict, Optional, Union, Tuple # Added Union, Tuple
import os
from .mouse_velocity import calculate_mouse_velocity
from .weapon_fire import detect_weapon_switches, detect_weapon_fire_sequences
from .weapon_inspect import detect_weapon_inspect_sequences # Added import
from interface.utils.logger import get_logger
from interface.utils.config_cache import get_config

# Set up logger
logger = get_logger(__file__)

# Get config cache
config = get_config()

class TickWriter:
    def __init__(self, demo_path: str, padding: Union[int, str] = 256, track_all_players: int = None): # Changed padding type hint
        """
        Initialize the TickWriter with demo path and processing parameters.
        
        Args:
            demo_path (str): Path to the demo file
            padding (Union[int, str]): Number of ticks to pad before/after collection, or "all".
            track_all_players (int, optional): Whether to track all players (0=killer only, 1=all players).
                                              If None, reads from config.
        """
        self.parser = demoparser2.DemoParser(demo_path)
        self.padding = padding # Can be int or "all"
        
        # Get track_all_players from config if not provided
        logger.info(f"TickWriter.__init__ received track_all_players={track_all_players} (type: {type(track_all_players).__name__ if track_all_players is not None else 'None'})")
        
        if track_all_players is None:
            self.track_all_players = config.get("project.TickByTick.TrackAllPlayers", 0)
            logger.info(f"Using config value for track_all_players: {self.track_all_players}")
        else:
            # Ensure track_all_players is an integer
            try:
                self.track_all_players = int(track_all_players)
                logger.info(f"Converted track_all_players to int: {self.track_all_players}")
            except (ValueError, TypeError):
                logger.warning(f"Failed to convert track_all_players to int, using default value")
                self.track_all_players = 0
            
        logger.info(f"TickWriter initialized with track_all_players={self.track_all_players} (type: {type(self.track_all_players).__name__})")
        
    def filter_collections(self, collections: List[Dict], enabled_collections: Dict[str, bool] = None) -> List[Dict]:
        """
        Filter collections based on the enabled_collections settings.
        
        Args:
            collections (List[Dict]): List of kill collections
            enabled_collections (Dict[str, bool], optional): Dictionary of enabled collection types.
                If None, returns all collections.
            
        Returns:
            List[Dict]: Filtered list of collections
        """
        # If enabled_collections is provided, use it to filter
        if enabled_collections is not None:
            # Create a mapping between config keys and collection types
            type_mapping = {
                "ACES": "ACE",
                "QUADS": "QUAD",
                "TRIPLES": "TRIPLE",
                "MULTI": "MULTI",
                "SINGLES": "SINGLE",
                "DOUBLES": "DOUBLE"
            }
            
            # Debug log the enabled_collections
            logger.info(f"Raw enabled_collections: {enabled_collections}")
            
            # Create a list of enabled collection types (uppercase)
            enabled_types_from_config = [
                collection_type.upper() 
                for collection_type, enabled in enabled_collections.items() 
                if enabled
            ]
            
            # Debug log the enabled_types_from_config
            logger.info(f"Enabled types from config (uppercase): {enabled_types_from_config}")
            
            # Map the config keys to the actual collection types
            enabled_types = []
            for config_type in enabled_types_from_config:
                if config_type in type_mapping:
                    enabled_types.append(type_mapping[config_type])
                else:
                    enabled_types.append(config_type)
            
            logger.info(f"Filtering collections based on enabled types: {enabled_types}")
            
            # Filter collections by enabled types
            filtered = [c for c in collections if c["Type"].upper() in enabled_types]
            logger.info(f"Filtered {len(collections)} collections to {len(filtered)} collections")
            return filtered
        
        # If no enabled_collections provided, return all collections
        logger.warning("No enabled_collections provided, returning all collections")
        return collections

    def get_tick_data(self, start_tick: int, end_tick: int) -> pd.DataFrame:
        """
        Get player data for specified tick range.
        
        Args:
            start_tick (int): Starting tick (with padding applied)
            end_tick (int): Ending tick (with padding applied)
            
        Returns:
            pd.DataFrame: Player data for each tick
        """
        # Properties we want to collect each tick
        wanted_props = [
            "player_name", "active_weapon_name", "item_def_idx", "team_num",
            "X", "Y", "Z", "pitch", "yaw",
            "user_id", "active_weapon_ammo", "total_ammo_left",
            "is_in_reload", "is_scoped", "INSPECT",
            "is_airborne", "velocity", "velocity_X", "velocity_Y", "velocity_Z",
            "is_alive", "is_strafing", "is_walking", "is_defusing",
            "FORWARD", "LEFT", "RIGHT", "BACK", "FIRE",
            "player_steamid", "active_weapon_skin", "weapon_stickers"
        ]
        
        # Get data for tick range - exclude the end tick to avoid including first tick of next round
        ticks = list(range(start_tick, end_tick))
        df = self.parser.parse_ticks(
            wanted_props=wanted_props,
            ticks=ticks
        )
        
        # Clean up columns
        df = df.reset_index(drop=True)  # Drop the index column
        
        # Add tick column
        if 'tick' in df.columns:
            df = df.rename(columns={'tick': 'Tick'})
        else:
            # Calculate number of players per tick
            players_per_tick = len(df) / len(ticks)
            players_per_tick = int(players_per_tick)
            # Create tick column
            df['Tick'] = df.index // players_per_tick + start_tick
        
        # Drop unwanted columns
        if 'steamid' in df.columns and 'player_steamid' in df.columns:
            df = df.drop('steamid', axis=1)
        if 'tick' in df.columns:
            df = df.drop('tick', axis=1)
        if 'name' in df.columns:
            df = df.drop('name', axis=1)
        
        # Rename columns to match expected output format
        column_mapping = {
            'player_name': 'PlayerName',
            'active_weapon_name': 'Weapon',
            'item_def_idx': 'WeaponID',
            'team_num': 'Team',
            'X': 'PosX',
            'Y': 'PosY', 
            'Z': 'PosZ',
            'pitch': 'ViewPitch',
            'yaw': 'ViewYaw',
            'user_id': 'PlayerIndex',
            'active_weapon_ammo': 'Ammo',
            'is_in_reload': 'InReload',
            'is_scoped': 'Scoped',
            'INSPECT': 'Inspecting',
            'player_steamid': 'steamid',
            'is_airborne': 'Airborne',
            'velocity': 'Velocity',
            'velocity_X': 'VelocityX',
            'velocity_Y': 'VelocityY',
            'velocity_Z': 'VelocityZ',
            'is_alive': 'Alive',
            'is_strafing': 'Strafing',
            'is_walking': 'Walking',
            'is_defusing': 'Defusing',
            'FORWARD': 'FW',
            'LEFT': 'LF',
            'RIGHT': 'RT',
            'BACK': 'BK',
            'FIRE': 'FIRE',
            'total_ammo_left': 'AmmoLeft'
            # 'active_weapon_skin' and 'weapon_stickers' will be handled directly
            # without renaming through this main mapping, as they are for intermediate use.
        }
        
        # Only rename columns that exist
        rename_cols = {k: v for k, v in column_mapping.items() if k in df.columns}
        df = df.rename(columns=rename_cols)
        
        # Convert team numbers to names
        df['Team'] = df['Team'].map({2: 'T', 3: 'CT'})
        
        # Convert boolean columns to int
        bool_cols = ['InReload', 'Scoped', 'Inspecting', 'Airborne', 'Alive',
                    'Strafing', 'Walking', 'Defusing', 'FW', 'LF', 'RT', 'BK', 'FIRE']
        for col in bool_cols:
            if col in df.columns:
                # Convert to boolean then int, handling NaN values
                df[col] = df[col].map({True: 1, False: 0, None: 0})
                
        # Convert ammo columns to int
        ammo_cols = ['Ammo', 'AmmoLeft']
        for col in ammo_cols:
            if col in df.columns:
                df[col] = df[col].fillna(0).astype(int)
            
        # Handle velocity values - truncate to 2 decimal places
        velocity_cols = ['Velocity', 'VelocityX', 'VelocityY', 'VelocityZ']
        for col in velocity_cols:
            if col in df.columns:
                df[col] = df[col].fillna(0).round(2)
        
        # Handle dead players
        dead_mask = ~df['Alive'].astype(bool)
        df.loc[dead_mask, 'Weapon'] = 'DEAD'
        df.loc[dead_mask, ['PosX', 'PosY', 'PosZ', 'ViewPitch', 'ViewYaw', 'Ammo', 'AmmoLeft',
                          'InReload', 'Scoped', 'Inspecting', 'Airborne', 'Velocity', 'VelocityX', 'VelocityY', 'VelocityZ',
                          'MouseVelocity', 'Strafing', 'Walking', 'Defusing', 'FW', 'LF', 'RT', 'BK', 'FIRE']] = 0
        
        # Calculate mouse velocity
        df = calculate_mouse_velocity(df)
        
        # Ensure 'weapon_stickers' (original name) is a list, even if it's None or NaN.
        # This column is fetched by wanted_props but not part of the main column_mapping.
        if 'weapon_stickers' in df.columns:
            df['weapon_stickers'] = df['weapon_stickers'].apply(lambda x: x if isinstance(x, list) else [])
        else:
            # If the column wasn't fetched (e.g. older demo or parser issue), add it as empty lists.
            # This ensures weapon_fire.py doesn't fail if the column is missing.
            df['weapon_stickers'] = [[] for _ in range(len(df))]

        # Ensure 'active_weapon_skin' (original name) exists.
        if 'active_weapon_skin' not in df.columns:
            df['active_weapon_skin'] = "" # Add empty string if not present
        
        # The DataFrame `df` returned here will contain 'active_weapon_skin' and 'weapon_stickers'.
        # These columns will be used by `detect_weapon_fire_sequences`.
        # They will NOT be included in the final per-player tick output because the
        # `columns` list used in `process_collection` to create the `grouped` data
        # does not include them. No explicit drop is needed here.
        return df

    def process_collection(self, collection: Dict) -> Tuple[Dict[str, pd.DataFrame], int, int]: # Changed return type
        """
        Process a single collection and return tick data, ticks tracked, and padding value for header.
        
        Args:
            collection (Dict): Kill collection data
            
        Returns:
            Tuple[Dict[str, pd.DataFrame], int, int]: 
                - Player data grouped by SteamID
                - Number of ticks tracked
                - Padding value for header (-1 for "all", int otherwise)
        """
        start_tick = 0
        end_tick = 0
        ticks_tracked = 0
        padding_value_for_header = 0
        
        try:
            if self.padding == "all":
                # Use round start/end ticks for "all" padding
                if "RoundFreezeEnd" not in collection or "RoundEndTick" not in collection:
                    logger.error(f"Missing RoundFreezeEnd or RoundEndTick in collection for 'all' padding. CollectionNum: {collection.get('CollectionNum')}")
                    raise KeyError("RoundFreezeEnd or RoundEndTick missing for 'all' padding")
                
                try:
                    start_tick = int(collection["RoundFreezeEnd"])
                    end_tick = int(collection["RoundEndTick"]) + 450 - 3  # Modified: Subtract 3 to parse 1 less tick
                    padding_value_for_header = -1 # Indicate "all" was used
                    logger.info(f"Using 'all' padding: start={start_tick} (RoundFreezeEnd), end={end_tick} (RoundEndTick+450-3)")
                except (ValueError, TypeError) as e:
                    logger.error(f"Invalid RoundFreezeEnd or RoundEndTick value for 'all' padding: {e}. CollectionNum: {collection.get('CollectionNum')}")
                    raise ValueError("Invalid round tick values for 'all' padding") from e
            
            elif isinstance(self.padding, int):
                # Use standard integer padding
                if "StartKillTick" not in collection or "EndKillTick" not in collection:
                    logger.error(f"Missing StartKillTick or EndKillTick in collection for integer padding. CollectionNum: {collection.get('CollectionNum')}")
                    raise KeyError("StartKillTick or EndKillTick missing for integer padding")
                
                try:
                    start_tick = int(collection["StartKillTick"]) - self.padding
                    end_tick = int(collection["EndKillTick"]) + self.padding - 3  # Modified: Subtract 3 to parse 1 less tick
                    padding_value_for_header = self.padding
                    logger.info(f"Using integer padding {self.padding}: start={start_tick}, end={end_tick} (EndKillTick+padding-3)")
                except (ValueError, TypeError) as e:
                    logger.error(f"Invalid StartKillTick or EndKillTick value for integer padding: {e}. CollectionNum: {collection.get('CollectionNum')}")
                    raise ValueError("Invalid kill tick values for integer padding") from e
            else:
                # Invalid padding type
                logger.error(f"Invalid padding type: {type(self.padding)}. Must be int or 'all'.")
                raise TypeError(f"Invalid padding type: {type(self.padding)}")

            # Ensure start_tick is not negative
            if start_tick < 0:
                logger.warning(f"Calculated start_tick {start_tick} is negative. Setting to 0.")
                start_tick = 0
                
            # Calculate ticks tracked (requested range)
            ticks_tracked = end_tick - start_tick + 1
            if ticks_tracked < 0:
                 logger.warning(f"Calculated negative ticks_tracked ({ticks_tracked}). Start: {start_tick}, End: {end_tick}. Setting to 0.")
                 ticks_tracked = 0
                 # If ticks tracked is 0, we probably don't want to process further
                 if start_tick > end_tick:
                     logger.error(f"Start tick ({start_tick}) is greater than end tick ({end_tick}). Cannot process collection.")
                     # Return empty data, 0 ticks tracked, and padding value
                     return {}, 0, padding_value_for_header

        except (KeyError, TypeError, ValueError) as e:
            logger.error(f"Error calculating tick range for CollectionNum {collection.get('CollectionNum')}: {e}")
            # Return empty data, 0 ticks tracked, and the determined padding value (or 0 if error occurred early)
            return {}, 0, padding_value_for_header if 'padding_value_for_header' in locals() else 0
        
        # Get tick data for the calculated range
        df = self.get_tick_data(start_tick, end_tick)
        
        # If DataFrame is empty, return early
        if df.empty:
            logger.warning(f"No tick data found for range {start_tick} to {end_tick}. CollectionNum: {collection.get('CollectionNum')}")
            # Return empty data, 0 ticks tracked (actual), and padding value
            return {}, 0, padding_value_for_header
             
        # Calculate ACTUAL ticks tracked based on the data returned
        actual_ticks_tracked = 0 # Initialize
        try:
            min_actual_tick = df['Tick'].min()
            max_actual_tick = df['Tick'].max()
            actual_ticks_tracked = max_actual_tick - min_actual_tick + 1
            logger.info(f"Actual tick range in data: {min_actual_tick} - {max_actual_tick} ({actual_ticks_tracked} ticks)")
        except Exception as e:
            logger.error(f"Error calculating actual ticks tracked: {e}. Falling back to requested range count.")
            actual_ticks_tracked = ticks_tracked # Fallback to originally calculated ticks_tracked

        # Detect weapon switches for the killer
        killer_steamid = collection["SteamID"]
        logger.debug(f"Processing collection for killer with SteamID: {killer_steamid}")
        logger.debug(f"DataFrame contains {len(df)} rows with {len(df['steamid'].unique())} unique SteamIDs")
        
        weapon_switches = detect_weapon_switches(df, killer_steamid)
        logger.debug(f"Detected {len(weapon_switches)} weapon switches")
        
        # Add to collection metadata
        collection["WeaponSwitchTicks"] = weapon_switches
        
        # Detect weapon fire sequences
        kill_ticks = collection["KillTicks"] if isinstance(collection["KillTicks"], list) else []
        
        # Prepare collection arrays for weapon fire detection
        # Instead of attaching directly to DataFrame (which causes warnings), 
        # we'll create a dictionary of arrays and pass it to the function
        collection_arrays = {}
        
        if "WeaponsID" in collection and collection["WeaponsID"]:
            collection_arrays['weapons_id'] = collection["WeaponsID"]
            logger.debug(f"Using collection's WeaponsID for weapon fire detection: {collection['WeaponsID']}")
            
        if "KillTicks" in collection and collection["KillTicks"]:
            collection_arrays['kill_ticks'] = collection["KillTicks"]
            logger.debug(f"Using collection's KillTicks for weapon fire detection: {collection['KillTicks']}")
            
        if "VictimsIndex" in collection and collection["VictimsIndex"]:
            collection_arrays['victims_index'] = collection["VictimsIndex"]
            logger.debug(f"Using collection's VictimsIndex for weapon fire detection: {collection['VictimsIndex']}")
            
        # Add weapon names for name-based matching
        if "Weapons" in collection and collection["Weapons"]:
            collection_arrays['weapons'] = collection["Weapons"]
            logger.debug(f"Using collection's Weapons for weapon fire detection: {collection['Weapons']}")
        
        # For backward compatibility, also set DataFrame attributes (with warnings suppressed)
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            if "WeaponsID" in collection and collection["WeaponsID"]:
                df.collection_weapons_id = collection["WeaponsID"]
            if "KillTicks" in collection and collection["KillTicks"]:
                df.collection_kill_ticks = collection["KillTicks"]
            if "VictimsIndex" in collection and collection["VictimsIndex"]:
                df.collection_victims_index = collection["VictimsIndex"]
            if "Weapons" in collection and collection["Weapons"]:
                df.collection_weapons = collection["Weapons"]
        
        # Pass both DataFrame and collection arrays to the function
        # This function will now also return unique_weapon_skins
        fire_sequences, unique_weapon_skins = detect_weapon_fire_sequences(df, killer_steamid, kill_ticks, collection) # Pass collection for logging context
        logger.debug(f"Detected {len(fire_sequences)} fire sequences")
        
        # Add to collection
        collection["WeaponFireSequences"] = fire_sequences
        collection["UniqueWeaponSkins"] = unique_weapon_skins # Store the skins collected by weapon_fire.py

        # Detect weapon inspect sequences
        inspect_sequences = detect_weapon_inspect_sequences(df, killer_steamid)
        logger.debug(f"Detected {len(inspect_sequences)} inspect sequences")
        collection["WeaponInspectSequences"] = inspect_sequences
        
        # Only extract weapon IDs if they don't already exist or are empty
        if "WeaponsID" not in collection or not collection["WeaponsID"]:
            logger.debug(f"WeaponsID not found in collection or empty, extracting from tick data")
            # Extract weapon IDs for the collection
            weapon_ids = []
            if "KillTicks" in collection and isinstance(collection["KillTicks"], list):
                for kill_tick in collection["KillTicks"]:
                    # Find the killer's weapon at this kill tick
                    killer_rows = df[(df['steamid'].astype(str) == str(killer_steamid)) & (df['Tick'] == int(kill_tick))]
                    if not killer_rows.empty and 'WeaponID' in killer_rows.columns:
                        weapon_id = killer_rows.iloc[0]['WeaponID']
                        # Convert to integer if it's a number
                        if pd.notna(weapon_id) and isinstance(weapon_id, (int, float)):
                            weapon_id = int(weapon_id)
                        weapon_ids.append(weapon_id)
            
            # Add weapon IDs to collection
            collection["WeaponsID"] = weapon_ids
        else:
            logger.debug(f"Using existing WeaponsID from collection: {collection['WeaponsID']}")
        
        # Extract player team information
        player_teams = {}
        for steamid in df['steamid'].unique():
            player_rows = df[df['steamid'] == steamid]
            if not player_rows.empty:
                player_name = player_rows.iloc[0]['PlayerName']
                team = player_rows.iloc[0]['Team']
                player_teams[str(steamid)] = team
        
        # Add player teams to collection
        collection["player_teams"] = player_teams
        
        # Group by SteamID and include death frame
        grouped = {}
        columns = ['Tick', 'Weapon', 'WeaponID',
                  'PosX', 'PosY', 'PosZ', 'ViewPitch', 'ViewYaw',
                  'PlayerIndex', 'Ammo', 'InReload', 'Scoped',
                  'Inspecting', 'Airborne', 'Velocity', 'VelocityX', 'VelocityY', 'VelocityZ',
                  'MouseVelocity', 'Strafing', 'Walking', 'Defusing', 'FW', 'LF', 'RT', 'BK', 'FIRE', 'Alive']
        
        # Get list of SteamIDs to process based on track_all_players setting
        logger.info(f"Processing collection - track_all_players={self.track_all_players} (type: {type(self.track_all_players).__name__})")
        
        # Force track_all_players to be an integer to avoid type comparison issues
        try:
            track_all_players_int = int(self.track_all_players)
        except (ValueError, TypeError):
            logger.warning(f"Failed to convert track_all_players to int, using default value 0")
            track_all_players_int = 0
            
        logger.info(f"Converted track_all_players to int: {track_all_players_int}")
        
        if track_all_players_int == 0:
            # Only process the killer's data
            steamids_to_process = [killer_steamid]
            logger.info(f"Only processing data for killer (SteamID: {killer_steamid})")
        else:
            # Process all players' data
            steamids_to_process = df['steamid'].unique()
            logger.info(f"Processing data for all {len(steamids_to_process)} players (SteamIDs: {steamids_to_process})")
        
        # Log the unique SteamIDs in the DataFrame for debugging
        unique_steamids = df['steamid'].unique()
        logger.debug(f"Unique SteamIDs in DataFrame: {unique_steamids}")
        
        # Check if killer's SteamID is in the DataFrame
        killer_in_df = killer_steamid in unique_steamids
        logger.debug(f"Killer SteamID {killer_steamid} found in DataFrame: {killer_in_df}")
        
        # If killer's SteamID is not in the DataFrame, try converting types
        if not killer_in_df:
            # Try converting killer_steamid to int if it's a string
            if isinstance(killer_steamid, str) and killer_steamid.isdigit():
                int_killer_steamid = int(killer_steamid)
                killer_in_df = int_killer_steamid in unique_steamids
                logger.debug(f"Killer SteamID {int_killer_steamid} (as int) found in DataFrame: {killer_in_df}")
                if killer_in_df:
                    killer_steamid = int_killer_steamid
                    steamids_to_process = [int_killer_steamid]
            
            # Try converting DataFrame SteamIDs to strings
            if not killer_in_df:
                str_steamids = [str(sid) for sid in unique_steamids]
                killer_in_df = str(killer_steamid) in str_steamids
                logger.debug(f"Killer SteamID {killer_steamid} (as string) found in DataFrame: {killer_in_df}")
                
                # If still not found, log all SteamIDs for debugging
                if not killer_in_df:
                    logger.warning(f"Killer SteamID {killer_steamid} not found in DataFrame. Available SteamIDs: {unique_steamids}")
                    logger.warning(f"SteamID types - Killer: {type(killer_steamid)}, DataFrame: {[type(sid) for sid in unique_steamids]}")
        
        # First track all the players in the dataframe for whom we'll create data entries
        all_processed_players = set()
        
        for steamid in steamids_to_process:
            # Try both exact match and string conversion for robustness
            exact_match = df['steamid'] == steamid
            str_match = df['steamid'].astype(str) == str(steamid)
            combined_match = exact_match | str_match
            
            player_df = df[combined_match].copy()
            
            # Keep track of which players we've processed
            all_processed_players.add(str(steamid))
            # We want to include data for all players, even if they're dead the whole time
            # Only filter if we have some alive frames, otherwise include all frames
            has_alive_frames = (player_df['Alive'] == 1).any()
            
            if has_alive_frames:
                # Standard filtering: keep alive frames and death frames
                death_frames = (player_df['Alive'] == 0) & (player_df['Alive'].shift(1) == 1)
                keep_frames = (player_df['Alive'] == 1) | death_frames
                filtered_df = player_df[keep_frames]
            else:
                # Player is dead the whole time, so keep all frames (or at minimum the first one)
                # This ensures the player is represented in the output
                logger.info(f"Player {steamid} has no alive frames, including all frames")
                filtered_df = player_df
                
                # If we have a lot of frames for a dead player, just take a few
                if len(filtered_df) > 10:
                    # Take first, last, and some middle frames
                    indices = [0, len(filtered_df)-1]  # first and last
                    # Add some middle frames if there are many
                    if len(filtered_df) > 20:
                        step = len(filtered_df) // 5
                        middle_indices = list(range(step, len(filtered_df)-step, step))[:3]
                        indices.extend(middle_indices)
                    filtered_df = filtered_df.iloc[sorted(indices)]
            
            # Always include the player in the output, even if there are no frames
            # (create a minimal frame if needed)
            if filtered_df.empty:
                # Create a minimal frame for this player
                min_frame = pd.DataFrame(columns=columns)
                min_frame.loc[0, 'Tick'] = int(collection["StartKillTick"])
                min_frame.loc[0, 'Weapon'] = 'DEAD'
                min_frame.loc[0, 'Alive'] = 0
                min_frame.loc[0, 'PlayerIndex'] = player_df.iloc[0]['PlayerIndex'] if not player_df.empty and 'PlayerIndex' in player_df.columns else 0
                
                # Fill remaining columns with 0 or empty values
                for col in columns:
                    if col not in min_frame.columns or pd.isna(min_frame.loc[0, col]):
                        if col in ['WeaponID', 'PosX', 'PosY', 'PosZ', 'ViewPitch', 'ViewYaw',
                                   'Ammo', 'InReload', 'Scoped', 'Inspecting', 'Airborne',
                                   'Velocity', 'VelocityX', 'VelocityY', 'VelocityZ', 'MouseVelocity',
                                   'Strafing', 'Walking', 'Defusing', 'FW', 'LF', 'RT', 'BK', 'FIRE']:
                            min_frame.loc[0, col] = 0
                        else:
                            min_frame.loc[0, col] = ''
                
                filtered_df = min_frame
                
            # Add to grouped data
            grouped[str(steamid)] = filtered_df[columns]
        
        # If track_all_players is 1, ensure all players are in the grouped dictionary
        if track_all_players_int == 1:
            # Get a list of all players in the game
            all_players = set([str(sid) for sid in df['steamid'].unique()])
            missing_players = all_players - all_processed_players
            
            # Log how many players are in the data and how many we added
            logger.info(f"Complete processing: added {len(all_processed_players)} players out of {len(all_players)} total")
            if missing_players:
                logger.info(f"Adding {len(missing_players)} players that were missed: {missing_players}")
                # For each missing player, create a minimal data entry
                for missing_steamid in missing_players:
                    # Find this player's rows in the dataframe
                    player_exact_match = df['steamid'] == missing_steamid
                    player_str_match = df['steamid'].astype(str) == missing_steamid
                    player_combined_match = player_exact_match | player_str_match
                    
                    player_df = df[player_combined_match].copy()
                    
                    if not player_df.empty:
                        # We have data for this player, process it normally
                        
                        # We want to include data for all players, even if they're dead the whole time
                        # Only filter if we have some alive frames, otherwise include all frames
                        has_alive_frames = (player_df['Alive'] == 1).any()
                        
                        if has_alive_frames:
                            # Standard filtering: keep alive frames and death frames
                            death_frames = (player_df['Alive'] == 0) & (player_df['Alive'].shift(1) == 1)
                            keep_frames = (player_df['Alive'] == 1) | death_frames
                            filtered_df = player_df[keep_frames]
                        else:
                            # Player is dead the whole time, include all frames or a subset
                            filtered_df = player_df
                            
                            # If we have a lot of frames for a dead player, just take a few
                            if len(filtered_df) > 10:
                                # Take first, last, and some middle frames
                                indices = [0, len(filtered_df)-1]  # first and last
                                # Add some middle frames if there are many
                                if len(filtered_df) > 20:
                                    step = len(filtered_df) // 5
                                    middle_indices = list(range(step, len(filtered_df)-step, step))[:3]
                                    indices.extend(middle_indices)
                                filtered_df = filtered_df.iloc[sorted(indices)]
                        
                        # Add to grouped data dictionary
                        if not filtered_df.empty:
                            grouped[missing_steamid] = filtered_df[columns]
                    else:
                        # No data found for this player, create a minimal entry
                        min_frame = pd.DataFrame(columns=columns)
                        min_frame.loc[0, 'Tick'] = int(collection["StartKillTick"])
                        min_frame.loc[0, 'Weapon'] = 'DEAD'
                        min_frame.loc[0, 'Alive'] = 0
                        
                        # Try to get PlayerIndex from the collection info
                        for player_line in collection.get("players", []):
                            parts = player_line.split(',')
                            if len(parts) >= 2 and parts[1] == missing_steamid and len(parts) > 2:
                                min_frame.loc[0, 'PlayerIndex'] = parts[2]
                                break
                        
                        # If we couldn't get a PlayerIndex, use 0
                        if 'PlayerIndex' not in min_frame.columns or pd.isna(min_frame.loc[0, 'PlayerIndex']):
                            min_frame.loc[0, 'PlayerIndex'] = 0
                        
                        # Fill remaining columns with 0 or empty values
                        for col in columns:
                            if col not in min_frame.columns or pd.isna(min_frame.loc[0, col]):
                                if col in ['WeaponID', 'PosX', 'PosY', 'PosZ', 'ViewPitch', 'ViewYaw',
                                        'Ammo', 'InReload', 'Scoped', 'Inspecting', 'Airborne',
                                        'Velocity', 'VelocityX', 'VelocityY', 'VelocityZ', 'MouseVelocity',
                                        'Strafing', 'Walking', 'Defusing', 'FW', 'LF', 'RT', 'BK', 'FIRE']:
                                    min_frame.loc[0, col] = 0
                                else:
                                    min_frame.loc[0, col] = ''
                        
                        grouped[missing_steamid] = min_frame
        
        # Skin processing is now handled by detect_weapon_fire_sequences

        # Debug the final output
        logger.info(f"Returning data for {len(grouped)} players: {list(grouped.keys())}")
        # Return grouped data, ACTUAL ticks_tracked, and padding_value_for_header
        return grouped, actual_ticks_tracked, padding_value_for_header
