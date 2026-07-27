//! S2R binary output writer for CS2 demo tick-by-tick data
//!
//! Writes per-collection replay data in the `.s2r` (S2 Replay) flat binary
//! format, designed for fast seekable loading in the S2DVRMod s&box editor.
//!
//! ## File Layout (little-endian, v4)
//!
//! ```text
//! [Header          – 64 bytes]
//! [Players block   – player_count × 46 bytes (includes frame_count per player)]
//! [Meta block      – 4 + meta_len bytes (JSON)]
//! [Frames block    – variable size, only alive ticks stored with tick prefix]
//! [Kill events     – 2 + kill_count × 12 bytes]
//! [Util events     – 2 + util_count × 24 bytes]
//! [Trajectories    – 4 + traj_count × variable bytes]
//! [Weapon Fire     – 2 + wf_count × variable bytes (CSR format)]
//! ```
//!
//! ## Header Layout (64 bytes)
//!
//! ```text
//! magic:           [u8; 4]  (offset  0)  "S2RF"
//! version:         u16      (offset  4)  = 5  (see S2R_VERSION)
//! player_count:    u8       (offset  6)
//! _pad:            u8       (offset  7)
//! tick_count:      u32      (offset  8)  total ticks in range (for reference)
//! min_tick:        i32      (offset 12)
//! players_offset:  u32      (offset 16)
//! meta_offset:     u32      (offset 20)
//! frames_offset:   u32      (offset 24)
//! kills_offset:    u32      (offset 28)
//! util_offset:     u32      (offset 32)
//! frame_stride:    u16      (offset 36)  = 39 bytes (4 tick + 35 data)
//! traj_offset:     u32      (offset 38)  trajectory block offset
//! wf_offset:       u32      (offset 42)  weapon fire block offset
//! _reserved:       [u8; 18] (offset 46)
//! ```
//!
//! ## Players Block (v3) — player_count × 46 bytes
//!
//! ```text
//! steamid:      u64      (8)
//! name:         [u8;32]  (32)
//! team:         u8       (1)   2=T  3=CT  0=unknown
//! frame_count:  u16      (2)   number of alive frames for this player
//! _pad:         [u8;3]   (3)
//! ```
//!
//! ## Frames Block (v3) — per-player variable length
//!
//! For each player, store only alive ticks:
//! ```text
//! tick:       i32   (4)   tick number
//! pos_x:      f32   (4)   CS2 world units
//! pos_y:      f32   (4)
//! pos_z:      f32   (4)
//! yaw:        i16   (2)   degrees × 182.044 (±180° → ±32767)
//! pitch:      i16   (2)   same scale
//! weapon_id:  u16   (2)   numeric item-def index
//! flags:      u16   (2)   see FLAGS_* constants below (no alive bit)
//! ammo:       u8    (1)
//! health:     u8    (1)   1–100
//! armor:      u8    (1)   0–100
//! vel_x:      i16   (2)   velocity_x × 10
//! vel_y:      i16   (2)   velocity_y × 10
//! vel_z:      i16   (2)   velocity_z × 10
//! mouse_vel:  i16   (2)   mouse_velocity × 10
//! ```
//! Total: 4 (tick) + 31 (data) = 35 bytes per alive frame
//!
//! ## Flags Bitfield (u16) — v3 (no alive bit)
//!
//! ```text
//! bit  0  in_reload
//! bit  1  scoped
//! bit  2  inspecting
//! bit  3  airborne
//! bit  4  walking
//! bit  5  defusing
//! bit  6  fw (forward key)
//! bit  7  lf (left key)
//! bit  8  rt (right key)
//! bit  9  bk (back key)
//! bit 10  fire
//! bit 11  crouching
//! ```

use super::data_types::TickRecord;
use super::grenade_processor::{GrenadeStats, GrenadeTrajectory, UtilityThrown, WeaponFireEvent};
use super::kill_collection_parser::{Collection, KillCollectionData};
use anyhow::{anyhow, Result};
use std::collections::HashMap;
use std::fs::File;
use std::io::{BufWriter, Write};
use std::path::Path;

// ─── Format constants ─────────────────────────────────────────────────────────

const S2R_MAGIC: &[u8; 4] = b"S2RF";
/// Format revision written into the header. Recorded per asset in `tick_assets` so a stale
/// output is detectable in SQL rather than only by reading the file back.
pub const S2R_VERSION: u16 = 5;

