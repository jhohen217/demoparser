from typing import Dict, List, Optional, Tuple
import pandas as pd
from demoparser2 import DemoParser
# Use standard Python exceptions instead of specialized ones
from interface.models.kill import Kill
from interface.models.collection import KillCollection
from interface.utils.calculations import (
    calculate_killer_radius,
    calculate_victims_radius,
    calculate_killer_move_distance
)
from interface.utils.parser_utils import (
    get_demo_info,
    get_player_info,
    get_round_info,
    get_death_events,
    get_kill_counts
)
from .csv_writer import CSVWriter
from interface.utils.logger import get_logger

# Set up logger
logger = get_logger(__file__)

class CollectionWriter:
    def __init__(self, demo_path: str, output_path: str):
        self.demo_path = demo_path
        self.parser = DemoParser(demo_path)
        self.csv_writer = CSVWriter(output_path)
        
        # Parse basic info
        self.demo_info = get_demo_info(self.parser, demo_path)
        self.player_info = get_player_info(self.parser)
        self.rounds = get_round_info(self.parser)
        self.death_events = get_death_events(self.parser)
        self.game_start_offset = self._get_game_start_offset() # Get game start offset
        
        # Assign kills to rounds based on tick (optimized)
        self._assign_kills_to_rounds()
        
        # Get kill counts using the improved round assignment
        self.kill_counts = get_kill_counts(self.death_events)
        
    def _assign_kills_to_rounds(self):
        """
        Assign each kill to its corresponding round based on tick.
        This is an optimized version that uses vectorized operations.
        """
        # Create a more memory-efficient approach by using interval lookup
        # Instead of storing every tick, we just store the round boundaries
        round_boundaries = []
        for round_info in self.rounds:
            round_num = round_info["Round"]
            start_tick = round_info["StartTick"]
            end_tick = round_info["EndTick"]
            round_boundaries.append((start_tick, end_tick, round_num))
        
        # Sort by start tick for faster lookup
        round_boundaries.sort(key=lambda x: x[0])
        
        # Create a vectorized function to find the round for a tick
        def get_round_for_tick(tick):
            for start, end, round_num in round_boundaries:
                if start <= tick <= end:
                    return round_num
            return None
        
        # Apply the function to all ticks in death_events
        self.death_events["correct_round"] = self.death_events["tick"].apply(get_round_for_tick)

    def _get_game_start_offset(self) -> float:
        """Parse round_start events to find the game_time of the first round."""
        try:
            # Explicitly request game_time in the parse_event call
            try:
                # Catch any exceptions that might occur during parse_event
                try:
                    round_df = self.parser.parse_event("round_start", other=["game_time"])
                except Exception as e:
                    logger.warning(f"Error parsing round_start events: {e}")
                    return 0.0
            except Exception as e:
                # This is a fallback in case the first exception handler fails
                logger.warning(f"Caught an exception when parsing 'round_start'. Defaulting GameStartOffset to 0.0. Error: {e}")
                return 0.0
            
            # Debug the returned data structure
            logger.debug(f"parse_event returned type: {type(round_df)}")
            if isinstance(round_df, list):
                logger.debug(f"List length: {len(round_df)}")
                if round_df and isinstance(round_df[0], pd.DataFrame):
                    logger.debug(f"First element type: {type(round_df[0])}, shape: {round_df[0].shape}")
                    logger.debug(f"Columns: {round_df[0].columns.tolist()}")
            elif isinstance(round_df, pd.DataFrame):
                logger.debug(f"DataFrame shape: {round_df.shape}")
                logger.debug(f"Columns: {round_df.columns.tolist()}")
            
            # Handle potential list return type
            if isinstance(round_df, list) and round_df and isinstance(round_df[0], pd.DataFrame):
                round_df = round_df[0]
            elif not isinstance(round_df, pd.DataFrame):
                logger.warning(f"parse_event for round_start returned unexpected type: {type(round_df)}. Defaulting GameStartOffset to 0.0")
                return 0.0

            if not round_df.empty:
                # Check if game_time column exists
                if "game_time" not in round_df.columns:
                    logger.warning(f"game_time column not found in round_start events. Available columns: {round_df.columns.tolist()}. Defaulting GameStartOffset to 0.0")
                    return 0.0
                
                # Get the first round's game_time
                first_round_time = round_df.iloc[0].get("game_time", 0.0)
                
                # Debug the extracted value
                logger.debug(f"Raw first_round_time value: {first_round_time}, type: {type(first_round_time)}")
                
                # Ensure it's a float, handle potential None or non-numeric types gracefully
                if first_round_time is None:
                    logger.warning("First round game_time is None. Defaulting GameStartOffset to 0.0")
                    return 0.0
                elif not isinstance(first_round_time, (int, float)):
                    try:
                        first_round_time = float(first_round_time)
                    except (ValueError, TypeError):
                        logger.warning(f"First round game_time is not numeric ({type(first_round_time)}). Defaulting GameStartOffset to 0.0")
                        return 0.0
                
                logger.info(f"Determined GameStartOffset: {first_round_time:.4f}")
                return float(first_round_time)
            else:
                logger.warning("No round_start events found. Defaulting GameStartOffset to 0.0")
                return 0.0
        except Exception as e:
            logger.error(f"Error parsing round_start events for GameStartOffset: {e}. Defaulting to 0.0")
            import traceback
            logger.error(traceback.format_exc())
            return 0.0

    def _create_kill_from_event(self, event: pd.Series) -> Kill:
        """Create a Kill object from a death event"""
        # Map weapon names to their correct IDs
        weapon_id_map = {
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
        
        # Get weapon name from the event
        weapon_name = event["weapon"].lower()
        
        # Get weapon ID from the map, or from attacker_item_def_idx if not in the map
        weapon_id = ""
        if weapon_name in weapon_id_map:
            weapon_id = weapon_id_map[weapon_name]
        elif "attacker_item_def_idx" in event:
            if pd.notna(event["attacker_item_def_idx"]):
                # Convert to integer and then to string to ensure it's a whole number
                weapon_id = str(int(event["attacker_item_def_idx"]))
                
        # Log the weapon name and ID for debugging
        logger.debug(f"Weapon: {weapon_name}, ID: {weapon_id}")
        
        return Kill(
            tick=event["tick"],
            killer_name=event["attacker_name"],
            killer_steamid=event["attacker_steamid"],
            killer_team=self._get_team_name(event["attacker_team_num"]),
            killer_weapon=event["weapon"].lower(),
            killer_weapon_id=weapon_id,
            killer_x=event["attacker_X"],
            killer_y=event["attacker_Y"],
            killer_z=event["attacker_Z"],
            killer_pitch=event["attacker_pitch"],
            killer_yaw=event["attacker_yaw"],
            victim_name=event["user_name"],
            victim_steamid=event["user_steamid"],
            victim_team=self._get_team_name(event["user_team_num"]),
            victim_x=event["user_X"],
            victim_y=event["user_Y"],
            victim_z=event["user_Z"],
            killer_index=self.player_info[self.player_info["steamid"].astype(str) == str(event["attacker_steamid"])].index[0] + 4,
            victim_index=self.player_info[self.player_info["steamid"].astype(str) == str(event["user_steamid"])].index[0] + 4,
            killer_is_controlling_bot=event.get("attacker_is_controlling_bot", False)
        )

    def _find_round_for_tick(self, tick: int) -> Optional[Dict[str, int]]:
        """Find the round info for a given tick"""
        for round_info in self.rounds:
            if round_info["StartTick"] <= tick <= round_info["EndTick"]:
                return round_info
        return None

    def _get_team_name(self, team_num: int) -> str:
        """Convert team number to team name"""
        return "T" if team_num == 2 else "CT"

    def _process_kill_sequence(self, events: pd.DataFrame) -> KillCollection:
        """Process a sequence of kills into a KillCollection"""
        # Sort events by tick to ensure chronological order
        events = events.sort_values("tick")
        
        # Create kills from all events (including team kills)
        # This matches the behavior of get_kill_counts in parser_utils.py
        kills = [self._create_kill_from_event(event) for _, event in events.iterrows()]

        if not kills:
            return None
        
        # Check if any kill in the sequence was made by the killer controlling a bot
        for kill_obj in kills:
            if kill_obj.killer_is_controlling_bot:
                # Log based on the first kill's info for consistency in identifying the sequence, but note the specific bot kill.
                logger.info(f"Skipping kill sequence by {kills[0].killer_name} (sequence starts tick {kills[0].tick}) because a kill (tick {kill_obj.tick}) was made while controlling a bot.")
                return None
            
        round_info = self._find_round_for_tick(kills[0].tick)
        
        # Determine collection type
        kill_count = len(kills)
        
        # Create a temporary collection to use its methods
        temp_collection = KillCollection(
            type="",
            collection_num=0,
            tick_duration=0,
            map_name="",
            killer_index=0,
            killer_team="",
            start_kill_tick=0,
            end_kill_tick=0,
            killer_name="",
            killer_steamid="",
            demo_name="",
            demo_path="",
            month="",
            killer_radius=0.0,
            victims_radius=0.0,
            killer_move_distance=0.0,
            victim_team="",
            round_start_tick=0,
            round_end_tick=0,
            round_freeze_end=0,
            round=0,
            weapons=[],
            weapons_id=[],  # Added weapons_id field
            kill_ticks=[],
            victim_indices=[],
            kills=kills
        )
        
        # Check for different collection types in order of priority
        if kill_count >= 3 and temp_collection.is_multi_kill():
            collection_type = "MULTI"
        elif kill_count == 5:
            collection_type = "ACE"
        elif kill_count == 4:
            collection_type = "QUAD"
        elif kill_count == 3:
            collection_type = "TRIPLE"
        elif kill_count == 2 and temp_collection.is_double_kill():
            collection_type = "DOUBLE"
        elif kill_count == 1 and temp_collection.is_single_kill():
            collection_type = "SINGLE"
        else:
            collection_type = "NORMAL"

        # Get killer's team and victim's team (all victims should be on same team)
        killer_team = kills[0].killer_team
        victim_team = kills[0].victim_team

        collection = KillCollection(
            type=collection_type,
            collection_num=0,  # Will be set later
            tick_duration=kills[-1].tick - kills[0].tick,
            map_name=self.demo_info["MapName"],
            killer_index=kills[0].killer_index,
            killer_team=killer_team,
            start_kill_tick=kills[0].tick,
            end_kill_tick=kills[-1].tick,
            killer_name=kills[0].killer_name,
            killer_steamid=kills[0].killer_steamid,
            demo_name=self.demo_info["DemoName"],
            demo_path=self.demo_info["DemoPath"],
            month=self.demo_info["Month"],
            killer_radius=0.0,  # Will be set by recalculate_stats
            victims_radius=0.0,  # Will be set by recalculate_stats
            killer_move_distance=0.0,  # Will be set by recalculate_stats
            victim_team=victim_team,
            round_start_tick=round_info["StartTick"],
            round_end_tick=round_info["EndTick"],
            round_freeze_end=round_info["RoundFreezeEnd"],
            round=round_info["Round"],
            weapons=[k.killer_weapon for k in kills],
            weapons_id=[k.killer_weapon_id for k in kills],  # Added weapons_id field
            kill_ticks=[k.tick for k in kills],
            victim_indices=[k.victim_index for k in kills],
            kills=kills
        )
        
        # Calculate all stats using the new centroid-based methods
        collection.recalculate_stats()
        return collection

    def process_collections(self) -> List[KillCollection]:
        """Process all kill collections from the demo"""
        collections = []
        collection_num = 1
        
        # Group deaths by correct round and killer
        grouped = self.death_events.dropna(subset=["correct_round"]).groupby(["correct_round", "attacker_steamid"])
        
        logger.info("Processing kill collections...")
        
        for (round_num, killer_id), group in grouped:
            # Process all groups, regardless of size
            # Check for multi-kills (3+ kills on same tick) or double-kills (2 kills on same tick)
            tick_counts = group["tick"].value_counts()
            has_multi = any(count >= 3 for count in tick_counts)
            has_double = any(count == 2 for count in tick_counts)
            
            # Process if:
            # 1. It's a multi-kill (3+ kills on same tick)
            # 2. It's a double-kill (2 kills on same tick)
            # 3. It has 3+ kills (TRIPLE, QUAD, ACE)
            # 4. It's a single kill that might pass the filter
            if has_multi or has_double or len(group) >= 3 or len(group) == 1:
                # Sort by tick to maintain chronological order
                group = group.sort_values("tick")
                collection = self._process_kill_sequence(group)
                if collection is None:
                    continue
                    
                # Only add collections with recognized types (skip NORMAL)
                if collection.type != "NORMAL":
                    collection.collection_num = collection_num
                    collections.append(collection)
                    collection_num += 1

        return collections

    def write(self) -> None:
        """Write all data to CSV file"""
        # Convert player info to expected format
        players = [
            {
                "name": row["name"],
                "steamid": row["steamid"],
                "index": idx + 4  # Player indices start at 4
            }
            for idx, row in self.player_info.iterrows()
        ]

        # Write all sections
        # CORRECTED: Only one call to write_demo_info, passing the offset
        self.csv_writer.write_demo_info(self.demo_info, self.kill_counts, self.game_start_offset) 
        self.csv_writer.write_rounds(self.rounds)
        self.csv_writer.write_players(players)
        
        # Process and write collections
        collections = self.process_collections()
        self.csv_writer.write_kill_collections(collections)
        
        # Write individual collection details
        for collection in collections:
            self.csv_writer.write_collection_details(collection.collection_num, collection.kills, collection.type)
            
        logger.info(f"Processed {len(collections)} kill collections.")
