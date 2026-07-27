//! Data processing utilities for CS2 demo parsing
//!
//! This module handles the main processing logic for extracting
//! tick-by-tick data from parsed CS2 demos.

use ahash::AHashMap;
use parser::first_pass::prop_controller::*;
use parser::parse_demo::DemoOutput;
use parser::second_pass::variants::{PropColumn, VarVec};
use std::collections::HashSet;

use super::button_press::ButtonParser;
use super::cache::DataCache;
use super::data_extraction::*;
use super::data_types::TickRecord;
use super::team_parser;
use super::velocity_processing::VelocityExtractor;

/// Data processing configuration
#[derive(Debug, Clone)]
pub struct ProcessingConfig {
    // pub target_steamid: u64,
    pub debug_output: bool,
    pub data_offset: usize,
}

impl ProcessingConfig {
    pub fn new(_target_steamid: u64) -> Self {
        Self {
            // target_steamid,
            debug_output: false,
            data_offset: 0,
        }
    }

    pub fn with_debug(mut self, debug: bool) -> Self {
        self.debug_output = debug;
        self
    }

    pub fn with_data_offset(mut self, offset: usize) -> Self {
        self.data_offset = offset;
        self
    }
}

/// Data processor for CS2 demo tick data
pub struct TickDataProcessor {
    config: ProcessingConfig,
    cache: DataCache,
    // dead_players: std::collections::HashSet<u64>,
    team_lookup: std::collections::HashMap<u64, String>,
}

impl TickDataProcessor {
    /// Create a new tick data processor
    pub fn new(config: ProcessingConfig) -> Self {
        Self {
            config,
            cache: DataCache::new(),
            // dead_players: HashSet::new(),
            team_lookup: std::collections::HashMap::new(),
        }
    }

    /// Process demo output for multiple players and return grouped records
    ///
    /// This is the high-performance version that processes all players in a single pass
    /// and groups the results by SteamID, avoiding the need for multiple demo parses.
    ///
    /// # Arguments
    /// * `output` - The parsed demo output containing all player data
    /// * `tracked_steamids` - Vector of SteamIDs to extract data for
    ///
    /// # Returns
    /// * HashMap mapping SteamID to vector of TickRecords for that player
    pub fn process_demo_output_multi_player(
        &mut self,
        output: &DemoOutput,
        tracked_steamids: &[u64],
    ) -> Result<std::collections::HashMap<u64, Vec<TickRecord>>, Box<dyn std::error::Error>> {
        let data_len = self.get_data_length(&output.df)?;

        if self.config.debug_output {
            println!(
                "Processing {} data points for {} players...",
                data_len,
                tracked_steamids.len()
            );
        }

        // Initialize cache with demo data
        self.cache.initialize(output, self.config.debug_output);

        // Build team lookup map from the dataframe
        self.team_lookup = team_parser::build_team_lookup_map(&output.df, &output.prop_controller);

        if self.config.debug_output {
            println!(
                "Built team lookup map with {} entries",
                self.team_lookup.len()
            );
            for (steamid, team) in &self.team_lookup {
                println!("  SteamID {}: Team {}", steamid, team);
            }
        }

        // Create a set for fast SteamID lookup
        let tracked_set: HashSet<u64> = tracked_steamids.iter().copied().collect();

        // Track dead players per SteamID
        let mut dead_players_multi: std::collections::HashMap<u64, bool> =
            std::collections::HashMap::new();

        // Initialize result map
        let mut grouped_records: std::collections::HashMap<u64, Vec<TickRecord>> =
            std::collections::HashMap::new();
        for &steamid in tracked_steamids {
            grouped_records.insert(steamid, Vec::new());
        }

        // Calculate velocity offset using the first tracked SteamID as reference
        let reference_steamid = tracked_steamids.get(0).copied().unwrap_or(0);
        let velocity_offset = self.cache.get_velocity_offset(
            &output.df,
            data_len,
            reference_steamid,
            self.config.debug_output,
        );

        if self.config.debug_output {
            println!(
                "Using cached velocity offset: {} (reference SteamID: {})",
                velocity_offset, reference_steamid
            );
        }

        for i in 0..data_len {
            // Get current player's SteamID
            let current_steamid =
                if let Some(steamid_data) = output.df.get(&self.cache.common_prop_ids.steamid_id) {
                    if let Some(VarVec::U64(steamids)) = &steamid_data.data {
                        if let Some(Some(steamid)) = steamids.get(i) {
                            *steamid
                        } else {
                            continue; // Skip if no SteamID
                        }
                    } else {
                        continue; // Skip if no SteamID data
                    }
                } else {
                    continue; // Skip if no SteamID column
                };

            // Only process if this player is in our tracked list
            if !tracked_set.contains(&current_steamid) {
                continue;
            }

            // Skip if player is already marked as dead
            if dead_players_multi
                .get(&current_steamid)
                .copied()
                .unwrap_or(false)
            {
                continue;
            }

            // Check if player is alive
            let alive = get_bool_as_u32(&output.df, &self.cache.common_prop_ids.is_alive_id, i);

            if alive == 0 {
                // Player died - create DEAD record and mark as dead
                let dead_record =
                    self.create_dead_record_for_steamid(&output.df, i, current_steamid)?;
                if let Some(records) = grouped_records.get_mut(&current_steamid) {
                    records.push(dead_record);
                }
                dead_players_multi.insert(current_steamid, true);
                continue;
            }

            let record = self.extract_tick_record_for_steamid(
                &output.df,
                i,
                velocity_offset,
                current_steamid,
            )?;
            if let Some(records) = grouped_records.get_mut(&current_steamid) {
                records.push(record);
            }
        }

        if self.config.debug_output {
            for (&steamid, records) in &grouped_records {
                println!("SteamID {}: {} records", steamid, records.len());
            }
        }

        Ok(grouped_records)
    }