const HEADER_SIZE: u32 = 64;
const PLAYER_ENTRY_SIZE: u32 = 46; // 8 + 32 + 1 + 2 + 3 (added frame_count: u16)
/// Frame data size in bytes (excluding tick prefix).
/// v5: 35 bytes — pos(12) + yaw_f32(4) + pitch_f32(4) + weapon(2) + flags(2) + ammo+health+armor(3) + vel_x,y,z,mouse(8)
const FRAME_DATA_SIZE: u16 = 35;
/// Tick prefix size for v5 format.
const TICK_PREFIX_SIZE: u16 = 4;
/// Total bytes per alive frame: tick (4) + data (35) = 39 bytes.
const FRAME_STRIDE: u16 = TICK_PREFIX_SIZE + FRAME_DATA_SIZE;
const KILL_ENTRY_SIZE: u32 = 12;
#[allow(dead_code)]
const UTIL_ENTRY_SIZE: u32 = 24; // documented for C# reader reference

/// Angle scale factor (kept for reference / backward-compat C# readers).
/// v5+ stores angles as f32 directly — this constant is no longer used by the writer.
#[allow(dead_code)]
const ANGLE_SCALE: f32 = 182.0444;

/// Velocity scale factor: encode units/s as i16 with 0.1 resolution.
/// max i16 (32767) / 10 = 3276.7 units/s — well above any CS2 speed cap.
const VEL_SCALE: f32 = 10.0;

/// Mouse velocity scale factor: encode degrees/tick as i16 with 0.1 resolution.
const MOUSE_VEL_SCALE: f32 = 10.0;

/// Clamp an f32, scale it, and convert to i16.
#[inline]
fn encode_scaled_i16(val: f32, scale: f32) -> i16 {
    (val * scale)
        .round()
        .clamp(i16::MIN as f32, i16::MAX as f32) as i16
}

// ─── Internal structures ──────────────────────────────────────────────────────

struct KillEvent {
    tick: i32,
    killer_idx: u8,
    victim_idx: u8,
    weapon_id: u16,
    kill_flags: u8, // bit 0=headshot, 1=thru_smoke, 2=no_scope, 3=attacker_blind, 4=penetrated
}

// ─── Helpers ──────────────────────────────────────────────────────────────────

/// Encode a degree angle into an i16 (clamped before cast).
#[inline]
fn encode_angle(degrees: f32) -> i16 {
    let scaled = degrees * ANGLE_SCALE;
    scaled.round().clamp(i16::MIN as f32, i16::MAX as f32) as i16
}

/// Write exactly 32 bytes as null-padded UTF-8 (truncated if longer than 31 chars).
fn write_name32(w: &mut impl Write, name: &str) -> Result<()> {
    let bytes = name.as_bytes();
    let len = bytes.len().min(31);
    w.write_all(&bytes[..len])?;
    // Zero-pad to exactly 32 bytes
    let padding = 32 - len;
    w.write_all(&vec![0u8; padding])?;
    Ok(())
}

/// Classify utility weapon name to a type byte.
fn util_type_byte(weapon: &str) -> u8 {
    let s = weapon.to_ascii_lowercase();
    if s.contains("flash") {
        1
    } else if s.contains("hegren") || s == "he" {
        2
    } else if s.contains("smoke") {
        3
    } else if s.contains("molotov") || s.contains("incgren") {
        4
    } else if s.contains("decoy") {
        5
    } else {
        0
    }
}

/// Map weapon name to ID using the shared weapon mapper.
fn map_weapon_name_to_id(weapon_name: &str) -> u16 {
    let weapon_map = super::weapon_mapper::create_weapon_name_to_id_map();
    let normalized = weapon_name.to_lowercase().replace("weapon_", "");
    weapon_map.get(&normalized).copied().unwrap_or(0) as u16
}

/// Parse a semicolon-delimited list string like `[45230;45350;45475]` into Vec<i32>.
fn parse_list_i32(s: &str) -> Vec<i32> {
    s.trim_matches(|c| c == '[' || c == ']')
        .split(';')
        .filter_map(|p| p.trim().parse::<i32>().ok())
        .collect()
}

/// Parse a semicolon-delimited list into Vec<u16>.
fn parse_list_u16(s: &str) -> Vec<u16> {
    s.trim_matches(|c| c == '[' || c == ']')
        .split(';')
        .filter_map(|p| p.trim().parse::<u16>().ok())
        .collect()
}

// ─── Kill events builder ──────────────────────────────────────────────────────

