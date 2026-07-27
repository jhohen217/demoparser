//! NPZ and S2R data loader for round replay visualization

use anyhow::{anyhow, Result};
use ndarray::{Array1, Array3, OwnedRepr, Ix1};
use ndarray_npy::NpzReader;
use std::collections::HashMap;
use std::fs::File;
use std::io::{BufReader, Read, Seek, SeekFrom};
use std::path::Path;

#[derive(Debug, Clone)]
pub struct NpzData {
    pub frames: Vec<i32>,
    pub pos: Array3<f32>, // [T, P, 3] - tick, player, xyz
    pub angles: Array3<f32>, // [T, P, 2] - tick, player, pitch/yaw
    pub player_meta: Vec<PlayerMeta>,
    pub kill_ticks: Vec<i32>,
    pub map_name: String,
    pub killer_index: usize,
    pub killer_steamid: u64,
    pub start_tick: i32,
    pub end_tick: i32,
    pub weapon_fire: Option<WeaponFireData>,
}

#[derive(Debug, Clone)]
pub struct WeaponFireData {
    pub tick: Vec<i32>,
    pub impact_tick: Vec<i32>,
    pub attacker: Vec<u8>,
    pub weapon_id: Vec<u16>,
    pub offsets: Vec<i32>,
    pub victim_idx: Vec<u8>,
    pub damage: Vec<u16>,
    pub kill: Vec<u8>,
}

#[derive(Debug, Clone, serde::Deserialize)]
pub struct PlayerMeta {
    pub steamid: String,
    pub name: String,
    pub index: usize,
    pub team: String,
}

#[derive(Debug, Clone, serde::Deserialize)]
pub struct CollectionInfo {
    pub collection_type: String,
    pub collection_num: u32,
    pub map_name: String,
    pub killer_index: u32,
    pub killer_steamid: u64,
    pub start_tick: u32,
    pub end_tick: u32,
    pub kill_ticks: String,
    pub killer_team: String,
    pub victim_team: String,
}

#[derive(Debug, Clone, serde::Deserialize)]
pub struct NpzMetadata {
    pub players: Vec<PlayerMeta>,
    pub kill_collection: CollectionInfo,
}

/// S2R-specific metadata structure (flat format, no kill_collection wrapper)
#[derive(Debug, Clone, serde::Deserialize)]
struct S2rMetadata {
    version: u32,
    collection_type: String,
    collection_num: u32,
    map_name: String,
    killer_index: u32,
    killer_steamid: String,
    start_tick: i32,
    end_tick: i32,
    kill_ticks: String,
    players: Vec<PlayerMeta>,
}

#[derive(Debug, Clone)]
pub struct PlayerBounds {
    pub min_x: f32,
    pub max_x: f32,
    pub min_y: f32,
    pub max_y: f32,
}

impl PlayerBounds {
    /// Calculate the center point of the bounds
    pub fn center(&self) -> (f32, f32) {
        let center_x = (self.min_x + self.max_x) / 2.0;
        let center_y = (self.min_y + self.max_y) / 2.0;
        (center_x, center_y)
    }

    /// Calculate the width and height of the bounds
    pub fn dimensions(&self) -> (f32, f32) {
        let width = self.max_x - self.min_x;
        let height = self.max_y - self.min_y;
        (width, height)
    }
}

