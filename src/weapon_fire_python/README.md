# CS2 Weapon Fire Parser (Python)

Python implementation of weapon fire analysis with hit detection, based on the Rust version in `ParseGrenades_rust`.

## Overview

This parser analyzes CS2 demo files to extract weapon fire events for a specific player, including:
- Every shot fired
- Hit detection (matching with `player_hurt` events)
- Kill tracking (matching with `player_death` events)
- Damage dealt per shot
- Comprehensive accuracy statistics
- Weapon usage breakdown

## Features

- **Hit Detection**: Automatically correlates weapon fire events with player_hurt events within 2 ticks
- **Kill Tracking**: Identifies which shots resulted in kills
- **Statistics**: Provides detailed accuracy metrics including hit rate, kill rate, and total damage
- **Weapon Breakdown**: Shows usage statistics per weapon type
- **Tick Range Filtering**: Analyze specific portions of the demo
- **Text Output**: Generates formatted output file with all events and statistics

## Requirements

```bash
pip install demoparser2 pandas
```

## Usage

### Basic Configuration

Edit the `main()` function in `main.py` to configure:

```python
demo_path = r"D:\test3\1-1b6fdb50-b6ff-470d-9998-33d766679f52.dem"
tick_start = 8460
tick_end = 24117
target_steamid = 76561198161305261
```

### Run the Parser

```bash
python main.py
```

### Output

The parser generates:
1. **Console Output**: Summary of first 20 events and statistics
2. **weapon_fire.txt**: Complete log of all events with full statistics

## Output Format

### Event Data

Each weapon fire event includes:
- **Tick**: Game tick when shot was fired
- **Weapon**: Weapon name (e.g., `weapon_m4a1`)
- **User**: Player name who fired the shot
- **Hit Player**: Name of player hit (or "MISS")
- **Victim SteamID**: SteamID of hit player
- **Damage**: Damage dealt
- **Kill**: Whether the shot resulted in a kill

### Statistics

- **Total Shots**: Number of weapon fire events
- **Hits**: Shots that hit a player
- **Kills**: Shots that resulted in kills
- **Misses**: Shots that didn't hit
- **Hit Rate**: Percentage of shots that hit
- **Kill Rate**: Percentage of shots that resulted in kills
- **Total Damage**: Sum of all damage dealt
- **Weapon Usage**: Breakdown by weapon type

## Example Output

```
=== CS2 Weapon Fire Events with Hit Detection ===
Generated: 2025-10-23 07:39:46 UTC
Total weapon fire events: 26

Tick       Weapon                    User                 Hit Player                     Damage     Kill      
============================================================================================================
23914      weapon_m4a1               Knothsa              MISS                           -          NO        
23920      weapon_m4a1               Knothsa              ThatRealNeat                   126        YES       
23926      weapon_m4a1               Knothsa              MISS                           -          NO        
...

ACCURACY STATISTICS:
------------------------------------------------------------
Total Shots:  26
Hits:         9
Kills:        4
Misses:       17
Hit Rate:     34.6%
Kill Rate:    15.4%
Total Damage: 476
```

## Implementation Details

### Event Correlation

The parser uses a 2-tick window to correlate events:
1. Parses `weapon_fire`, `player_hurt`, and `player_death` events
2. For each weapon_fire event, searches for matching player_hurt within +2 ticks
3. If a hurt event is found, checks for matching player_death to determine kills
4. Uses SteamID matching to ensure correct player correlation

### Performance

The parser uses three event queries:
- `weapon_fire` events with player properties
- `player_hurt` events with player properties
- `player_death` events with player properties

All events are parsed in a single pass using `parse_events()` for efficiency.

## Comparison with Rust Version

This Python implementation provides identical functionality to the Rust version in `ParseGrenades_rust`, with these differences:

**Similarities:**
- Same event correlation logic (2-tick window)
- Same output format
- Same statistics calculations
- Same hit detection and kill tracking

**Differences:**
- Uses demoparser2 Python API instead of Rust parser
- Leverages pandas DataFrames for event processing
- Single-pass parsing (vs 3-pass in Rust version)
- Simplified configuration (no command-line parsing)

## API Usage

The parser can also be used as a library:

```python
from main import parse_weapon_fire, display_summary, write_output

# Parse events
events = parse_weapon_fire(
    demo_path="path/to/demo.dem",
    target_steamid=76561198161305261,
    tick_start=0,
    tick_end=100000
)

# Display to console
display_summary(events)

# Write to file
write_output(events, "output.txt")
```

## Data Structure

The `WeaponFireEvent` class contains:
```python
class WeaponFireEvent:
    tick: int                          # Game tick
    weapon: str                        # Weapon name
    user_steamid: int                  # Shooter's SteamID
    user_name: str                     # Shooter's name
    hit_player: Optional[str]          # Hit player's name (None if miss)
    hit_player_steamid: Optional[int]  # Hit player's SteamID
    damage: int                        # Damage dealt (0 if miss)
    is_kill: bool                      # True if shot resulted in kill
```

## Notes

- The parser automatically filters events to only show the target player's shots
- Hit detection is based on temporal proximity (within 2 ticks)
- Multiple hits in the same tick window will only show the first match
- Weapon itemid is not available in weapon_fire events (unlike some other event types)

## License

Part of the demoparser project. See main repository for license details.
