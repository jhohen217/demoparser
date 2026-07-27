# KillCollection Database Schema Documentation

This document describes the complete database schema for kill collections, detailing which fields are available at each processing stage and which writer populates each field.

---

## Schema Overview

The `KillCollection` struct contains **39 fields** that store metadata about multi-kill sequences in CS:GO demos. These fields are populated in two stages:

1. **Collections Stage** - Initial parsing extracts kill events and metadata (28 fields)
2. **Tick-by-Tick Stage** - Deep parsing analyzes tick-level data for utilities and accuracy (11 fields)

---

## Complete Field List

### Stage 1: Collections Writer Fields
**Location:** `interface/src/core/tick_processor.rs`  
**When:** Created during initial demo parsing

These fields are fully populated when collections are initially created:

| # | Field Name | Type | Description | Example |
|---|------------|------|-------------|---------|
| 1 | `collection_type` | String | Type of collection | "ACE", "QUAD", "TRIPLE", "DOUBLE", "SINGLE", "MULTI" |
| 2 | `collection_num` | i32 | Sequential collection number within demo | 1, 2, 3... |
| 3 | `col_total` | i32 | Total collections in the demo | 15 |
| 4 | `tick_duration` | i32 | Duration in ticks from first to last kill | 245 |
| 5 | `map_name` | String | Map name | "de_dust2", "de_inferno" |
| 6 | `killer_index` | i32 | Player index of killer | 4, 5, 6... |
| 7 | `killer_team` | String | Team of killer | "T" or "CT" |
| 8 | `start_kill_tick` | i32 | Tick of first kill in collection | 45230 |
| 9 | `end_kill_tick` | i32 | Tick of last kill in collection | 45475 |
| 10 | `killer_name` | String | Player name of killer | "PlayerName" |
| 11 | `killer_steamid` | String | SteamID64 of killer | "76561198012345678" |
| 12 | `demo_name` | String | Demo filename | "match_001.dem" |
| 13 | `demo_path` | String | Full path to demo file | "/path/to/match_001.dem" |
| 14 | `folder` | String | Organization folder name | "test4", "production" |
| 15 | `killer_radius` | f32 | Distance covered by killer during kills | 125.5 |
| 16 | `victims_radius` | f32 | Distance spread of victim positions | 89.3 |
| 17 | `killer_move_distance` | f32 | Total movement distance of killer | 234.7 |
| 18 | `victim_team` | String | Team of victims | "T" or "CT" |
| 19 | `round_start_tick` | i32 | Round start tick | 44000 |
| 20 | `round_end_tick` | i32 | Round end tick | 46500 |
| 21 | `round_freeze_end` | i32 | Freeze time end tick | 44150 |
| 22 | `round` | i32 | Round number | 12 |
| 23 | `weapons` | Vec\<String\> | Weapons used for kills (use in UI when TickData=0) | ["ak47", "ak47", "knife"] |
| 24 | `weapons_id` | Vec\<String\> | Weapon IDs | ["7", "7", "42"] |
| 25 | `kill_ticks` | Vec\<i32\> | Tick for each kill | [45230, 45350, 45475] |
| 26 | `victim_indices` | Vec\<i32\> | Player index for each victim | [8, 9, 10] |
| 27 | `kills` | Vec\<Kill\> | Array of individual Kill structs with full details per kill (see Kill Struct section below) | One Kill object per kill in collection |
| 28 | `game_version` | u32 | CS:GO game version | 13999 |

---

### Stage 2: Tick Writer Fields (Placeholders)
**Location:** `src/tick_by_tick/collection_processor.rs`  
**When:** Populated during tick-by-tick parsing

These fields are **initialized as empty/zero** at Collections stage and filled by the Tick Writer:

| # | Field Name | Type | Initial Value | Populated By | Description |
|---|------------|------|---------------|--------------|-------------|
| 29 | `tag` | String | `""` (empty) | 📝 **User/External** | Custom tag field for external use |
| 30 | `util_thrown` | String | `""` | 🔧 **Tick Writer** | Format: `[weapon1;weapon2;...]` - Utilities thrown |
| 31 | `parsed` | u32 | `0` | 🔧 **Tick Writer** | Set to `1` when tick data exists |
| 32 | `hits` | u32 | `0` | 🔧 **Tick Writer** | Total bullets that connected with enemies |
| 33 | `misses` | u32 | `0` | 🔧 **Tick Writer** | Total bullets that missed |
| 34 | `hit_rate` | f32 | `0.0` | 🔧 **Tick Writer** | Calculated as `hits / (hits + misses)` |
| 35 | `util_thrown_ticks` | String | `""` | 🔧 **Tick Writer** | Format: `[tick1;tick2;...]` - When utilities thrown |
| 36 | `util_land_ticks` | String | `""` | 🔧 **Tick Writer** | Format: `[tick1;tick2;...]` - When utilities landed |
| 37 | `weapons_damaged` | String | `""` | 🔧 **Tick Writer** | Format: `[weapon1;weapon2;...]` - Weapons that dealt damage |
| 38 | `weapons_damaged_num_hits` | String | `""` | 🔧 **Tick Writer** | Format: `[count1;count2;...]` - Hits per weapon |
| 39 | `weapons_damaged_hits_formatted` | String | `""` | 🔧 **Tick Writer** | Format: `[ak47(8) - glock(2)]` - Display format (use in UI when TickData=1) |

---

## Kill Struct Details