impl NpzData {
    /// Load NPZ file from path
    pub fn load_from_file(path: &Path) -> Result<Self> {
        if !path.exists() {
            return Err(anyhow!("NPZ file not found: {}", path.display()));
        }

        let file = File::open(path)?;
        let mut npz = NpzReader::new(file)?;

        // Load dense arrays
        let frames: Array1<i32> = npz.by_name("frames")
            .map_err(|e| anyhow!("Failed to load frames: {}", e))?;
        
        let pos: Array3<f32> = npz.by_name("pos")
            .map_err(|e| anyhow!("Failed to load pos: {}", e))?;

        let angles: Array3<f32> = npz.by_name("angles")
            .map_err(|e| anyhow!("Failed to load angles: {}", e))?;

        // Load metadata
        let meta_bytes: Array1<u8> = npz.by_name("meta")
            .map_err(|e| anyhow!("Failed to load metadata: {}", e))?;
        
        let meta_json: Vec<u8> = meta_bytes.to_vec();
        let metadata: NpzMetadata = serde_json::from_slice(&meta_json)
            .map_err(|e| anyhow!("Failed to parse metadata: {}", e))?;

        // Parse kill ticks from metadata
        let kill_ticks: Vec<i32> = metadata.kill_collection.kill_ticks
            .split(';')
            .filter_map(|s| s.parse::<i32>().ok())
            .collect();

        // Load weapon fire arrays if present
        let weapon_fire = if let Ok(wf_tick) = npz.by_name::<OwnedRepr<i32>, Ix1>("wf_tick") {
            Some(WeaponFireData {
                tick: wf_tick.to_vec(),
                impact_tick: npz.by_name::<OwnedRepr<i32>, Ix1>("wf_impact_tick").map(|a| a.to_vec()).unwrap_or_default(),
                attacker: npz.by_name::<OwnedRepr<u8>, Ix1>("wf_attacker").map(|a| a.to_vec()).unwrap_or_default(),
                weapon_id: npz.by_name::<OwnedRepr<u16>, Ix1>("wf_weapon_id").map(|a| a.to_vec()).unwrap_or_default(),
                offsets: npz.by_name::<OwnedRepr<i32>, Ix1>("wf_offsets").map(|a| a.to_vec()).unwrap_or_default(),
                victim_idx: npz.by_name::<OwnedRepr<u8>, Ix1>("wf_victim_idx").map(|a| a.to_vec()).unwrap_or_default(),
                damage: npz.by_name::<OwnedRepr<u16>, Ix1>("wf_damage").map(|a| a.to_vec()).unwrap_or_default(),
                kill: npz.by_name::<OwnedRepr<u8>, Ix1>("wf_kill").map(|a| a.to_vec()).unwrap_or_default(),
            })
        } else {
            None
        };

        Ok(NpzData {
            frames: frames.to_vec(),
            pos,
            angles,
            player_meta: metadata.players,
            kill_ticks,
            map_name: metadata.kill_collection.map_name,
            killer_index: metadata.kill_collection.killer_index as usize,
            killer_steamid: metadata.kill_collection.killer_steamid,
            start_tick: metadata.kill_collection.start_tick as i32,
            end_tick: metadata.kill_collection.end_tick as i32,
            weapon_fire,
        })
    }

    /// Get player position at a specific tick index
    pub fn get_player_position(&self, tick_idx: usize, player_idx: usize) -> Option<(f32, f32, f32)> {
        if tick_idx >= self.frames.len() || player_idx >= self.pos.shape()[1] {
            return None;
        }

        let x = self.pos[[tick_idx, player_idx, 0]];
        let y = self.pos[[tick_idx, player_idx, 1]];
        let z = self.pos[[tick_idx, player_idx, 2]];

        // Check for NaN (player not present at this tick)
        if x.is_nan() || y.is_nan() || z.is_nan() {
            return None;
        }

        Some((x, y, z))
    }

    /// Get player view angles at a specific tick index (pitch, yaw)
    pub fn get_player_angles(&self, tick_idx: usize, player_idx: usize) -> Option<(f32, f32)> {
        if tick_idx >= self.frames.len() || player_idx >= self.angles.shape()[1] {
            return None;
        }

        let pitch = self.angles[[tick_idx, player_idx, 0]];
        let yaw = self.angles[[tick_idx, player_idx, 1]];

        // Check for NaN
        if pitch.is_nan() || yaw.is_nan() {
            return None;
        }

        Some((pitch, yaw))
    }

    /// Get tick index from absolute tick number
    pub fn get_tick_index(&self, tick: i32) -> Option<usize> {
        self.frames.iter().position(|&t| t == tick)
    }

    /// Get number of players
    pub fn num_players(&self) -> usize {
        self.pos.shape()[1]
    }

    /// Get number of ticks
    pub fn num_ticks(&self) -> usize {
        self.frames.len()
    }

    /// Get player metadata by index
    pub fn get_player_meta(&self, player_idx: usize) -> Option<&PlayerMeta> {
        self.player_meta.get(player_idx)
    }

    /// Check if a tick is a kill tick
    pub fn is_kill_tick(&self, tick: i32) -> bool {
        self.kill_ticks.contains(&tick)
    }

