import math
from typing import List, Tuple
from ..models.kill import Kill

def calculate_3d_distance(x1: float, y1: float, z1: float, x2: float, y2: float, z2: float) -> float:
    """Calculate the 3D distance between two points"""
    return math.sqrt((x2 - x1)**2 + (y2 - y1)**2 + (z2 - z1)**2)

def calculate_centroid(points: List[Tuple[float, float, float]]) -> Tuple[float, float, float]:
    """Calculate the average position (centroid) of a set of points"""
    if not points:
        return (0.0, 0.0, 0.0)
    
    sum_x = sum(p[0] for p in points)
    sum_y = sum(p[1] for p in points)
    sum_z = sum(p[2] for p in points)
    count = len(points)
    
    return (sum_x / count, sum_y / count, sum_z / count)

def calculate_max_distance_from_centroid(points: List[Tuple[float, float, float]], centroid: Tuple[float, float, float]) -> float:
    """Calculate the maximum distance from any point to the centroid"""
    if not points:
        return 0.0
    
    max_distance = 0.0
    for point in points:
        distance = calculate_3d_distance(
            centroid[0], centroid[1], centroid[2],
            point[0], point[1], point[2]
        )
        max_distance = max(max_distance, distance)
    
    return round(max_distance, 2)

def calculate_killer_radius(kills: List[Kill]) -> float:
    """Calculate the radius of killer positions from their centroid"""
    if len(kills) < 2:
        return 0.0
    
    killer_positions = [(k.killer_x, k.killer_y, k.killer_z) for k in kills]
    centroid = calculate_centroid(killer_positions)
    return calculate_max_distance_from_centroid(killer_positions, centroid)

def calculate_victims_radius(kills: List[Kill]) -> float:
    """Calculate the radius of victim positions from their centroid"""
    if len(kills) < 2:
        return 0.0
    
    victim_positions = [(k.victim_x, k.victim_y, k.victim_z) for k in kills]
    centroid = calculate_centroid(victim_positions)
    return calculate_max_distance_from_centroid(victim_positions, centroid)

def calculate_killer_move_distance(kills: List[Kill]) -> float:
    """Calculate the total distance moved by the killer during the collection"""
    if len(kills) < 2:
        return 0.0
    
    # Sort kills by tick to ensure chronological order
    sorted_kills = sorted(kills, key=lambda k: k.tick)
    
    total_distance = 0.0
    for i in range(1, len(sorted_kills)):
        distance = calculate_3d_distance(
            sorted_kills[i-1].killer_x, sorted_kills[i-1].killer_y, sorted_kills[i-1].killer_z,
            sorted_kills[i].killer_x, sorted_kills[i].killer_y, sorted_kills[i].killer_z
        )
        total_distance += distance
    return round(total_distance, 2)

def calculate_movement_since_last_kill(current_kill: Kill, previous_kill: Kill) -> Tuple[int, float]:
    """Calculate ticks and distance since last kill"""
    ticks_since = current_kill.tick - previous_kill.tick
    distance_moved = calculate_3d_distance(
        previous_kill.killer_x, previous_kill.killer_y, previous_kill.killer_z,
        current_kill.killer_x, current_kill.killer_y, current_kill.killer_z
    )
    return ticks_since, round(distance_moved, 2)
