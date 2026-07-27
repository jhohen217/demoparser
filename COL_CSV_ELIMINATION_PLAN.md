# Kill Collection CSV Elimination Plan

## Overview
Eliminate intermediate _col CSV files and use in-memory data structures to pass collection data directly from demo parsing to master files and tick-by-tick processing.

## Current Architecture

```
Demo File 
  ↓
CollectionWriter (interface/core)
  ↓
_col.csv (ParserOutput/KillCollections/{folder}/{demo_name}_col.csv)
  ↓
  ├→ MasterWriter → Master CSV + DuckDB
  └→ TickByTickProcessor → Detailed analysis CSV/NPZ files
```

## Target Architecture

```
Demo File 
  ↓
CollectionWriter (interface/core) [returns in-memory KillCollectionData]
  ↓
  ├→ MasterWriter (ALWAYS writes ALL collections) → Master CSV + DuckDB
  └→ TickByTickProcessor (OPTIONAL, filtered by type) → Detailed analysis CSV/NPZ files

Later:
Master Database → Query for collection metadata → TickByTickProcessor (deferred parsing)
```

### Key Design Principle: Separation of Concerns

**Master Files = Source of Truth**
- ALWAYS write ALL collections to master files (ACE, QUAD, TRIPLE, MULTI, DOUBLE, SINGLE)
- Master file writing is NOT affected by tick-by-tick filters
- Stores complete collection metadata needed for later tick-by-tick processing

**Tick-by-Tick = Optional Detailed Analysis**
- Can be run immediately OR deferred to later
- Uses type filters (e.g., skip QUAD, only parse ACE/TRIPLE)
- Can read collection metadata from master database instead of _col CSV
- `TickData` flag in master tracks which collections have been tick-by-tick processed

## CRITICAL FINDING: Two Different Collection Types

The project currently uses **TWO different Collection structs**:

1. **`interface::models::collection::KillCollection`** (~40 fields)
   - Used by: CollectionWriter, Master files, DuckDB
   - Has: `kills: Vec<Kill>`, `game_version`, grenade stats, parsed flags
   - Already has all needed data in memory!

2. **`tick_by_tick::kill_collection_parser::Collection`** (~25 fields)
   - Used by: Tick-by-tick CSV parser
   - Simpler structure, just metadata for re-parsing
   - Created by parsing the _col CSV

### Core Structure for Tick-by-Tick (exists in `kill_collection_parser.rs`):
```rust
pub struct KillCollectionData {
    pub demo_info: DemoInfo,
    pub rounds: Vec<RoundInfo>,
    pub players: Vec<PlayerInfo>,
    pub collections: Vec<Collection>,  // ← This is tick_by_tick::Collection, not interface::KillCollection!
    pub collection_details: HashMap<u32, Vec<CollectionDetail>>,
}
```

### What Each Component Needs:

#### MasterWriter needs:
- `Vec<interface::models::collection::KillCollection>` (full ~40 field struct)
- This already comes from `CollectionWriter::get_collections()`

#### TickByTickProcessor needs:
- `KillCollectionData` struct with:
  - `demo_info` (demo path for re-parsing, game_start_offset)
  - `rounds` (for tick range calculation with freeze_end)
  - **`players`** (CRITICAL - used for two purposes):
    1. **track_all_players mode**: When enabled, tick-by-tick tracks every player in this list
    2. **Output CSV**: The `[PLAYERS]` section is written with this data
  - `collections: Vec<tick_by_tick::Collection>` (simpler ~25 field struct)
  - `collection_details` (victim steamids for tracking)

**Note**: We need to convert from `KillCollection` → `tick_by_tick::Collection`

### Player Data Deep Dive

The `[PLAYERS]` section from _col CSV contains:
```csv
PlayerName,SteamID,KillerIndex,Team
Player1,76561198012345678,0,CT
Player2,76561198087654321,1,T
...
```

**Why Tick-by-Tick Needs This:**

1. **`track_all_players` Mode**:
   ```rust
   if self.config.track_all_players {
       for player in &collection_data.players {
           if !steamids.contains(&player.steam_id) {
               steamids.push(player.steam_id);  // Track this player!
           }
       }
   }
   ```