    /// Calculate the bounding box of all player positions across all ticks
    pub fn calculate_player_bounds(&self) -> Option<PlayerBounds> {
        let mut min_x = f32::INFINITY;
        let mut max_x = f32::NEG_INFINITY;
        let mut min_y = f32::INFINITY;
        let mut max_y = f32::NEG_INFINITY;
        let mut found_valid = false;

        // Iterate through all ticks and players
        for tick_idx in 0..self.num_ticks() {
            for player_idx in 0..self.num_players() {
                if let Some((x, y, _z)) = self.get_player_position(tick_idx, player_idx) {
                    min_x = min_x.min(x);
                    max_x = max_x.max(x);
                    min_y = min_y.min(y);
                    max_y = max_y.max(y);
                    found_valid = true;
                }
            }
        }

        if found_valid {
            Some(PlayerBounds {
                min_x,
                max_x,
                min_y,
                max_y,
            })
        } else {
            None
        }
    }

    /// Calculate the median altitude (Z coordinate) across all players and ticks
    /// This is used to determine which radar layer to use for multi-level maps
    pub fn calculate_median_altitude(&self) -> Option<f32> {
        let mut altitudes = Vec::new();

        // Collect all valid Z coordinates
        for tick_idx in 0..self.num_ticks() {
            for player_idx in 0..self.num_players() {
                if let Some((_x, _y, z)) = self.get_player_position(tick_idx, player_idx) {
                    altitudes.push(z);
                }
            }
        }

        if altitudes.is_empty() {
            return None;
        }

        // Sort and find median
        altitudes.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
        let mid = altitudes.len() / 2;
        
        if altitudes.len() % 2 == 0 && mid > 0 {
            Some((altitudes[mid - 1] + altitudes[mid]) / 2.0)
        } else {
            Some(altitudes[mid])
        }
    }
}

// =============================================================================
// S2R Binary Format Loader (v3)
// =============================================================================

const S2R_MAGIC: &[u8; 4] = b"S2RF";

/// S2R header structure
#[derive(Debug, Clone)]
pub struct S2rHeader {
    pub version: u16,
    pub player_count: u8,
    pub tick_count: u32,
    pub min_tick: i32,
    pub players_offset: u32,
    pub meta_offset: u32,
    pub frames_offset: u32,
    pub kills_offset: u32,
    pub util_offset: u32,
    pub frame_stride: u16,
}

/// S2R player entry (v3)
#[derive(Debug, Clone)]
pub struct S2rPlayer {
    pub steamid: u64,
    pub name: String,
    pub team: u8,        // 2=T, 3=CT, 0=unknown
    pub frame_count: u16,
}

/// S2R frame data for a single tick
#[derive(Debug, Clone)]
pub struct S2rFrame {
    pub tick: i32,
    pub pos_x: f32,
    pub pos_y: f32,
    pub pos_z: f32,
    pub yaw: f32,
    pub pitch: f32,
    pub weapon_id: u16,
    pub flags: u16,
    pub ammo: u8,
    pub health: u8,
    pub armor: u8,
    pub vel_x: i16,
    pub vel_y: i16,
    pub vel_z: i16,
    pub mouse_vel: i16,
}

/// S2R loaded data
#[derive(Debug, Clone)]
pub struct S2rData {
    pub header: S2rHeader,
    pub players: Vec<S2rPlayer>,
    pub meta_json: String,
    pub player_meta: Vec<PlayerMeta>,
    pub kill_ticks: Vec<i32>,
    pub map_name: String,
    pub killer_index: usize,
    pub killer_steamid: u64,
    pub start_tick: i32,
    pub end_tick: i32,
    /// Per-player frame lookup: player_idx -> tick -> frame
    pub frames: Vec<HashMap<i32, S2rFrame>>,
}