fn build_kill_events(
    collection: &Collection,
    collection_data: &KillCollectionData,
    steamid_to_idx: &HashMap<u64, usize>,
) -> Vec<KillEvent> {
    // Prefer per-kill details when available (from CSV collection details section)
    if let Some(details) = collection_data
        .collection_details
        .get(&collection.collection_num)
    {
        return details
            .iter()
            .map(|d| {
                let killer_idx = steamid_to_idx
                    .get(&d.killer_steamid)
                    .copied()
                    .unwrap_or(255) as u8;
                let victim_idx = steamid_to_idx
                    .get(&d.victim_steamid)
                    .copied()
                    .unwrap_or(255) as u8;
                KillEvent {
                    tick: d.kill_tick as i32,
                    killer_idx,
                    victim_idx,
                    weapon_id: d.player_weapon_id as u16,
                    kill_flags: 0,
                }
            })
            .collect();
    }

    // Fallback: parse the aggregated string fields on the Collection
    let ticks = parse_list_i32(&collection.kill_ticks);
    let victims = parse_list_i32(&collection.victims_index);
    let weapons = parse_list_u16(&collection.weapons_id);
    let killer_idx = steamid_to_idx
        .get(&collection.steam_id)
        .copied()
        .unwrap_or(0) as u8;

    ticks
        .iter()
        .enumerate()
        .map(|(i, &tick)| KillEvent {
            tick,
            killer_idx,
            victim_idx: victims.get(i).copied().unwrap_or(255) as u8,
            weapon_id: weapons.get(i).copied().unwrap_or(0),
            kill_flags: 0,
        })
        .collect()
}

// ─── Meta JSON builder ────────────────────────────────────────────────────────

fn build_meta_json(
    collection: &Collection,
    collection_data: &KillCollectionData,
    steamid_to_idx: &HashMap<u64, usize>,
    grouped_records: &HashMap<u64, Vec<TickRecord>>,
    grenade_stats: &GrenadeStats,
    weapon_switch_ticks: &[i32],
    pad_ticks: i32,
) -> Result<String> {
    // Build player list ordered by index.
    // Normalise team to "T"/"CT"/"?" here — PlayerInfo.team may hold a raw numeric
    // string ("2"/"3") or "Unknown" depending on the CSV parsing path. The reader
    // should never have to guess the team format.
    //
    // PRIORITY:
    // 1. CSV team (if valid T/CT)
    // 2. Demo-parsed team from TickRecords (fallback when CSV has no valid team)
    // 3. Default to "?" (unknown)
    let mut players: Vec<serde_json::Value> = collection_data
        .players
        .iter()
        .filter_map(|p| {
            steamid_to_idx.get(&p.steam_id).map(|&idx| {
                // Try CSV team first
                let csv_team = match p.team.trim() {
                    "T" | "2" | "Terrorist" => Some("T"),
                    "CT" | "3" | "Counter-Terrorist" => Some("CT"),
                    _ => None,
                };

                // Fallback to demo-parsed team from TickRecords
                let team_str = csv_team
                    .or_else(|| {
                        grouped_records
                            .get(&p.steam_id)
                            .and_then(|records| records.first())
                            .map(|rec| rec.team.as_str())
                            .and_then(|t| match t {
                                "T" | "2" | "Terrorist" => Some("T"),
                                "CT" | "3" | "Counter-Terrorist" => Some("CT"),
                                _ => None,
                            })
                    })
                    .unwrap_or("?");

                serde_json::json!({
                    "steamid": p.steam_id.to_string(),
                    "name":    p.player_name,
                    "index":   idx,
                    "team":    team_str,
                })
            })
        })
        .collect();
    players.sort_by_key(|v| v["index"].as_u64().unwrap_or(0));

    let padding_value = if pad_ticks == 0 { -1 } else { pad_ticks };

    let meta = serde_json::json!({
        "version":                  1,
        "collection_type":          collection.collection_type,
        "collection_num":           collection.collection_num,
        "tick_duration":            collection.tick_duration,
        "map_name":                 collection.map_name,
        "game_version":             collection_data.demo_info.game_version,
        "killer_index":             collection.killer_index,
        "killer_team":              collection.killer_team,
        "start_tick":               collection.start_kill_tick,
        "end_tick":                 collection.end_kill_tick,
        "killer_name":              collection.killer_name,
        "killer_steamid":           collection.steam_id.to_string(),
        "demo_name":                collection.demo_name,
        "folder":                   collection.folder,
        "killer_radius":            collection.killer_radius,
        "victims_radius":           collection.victims_radius,
        "killer_move_distance":     collection.killer_move_distance,
        "victim_team":              collection.victim_team,
        "round_start_tick":         collection.round_start_tick,
        "round_end_tick":           collection.round_end_tick,
        "round_freeze_end":         collection.round_freeze_end,
        "round":                    collection.round,
        "weapons":                  collection.weapons,
        "weapons_id":               collection.weapons_id,
        "kill_ticks":               collection.kill_ticks,
        "victims_index":            collection.victims_index,
        "weapon_switch_ticks":      weapon_switch_ticks,
        "padding":                  padding_value,
        "ticks_tracked":            collection.tick_duration,
        "game_start_offset":        collection_data.demo_info.game_start_offset,
        "parsed":                   1u32,
        "hits":                     grenade_stats.hits,
        "misses":                   grenade_stats.misses,
        "hit_rate":                 grenade_stats.hit_rate,
        "util_thrown":              grenade_stats.util_thrown,
        "util_thrown_ticks":        grenade_stats.util_thrown_ticks,
        "util_land_ticks":          grenade_stats.util_land_ticks,
        "weapons_damaged":          grenade_stats.weapons_damaged,
        "weapons_damaged_num_hits": grenade_stats.weapons_damaged_num_hits,
        "total_ticks":              collection_data.demo_info.total_ticks,
        "players":                  players,
    });

    Ok(serde_json::to_string(&meta)?)
}

