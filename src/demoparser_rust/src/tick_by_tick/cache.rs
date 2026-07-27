//! Caching utilities for CS2 demo parsing
//!
//! This module provides efficient caching mechanisms to avoid repeated
//! property lookups and calculations during tick data processing.

use ahash::AHashMap;
use parser::first_pass::prop_controller::*;
use parser::parse_demo::DemoOutput;
use parser::second_pass::variants::{PropColumn, VarVec};
use std::collections::HashMap;

use super::data_extraction::get_f32_value;

/// Cached property IDs for frequently accessed properties
#[derive(Debug, Clone)]
pub struct CommonPropertyIds {
    pub velocity_id: u32,
    pub velocity_x_id: u32,
    pub velocity_y_id: u32,
    pub velocity_z_id: u32,
    pub player_x_id: u32,
    pub player_y_id: u32,
    pub player_z_id: u32,
    pub pitch_id: u32,
    pub yaw_id: u32,
    // pub entity_id_id: u32,
    pub steamid_id: u32,
    pub tick_id: u32,
    pub weapon_name_id: u32,
    pub is_airborne_id: u32,
    pub is_alive_id: u32,
}

impl CommonPropertyIds {
    pub fn new() -> Self {
        Self {
            velocity_id: VELOCITY_ID,
            velocity_x_id: VELOCITY_X_ID,
            velocity_y_id: VELOCITY_Y_ID,
            velocity_z_id: VELOCITY_Z_ID,
            player_x_id: PLAYER_X_ID,
            player_y_id: PLAYER_Y_ID,
            player_z_id: PLAYER_Z_ID,
            pitch_id: PITCH_ID,
            yaw_id: YAW_ID,
            // entity_id_id: ENTITY_ID_ID,
            steamid_id: STEAMID_ID,
            tick_id: TICK_ID,
            weapon_name_id: WEAPON_NAME_ID,
            is_airborne_id: IS_AIRBORNE_ID,
            is_alive_id: IS_ALIVE_ID,
        }
    }
}

/// Comprehensive data cache to avoid repeated lookups
#[derive(Debug)]
pub struct DataCache {
    /// Property name to ID mapping (cached once)
    pub name_to_id: HashMap<String, u32>,

    /// Common property IDs for fast access
    pub common_prop_ids: CommonPropertyIds,

    /// Detected velocity offset (cached once)
    velocity_offset: Option<usize>,

    /// Flag to track if cache has been initialized
    initialized: bool,
}

impl DataCache {
    pub fn new() -> Self {
        Self {
            name_to_id: HashMap::new(),
            common_prop_ids: CommonPropertyIds::new(),
            velocity_offset: None,
            initialized: false,
        }
    }

    /// Initialize the cache with data from demo output
    pub fn initialize(&mut self, output: &DemoOutput, debug: bool) {
        if self.initialized {
            return;
        }

        // Cache property name to ID mapping
        for (id, name) in &output.prop_controller.id_to_name {
            self.name_to_id.insert(name.clone(), *id);
        }

        if debug {
            println!("Cached {} property mappings", self.name_to_id.len());
        }

        self.initialized = true;
    }

    /// Get or calculate velocity offset
    pub fn get_velocity_offset(
        &mut self,
        df: &AHashMap<u32, PropColumn>,
        data_len: usize,
        target_steamid: u64,
        debug: bool,
    ) -> usize {
        if let Some(offset) = self.velocity_offset {
            return offset;
        }

        let offset = self.detect_velocity_offset(df, data_len, target_steamid, debug);
        self.velocity_offset = Some(offset);

        if debug {
            println!("Cached velocity offset: {}", offset);
        }

        offset
    }

    /// Detect velocity offset (moved from TickDataProcessor)
    fn detect_velocity_offset(
        &self,
        df: &AHashMap<u32, PropColumn>,
        data_len: usize,
        target_steamid: u64,
        debug: bool,
    ) -> usize {
        // Find entries for target player
        let mut target_player_indices = Vec::new();

        for i in 0..std::cmp::min(data_len, 20) {
            if let Some(steamid_data) = df.get(&self.common_prop_ids.steamid_id) {
                if let Some(VarVec::U64(steamids)) = &steamid_data.data {
                    if let Some(Some(steamid)) = steamids.get(i) {
                        if *steamid == target_steamid {
                            target_player_indices.push(i);
                        }
                    }
                }
            }
        }

        if target_player_indices.is_empty() {
            if debug {
                println!("WARNING: No target player data found for velocity offset detection");
            }
            return 0;
        }

        // Check velocity data length
        let velocity_data_len = if let Some(vel_data) = df.get(&self.common_prop_ids.velocity_id) {
            vel_data.len()
        } else {
            if debug {
                println!("WARNING: No velocity data found in dataframe");
            }
            return 0;
        };

        if debug {
            println!("Target player indices: {:?}", target_player_indices);
            println!("Velocity data length: {}", velocity_data_len);
        }

        // Try different offsets
        for offset in 0..=5 {
            let mut found_valid_velocity = false;

            for &player_idx in &target_player_indices {
                let velocity_idx = player_idx + offset;

                if velocity_idx < velocity_data_len {
                    if let Some(velocity) =
                        get_f32_value(df, &self.common_prop_ids.velocity_id, velocity_idx)
                    {
                        if velocity > 0.1 {
                            if debug {
                                println!("Found valid velocity {} at player_idx={}, velocity_idx={} (offset={})", 
                                        velocity, player_idx, velocity_idx, offset);
                            }
                            found_valid_velocity = true;
                            break;
                        }
                    }
                }
            }

            if found_valid_velocity {
                if debug {
                    println!("Detected velocity offset: {}", offset);
                }
                return offset;
            }
        }

        if debug {
            println!("WARNING: Could not detect velocity offset, using 0");
        }

        0
    }
}