    /// Get the data length from the tick column
    fn get_data_length(
        &self,
        df: &AHashMap<u32, PropColumn>,
    ) -> Result<usize, Box<dyn std::error::Error>> {
        if let Some(tick_data) = df.get(&TICK_ID) {
            Ok(tick_data.len())
        } else {
            Err("No tick data found".into())
        }
    }

    /// Extract cached property value as u32
    fn extract_cached_property(
        &self,
        df: &AHashMap<u32, PropColumn>,
        index: usize,
        property_name: &str,
    ) -> Option<u32> {
        if let Some(prop_id) = self.cache.name_to_id.get(property_name) {
            get_u32_value(df, prop_id, index)
        } else {
            None
        }
    }

    /// Extract cached boolean property value as u32
    fn extract_cached_bool_property(
        &self,
        df: &AHashMap<u32, PropColumn>,
        index: usize,
        property_name: &str,
    ) -> u32 {
        if let Some(prop_id) = self.cache.name_to_id.get(property_name) {
            get_bool_as_u32(df, prop_id, index)
        } else {
            0
        }
    }

    /// Create a DEAD record for a specific SteamID (multi-player version)
    fn create_dead_record_for_steamid(
        &mut self,
        df: &AHashMap<u32, PropColumn>,
        index: usize,
        steamid: u64,
    ) -> Result<TickRecord, Box<dyn std::error::Error>> {
        // Get tick and player information
        let tick = get_i32_value(df, &self.cache.common_prop_ids.tick_id, index).unwrap_or(0);

        // Extract team information from lookup map
        let team = self
            .team_lookup
            .get(&steamid)
            .cloned()
            .unwrap_or_else(|| "Unknown".to_string());

        Ok(TickRecord {
            tick,
            weapon: "DEAD".to_string(),
            weapon_id: "nan".to_string(),
            pos_x: f32::NAN, // Changed from 0.0 to NAN to prevent rendering at origin
            pos_y: f32::NAN, // Changed from 0.0 to NAN to prevent rendering at origin
            pos_z: f32::NAN, // Changed from 0.0 to NAN to prevent rendering at origin
            view_pitch: 0.0,
            view_yaw: 0.0,
            steamid,
            team,
            ammo: 0,
            in_reload: 0,
            scoped: 0,
            inspecting: 0,
            airborne: 0,
            velocity: 0.00,
            velocity_x: 0.00,
            velocity_y: 0.00,
            velocity_z: 0.00,
            mouse_velocity: 0.0,
            walking: 0,
            defusing: 0,
            fw: 0,
            lf: 0,
            rt: 0,
            bk: 0,
            fire: 0,
            alive: 0,
            health: 0,
            armor: 0,
            crouching: 0,
        })
    }

