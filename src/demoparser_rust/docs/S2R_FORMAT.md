# S2R Format — S2 Replay Binary Format

> **Location in project:** `src/demoparser_rust/src/tick_by_tick/s2r_output.rs` (writer), `src/demoparser_rust/CollectionBrowser/src/s2r_loader.rs` (reader), `src/demoparser_rust/release/s2r_inspector.py` (inspector/debugger)

---

## Overview

The `.s2r` (**S2 Replay**) format is a compact, seekable flat-binary file format used in this project to store per-collection CS2 match replay data. It is the primary output format produced alongside `.npz` files when the tick-by-tick parser processes a kill collection.

The format is designed for:
- **Fast seekable loading** in the S2DVRMod s&box editor and the CollectionBrowser radar view
- **Minimal overhead** — only alive frames are stored, with no wasted bytes for dead ticks
- **Self-describing** — all offsets are embedded in the 64-byte header, so any block can be accessed without scanning

**Current version: v5**  
The format has been backwards-compatible from v2 onward; the loader (`s2r_loader.rs`) handles v2–v5 transparently.

---

## File Layout

All values are **little-endian**. Offsets for every section are stored in the header.

```
[Header          — 64 bytes fixed]
[Players block   — player_count × 46 bytes]
[Meta block      — 4-byte length prefix + JSON payload]
[Frames block    — variable size, alive-only frames per player]
[Kill events     — 2-byte count + kill_count × 12 bytes]
[Util events     — 2-byte count + util_count × 24 bytes]
[Trajectories    — 4-byte count + variable-length per grenade]
[Weapon Fire     — 2-byte count + variable-length CSR rows]
```

---

## Section Reference

### 1. Header — 64 bytes

| Offset | Size | Type     | Field            | Notes |
|--------|------|----------|------------------|-------|
| 0      | 4    | `[u8;4]` | `magic`          | Always `"S2RF"` |
| 4      | 2    | `u16`    | `version`        | Currently `5` |
| 6      | 1    | `u8`     | `player_count`   | Max 255 |
| 7      | 1    | `u8`     | `_pad`           | Reserved |
| 8      | 4    | `u32`    | `tick_count`     | Total ticks in range (for reference) |
| 12     | 4    | `i32`    | `min_tick`       | Lowest tick number in this collection |
| 16     | 4    | `u32`    | `players_offset` | Byte offset to Players block |
| 20     | 4    | `u32`    | `meta_offset`    | Byte offset to Meta block |
| 24     | 4    | `u32`    | `frames_offset`  | Byte offset to Frames block |
| 28     | 4    | `u32`    | `kills_offset`   | Byte offset to Kill events block |
| 32     | 4    | `u32`    | `util_offset`    | Byte offset to Utility events block |
| 36     | 2    | `u16`    | `frame_stride`   | Bytes per alive frame (use this to seek) |
| 38     | 4    | `u32`    | `traj_offset`    | Byte offset to Trajectories block (v4+) |
| 42     | 4    | `u32`    | `wf_offset`      | Byte offset to Weapon Fire block (v4+) |
| 46     | 18   | `[u8;18]`| `_reserved`      | Zero-padded |

---

### 2. Players Block — `player_count × 46 bytes`

One entry per player, sorted by Steam ID for determinism.

| Offset | Size | Type      | Field         | Notes |
|--------|------|-----------|---------------|-------|
| 0      | 8    | `u64`     | `steamid`     | Steam 64-bit ID |
| 8      | 32   | `[u8;32]` | `name`        | Null-terminated UTF-8, zero-padded |
| 40     | 1    | `u8`      | `team`        | `2`=T, `3`=CT, `0`=unknown |
| 41     | 2    | `u16`     | `frame_count` | Number of alive frames for this player (v3+) |
| 43     | 3    | `[u8;3]`  | `_pad`        | Reserved |

> **v2 files:** Entry is 44 bytes (no `frame_count` or `_pad`).

---

### 3. Meta Block — `4 + meta_len bytes`

| Size        | Type     | Field      | Notes |
|-------------|----------|------------|-------|
| 4           | `u32`    | `meta_len` | Byte length of the JSON that follows |
| `meta_len`  | `[u8;*]` | JSON       | UTF-8 encoded JSON object |

#### Meta JSON Fields