impl S2rData {
    /// Load S2R file from path
    pub fn load_from_file(path: &Path) -> Result<Self> {
        if !path.exists() {
            return Err(anyhow!("S2R file not found: {}", path.display()));
        }

        let file = File::open(path)?;
        let mut reader = BufReader::new(file);

        // Read header (64 bytes)
        let mut magic = [0u8; 4];
        reader.read_exact(&mut magic)?;
        if &magic != S2R_MAGIC {
            return Err(anyhow!("Invalid S2R magic: expected S2RF, got {:?}", magic));
        }

        let version = read_u16(&mut reader)?;
        let player_count = read_u8(&mut reader)?;
        let _pad = read_u8(&mut reader)?;
        let tick_count = read_u32(&mut reader)?;
        let min_tick = read_i32(&mut reader)?;
        let players_offset = read_u32(&mut reader)?;
        let meta_offset = read_u32(&mut reader)?;
        let frames_offset = read_u32(&mut reader)?;
        let kills_offset = read_u32(&mut reader)?;
        let util_offset = read_u32(&mut reader)?;
        let frame_stride = read_u16(&mut reader)?;
        
        // Skip reserved bytes to complete 64-byte header
        reader.seek(SeekFrom::Start(64))?;

        let header = S2rHeader {
            version,
            player_count,
            tick_count,
            min_tick,
            players_offset,
            meta_offset,
            frames_offset,
            kills_offset,
            util_offset,
            frame_stride,
        };

        // Read players block (v3: 46 bytes per player)
        let mut players = Vec::with_capacity(player_count as usize);
        for _ in 0..player_count {
            let steamid = read_u64(&mut reader)?;
            let name = read_name32(&mut reader)?;
            let team = read_u8(&mut reader)?;
            let frame_count = read_u16(&mut reader)?;
            let mut _pad = [0u8; 3];
            reader.read_exact(&mut _pad)?;
            
            players.push(S2rPlayer {
                steamid,
                name,
                team,
                frame_count,
            });
        }

        // Read meta block
        let meta_len = read_u32(&mut reader)?;
        let mut meta_bytes = vec![0u8; meta_len as usize];
        reader.read_exact(&mut meta_bytes)?;
        let meta_json = String::from_utf8(meta_bytes.clone())
            .map_err(|e| anyhow!("Invalid UTF-8 in meta: {}", e))?;

        // Parse meta JSON using S2R-specific flat structure
        let metadata: S2rMetadata = serde_json::from_slice(&meta_bytes)
            .map_err(|e| anyhow!("Failed to parse S2R metadata: {}", e))?;

        // Parse kill_ticks - handle both "[123;456]" and "123;456" formats
        let kill_ticks: Vec<i32> = metadata.kill_ticks
            .trim_matches(|c| c == '[' || c == ']')
            .split(';')
            .filter_map(|s| s.trim().parse::<i32>().ok())
            .collect();

        // Read frames block (v3: variable length per player)
        let mut frames: Vec<HashMap<i32, S2rFrame>> = Vec::with_capacity(player_count as usize);
        
        for player_idx in 0..player_count as usize {
            let frame_count = players[player_idx].frame_count;
            let mut player_frames = HashMap::with_capacity(frame_count as usize);
            
            for _ in 0..frame_count {
                let frame = read_s2r_frame(&mut reader, version)?;
                player_frames.insert(frame.tick, frame);
            }
            
            frames.push(player_frames);
        }

        Ok(S2rData {
            header,
            players,
            meta_json,
            player_meta: metadata.players,
            kill_ticks,
            map_name: metadata.map_name,
            killer_index: metadata.killer_index as usize,
            killer_steamid: metadata.killer_steamid.parse::<u64>().unwrap_or(0),
            start_tick: metadata.start_tick,
            end_tick: metadata.end_tick,
            frames,
        })
    }

    /// Get frame for a player at a specific tick
    pub fn get_frame(&self, player_idx: usize, tick: i32) -> Option<&S2rFrame> {
        self.frames.get(player_idx)?.get(&tick)
    }

    /// Get number of players
    pub fn num_players(&self) -> usize {
        self.players.len()
    }

    /// Get player position at tick (returns None if dead)
    pub fn get_player_position(&self, player_idx: usize, tick: i32) -> Option<(f32, f32, f32)> {
        let frame = self.get_frame(player_idx, tick)?;
        Some((frame.pos_x, frame.pos_y, frame.pos_z))
    }

    /// Get player angles at tick (returns None if dead)
    pub fn get_player_angles(&self, player_idx: usize, tick: i32) -> Option<(f32, f32)> {
        let frame = self.get_frame(player_idx, tick)?;
        Some((frame.pitch, frame.yaw))
    }

    /// Check if player is alive at tick
    pub fn is_player_alive(&self, player_idx: usize, tick: i32) -> bool {
        self.get_frame(player_idx, tick).is_some()
    }

    /// Get player metadata by index
    pub fn get_player_meta(&self, player_idx: usize) -> Option<&PlayerMeta> {
        self.player_meta.get(player_idx)
    }

    /// Check if a tick is a kill tick
    pub fn is_kill_tick(&self, tick: i32) -> bool {
        self.kill_ticks.contains(&tick)
    }