2. **Output CSV Writing**:
   ```rust
   writeln!(writer, "[PLAYERS]")?;
   for player in &collection_data.players {
       writeln!(writer, "{},{},{},{}", 
           player.player_name, player.steam_id, 
           player.killer_index, player.team)?;
   }
   ```

**Where Does This Data Come From:**
- `DemoProcessor::get_player_info()` extracts all players from the demo
- Currently written to _col CSV `[PLAYERS]` section
- **Must be preserved in memory** when eliminating _col CSV

**Storage Requirement:**
- Small: ~10 players × 4 fields = ~40 values per demo
- Negligible memory impact compared to collection data

## Master File Data Structure

### What Gets Written to Master Files

The master files store the complete `KillCollection` struct (~40 fields), which contains ALL essential data needed for:
1. Browsing/querying collections
2. Later tick-by-tick processing
3. Statistical analysis
4. Filtering and searching

### Complete Master File Fields (per collection):

#### **Identity & Classification:**
- `collection_type` - ACE, QUAD, TRIPLE, MULTI, DOUBLE, SINGLE
- `collection_num` - Unique identifier within demo
- `demo_name` - Source demo file
- `demo_path` - Full path to demo
- `folder` - Organization folder (e.g., "competitive", "matchmaking")
- `map_name` - Map played on
- `game_version` - CS:GO version

#### **Tick Ranges (Critical for Re-parsing):**
- `tick_duration` - Total ticks in collection
- `start_kill_tick` - First kill tick
- `end_kill_tick` - Last kill tick
- `round_start_tick` - Round start
- `round_end_tick` - Round end
- `round_freeze_end` - Freeze time end (for movement detection)
- `round` - Round number
- `kill_ticks` - Array of individual kill ticks `[tick1;tick2;tick3]`

#### **Killer Information:**
- `killer_name` - Player name
- `killer_steamid` - Steam ID (u64)
- `killer_index` - Player index
- `killer_team` - T or CT
- `killer_radius` - Distance killer moved
- `killer_move_distance` - Total movement

#### **Victim Information:**
- `victim_team` - T or CT
- `victim_indices` - Array of victim player indices `[idx1;idx2;idx3]`
- `victims_radius` - Distance between victims
- `kills` - Full Kill details (positions, weapons, etc.) for each victim

#### **Weapon Data:**
- `weapons` - Array of weapons used `[ak47;usp_silencer]`
- `weapons_id` - Array of weapon IDs `[7;61]`

#### **Player Roster (NEW - for deferred tick-by-tick without _col CSV):**
- `player_names` - Array of all player names `[Player1;Player2;Player3;...]`
- `player_steamids` - Array of all player SteamIDs `[76561198012345678;76561198087654321;...]`
- `player_indices` - Array of all player indices `[0;1;2;3;4;5;6;7;8;9]`
- `player_teams` - Array of all player teams `[CT;CT;CT;CT;CT;T;T;T;T;T]`

**Purpose**: Store complete player roster to enable deferred tick-by-tick processing without _col CSV. Arrays maintain order so index N represents same player across all arrays.

**Enables**: Reconstruct `Vec<PlayerInfo>` from master DB for `track_all_players` mode and `[PLAYERS]` section output.

#### **Per-Kill Details (NEW - for external script compatibility):**

The `[COLLECTION N]` sections in _col CSV contain detailed per-kill data. While tick-by-tick re-parses the demo for this data, external scripts may rely on having this readily available in the master database.

**Per-Kill Arrays (ordered by kill sequence) - Triple Kill Example:**

Imagine a TRIPLE kill where the killer gets 3 kills in sequence:
- Kill 1 @ tick 45678: at position (1234.56, 2345.62, 64.03), aiming at pitch -5.23°, yaw 45.31°
- Kill 2 @ tick 45723: at position (1235.21, 2346.15, 64.12), aiming at pitch -6.15°, yaw 46.12° (moved 12.5 units)
- Kill 3 @ tick 45746: at position (1236.84, 2347.31, 64.21), aiming at pitch -4.87°, yaw 47.21° (moved 8.3 units)