| Field                      | Type     | Description |
|----------------------------|----------|-------------|
| `version`                  | int      | Meta schema version (`1`) |
| `collection_type`          | string   | e.g. `"ACE"`, `"4k"`, `"3k"` |
| `collection_num`           | int      | Sequential index of this collection in the demo |
| `tick_duration`            | int      | Number of ticks in the collection window |
| `map_name`                 | string   | CS2 map name, e.g. `"de_dust2"` |
| `game_version`             | int      | CS2 build version |
| `killer_index`             | int      | Player array index of the killer |
| `killer_team`              | string   | `"T"` or `"CT"` |
| `start_tick`               | int      | First kill tick (collection start) |
| `end_tick`                 | int      | Last kill tick (collection end) |
| `killer_name`              | string   | Display name of the killer |
| `killer_steamid`           | string   | Steam ID as decimal string |
| `demo_name`                | string   | Source demo filename |
| `folder`                   | string   | Source folder path |
| `killer_radius`            | float    | Movement radius of the killer |
| `victims_radius`           | float    | Spread radius of victims |
| `killer_move_distance`     | float    | Total distance moved by killer |
| `victim_team`              | string   | Team of the victims |
| `round_start_tick`         | int      | Tick when the round started |
| `round_end_tick`           | int      | Tick when the round ended |
| `round_freeze_end`         | int      | Tick when freeze time ended |
| `round`                    | int      | Round number |
| `weapons`                  | string   | Semicolon-delimited weapon names |
| `weapons_id`               | string   | Semicolon-delimited weapon IDs |
| `kill_ticks`               | string   | Semicolon-delimited kill tick list, e.g. `"[45230;45350]"` |
| `victims_index`            | string   | Semicolon-delimited victim player indices |
| `weapon_switch_ticks`      | int[]    | Ticks where the killer switched weapons |
| `padding`                  | int      | Pre-kill padding ticks added (`-1` if none) |
| `ticks_tracked`            | int      | Alias for `tick_duration` |
| `game_start_offset`        | int      | Offset from demo start to game start tick |
| `parsed`                   | int      | Always `1` when written |
| `hits`                     | int      | Grenade hits by killer |
| `misses`                   | int      | Grenade misses by killer |
| `hit_rate`                 | float    | Grenade hit rate (0.0–1.0) |
| `util_thrown`              | int      | Grenades thrown count |
| `util_thrown_ticks`        | int[]    | Ticks when grenades were thrown |
| `util_land_ticks`          | int[]    | Ticks when grenades landed |
| `weapons_damaged`          | string[] | Weapon names involved in grenade hits |
| `weapons_damaged_num_hits` | int[]    | Hit counts per weapon |
| `total_ticks`              | int      | Total ticks in the full demo |
| `players`                  | object[] | Player list (see below) |

#### `players` Array Entry

```json
{
  "steamid": "76561198012345678",
  "name": "PlayerName",
  "index": 0,
  "team": "CT"
}
```

---

### 4. Frames Block — Alive-only, variable length

Frames are stored **per-player** in player-index order. Only ticks where the player was alive are stored. The reader uses `frame_count` from the Players block to know how many frames to read for each player.

#### v5 Frame (current) — 39 bytes total

| Offset | Size | Type  | Field        | Notes |
|--------|------|-------|--------------|-------|
| 0      | 4    | `i32` | `tick`       | Absolute game tick number |
| 4      | 4    | `f32` | `pos_x`      | World X position (CS2 units) |
| 8      | 4    | `f32` | `pos_y`      | World Y position |
| 12     | 4    | `f32` | `pos_z`      | World Z position |
| 16     | 4    | `f32` | `yaw`        | View yaw in degrees (v5: raw f32, was i16 in v3/v4) |
| 20     | 4    | `f32` | `pitch`      | View pitch in degrees (v5: raw f32, was i16 in v3/v4) |
| 24     | 2    | `u16` | `weapon_id`  | Numeric item-def weapon index |
| 26     | 2    | `u16` | `flags`      | Player state bitfield (see below) |
| 28     | 1    | `u8`  | `ammo`       | Current ammo count |
| 29     | 1    | `u8`  | `health`     | Player health (1–100) |
| 30     | 1    | `u8`  | `armor`      | Armor value (0–100) |
| 31     | 2    | `i16` | `vel_x`      | Velocity X × 10 (divide by 10 to get units/s) |
| 33     | 2    | `i16` | `vel_y`      | Velocity Y × 10 |
| 35     | 2    | `i16` | `vel_z`      | Velocity Z × 10 |
| 37     | 2    | `i16` | `mouse_vel`  | Mouse velocity × 10 (degrees/tick) |