    /// Get all unique ticks across all players (sorted)
    pub fn get_all_ticks(&self) -> Vec<i32> {
        let mut ticks: std::collections::HashSet<i32> = std::collections::HashSet::new();
        for player_frames in &self.frames {
            for &tick in player_frames.keys() {
                ticks.insert(tick);
            }
        }
        let mut ticks: Vec<i32> = ticks.into_iter().collect();
        ticks.sort();
        ticks
    }

    /// Calculate player bounds
    pub fn calculate_player_bounds(&self) -> Option<PlayerBounds> {
        let mut min_x = f32::INFINITY;
        let mut max_x = f32::NEG_INFINITY;
        let mut min_y = f32::INFINITY;
        let mut max_y = f32::NEG_INFINITY;
        let mut found_valid = false;

        for player_frames in &self.frames {
            for frame in player_frames.values() {
                min_x = min_x.min(frame.pos_x);
                max_x = max_x.max(frame.pos_x);
                min_y = min_y.min(frame.pos_y);
                max_y = max_y.max(frame.pos_y);
                found_valid = true;
            }
        }

        if found_valid {
            Some(PlayerBounds { min_x, max_x, min_y, max_y })
        } else {
            None
        }
    }
}

// Helper functions for reading binary data
fn read_u8<R: Read>(reader: &mut R) -> Result<u8> {
    let mut buf = [0u8; 1];
    reader.read_exact(&mut buf)?;
    Ok(buf[0])
}

fn read_u16<R: Read>(reader: &mut R) -> Result<u16> {
    let mut buf = [0u8; 2];
    reader.read_exact(&mut buf)?;
    Ok(u16::from_le_bytes(buf))
}

fn read_u32<R: Read>(reader: &mut R) -> Result<u32> {
    let mut buf = [0u8; 4];
    reader.read_exact(&mut buf)?;
    Ok(u32::from_le_bytes(buf))
}

fn read_u64<R: Read>(reader: &mut R) -> Result<u64> {
    let mut buf = [0u8; 8];
    reader.read_exact(&mut buf)?;
    Ok(u64::from_le_bytes(buf))
}

fn read_i32<R: Read>(reader: &mut R) -> Result<i32> {
    let mut buf = [0u8; 4];
    reader.read_exact(&mut buf)?;
    Ok(i32::from_le_bytes(buf))
}

fn read_i16<R: Read>(reader: &mut R) -> Result<i16> {
    let mut buf = [0u8; 2];
    reader.read_exact(&mut buf)?;
    Ok(i16::from_le_bytes(buf))
}

fn read_f32<R: Read>(reader: &mut R) -> Result<f32> {
    let mut buf = [0u8; 4];
    reader.read_exact(&mut buf)?;
    Ok(f32::from_le_bytes(buf))
}

fn read_name32<R: Read>(reader: &mut R) -> Result<String> {
    let mut buf = [0u8; 32];
    reader.read_exact(&mut buf)?;
    // Find null terminator
    let end = buf.iter().position(|&b| b == 0).unwrap_or(32);
    String::from_utf8(buf[..end].to_vec())
        .map_err(|e| anyhow!("Invalid UTF-8 in name: {}", e))
}

/// Decode angle from i16 to degrees
fn decode_angle(encoded: i16) -> f32 {
    encoded as f32 / 182.0444
}

/// Read a single S2R frame (v3 format: 4 tick + 28 data = 32 bytes)
fn read_s2r_frame<R: Read>(reader: &mut R, _version: u16) -> Result<S2rFrame> {
    let tick = read_i32(reader)?;
    let pos_x = read_f32(reader)?;
    let pos_y = read_f32(reader)?;
    let pos_z = read_f32(reader)?;
    let yaw_encoded = read_i16(reader)?;
    let pitch_encoded = read_i16(reader)?;
    let weapon_id = read_u16(reader)?;
    let flags = read_u16(reader)?;
    let ammo = read_u8(reader)?;
    let health = read_u8(reader)?;
    let armor = read_u8(reader)?;
    let vel_x = read_i16(reader)?;
    let vel_y = read_i16(reader)?;
    let vel_z = read_i16(reader)?;
    let mouse_vel = read_i16(reader)?;

    Ok(S2rFrame {
        tick,
        pos_x,
        pos_y,
        pos_z,
        yaw: decode_angle(yaw_encoded),
        pitch: decode_angle(pitch_encoded),
        weapon_id,
        flags,
        ammo,
        health,
        armor,
        vel_x,
        vel_y,
        vel_z,
        mouse_vel,
    })
}