Arrays store each kill's data in sequence:

- `kill_killer_pos_x` = `[1234.562500;1235.218750;1236.843750]` (killer's X at each kill)
- `kill_killer_pos_y` = `[2345.625000;2346.156250;2347.312500]` (killer's Y at each kill)
- `kill_killer_pos_z` = `[64.031250;64.125000;64.218750]` (killer's Z at each kill)
- `kill_killer_view_pitch` = `[-5.234375;-6.156250;-4.875000]` (killer's pitch at each kill)
- `kill_killer_view_yaw` = `[45.312500;46.125000;47.218750]` (killer's yaw at each kill)
- `kill_victim_pos_x` = `[3456.718750;3457.281250;3458.156250]` (victim 1, victim 2, victim 3 X positions)
- `kill_victim_pos_y` = `[4567.843750;4568.312500;4569.062500]` (victim 1, victim 2, victim 3 Y positions)
- `kill_victim_pos_z` = `[64.531250;64.625000;64.718750]` (victim 1, victim 2, victim 3 Z positions)
- `kill_distance` = `[15.234567;18.543210;12.345678]` (distance to each victim)
- `kill_weapons` = `[ak47;ak47;ak47]` (weapon used for each kill)
- `kill_weapon_ids` = `[7;7;7]` (weapon IDs for each kill)
- `kill_ticks_since_last` = `[0;45;23]` (0 for first kill, 45 ticks to kill 2, 23 ticks to kill 3)
- `kill_distance_moved` = `[0.000000;12.500000;8.300000]` (0 for first, then movement between kills)

**Index Mapping:**
- Index 0 = First kill (victim 1)
- Index 1 = Second kill (victim 2) 
- Index 2 = Third kill (victim 3)

**Purpose**: 
- Provides complete kill sequence data without re-parsing
- Enables external scripts/analysis tools to query specific kill details
- Maintains backward compatibility with scripts that relied on _col CSV data
- Arrays maintain kill order, so index N represents the Nth kill

**Note**: Tick-by-tick processor doesn't use these arrays (it re-parses), but they're valuable for:
- Quick visualization of kill sequences
- Statistical analysis without demo re-parsing
- External tools that need immediate access to kill details
- Maintaining feature parity with _col CSV format

#### **Grenade Statistics (Added by Tick-by-Tick):**
- `util_thrown` - Utilities thrown `[flashbang(2);hegrenade(1)]`
- `util_thrown_ticks` - When utilities were thrown `[12345;12350]`
- `util_land_ticks` - When utilities landed `[12348;12353]`
- `weapons_damaged` - Weapons that dealt damage `[ak47;usp]`
- `weapons_damaged_num_hits` - Hits per weapon `[5;2]`
- `hits` - Total bullets that hit
- `misses` - Total bullets that missed  
- `hit_rate` - Percentage (hits / total shots)

#### **Processing Status & Metadata:**
- `TickData` - Flag: 0 = not tick-by-tick processed, 1 = processed
- `GrenadeTraj` - Trajectory mode: 0 = none, 1 = killer only, 2 = all players
- `created_at` - Timestamp when collection was first written (ISO 8601)
- `tag` - User-defined tag for organization

### DuckDB Schema (42 columns + Metadata):

The DuckDB tables mirror the CSV structure with proper types:

```sql
-- Metadata table (one row per database file)
CREATE TABLE manifest_info (
    type TEXT,                    -- Collection type (ACE, QUAD, etc.)
    folder TEXT,                  -- Folder name
    demo_base_path TEXT,          -- Base path for demos (e.g., "D:/demos/competitive/")
    total_demos INTEGER,
    total_collections INTEGER,
    unique_steam_ids INTEGER,
    last_updated TEXT
)

-- Collections table (44 fields total)
CREATE TABLE kill_collections (
    -- ═══════════════════════════════════════════════════════════
    -- COLLECTION INFO (11 fields)
    -- Identity, metadata, and basic collection information
    -- ═══════════════════════════════════════════════════════════
    steam_id TEXT,                -- Primary key: Player's SteamID
    demo_name TEXT,               -- Primary key: Demo filename (no path)
    round INTEGER,                -- Primary key: Round number
    type TEXT,                    -- ACE, QUAD, TRIPLE, MULTI, DOUBLE, SINGLE
    collection_num INTEGER,       -- Unique identifier within demo
    tick_duration INTEGER,        -- Total ticks in collection
    map_name TEXT,                -- de_dust2, de_mirage, etc.
    game_version INTEGER,         -- CS:GO version
    TickData INTEGER,             -- 0 = not tick-by-tick processed, 1 = processed
    GrenadeTraj INTEGER,          -- 0 = no trajectories, 1+ = trajectory mode used
    tag TEXT,                     -- User-defined tag
    created_at TEXT,              -- Timestamp when collection was first written (ISO 8601)
    
    -- ═══════════════════════════════════════════════════════════
    -- KILLER INFORMATION (7 fields)
    -- ═══════════════════════════════════════════════════════════
    killer_index INTEGER,         -- Player index in demo
    killer_team TEXT,             -- T or CT
    killer_name TEXT,             -- Player display name
    killer_radius REAL,           -- Distance killer moved during collection
    killer_move_distance REAL,    -- Total movement distance
    start_kill_tick INTEGER,      -- First kill tick
    end_kill_tick INTEGER,        -- Last kill tick
    
    -- ═══════════════════════════════════════════════════════════
    -- VICTIM INFORMATION (2 fields)
    -- ═══════════════════════════════════════════════════════════
    victim_team TEXT,             -- T or CT
    victims_radius REAL,          -- Distance between victims
    
    -- ═══════════════════════════════════════════════════════════
    -- ROUND TIMING (3 fields)
    -- ═══════════════════════════════════════════════════════════
    round_start_tick INTEGER,     -- Round start tick
    round_end_tick INTEGER,       -- Round end tick
    round_freeze_end INTEGER,     -- Freeze time end tick
    
    -- ═══════════════════════════════════════════════════════════
    -- WEAPON & KILL DATA (4 fields)
    -- ═══════════════════════════════════════════════════════════
    weapons TEXT,                 -- Weapons per kill [ak47;ak47;usp_silencer]
    weapons_id TEXT,              -- Weapon IDs per kill [7;7;61]
    kill_ticks TEXT,              -- Tick of each kill [45678;45723;45746]
    victims_index TEXT,           -- Victim indices [1;3;5]
    
    -- ═══════════════════════════════════════════════════════════
    -- GRENADE DATA (1 field)
    -- ═══════════════════════════════════════════════════════════
    util_thrown TEXT,             -- [flashbang(2);hegrenade(1)]
    
    -- ═══════════════════════════════════════════════════════════
    -- [NEW] PLAYER ROSTER ARRAYS (4 fields)
    -- Enable deferred tick-by-tick without _col CSV
    -- ═══════════════════════════════════════════════════════════
    all_player_names TEXT,        -- [Player1;Player2;Player3;...]
    all_player_steamids TEXT,     -- [76561198012345678;76561198087654321;...]
    all_player_indices TEXT,      -- [0;1;2;3;4;5;6;7;8;9]
    all_player_teams TEXT,        -- [CT;CT;CT;CT;CT;T;T;T;T;T]
    
    -- ═══════════════════════════════════════════════════════════
    -- [NEW] PER-KILL DETAIL ARRAYS (11 fields)
    -- Maintain script compatibility & quick access to kill details
    -- All arrays synchronized by kill index (0=first, 1=second, etc.)
    -- ═══════════════════════════════════════════════════════════
    
    -- Killer Position & View (5 fields)
    killer_pos_x TEXT,            -- [1234.562500;1235.218750;1236.843750]
    killer_pos_y TEXT,            -- [2345.625000;2346.156250;2347.312500]
    killer_pos_z TEXT,            -- [64.031250;64.125000;64.218750]
    killer_view_pitch TEXT,       -- [-5.234375;-6.156250;-4.875000]
    killer_view_yaw TEXT,         -- [45.312500;46.125000;47.218750]
    
    -- Victim Position (3 fields)
    victim_pos_x TEXT,            -- [3456.718750;3457.281250;3458.156250]
    victim_pos_y TEXT,            -- [4567.843750;4568.312500;4569.062500]
    victim_pos_z TEXT,            -- [64.531250;64.625000;64.718750]
    
    -- Kill Metrics (3 fields)
    victim_distance TEXT,         -- [15.234567;18.543210;12.345678]
    ticks_between_kills TEXT,     -- [0;45;23] (0 for first kill)
    movement_between_kills TEXT,  -- [0.000000;12.500000;8.300000]
    
    PRIMARY KEY (steam_id, demo_name, round)
)
```

**Field Count:**
- Collection Info: 11 fields (includes TickData, GrenadeTraj, and created_at timestamp)
- Killer Information: 7 fields
- Victim Information: 2 fields
- Round Timing: 3 fields
- Weapon & Kill Data: 4 fields
- Grenade Data: 1 field
- Player Roster Arrays: 4 fields (all_player_*)
- Per-Kill Detail Arrays: 11 fields
- **Total: 43 fields**

**Timestamp Format:**
- `created_at`: ISO 8601 format (e.g., "2024-11-19T05:25:41Z")
- Set when collection is first written to master file
- Never modified after initial creation
- Used for tracking when data was ingested/processed

**GrenadeTraj Field Values:**
- `0` = No grenade trajectories parsed
- `1` = Killer-only trajectories (config.grenade_trajectory_mode = 1)
- `2` = All tracked players trajectories (config.grenade_trajectory_mode = 2)

This field is automatically populated by `collection_processor.rs` based on the `config.grenade_trajectory_mode` setting used during tick-by-tick processing. The infrastructure is already in place via the existing update logic that sets `traj_mode` in DuckDB updates.

### Path Storage Optimization:

**Instead of storing full paths in every row:**
```
OLD: "D:/demos/competitive/2024-01/demo_001.dem" (x1000 rows = lots of redundancy)
```

**Store base path once in metadata:**
```
manifest_info.demo_base_path = "D:/demos/competitive/"
kill_collections.demo_name = "demo_001.dem"
kill_collections.demo_relative_path = "2024-01/" (if organized in subdirectories)

Reconstructed: demo_base_path + demo_relative_path + demo_name
```

**Benefits:**
1. **Less storage** - Path stored once vs. thousands of times
2. **Easy migration** - Change drive? Update one field in manifest_info
3. **Portability** - Move demo directory, update single metadata entry
4. **Cleaner data** - Collections don't need to know absolute paths

**Implementation Note:**
The `KillCollection` struct still has `demo_path`, but when writing to DuckDB:
- Extract base path → store in `manifest_info.demo_base_path`
- Extract relative components → store in collection rows
- When reading back, reconstruct full path from components

### Why This Data Enables Deferred Processing:

With this master file data, tick-by-tick can:
1. **Re-parse the demo** using `demo_path`
2. **Know exact tick range** using `start_kill_tick`, `end_kill_tick`, `round_freeze_end`
3. **Track correct players** using `killer_steamid` and `victim_indices`
4. **Calculate padding** using round tick boundaries
5. **Resume processing** by checking `TickData` flag
6. **Filter by type** before processing (e.g., skip QUAD in filter, process QUAD later from master)

### Example Master File Entry:

**CSV Master File** (legacy format with full paths):
```csv
ACE,1,235,de_ancient,4,CT,45678,46012,PlayerName,76561198012345678,demo_2024_01_15.dem,competitive,
12.5,8.3,145.2,T,44500,47000,45678,15,[ak47;usp_silencer],[7;61],[45678;45720;45850;46000;46012],
[1;3;5;7;9],1,[flashbang(2);smokegrenade(1)],[45700;45750;46100],[45702;45755;46105],[ak47;usp],
[15;3],15,3,0.833
```

**DuckDB Storage** (optimized with metadata):
```sql
-- Stored once in manifest_info
demo_base_path: "D:/demos/competitive/"

-- Stored per collection (no redundant base path)
demo_name: "demo_2024_01_15.dem"
demo_relative_path: "2024-01/"

-- Reconstructed when needed:
full_path = "D:/demos/competitive/2024-01/demo_2024_01_15.dem"
```

This single row contains everything needed to:
- Display the collection in CollectionBrowser
- Query/filter collections by any criteria
- Later re-parse just this collection for detailed tick-by-tick analysis
- Track if tick-by-tick processing is complete
- Easily migrate if demo directory moves (update manifest_info.demo_base_path)

## Implementation Steps

### Phase 1: Create Conversion Module
1. Create new module `src/demoparser_rust/src/collection_converter.rs`
2. Implement `convert_to_tick_by_tick_format()`:
   - Takes `Vec<KillCollection>` + demo metadata
   - Returns `KillCollectionData` for tick-by-tick processing
3. This eliminates the need to write/read CSV

### Phase 2: Modify Demo Processor
1. Update `demo_processor.rs::process_single_demo_file_no_masters()`:
   - Keep returning CSV path OR add option to return in-memory data
   - Add `write_col_csv` config flag (default false)
2. Update `demo_processor.rs::process_single_demo_file()`:
   - Get `Vec<KillCollection>` from CollectionWriter (already does this!)
   - **ALWAYS pass ALL collections to master writer** (no filtering)
   - **OPTIONALLY** convert to `KillCollectionData` and pass to tick-by-tick
   - Tick-by-tick filtering happens INSIDE the processor, NOT before

### Phase 3: Update Master Writer
1. Master writer already has methods that work with `Vec<KillCollection>`
2. The main change needed:
   - `write_master_csv()` already accepts `&[KillCollection]`
   - Remove dependency on CSV file reading
   - Accept in-memory `Vec<KillCollection>` directly
3. **This is already mostly in place!**

### Phase 4: Update Tick-By-Tick Processor
1. Modify `collection_processor.rs::process_collections()`:
   - Accept `&KillCollectionData` directly (already does this!)
   - Already has `should_process_collection()` filtering logic built-in
   - No changes needed here
2. Add new method `process_from_master()`:
   - Query master database for collection metadata
   - Convert database rows to `KillCollectionData`
   - Enable tick-by-tick processing without _col CSV files
3. Remove CSV parsing step from demo flow

### Phase 5: Update Batch Processor
1. Modify `batch_processor.rs::process_batch_collections_to_masters()`:
   - Accept `Vec<(Vec<KillCollection>, String)>` (collections + folder) instead of CSV paths
   - Group collections from memory instead of reading CSVs
2. Update main.rs batch processing flow to collect in-memory data

### Phase 6: Clean Up
1. Remove `csv_parser.rs::read_collections_from_csv()` or mark as deprecated
2. Remove `csv_parser.rs::parse_collection_from_csv()` or mark as deprecated
3. Update drag_and_drop.rs to use in-memory data
4. Remove _col CSV file path generation utilities

### Phase 7: Configuration
1. Add config option to optionally write _col CSV for debugging
2. Default to in-memory only mode

## NPZ Output Optimization

### Grenade Trajectory Storage Strategy

For large-scale batch processing (15k+ demos), grenade trajectory data should be stored in **separate NPZ files** rather than embedded in the main tick-by-tick NPZ files.

**File Structure:**
```
{TYPE}_{DEMO}_{NUM}.npz          ← Main tick-by-tick data (always created)
{TYPE}_{DEMO}_{NUM}_traj.npz     ← Trajectory data (only when trajectory_mode > 0)
```

**Performance Benefits:**

1. **Faster Writes (Most Common Case)**:
   - When `trajectory_mode = 0` (default), no trajectory file is created
   - Base NPZ file is smaller and faster to serialize
   - Eliminates overhead of empty/null trajectory arrays

2. **Selective Loading**:
   - Analysis pipelines can load base NPZ without trajectory data
   - Trajectory data only loaded when explicitly needed
   - Reduces memory footprint in most workflows

3. **Batch Processing Efficiency**:
   - Skip trajectory files entirely when not needed
   - Faster parallel processing (smaller files = faster I/O)
   - Better disk cache utilization

4. **File Size Optimization**:
   - Base NPZ remains lean regardless of trajectory settings
   - Trajectory files only exist when data was captured
   - Easier to identify which collections have trajectory data

**Implementation:**
```rust
// Always write main tick data
write_collection_npz(&npz_path, &grouped_records, ...)?;

// Only write trajectories when mode > 0 and data exists
if self.config.grenade_trajectory_mode > 0 && !grenade_trajectories.is_empty() {
    let traj_path = npz_path.with_file_name(
        format!("{}_traj.npz", npz_path.file_stem().unwrap().to_str().unwrap())
    );
    write_trajectory_npz(&traj_path, &grenade_trajectories)?;
}
```

**Why This Matters for 15k Demos:**
- Most collections processed with `trajectory_mode = 0`
- Separate files = ~30-40% faster NPZ writes for base data
- Trajectory data isolated = easier to manage, query, and skip
- Total processing time significantly reduced at scale

## Benefits

1. **Performance**: No I/O overhead for intermediate files
2. **Reliability**: No file corruption issues
3. **Simplicity**: Cleaner data flow
4. **Disk Space**: No intermediate CSV files
5. **Memory Efficiency**: Data only exists once in memory
6. **NPZ Optimization**: Separate trajectory files for faster batch processing

## Potential Issues & Solutions

### Issue 1: Large Batches May Exceed Memory
**Solution**: Process demos in smaller batches, accumulate to master after each demo

### Issue 2: Cannot Resume Tick-By-Tick Processing Later
**Solution**: This is explicitly supported! Query master database/DuckDB to get collection metadata for deferred tick-by-tick processing. Master files contain ALL necessary metadata to reconstruct the tick ranges and re-parse demos.

### Issue 3: Debugging Harder Without CSV Files
**Solution**: Add optional debug mode to write CSV files when needed

### Issue 4: Filtering Collections for Tick-by-Tick
**Solution**: Master files store ALL collections regardless of type. Tick-by-tick filtering is applied during processing, not during master file writing. This allows selective processing now or later.

## Files to Modify

1. `src/demoparser_rust/src/collection_converter.rs` [NEW - converts KillCollection to tick_by_tick format]
2. `src/demoparser_rust/src/demo_processor.rs` [MODIFY - remove CSV writes, pass in-memory data]
3. `src/demoparser_rust/KillCollectionWriter/KillCollectionMaster/src/master_writer.rs` [MINOR - already mostly works with Vec<KillCollection>]
4. `src/demoparser_rust/KillCollectionWriter/KillCollectionMaster/src/duckdb_writer.rs` [MODIFY - implement path splitting, store base path in manifest_info]
5. `src/demoparser_rust/src/batch_processor.rs` [MODIFY - accept in-memory data instead of CSV paths]
6. `src/demoparser_rust/src/main.rs` [MODIFY - collect in-memory data for batch]
7. `src/demoparser_rust/KillCollectionWriter/src/lib.rs` [MODIFY - add config for optional CSV writing]
8. `src/demoparser_rust/config/mod.rs` [MODIFY - add write_col_csv flag]
9. `src/demoparser_rust/CollectionBrowser/src/database.rs` [MODIFY - read base path from manifest_info, reconstruct full paths]

## Migration Strategy

1. Implement new in-memory path alongside existing CSV path
2. Add feature flag to toggle between modes
3. Test thoroughly with both modes
4. Default to new mode after validation
5. Eventually remove CSV code path

## Testing Requirements

1. Verify ALL collections reach master files (regardless of tick-by-tick filters)
2. Verify tick-by-tick filtering works correctly (e.g., skip QUAD, process ACE)
3. Verify tick-by-tick processing works with in-memory data
4. Test deferred tick-by-tick: write masters, then later query and process from database
5. Test batch processing with multiple demos
6. Verify no memory leaks with large batches
7. Compare master file output between old and new paths
8. Test error recovery (demo parsing failure, master write failure)
9. Verify `parsed` flag correctly tracks tick-by-tick completion status