> **v3/v4 frames** are 35 bytes. Angles are stored as `i16` scaled by `182.0444`  
> (`degrees × 182.044` → `i16`; divide by `182.044` to recover degrees).

#### Flags Bitfield (`u16`)

| Bit | Name         | Meaning |
|-----|--------------|---------|
| 0   | `in_reload`  | Player is reloading |
| 1   | `scoped`     | Player is scoped in |
| 2   | `inspecting` | Player is inspecting weapon |
| 3   | `airborne`   | Player is in the air |
| 4   | `walking`    | Player is walking (shift-walk) |
| 5   | `defusing`   | Player is defusing |
| 6   | `fw`         | Forward key held |
| 7   | `lf`         | Left key held |
| 8   | `rt`         | Right key held |
| 9   | `bk`         | Back key held |
| 10  | `fire`       | Fire button held |
| 11  | `crouching`  | Player is crouching |

---

### 5. Kill Events Block — `2 + kill_count × 12 bytes`

| Offset | Size | Type  | Field         | Notes |
|--------|------|-------|---------------|-------|
| 0      | 2    | `u16` | `count`       | Number of kill events |

Each kill entry (12 bytes):

| Offset | Size | Type   | Field         | Notes |
|--------|------|--------|---------------|-------|
| 0      | 4    | `i32`  | `tick`        | Game tick of the kill |
| 4      | 1    | `u8`   | `killer_idx`  | Player array index of killer |
| 5      | 1    | `u8`   | `victim_idx`  | Player array index of victim |
| 6      | 2    | `u16`  | `weapon_id`   | Weapon used |
| 8      | 1    | `u8`   | `kill_flags`  | `bit0`=headshot, `bit1`=thru_smoke, `bit2`=no_scope, `bit3`=attacker_blind, `bit4`=penetrated |
| 9      | 3    | `[u8;3]` | `_pad`     | Reserved |

---

### 6. Utility Events Block — `2 + util_count × 24 bytes`

| Offset | Size | Type  | Field        | Notes |
|--------|------|-------|--------------|-------|
| 0      | 2    | `u16` | `count`      | Number of utility throw events |

Each utility entry (24 bytes):

| Offset | Size | Type   | Field          | Notes |
|--------|------|--------|----------------|-------|
| 0      | 4    | `i32`  | `tick_throw`   | Tick when grenade was thrown |
| 4      | 4    | `i32`  | `tick_land`    | Tick when grenade landed/detonated |
| 8      | 1    | `u8`   | `thrower_idx`  | Player array index of thrower |
| 9      | 1    | `u8`   | `type`         | `1`=flash, `2`=HE, `3`=smoke, `4`=molotov/incendiary, `5`=decoy, `0`=unknown |
| 10     | 2    | `u16`  | `entity_id`    | Grenade entity ID (v5), was padding in v3/v4 |
| 12     | 4    | `f32`  | `land_pos_x`   | Landing X world position |
| 16     | 4    | `f32`  | `land_pos_y`   | Landing Y world position |
| 20     | 4    | `f32`  | `land_pos_z`   | Landing Z world position |

---

### 7. Grenade Trajectories Block — `4 + variable bytes`

| Offset | Size | Type  | Field   | Notes |
|--------|------|-------|---------|-------|
| 0      | 4    | `u32` | `count` | Number of trajectories |

Each trajectory entry (v5 header = 8 bytes + `point_count × 16` bytes):

| Offset | Size | Type   | Field          | Notes |
|--------|------|--------|----------------|-------|
| 0      | 1    | `u8`   | `thrower_idx`  | Player array index |
| 1      | 1    | `u8`   | `type`         | Same type codes as Util Events |
| 2      | 2    | `u16`  | `point_count`  | Number of trajectory points |
| 4      | 4    | `u32`  | `entity_id`    | Grenade entity ID (v5) |

Each trajectory point (16 bytes):

| Offset | Size | Type  | Field   | Notes |
|--------|------|-------|---------|-------|
| 0      | 4    | `i32` | `tick`  | Game tick at this point |
| 4      | 4    | `f32` | `pos_x` | World X |
| 8      | 4    | `f32` | `pos_y` | World Y |
| 12     | 4    | `f32` | `pos_z` | World Z |

---

