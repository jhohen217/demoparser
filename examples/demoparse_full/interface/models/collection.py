from dataclasses import dataclass
from typing import List, Tuple
from .kill import Kill
from ..utils.calculations import (
    calculate_centroid,
    calculate_max_distance_from_centroid,
    calculate_killer_radius,
    calculate_victims_radius,
    calculate_killer_move_distance
)
from ..utils.single_filter import filter_single_collection

@dataclass
class KillCollection:
    type: str  # ACE, QUAD, TRIPLE, MULTI
    collection_num: int
    tick_duration: int
    map_name: str
    killer_index: int
    killer_team: str
    start_kill_tick: int
    end_kill_tick: int
    killer_name: str
    killer_steamid: str
    demo_name: str
    demo_path: str
    month: str
    killer_radius: float
    victims_radius: float
    killer_move_distance: float
    victim_team: str
    round_start_tick: int
    round_end_tick: int
    round_freeze_end: int
    round: int
    weapons: List[str]
    weapons_id: List[str]  # New field for weapon IDs
    kill_ticks: List[int]
    victim_indices: List[int]
    kills: List[Kill]

    @property
    def kill_count(self) -> int:
        return len(self.kills)

    def is_multi_kill(self) -> bool:
        """Check if this is a multi-kill (3+ kills on same tick)"""
        if len(self.kills) < 3:
            return False
        # Count occurrences of each tick
        tick_counts = {}
        for kill in self.kills:
            tick_counts[kill.tick] = tick_counts.get(kill.tick, 0) + 1
        # Check if any tick has 3 or more kills
        return any(count >= 3 for count in tick_counts.values())
        
    def is_double_kill(self) -> bool:
        """Check if this is a double-kill (exactly 2 kills on same tick)"""
        if len(self.kills) != 2:
            return False
        return self.kills[0].tick == self.kills[1].tick
        
    def is_single_kill(self) -> bool:
        """
        Check if this is a single kill that passes the filter.
        A kill is classified as SINGLE only if:
        1. There is exactly 1 kill in the collection
        2. It passes the custom filter defined in single_filter.py
        """
        return filter_single_collection(self.kills)

    @property
    def killer_centroid(self) -> Tuple[float, float, float]:
        """Calculate the average position of the killer during the collection"""
        killer_positions = [(k.killer_x, k.killer_y, k.killer_z) for k in self.kills]
        return calculate_centroid(killer_positions)

    @property
    def victims_centroid(self) -> Tuple[float, float, float]:
        """Calculate the average position of the victims during the collection"""
        victim_positions = [(k.victim_x, k.victim_y, k.victim_z) for k in self.kills]
        return calculate_centroid(victim_positions)

    def recalculate_stats(self) -> None:
        """Recalculate all collection statistics"""
        self.killer_radius = calculate_killer_radius(self.kills)
        self.victims_radius = calculate_victims_radius(self.kills)
        self.killer_move_distance = calculate_killer_move_distance(self.kills)
