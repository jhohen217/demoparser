import pandas as pd
from typing import Dict, List
import os
from interface.utils.logger import get_logger

# Set up logger
logger = get_logger(__file__)

class CSVWriter:
    def write_collection(self, collection: Dict, tick_data: Dict[str, pd.DataFrame], output_path: str, ticks_tracked: int, padding_for_header: int, game_start_offset: float) -> None: # Renamed to game_start_offset
        """
        Write a kill collection and its tick data to a CSV file.
        
        Args:
            collection (Dict): Kill collection metadata
            tick_data (Dict[str, pd.DataFrame]): Tick data grouped by SteamID
            output_path (str): Path to write the CSV file
            ticks_tracked (int): Total number of ticks included in the data sections
            padding_for_header (int): Padding value to write in the header (-1 for "all")
            game_start_offset (float): The game time of the first round start event.
        """
        # If there is no tick data, log it and do not write the file.
        if not tick_data:
            logger.warning(f"No tick data provided for collection. Skipping file write for: {output_path}")
            return

        # Ensure output directory exists
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        
        logger.info(f"Writing collection data to: {output_path}")
        
        with open(output_path, 'w', newline='') as f:
            # Write kill collection metadata
            f.write("[KILL_COLLECTION]\n")
            metadata_fields = [
                "Type", "CollectionNum", "TickDuration", "MapName",
                "KillerIndex", "KillerTeam", "StartKillTick", "EndKillTick",
                "KillerName", "SteamID", "DemoName", "DemoPath", "Month", "KillerRadius",
                "VictimsRadius", "KillerMoveDistance", "VictimTeam",
                "RoundStartTick", "RoundEndTick", "RoundFreezeEnd", "Round",
                "Weapons", "WeaponsID", "KillTicks", "VictimsIndex", "WeaponSwitchTicks",
                "Padding", "TicksTracked", "GameStartOffset" # Renamed to GameStartOffset
            ]
            
            # Add the new fields to the collection dictionary before writing
            collection["Padding"] = padding_for_header
            collection["TicksTracked"] = ticks_tracked
            collection["GameStartOffset"] = f"{game_start_offset:.4f}" # Add formatted GameStartOffset
            
            for field in metadata_fields:
                if field in collection:
                    value = collection[field]
                    # Format array values without spaces and with semicolons
                    if field in ["Weapons", "WeaponsID", "KillTicks", "VictimsIndex", "WeaponSwitchTicks"] and isinstance(value, list):
                        value = f"[{';'.join(str(x) for x in value)}]"
                    # Convert team names
                    elif field in ["KillerTeam", "VictimTeam"]:
                        value = "T" if value == "TERRORIST" else value
                    f.write(f"{field},{value}\n")
            f.write("\n")
            
            # Write players section
            f.write("[PLAYERS]\n")
            f.write("PlayerName,SteamID,KillerIndex,Team\n")
            if "players" in collection:
                for player_line in collection["players"]:
                    parts = player_line.split(',')
                    if len(parts) >= 2:
                        player_name = parts[0]
                        steamid = parts[1]
                        killer_index = parts[2] if len(parts) > 2 else ""
                        
                        # Get team from player_teams if available
                        team = ""
                        if "player_teams" in collection and steamid in collection["player_teams"]:
                            team = collection["player_teams"][steamid]
                        
                        f.write(f"{player_name},{steamid},{killer_index},{team}\n")
            f.write("\n")
            
            # Write weapon fire section
            if "WeaponFireSequences" in collection and collection["WeaponFireSequences"]:
                f.write("[WEAPON_FIRE]\n")
                f.write("start,end,weapon,weaponID,BulletsUsed,kill,victims\n")
                
                for sequence in collection["WeaponFireSequences"]:
                    weapon_id = sequence.get('weapon_id', "")
                    # Format victims list as a semicolon-separated string inside brackets
                    victims_str = f"[{';'.join(str(v) for v in sequence.get('victims', []))}]"
                    f.write(f"{sequence['start']},{sequence['end']},{sequence['weapon']},{weapon_id},{sequence['bullets_used']},{sequence['kill']},{victims_str}\n")
                
                f.write("\n")

            # Write weapon inspect section
            if "WeaponInspectSequences" in collection and collection["WeaponInspectSequences"]:
                f.write("[WEAPON_INSPECTS]\n")
                f.write("Tick,Weapon,WeaponID\n")
                
                for inspect_event in collection["WeaponInspectSequences"]:
                    tick = inspect_event.get('Tick', '')
                    weapon = inspect_event.get('Weapon', '')
                    weapon_id = inspect_event.get('WeaponID', '')
                    f.write(f"{tick},{weapon},{weapon_id}\n")
                
                f.write("\n")

            # Write SKINS section
            if "UniqueWeaponSkins" in collection and collection["UniqueWeaponSkins"]:
                f.write("[SKINS]\n")
                # Sort the skins for consistent output order, though set itself is unordered
                sorted_skins = sorted(list(collection["UniqueWeaponSkins"]))
                for skin_entry in sorted_skins:
                    f.write(f"[{skin_entry}]\n") # Enclose each entry in []
                f.write("\n")
            
            # Write per-player tick data sections
            for steamid, df in tick_data.items():
                f.write(f"[{steamid}]\n")
                
                # Write header
                columns = [
                    "Tick", "Weapon", "WeaponID",
                    "PosX", "PosY", "PosZ", "ViewPitch", "ViewYaw",
                    "PlayerIndex", "Ammo", "InReload", "Scoped",
                    "Inspecting", "Airborne", "Velocity", "VelocityX", "VelocityY", "VelocityZ",
                    "MouseVelocity", "Strafing", "Walking", "Defusing", "FW", "LF", "RT", "BK", "FIRE", "Alive"
                ]
                f.write(",".join(columns) + "\n")
                
                # Write data
                for _, row in df.iterrows():
                    values = []
                    for col in columns:
                        val = row[col]
                        # Handle velocity values - truncate to 2 decimal places
                        if col in ['Velocity', 'VelocityX', 'VelocityY', 'VelocityZ'] and pd.notna(val):
                            val = f"{float(val):.2f}"
                        # Handle boolean values
                        elif col in ['Strafing', 'Walking', 'Defusing', 'FW', 'LF', 'RT', 'BK', 'FIRE']:
                            val = '1' if pd.notna(val) and val else '0'
                        # Handle WeaponID - convert to integer if it's a number
                        elif col == 'WeaponID' and pd.notna(val) and isinstance(val, (int, float)):
                            val = str(int(val))
                        values.append(str(val))
                    f.write(",".join(values) + "\n")
                f.write("\n")

    def get_output_path(self, collection: Dict, output_dir: str) -> str:
        """
        Generate the output path for a collection following the naming convention:
        {TYPE}_{MAP}_{DEMONAME}_{COLLECTIONNUM}.csv
        
        Args:
            collection (Dict): Kill collection data
            output_dir (str): Directory to write output files
            
        Returns:
            str: Full path for the output CSV file
        """
        # Extract components for filename
        collection_type = collection["Type"]
        map_name = collection["MapName"].split("/")[-1]  # Remove any path components
        if map_name.startswith("de_"):
            map_name = map_name[3:]  # Remove "de_" prefix
        demo_name = collection["DemoName"].replace(".dem", "")
        collection_num = collection["CollectionNum"]
        player_index = collection["KillerIndex"]  # Add player index
        
        # Create filename with player index
        filename = f"{collection_type}_{map_name}_{demo_name}_{collection_num}_{player_index}.csv"
        
        return os.path.join(output_dir, filename)