### 8. Weapon Fire Block — `2 + variable bytes` (v4+)

Stores per-shot events in CSR (Compressed Sparse Row) format — each shot can hit zero or more victims.

| Offset | Size | Type  | Field   | Notes |
|--------|------|-------|---------|-------|
| 0      | 2    | `u16` | `count` | Number of weapon fire events |

Each weapon fire event (variable length):

| Offset | Size | Type  | Field           | Notes |
|--------|------|-------|-----------------|-------|
| 0      | 4    | `i32` | `tick`          | Tick the shot was fired |
| 4      | 4    | `i32` | `impact_tick`   | Tick bullet impacted (`-1` = no registered impact) |
| 8      | 1    | `u8`  | `attacker_idx`  | Player array index of shooter |
| 9      | 2    | `u16` | `weapon_id`     | Weapon used |
| 11     | 1    | `u8`  | `victim_count`  | Number of victims hit (0 = miss) |

Per victim (4 bytes each, repeated `victim_count` times):

| Offset | Size | Type  | Field        | Notes |
|--------|------|-------|--------------|-------|
| 0      | 1    | `u8`  | `victim_idx` | Player array index (`255`=unknown/world) |
| 1      | 2    | `u16` | `damage`     | Damage dealt |
| 3      | 1    | `u8`  | `is_kill`    | `1`=killed, `0`=not killed |

> v3 files do not have this block; the loader falls back to synthesizing weapon fire data from the Kill Events block.

---

## Version History

| Version | Key Changes |
|---------|-------------|
| v2      | Original format. Fixed-grid frames (all ticks, all players). Player entries 44 bytes. |
| v3      | Players block gains `frame_count` (u16). Frames become alive-only with tick prefix. Player entries 46 bytes. |
| v4      | Added `traj_offset` and `wf_offset` in header. Grenade Trajectories block and Weapon Fire block introduced. Utility events `entity_id` was padding in earlier versions. |
| v5      | Angles changed from `i16` (scaled) to `f32` (degrees). Frame size increases from 35 to 39 bytes. Trajectory `entity_id` widened from `u16` to `u32`. |

---

## How It Is Used in This Project

### Writing (Parser → S2R)

The tick-by-tick parser (`collection_processor.rs`) calls `write_collection_s2r()` after completing a two-pass demo parse:

1. **Pass 1 (player data):** Collects per-tick position, angle, health, ammo, velocity, and flag state for each player into `grouped_records: HashMap<u64, Vec<TickRecord>>`.
2. **Pass 2 (grenade data):** Collects utility throw events, grenade trajectory points, and weapon fire events.
3. The writer serialises all collected data into the `.s2r` binary, computing section offsets before writing so the header can be written first.

Output files are named using the same convention as NPZ files but with a `.s2r` extension, e.g.:

```
ACE_1-6497baae-ef12-4d78-95b9-f6fd432c9131_4_s2r
```

### Reading (CollectionBrowser)

`s2r_loader.rs` implements `NpzData::load_from_s2r_file()` which reads an `.s2r` file and produces the same `NpzData` struct that the radar view uses — making `.s2r` a drop-in alternative to `.npz` with no external dependencies.

The loader is version-aware and handles all formats from v2 to v5:
- v2 uses fixed-grid frame parsing
- v3/v4 use variable-length alive-only frames with i16 angles
- v5 uses variable-length alive-only frames with f32 angles

### Inspection / Debugging

`s2r_inspector.py` and `s2r_diag.py` provide drag-and-drop tools to parse and human-read `.s2r` files:

```
python s2r_inspector.py <file.s2r>
```

This produces a `.txt` dump alongside the `.s2r` file showing the header, player list, kill events, utility events, trajectories, weapon fire, and per-player tick tables — useful for verifying parser output.

---

## Relationship to NPZ

`.s2r` and `.npz` files carry equivalent data; both are produced for each collection. The key differences:

| Feature           | `.npz`                        | `.s2r`                         |
|-------------------|-------------------------------|-------------------------------|
| Encoding          | NumPy compressed arrays       | Custom flat binary             |
| Dependencies      | NumPy (Python)                | None (pure binary)             |
| Seekability       | Requires full decompression   | Random access via header offsets |
| Angle precision   | f64 (double)                  | f32 (v5+) / scaled i16 (v3/v4) |
| Primary use       | Python analytics / tooling    | CollectionBrowser / s&box editor |