// ─── Main writer ──────────────────────────────────────────────────────────────

/// Write a `.s2r` file from parsed tick data alongside the NPZ file.
///
/// The output path should use the same naming convention as the NPZ file,
/// just with `.s2r` extension instead of `.npz`.
pub fn write_collection_s2r(
    output_path: &Path,
    grouped_records: &HashMap<u64, Vec<TickRecord>>,
    collection: &Collection,
    collection_data: &KillCollectionData,
    utility_thrown: &[UtilityThrown],
    grenade_trajectories: &[GrenadeTrajectory],
    weapon_fire_events: &[WeaponFireEvent],
    grenade_stats: &GrenadeStats,
    weapon_switch_ticks: &[i32],
    pad_ticks: i32,
) -> Result<()> {
    // ── Steamid → index mapping (sorted for determinism) ──────────────────────
    let mut sorted_steamids: Vec<u64> = grouped_records.keys().copied().collect();
    sorted_steamids.sort();
    let steamid_to_idx: HashMap<u64, usize> = sorted_steamids
        .iter()
        .enumerate()
        .map(|(i, &s)| (s, i))
        .collect();
    let player_count = sorted_steamids.len();
    if player_count > 255 {
        return Err(anyhow!("Player count {} exceeds u8 maximum", player_count));
    }

    // ── Tick range ─────────────────────────────────────────────────────────────
    let mut min_tick = i32::MAX;
    let mut max_tick = i32::MIN;
    for records in grouped_records.values() {
        for r in records {
            if r.tick < min_tick {
                min_tick = r.tick;
            }
            if r.tick > max_tick {
                max_tick = r.tick;
            }
        }
    }
    if min_tick == i32::MAX || max_tick == i32::MIN {
        return Err(anyhow!(
            "No tick data found for collection {}",
            collection.collection_num
        ));
    }
    let tick_count = (max_tick - min_tick + 1) as u32;

    // ── Build variable-length sections ahead of time to compute offsets ───────
    let meta_json = build_meta_json(
        collection,
        collection_data,
        &steamid_to_idx,
        grouped_records,
        grenade_stats,
        weapon_switch_ticks,
        pad_ticks,
    )?;
    let meta_bytes = meta_json.as_bytes();
    let meta_len = meta_bytes.len() as u32;

    let kill_events = build_kill_events(collection, collection_data, &steamid_to_idx);
    let kill_count = kill_events.len() as u32;
    let util_count = utility_thrown.len() as u32;

    // ── Count alive frames per player for v3 format ────────────────────────────
    let mut alive_frame_counts: Vec<u16> = Vec::with_capacity(player_count);
    for &sid in &sorted_steamids {
        let count = grouped_records
            .get(&sid)
            .map(|records| records.iter().filter(|r| r.alive > 0).count() as u16)
            .unwrap_or(0);
        alive_frame_counts.push(count);
    }

    // ── Compute frames block size (v3: variable per player) ────────────────────
    let frames_block_size: u32 = alive_frame_counts
        .iter()
        .map(|&count| (count as u32) * (FRAME_STRIDE as u32))
        .sum();

    // ── Compute section offsets ────────────────────────────────────────────────
    let players_offset: u32 = HEADER_SIZE;
    let meta_offset: u32 = players_offset + (player_count as u32 * PLAYER_ENTRY_SIZE);
    let frames_offset: u32 = meta_offset + 4 + meta_len;
    let kills_offset: u32 = frames_offset + frames_block_size;
    let util_offset: u32 = kills_offset + 2 + kill_count * KILL_ENTRY_SIZE;

    // Trajectory block: 4 (count u32) + per-traj: 8 header + 16 * point_count
    // v5 traj header: thrower(1)+type(1)+point_count(2)+entity_id(4) = 8 bytes
    let traj_block_size: u32 = 4 + grenade_trajectories
        .iter()
        .map(|t| 8u32 + 16 * t.trajectory_points.len() as u32)
        .sum::<u32>();
    let traj_offset: u32 = util_offset + 2 + util_count * UTIL_ENTRY_SIZE;
    let wf_offset: u32 = traj_offset + traj_block_size;

    // ── Ensure output directory exists ────────────────────────────────────────
    if let Some(parent) = output_path.parent() {
        std::fs::create_dir_all(parent)?;
    }

    let file = File::create(output_path)?;
    let mut w = BufWriter::with_capacity(1 << 20, file); // 1 MB write buffer

    // =========================================================================
    // HEADER — 64 bytes
    // =========================================================================
    w.write_all(S2R_MAGIC)?; // [0..4]   magic "S2RF"
    w.write_all(&S2R_VERSION.to_le_bytes())?; // [4..6]   version
    w.write_all(&[player_count as u8])?; // [6]      player_count
    w.write_all(&[0u8])?; // [7]      _pad
    w.write_all(&tick_count.to_le_bytes())?; // [8..12]  tick_count
    w.write_all(&min_tick.to_le_bytes())?; // [12..16] min_tick
    w.write_all(&players_offset.to_le_bytes())?; // [16..20] players_offset
    w.write_all(&meta_offset.to_le_bytes())?; // [20..24] meta_offset
    w.write_all(&frames_offset.to_le_bytes())?; // [24..28] frames_offset
    w.write_all(&kills_offset.to_le_bytes())?; // [28..32] kills_offset
    w.write_all(&util_offset.to_le_bytes())?; // [32..36] util_offset
    w.write_all(&FRAME_STRIDE.to_le_bytes())?; // [36..38] frame_stride — use this to seek
    w.write_all(&traj_offset.to_le_bytes())?; // [38..42] traj_offset
    w.write_all(&wf_offset.to_le_bytes())?; // [42..46] wf_offset
    w.write_all(&[0u8; 18])?; // [46..64] reserved

    // =========================================================================
    // PLAYERS BLOCK (v3) — player_count × 46 bytes
    //   steamid:     u64   (8)
    //   name:        [u8;32]
    //   team:        u8    (1)   2=T  3=CT  0=unknown
    //   frame_count: u16   (2)   number of alive frames for this player
    //   _pad:        [u8;3]
    // =========================================================================
    for (idx, &sid) in sorted_steamids.iter().enumerate() {
        let info = collection_data.players.iter().find(|p| p.steam_id == sid);
        let name = info.map(|p| p.player_name.as_str()).unwrap_or("Unknown");

        // PRIORITY:
        // 1. CSV team (if valid T/CT)
        // 2. Demo-parsed team from TickRecords (fallback when CSV has no valid team)
        // 3. Default to 0 (unknown)
        let csv_team: Option<u8> = info.and_then(|p| match p.team.as_str() {
            "T" | "2" => Some(2),
            "CT" | "3" => Some(3),
            _ => None,
        });

        let team: u8 = csv_team.unwrap_or_else(|| {
            grouped_records
                .get(&sid)
                .and_then(|records| records.first())
                .map(|rec| match rec.team.as_str() {
                    "T" | "2" => 2,
                    "CT" | "3" => 3,
                    _ => 0,
                })
                .unwrap_or(0)
        });

        let frame_count = alive_frame_counts[idx];

        w.write_all(&sid.to_le_bytes())?; // steamid: u64
        write_name32(&mut w, name)?; // name: [u8; 32]
        w.write_all(&[team])?; // team: u8
        w.write_all(&frame_count.to_le_bytes())?; // frame_count: u16
        w.write_all(&[0u8; 3])?; // _pad
    }

    // =========================================================================
    // META BLOCK — 4 + meta_len bytes
    // =========================================================================
    w.write_all(&meta_len.to_le_bytes())?;
    w.write_all(meta_bytes)?;

    // =========================================================================
    // FRAMES BLOCK (v3) — per-player variable length, only alive frames
    //   For each player, in player index order:
    //     For each alive tick:
    //       tick:       i32   (4)   tick number
    //       pos_x:      f32   (4)
    //       pos_y:      f32   (4)
    //       pos_z:      f32   (4)
    //       yaw:        i16   (2)
    //       pitch:      i16   (2)
    //       weapon_id:  u16   (2)
    //       flags:      u16   (2)   no alive bit
    //       ammo:       u8    (1)
    //       health:     u8    (1)
    //       armor:      u8    (1)
    //       vel_x:      i16   (2)
    //       vel_y:      i16   (2)
    //       vel_z:      i16   (2)
    //       mouse_vel:  i16   (2)
    //     Total: 4 + 31 = 35 bytes per alive frame
    // =========================================================================
    for &sid in &sorted_steamids {
        let records = grouped_records
            .get(&sid)
            .map(|r| r.as_slice())
            .unwrap_or(&[]);

        // Write only alive frames, sorted by tick
        for rec in records.iter().filter(|r| r.alive > 0) {
            // Build flags (bits 0–11, no alive bit in v5)
            let mut flags: u16 = 0;
            if rec.in_reload > 0 {
                flags |= 1 << 0;
            }
            if rec.scoped > 0 {
                flags |= 1 << 1;
            }
            if rec.inspecting > 0 {
                flags |= 1 << 2;
            }
            if rec.airborne > 0 {
                flags |= 1 << 3;
            }
            if rec.walking > 0 {
                flags |= 1 << 4;
            }
            if rec.defusing > 0 {
                flags |= 1 << 5;
            }
            if rec.fw > 0 {
                flags |= 1 << 6;
            }
            if rec.lf > 0 {
                flags |= 1 << 7;
            }
            if rec.rt > 0 {
                flags |= 1 << 8;
            }
            if rec.bk > 0 {
                flags |= 1 << 9;
            }
            if rec.fire > 0 {
                flags |= 1 << 10;
            }
            if rec.crouching > 0 {
                flags |= 1 << 11;
            }

            let weapon_id: u16 = rec.weapon_id.parse().unwrap_or(0);
            let ammo = rec.ammo.min(255) as u8;

            // Velocity components scaled to i16
            let vel_x = encode_scaled_i16(rec.velocity_x, VEL_SCALE);
            let vel_y = encode_scaled_i16(rec.velocity_y, VEL_SCALE);
            let vel_z = encode_scaled_i16(rec.velocity_z, VEL_SCALE);
            let mouse_vel = encode_scaled_i16(rec.mouse_velocity, MOUSE_VEL_SCALE);

            // Write tick prefix
            w.write_all(&rec.tick.to_le_bytes())?; // tick: i32

            // Write frame data (35 bytes, v5: yaw/pitch as f32)
            w.write_all(&rec.pos_x.to_le_bytes())?; // pos_x:  f32
            w.write_all(&rec.pos_y.to_le_bytes())?; // pos_y:  f32
            w.write_all(&rec.pos_z.to_le_bytes())?; // pos_z:  f32
            w.write_all(&rec.view_yaw.to_le_bytes())?; // yaw:    f32 (v5: was i16)
            w.write_all(&rec.view_pitch.to_le_bytes())?; // pitch:  f32 (v5: was i16)
            w.write_all(&weapon_id.to_le_bytes())?; // weapon_id: u16
            w.write_all(&flags.to_le_bytes())?; // flags:  u16
            w.write_all(&[ammo])?; // ammo:   u8
            w.write_all(&[rec.health])?; // health: u8
            w.write_all(&[rec.armor])?; // armor:  u8
            w.write_all(&vel_x.to_le_bytes())?; // vel_x:  i16
            w.write_all(&vel_y.to_le_bytes())?; // vel_y:  i16
            w.write_all(&vel_z.to_le_bytes())?; // vel_z:  i16
            w.write_all(&mouse_vel.to_le_bytes())?; // mouse:  i16
        }
    }

    // =========================================================================
    // KILL EVENTS BLOCK — 2 + kill_count × 12 bytes
    //   count:      u16
    //   tick:       i32   (4)
    //   killer_idx: u8    (1)
    //   victim_idx: u8    (1)
    //   weapon_id:  u16   (2)
    //   kill_flags: u8    (1)   bit0=headshot, bit1=thru_smoke, bit2=no_scope
    //   _pad:       [u8;3] (3)
    // =========================================================================
    w.write_all(&(kill_events.len() as u16).to_le_bytes())?;
    for ev in &kill_events {
        w.write_all(&ev.tick.to_le_bytes())?;
        w.write_all(&[ev.killer_idx])?;
        w.write_all(&[ev.victim_idx])?;
        w.write_all(&ev.weapon_id.to_le_bytes())?;
        w.write_all(&[ev.kill_flags])?;
        w.write_all(&[0u8; 3])?;
    }

    // =========================================================================
    // UTILITY EVENTS BLOCK — 2 + util_count × 24 bytes
    //   count:       u16
    //   tick_throw:  i32   (4)
    //   tick_land:   i32   (4)
    //   thrower_idx: u8    (1)
    //   type:        u8    (1)   1=flash 2=he 3=smoke 4=molotov 5=decoy
    //   entity_id:   u16   (2)   v5: grenade entity ID (was pad in v3/v4)
    //   land_pos:    [f32;3] (12)
    // =========================================================================
    w.write_all(&(utility_thrown.len() as u16).to_le_bytes())?;
    for ut in utility_thrown {
        let thrower_idx = steamid_to_idx
            .get(&ut.thrower_steamid)
            .copied()
            .unwrap_or(255) as u8;
        let utype = util_type_byte(&ut.weapon);
        let entity_id_u16 = (ut.entity_id as u32 & 0xFFFF) as u16; // truncate to u16

        w.write_all(&ut.tick_throw.to_le_bytes())?;
        w.write_all(&ut.tick_land.to_le_bytes())?;
        w.write_all(&[thrower_idx])?;
        w.write_all(&[utype])?;
        w.write_all(&entity_id_u16.to_le_bytes())?; // entity_id: u16 (v5)
        w.write_all(&ut.util_pos_x.to_le_bytes())?;
        w.write_all(&ut.util_pos_y.to_le_bytes())?;
        w.write_all(&ut.util_pos_z.to_le_bytes())?;
    }

    // =========================================================================
    // GRENADE TRAJECTORIES BLOCK — 4 + traj_count × variable bytes
    //   count:        u32   (4)
    //   For each trajectory (v5 header = 8 bytes):
    //     thrower_idx: u8    (1)
    //     type:        u8    (1)   1=flash 2=he 3=smoke 4=molotov 5=decoy
    //     point_count: u16   (2)
    //     entity_id:   u32   (4)   v5: grenade entity ID
    //     points:      [i32, f32, f32, f32] × point_count (each point = 16 bytes)
    //       tick:      i32   (4)
    //       pos_x:     f32   (4)
    //       pos_y:     f32   (4)
    //       pos_z:     f32   (4)
    // =========================================================================
    w.write_all(&(grenade_trajectories.len() as u32).to_le_bytes())?;
    for traj in grenade_trajectories {
        let thrower_idx = steamid_to_idx.get(&traj.steamid).copied().unwrap_or(255) as u8;
        let utype = util_type_byte(&traj.grenade_type);
        let point_count = traj.trajectory_points.len() as u16;

        w.write_all(&[thrower_idx])?;
        w.write_all(&[utype])?;
        w.write_all(&point_count.to_le_bytes())?;
        w.write_all(&(traj.entity_id as u32).to_le_bytes())?; // entity_id: u32 (v5)

        for point in &traj.trajectory_points {
            w.write_all(&point.tick.to_le_bytes())?;
            w.write_all(&point.pos_x.to_le_bytes())?;
            w.write_all(&point.pos_y.to_le_bytes())?;
            w.write_all(&point.pos_z.to_le_bytes())?;
        }
    }

    // =========================================================================
    // WEAPON FIRE EVENTS BLOCK (v4) — 2 + wf_count × variable bytes (CSR format)
    //   count:        u16   (2)
    //   For each weapon fire event:
    //     tick:         i32   (4)   when shot was fired
    //     impact_tick:  i32   (4)   when bullet landed (-1 if no impact)
    //     attacker_idx: u8    (1)   shooter player index
    //     weapon_id:    u16   (2)   weapon used
    //     victim_count: u8    (1)   number of victims hit (CSR row length)
    //     For each victim:
    //       victim_idx: u8    (1)   hit player index (255 = unknown/world)
    //       damage:     u16   (2)   damage dealt
    //       is_kill:    u8    (1)   1 = killed, 0 = not
    // =========================================================================
    // Resolve the killer's player index once.
    // process_weapon_fire_events() already filters to only the killer's shots,
    // so every event's attacker is collection.steam_id.  Resolving via
    // wf.attacker_steamid is unreliable because the CS2 weapon_fire game-event
    // only carries a user-id (not a steamid), which may not resolve correctly.
    let killer_attacker_idx: u8 = steamid_to_idx
        .get(&collection.steam_id)
        .copied()
        .unwrap_or(255) as u8;

    w.write_all(&(weapon_fire_events.len() as u16).to_le_bytes())?;
    for wf in weapon_fire_events {
        let attacker_idx = killer_attacker_idx;
        let weapon_id = map_weapon_name_to_id(&wf.weapon);
        let impact_tick = wf.impact_tick.unwrap_or(-1);
        let victim_count = wf.victim_steamids.len() as u8;

        w.write_all(&wf.tick.to_le_bytes())?; // tick: i32
        w.write_all(&impact_tick.to_le_bytes())?; // impact_tick: i32
        w.write_all(&[attacker_idx])?; // attacker_idx: u8
        w.write_all(&weapon_id.to_le_bytes())?; // weapon_id: u16
        w.write_all(&[victim_count])?; // victim_count: u8

        // Write victims (CSR data)
        for i in 0..wf.victim_steamids.len() {
            let victim_idx = steamid_to_idx
                .get(&wf.victim_steamids[i])
                .copied()
                .unwrap_or(255) as u8;
            let damage = wf.damages[i].min(65535) as u16;
            let is_kill = if wf.kill_flags[i] { 1u8 } else { 0u8 };

            w.write_all(&[victim_idx])?; // victim_idx: u8
            w.write_all(&damage.to_le_bytes())?; // damage: u16
            w.write_all(&[is_kill])?; // is_kill: u8
        }
    }

    w.flush()?;
    Ok(())
}