Each `KillCollection` contains a `Vec<Kill>` (field #27) with detailed information for every kill in the collection. Each `Kill` struct contains:

**Kill Event Data (33 fields):**
- **tick** - When the kill occurred
- **killer_name**, **killer_steamid**, **killer_team** - Killer identity
- **killer_pos_x/y/z** - Killer 3D position at kill moment
- **killer_view_pitch**, **killer_view_yaw** - Killer aim angles
- **victim_name**, **victim_steamid**, **victim_team** - Victim identity  
- **victim_pos_x/y/z** - Victim 3D position at death
- **weapon**, **weapon_id** - Weapon used for this specific kill
- **distance_to_enemy** - Distance between killer and victim
- **headshot** - Was it a headshot?
- **penetrated** - Did bullet go through a surface?
- **attacker_blind** - Was attacker blind/flashed?
- **thru_smoke** - Kill through smoke?
- **no_scope** - Sniper kill without scoping?
- **round** - Round number
- **round_start_tick**, **round_end_tick**, **round_freeze_end** - Round timing
- **ticks_since_last_kill** - Time gap between this and previous kill
- **distance_moved_since_last_kill** - Movement between kills
- **killer_index**, **victim_index** - Player indices
- **killer_is_controlling_bot** - Was killer controlling a bot?

**Example:**
```rust
// An ACE collection would have 5 Kill structs in the kills vector
collection.kills[0] // First kill details
collection.kills[1] // Second kill details
collection.kills[2] // Third kill details
collection.kills[3] // Fourth kill details
collection.kills[4] // Fifth kill details
```

> **Note:** The `kills` vector provides granular per-kill data, while the collection-level fields (`weapons`, `kill_ticks`, etc.) provide aggregated arrays for quick access.

---

## Data Flow

```
┌──────────────────────────────────────┐
│  Demo File (.dem)                    │
└────────────────┬─────────────────────┘
                 │
                 ▼
┌──────────────────────────────────────┐
│  Collections Writer                  │
│  (tick_processor.rs)                 │
│                                      │
│  - Parses game events                │
│  - Groups kills by player/round      │
│  - Calculates positions & distances  │
│  - Creates KillCollection structs    │
│                                      │
│  Populates: 28 fields                │
│  Placeholders: 11 fields (empty/0)   │
└────────────────┬─────────────────────┘
                 │
                 ▼
┌──────────────────────────────────────┐
│  Master CSV / DuckDB                 │
│  (Collections Stage Complete)        │
│                                      │
│  ✅ All metadata available           │
│  📝 Utility/accuracy fields = 0      │
└────────────────┬─────────────────────┘
                 │
                 ▼
┌──────────────────────────────────────┐
│  Tick-by-Tick Writer                 │
│  (collection_processor.rs)           │
│                                      │
│  - Re-parses tick-level data         │
│  - Tracks utility throws & lands     │
│  - Calculates weapon accuracy        │
│  - Processes grenade trajectories    │
│                                      │
│  Updates: 10 placeholder fields      │
│  Sets parsed = 1                     │
└────────────────┬─────────────────────┘
                 │
                 ▼
┌──────────────────────────────────────┐
│  Master CSV / DuckDB                 │
│  (Tick-by-Tick Stage Complete)       │
│                                      │
│  ✅ All fields populated              │
│  ✅ NPZ file created with tick data  │
└──────────────────────────────────────┘
```

---

## Key Points for Development

### At Collections Stage You Have:
✅ **Kill metadata** - positions, weapons, timing  
✅ **Player information** - names, SteamIDs, teams  
✅ **Round context** - round number, start/end ticks  
✅ **Movement metrics** - distances, radii  
✅ **Weapon information** - weapons used for kills (from kill events)  
✅ **Full kill details** - complete Kill struct for each kill with positions, accuracy flags, and more

### At Collections Stage You DON'T Have:
❌ **Utility data** - grenades thrown/landed  
❌ **Accuracy stats** - hits, misses, hit rate  
❌ **Tick-level player data** - detailed movement per tick  
❌ **Weapon damage breakdown** - which weapons dealt damage  
❌ **Grenade trajectories** - projectile paths  

### Identifying Parsed Collections

To check if a collection has been tick-parsed:

```rust
if collection.parsed == 1 {
    // Tick data is available
    // util_thrown, hits, misses, hit_rate are valid
} else {
    // Only collections-stage data available
    // Tick fields are placeholders (empty/0)
}
```

### UI Display Logic for Weapons Column

When displaying weapon information in a data table:

```rust
// Weapons column display logic
let weapons_display = if collection.parsed == 1 {
    // Use tick-parsed accuracy data
    &collection.weapons_damaged_hits_formatted
} else {
    // Use collection-stage weapon list
    format!("[{}]", collection.weapons.join(", "))
};
```

**Why two weapon fields?**
- **`weapons`** (Vec\<String\>) - Weapons that got the kills (from kill events)
- **`weapons_damaged_hits_formatted`** (String) - Weapons that dealt damage with hit counts (from tick parsing)

These can differ because tick parsing tracks all damage dealt during the sequence, not just the final kill shots.

### DuckDB Special Fields

The DuckDB database contains two additional fields not in the struct:

- **`TickData`** - Set to `1` when tick parsing complete (maps to `parsed` field)
- **`GrenadeTraj`** - Grenade trajectory mode (0=disabled, 1=killer only, 2=all players)

---

## Field Population Code References

### Collections Writer
- **File:** `src/demoparser_rust/interface/src/core/tick_processor.rs`
- **Function:** `create_collection()`
- **Constructor:** `KillCollection::new()`

### Tick Writer Updates
- **File:** `src/demoparser_rust/src/tick_by_tick/collection_processor.rs`
- **Function:** `process_single_collection()`
- **Updates CSV:** `update_master_file()`
- **Updates DuckDB:** `apply_batched_duckdb_updates()`

### Grenade Processing
- **File:** `src/demoparser_rust/src/tick_by_tick/grenade_processor.rs`
- **Functions:**
  - `process_weapon_fire_events()`
  - `process_utility_thrown()`
  - `process_grenade_trajectories()`
  - `calculate_grenade_stats()`

---

## Version History

- **Current Version:** Schema with 39 fields
- **Last Updated:** December 2025
- **Location:** `interface/src/models/collection.rs`

---

## Related Documentation

- **Kill Struct Source:** `interface/src/models/kill.rs` - Full Kill struct definition with all 33 fields
- **Collection Struct Source:** `interface/src/models/collection.rs` - Full KillCollection struct definition
- **Collections Creation:** `interface/src/core/tick_processor.rs` - Where collections are initially created
- **Tick Parsing:** `src/tick_by_tick/collection_processor.rs` - Where tick fields are populated
- **CSV Deprecation:** `COL_CSV_ELIMINATION_PLAN.md` - Future plans for CSV removal
- **Database Optimization:** `DUCKDB_OPTIMIZATION_SUMMARY.md` - DuckDB performance improvements
