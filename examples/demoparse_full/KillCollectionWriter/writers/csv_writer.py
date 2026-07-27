from typing import Dict, List
import csv
from interface.models.kill import Kill
from interface.models.collection import KillCollection

class CSVWriter:
    def __init__(self, output_path: str):
        self.output_path = output_path

    def write_demo_info(self, demo_info: Dict[str, str], kill_counts: Dict[str, int], game_start_offset: float) -> None: # Renamed to game_start_offset
        """Write demo information section"""
        with open(self.output_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(['[DEMO_INFO]'])
            
            # Write demo info
            for key, value in demo_info.items():
                writer.writerow([key, value])
                
            # Write GameStartOffset
            writer.writerow(['GameStartOffset', f"{game_start_offset:.4f}"]) # Write GameStartOffset
            
            # Write kill counts
            for key, value in kill_counts.items():
                writer.writerow([key, value])
            
            writer.writerow([])  # Empty row for separation

    def write_rounds(self, rounds: List[Dict[str, int]]) -> None:
        """Write rounds information section"""
        with open(self.output_path, 'a', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(['[ROUNDS]'])
            writer.writerow(['Round', 'StartTick', 'EndTick', 'RoundFreezeEnd'])
            
            for round_info in rounds:
                writer.writerow([
                    round_info['Round'],
                    round_info['StartTick'],
                    round_info['EndTick'],
                    round_info['RoundFreezeEnd']
                ])
            
            writer.writerow([])

    def write_players(self, players: List[Dict[str, str]]) -> None:
        """Write players information section"""
        with open(self.output_path, 'a', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(['[PLAYERS]'])
            writer.writerow(['PlayerName', 'SteamID', 'KillerIndex'])
            
            for player in players:
                writer.writerow([
                    player['name'],
                    player['steamid'],
                    player['index']
                ])
            
            writer.writerow([])

    def write_kill_collections(self, collections: List[KillCollection]) -> None:
        """Write kill collections summary section"""
        with open(self.output_path, 'a', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(['[KILL_COLLECTIONS]'])
            writer.writerow([
                'Type', 'CollectionNum', 'TickDuration', 'MapName', 'KillerIndex',
                'KillerTeam', 'StartKillTick', 'EndKillTick', 'KillerName', 'SteamID',
                'DemoName', 'Month', 'KillerRadius', 'VictimsRadius', 'KillerMoveDistance',
                'VictimTeam', 'RoundStartTick', 'RoundEndTick', 'RoundFreezeEnd',
                'Round', 'Weapons', 'WeaponsID', 'KillTicks', 'VictimsIndex', 'TickParsed'
            ])
            
            for collection in collections:
                writer.writerow([
                    collection.type,
                    collection.collection_num,
                    collection.tick_duration,
                    collection.map_name,
                    collection.killer_index,
                    collection.killer_team,
                    collection.start_kill_tick,
                    collection.end_kill_tick,
                    collection.killer_name,
                    collection.killer_steamid,
                    collection.demo_name,
                    collection.month,
                    str(collection.killer_radius),
                    str(collection.victims_radius),
                    str(collection.killer_move_distance),
                    collection.victim_team,
                    collection.round_start_tick,
                    collection.round_end_tick,
                    collection.round_freeze_end,
                    collection.round,
                    f"[{';'.join(collection.weapons)}]",
                    f"[{';'.join(collection.weapons_id)}]",  # Added WeaponsID
                    f"[{';'.join(map(str, collection.kill_ticks))}]",
                    f"[{';'.join(map(str, collection.victim_indices))}]",
                    "0"  # Default TickParsed value is 0
                ])
            
            writer.writerow([])

    def write_collection_details(self, collection_num: int, kills: List[Kill], collection_type: str = None) -> None:
        """Write detailed information for a specific kill collection"""
        with open(self.output_path, 'a', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow([f'[COLLECTION {collection_num}]'])
            writer.writerow([
                'Type', 'KillTick', 'KillerName', 'KillerSteamid', 'PlayerTeam',
                'PlayerWeapon', 'PlayerWeaponID', 'PlayerPosX', 'PlayerPosY', 'PlayerPosZ',
                'PlayerViewPitch', 'PlayerViewYaw', 'VictimName', 'VictimSteamid',
                'VictimTeam', 'VictimPosX', 'VictimPosY', 'VictimPosZ',
                'DistanceToEnemy', 'TicksSinceLastKill', 'DistanceMovedSinceLastKill',
                'KillerIndex', 'VictimIndex'
            ])
            
            prev_kill = None
            for kill in kills:
                ticks_since = 0
                distance_moved = 0.0
                if prev_kill:
                    from interface.utils.calculations import calculate_movement_since_last_kill
                    ticks_since, distance_moved = calculate_movement_since_last_kill(kill, prev_kill)
                
                # Determine type based on number of kills and timing
                kill_type = 'NORMAL'
                if len(kills) == 5:
                    kill_type = 'ACE'
                elif len(kills) == 4:
                    kill_type = 'QUAD'
                elif len(kills) == 3:
                    kill_type = 'TRIPLE'
                elif len(kills) >= 3 and len(set(k.tick for k in kills[:3])) == 1:
                    kill_type = 'MULTI'
                elif len(kills) == 2 and kills[0].tick == kills[1].tick:
                    kill_type = 'DOUBLE'
                elif len(kills) == 1 and collection_type == 'SINGLE':
                    kill_type = 'SINGLE'
                
                writer.writerow([
                    kill_type,
                    kill.tick,
                    kill.killer_name,
                    kill.killer_steamid,
                    kill.killer_team,
                    kill.killer_weapon,
                    kill.killer_weapon_id,  # Added PlayerWeaponID
                    str(kill.killer_x),
                    str(kill.killer_y),
                    str(kill.killer_z),
                    str(kill.killer_pitch),
                    str(kill.killer_yaw),
                    kill.victim_name,
                    kill.victim_steamid,
                    kill.victim_team,
                    str(kill.victim_x),
                    str(kill.victim_y),
                    str(kill.victim_z),
                    str(kill.distance_to_enemy()),
                    ticks_since,
                    str(distance_moved),
                    kill.killer_index,
                    kill.victim_index
                ])
                prev_kill = kill
