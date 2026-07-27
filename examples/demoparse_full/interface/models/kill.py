from dataclasses import dataclass
import math

@dataclass
class Kill:
    tick: int
    killer_name: str
    killer_steamid: str
    killer_team: str
    killer_weapon: str
    killer_weapon_id: str
    killer_x: float
    killer_y: float
    killer_z: float
    killer_pitch: float
    killer_yaw: float
    victim_name: str
    victim_steamid: str
    victim_team: str
    victim_x: float
    victim_y: float
    victim_z: float
    killer_index: int
    victim_index: int
    killer_is_controlling_bot: bool

    def distance_to_enemy(self) -> float:
        """Calculate the 3D distance between killer and victim"""
        return math.sqrt(
            (self.victim_x - self.killer_x)**2 +
            (self.victim_y - self.killer_y)**2 +
            (self.victim_z - self.killer_z)**2
        )
