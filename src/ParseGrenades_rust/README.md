# ParseGrenades - Rust Implementation

A Rust implementation of the `parse_grenades()` functionality for CS2 demo files. This tool parses grenade trajectories from demo files, tracking all grenade movements with full 3D coordinates.

## Features

- Parse all grenade types: Smoke, HE, Flashbang, Molotov, Incendiary, Decoy
- Track grenade trajectories with 3D coordinates (X, Y, Z) for each tick
- Support for tick range filtering
- Group grenades by entity_id to track individual grenades
- Display thrower information (name, SteamID)
- Export detailed trajectory data to text file

## Building

```bash
cd src/ParseGrenades_rust
cargo build --release
```

## Usage

### Basic Usage

The program is configured to parse the demo file at the path specified in `main.rs`:

```bash
cargo run --release
```

### Customizing Tick Range

Edit the `main.rs` file to change the tick range:

```rust
let tick_start = 0;
let tick_end = 100000;  // Adjust to your needs
```

### Customizing Demo Path

Edit the `main.rs` file to change the demo file path:

```rust
let demo_path = r"C:\path\to\your\demo.dem";
```

## Output

The program produces two types of output:

### 1. Console Output

Displays a summary table showing:
- Entity ID (unique identifier for each grenade)
- Grenade Type
- Thrower name
- Thrower SteamID
- Number of trajectory points

Example:
```
Entity ID  Grenade Type         Thrower                  SteamID         Points    
280        SmokeGrenade         PlayerName               76561198000000  45        
285        CHEGrenadeProjectile PlayerName2              76561198000001  32        
```

### 2. File Output

Creates `grenade_trajectories_output.txt` with detailed trajectory data for each grenade:
- Complete trajectory with tick-by-tick coordinates
- Thrower information
- Tick range for each grenade

Example:
```
====================================================================================================
GRENADE #280 - SmokeGrenade
Thrower: PlayerName (SteamID: 76561198000000)
Total trajectory points: 45
Tick range: 5920 to 5964
----------------------------------------------------------------------------------------------------
Tick       X               Y               Z              
----------------------------------------------------------------------------------------------------
5920       694.50          2116.91         258.72         
5921       698.34          2118.45         260.15         
...
```

## Comparison with Python/JavaScript Versions

This Rust implementation provides equivalent functionality to:

### Python
```python
from demoparser2 import DemoParser
parser = DemoParser("demo.dem")
df = parser.parse_grenades()
```

### JavaScript
```javascript
const {parseGrenades} = require('@laihoe/demoparser2');
const grenades = parseGrenades("demo.dem");
```

## Output Format

The output includes the following fields for each grenade trajectory point:

| Field           | Type   | Description                                    |
|-----------------|--------|------------------------------------------------|
| tick            | i32    | Game tick number                               |
| entity_id       | i32    | Unique identifier for the grenade              |
| grenade_type    | String | Type of grenade (e.g., "SmokeGrenade")        |
| thrower_steamid | u64    | SteamID of the player who threw the grenade   |
| thrower_name    | String | Name of the player who threw the grenade      |
| x               | f32    | X coordinate in game world                     |
| y               | f32    | Y coordinate in game world                     |
| z               | f32    | Z coordinate in game world                     |

## Grenade Types

The parser recognizes the following grenade types:
- `SmokeGrenade` - Smoke grenades
- `CHEGrenadeProjectile` - High Explosive (HE) grenades
- `CFlashbangProjectile` - Flashbang grenades
- `CMolotovProjectile` - Molotov cocktails
- `CIncendiaryGrenade` - Incendiary grenades (CT side)
- `CDecoyProjectile` - Decoy grenades

## Technical Details

### Parser Configuration

The parser uses the following settings:
- `parse_projectiles: true` - Enables projectile tracking
- `parse_grenades: true` - Enables grenade-specific parsing
- `parse_ents: true` - Enables entity parsing

### Properties Extracted

The following properties are extracted from the demo:
- `tick` - Current game tick
- `steamid` - Player SteamID
- `name` - Player name
- `grenade_type` - Type of grenade
- `X`, `Y`, `Z` - 3D coordinates
- `grenade_entity_id` - Unique grenade identifier

## Notes

- Grenades are tracked from the moment they're thrown until they expire or detonate
- Each grenade is assigned a unique `entity_id` which remains constant throughout its trajectory
- The parser captures approximately 64 ticks per second (tickrate dependent)
- Coordinates are in game units (Source Engine coordinate system)

## Troubleshooting

### No grenades found

If the output shows "No grenades found", this could mean:
1. No grenades were thrown in the specified tick range
2. The tick range is too small - try increasing it
3. The demo file may be corrupted or incompatible

### Parser errors

If you encounter parsing errors:
1. Ensure the demo file is a valid CS2 demo file
2. Check that the demo file path is correct
3. Verify the demo file isn't corrupted (try opening it in CS2)