/// Read the format version from an existing S2R file.
///
/// Returns `None` if the file is missing, too short to hold a header, or does not carry the
/// S2RF magic - all of which mean "not a usable S2R output" for skip-check purposes.
pub fn read_s2r_version(path: &Path) -> Option<u16> {
    let bytes = std::fs::read(path).ok()?;
    if bytes.len() < HEADER_SIZE as usize || &bytes[0..4] != S2R_MAGIC {
        return None;
    }
    Some(u16::from_le_bytes([bytes[4], bytes[5]]))
}

/// Whether `path` is an S2R file this build considers current.
///
/// A file written by an older revision of the format is not a valid reason to skip
/// regeneration, which the previous existence-only check could not express.
pub fn is_current_s2r(path: &Path) -> bool {
    read_s2r_version(path) == Some(S2R_VERSION)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The module docblock is the reference any consumer of this format reads, and it had
    /// drifted two revisions (documenting version 4 and a 35-byte stride while the writer
    /// emitted version 5 and 39). Pin the constants so the next change to them fails here
    /// and prompts updating the docs above.
    #[test]
    fn documented_header_values_match_the_constants() {
        assert_eq!(S2R_VERSION, 5, "docblock documents version 5");
        assert_eq!(FRAME_STRIDE, 39, "docblock documents a 39-byte frame stride");
        assert_eq!(TICK_PREFIX_SIZE, 4, "docblock documents a 4-byte tick prefix");
        assert_eq!(FRAME_DATA_SIZE, 35, "docblock documents 35 bytes of frame data");
        assert_eq!(FRAME_STRIDE, TICK_PREFIX_SIZE + FRAME_DATA_SIZE);
    }

    fn header_with_version(version: u16) -> Vec<u8> {
        let mut bytes = vec![0u8; HEADER_SIZE as usize];
        bytes[0..4].copy_from_slice(S2R_MAGIC);
        bytes[4..6].copy_from_slice(&version.to_le_bytes());
        bytes
    }

    #[test]
    fn current_version_file_is_accepted() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("c.s2r");
        std::fs::write(&path, header_with_version(S2R_VERSION)).unwrap();

        assert_eq!(read_s2r_version(&path), Some(S2R_VERSION));
        assert!(is_current_s2r(&path));
    }

    /// An output written by an older revision must not suppress regeneration.
    #[test]
    fn older_version_file_is_not_current() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("c.s2r");
        std::fs::write(&path, header_with_version(S2R_VERSION - 1)).unwrap();

        assert!(!is_current_s2r(&path));
    }

    #[test]
    fn missing_truncated_and_foreign_files_are_not_current() {
        let dir = tempfile::tempdir().unwrap();

        let missing = dir.path().join("absent.s2r");
        assert!(!is_current_s2r(&missing));

        // Survivor of an interrupted write: correct magic, too short to be a header.
        let truncated = dir.path().join("truncated.s2r");
        std::fs::write(&truncated, b"S2RF\x05\x00").unwrap();
        assert!(!is_current_s2r(&truncated));

        let foreign = dir.path().join("foreign.s2r");
        std::fs::write(&foreign, vec![0u8; HEADER_SIZE as usize]).unwrap();
        assert!(!is_current_s2r(&foreign));
    }
}