    /// Extract a complete tick record for a specific SteamID (multi-player version)
    fn extract_tick_record_for_steamid(
        &mut self,
        df: &AHashMap<u32, PropColumn>,
        index: usize,
        velocity_offset: usize,
        steamid: u64,
    ) -> Result<TickRecord, Box<dyn std::error::Error>> {
        let debug_first_tick = self.config.debug_output && index == 0;

        // Basic tick data using cached property IDs
        let tick = get_i32_value(df, &self.cache.common_prop_ids.tick_id, index).unwrap_or(0);
        let weapon_name = get_string_value(df, &self.cache.common_prop_ids.weapon_name_id, index)
            .unwrap_or_default();

        // Extract weapon ID with fallback logic
        let weapon_id = extract_weapon_id(df, &self.cache.name_to_id, index, debug_first_tick);

        // Position data using cached property IDs
        let pos_x =
            get_f32_value(df, &self.cache.common_prop_ids.player_x_id, index).unwrap_or(0.0);
        let pos_y =
            get_f32_value(df, &self.cache.common_prop_ids.player_y_id, index).unwrap_or(0.0);
        let pos_z =
            get_f32_value(df, &self.cache.common_prop_ids.player_z_id, index).unwrap_or(0.0);
        let pitch = get_f32_value(df, &self.cache.common_prop_ids.pitch_id, index).unwrap_or(0.0);
        let yaw = get_f32_value(df, &self.cache.common_prop_ids.yaw_id, index).unwrap_or(0.0);

        // Button data using specialized parser
        let button_mask =
            ButtonParser::find_button_mask(df, &self.cache.name_to_id, index, debug_first_tick);
        let button_states = ButtonParser::extract_button_states(button_mask);

        if debug_first_tick {
            println!(
                "DEBUG: Button mask found: 0x{:08X} ({})",
                button_mask, button_mask
            );
            ButtonParser::debug_print_buttons(button_mask, &button_states);
        }

        // Weapon state using cached lookups
        let ammo = self
            .extract_cached_property(df, index, "m_iClip1")
            .unwrap_or(0);
        let in_reload = self.extract_cached_bool_property(df, index, "m_bInReload");
        let scoped = self.extract_cached_bool_property(df, index, "CCSPlayerPawn.m_bIsScoped");
        let inspecting = button_states.inspect;

        // Extract velocity data using the dedicated velocity processor
        let (velocity, velocity_x, velocity_y, velocity_z) =
            VelocityExtractor::extract_velocity_data(
                df,
                &self.cache.common_prop_ids,
                index,
                velocity_offset,
                debug_first_tick,
            );

        let airborne = get_bool_as_u32(df, &self.cache.common_prop_ids.is_airborne_id, index);

        // Calculate mouse velocity and round to 2 decimal places
        let mouse_velocity = super::velocity_processing::round_to_2_decimals(
            calculate_mouse_velocity(df, &self.cache.common_prop_ids.yaw_id, index, yaw),
        );

        // Movement states using cached lookups
        let walking = self.extract_cached_bool_property(df, index, "CCSPlayerPawn.m_bIsWalking");
        let defusing = self.extract_cached_bool_property(df, index, "CCSPlayerPawn.m_bIsDefusing");

        // Player state using cached property ID
        let alive = get_bool_as_u32(df, &self.cache.common_prop_ids.is_alive_id, index);

        // Vitals (full property paths as registered in parser_config)
        let health = self
            .extract_cached_property(df, index, "CCSPlayerPawn.m_iHealth")
            .unwrap_or(100)
            .min(255) as u8;
        let armor = self
            .extract_cached_property(df, index, "CCSPlayerPawn.m_ArmorValue")
            .unwrap_or(0)
            .min(255) as u8;

        // Crouch state (full path: CCSPlayerPawn → CCSPlayer_MovementServices → m_bDucked)
        let crouching = self.extract_cached_bool_property(
            df,
            index,
            "CCSPlayerPawn.CCSPlayer_MovementServices.m_bDucked",
        );

        // Extract team information from lookup map
        let team = self
            .team_lookup
            .get(&steamid)
            .cloned()
            .unwrap_or_else(|| "Unknown".to_string());

        Ok(TickRecord {
            tick,
            weapon: weapon_name,
            weapon_id,
            pos_x,
            pos_y,
            pos_z,
            view_pitch: pitch,
            view_yaw: yaw,
            steamid,
            team,
            ammo,
            in_reload,
            scoped,
            inspecting,
            airborne,
            velocity,
            velocity_x,
            velocity_y,
            velocity_z,
            mouse_velocity,
            walking,
            defusing,
            fw: button_states.forward,
            lf: button_states.left,
            rt: button_states.right,
            bk: button_states.back,
            fire: button_states.fire,
            alive,
            health,
            armor,
            crouching,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    // ProcessingConfig no longer carries a target_steamid: the processor handles every
    // tracked player in one pass (process_demo_output_multi_player), so a single target
    // is meaningless. The constructor still accepts and ignores the argument.
    #[test]
    fn test_processing_config_creation() {
        let config = ProcessingConfig::new(12345)
            .with_debug(true)
            .with_data_offset(2);

        assert_eq!(config.debug_output, true);
        assert_eq!(config.data_offset, 2);
    }

    #[test]
    fn test_processor_creation() {
        let config = ProcessingConfig::new(12345);
        let processor = TickDataProcessor::new(config);

        assert_eq!(processor.config.debug_output, false);
        assert_eq!(processor.config.data_offset, 0);
    }
}
