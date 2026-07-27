//! Data types and structures for CS2 demo parsing
//!
//! This module contains the main data structures used to represent
//! tick-by-tick player data extracted from CS2 demo files.

use serde::Serialize;

/// Represents a weapon fire sequence (burst/spray)
#[allow(dead_code)]
#[derive(Debug, Clone)]
pub struct WeaponFireSequence {
    pub start_tick: i32,
    pub end_tick: i32,
    pub weapon: String,
    pub weapon_id: String,
    pub bullets_used: u32,
    pub kill: u32,         // 0 or 1
    pub victims: Vec<u32>, // victim indices
}

/// Represents a single tick of player data extracted from a CS2 demo
///
/// This structure contains all the relevant information about a player's state
/// at a specific tick, including position, weapon, movement, and input data.
#[derive(Debug, Serialize, Clone)]
#[allow(dead_code)]
pub struct TickRecord {
    #[serde(rename = "Tick")]
    pub tick: i32,

    #[serde(rename = "Weapon")]
    pub weapon: String,

    #[serde(rename = "WeaponID")]
    pub weapon_id: String,

    // Position data
    #[serde(rename = "PosX")]
    pub pos_x: f32,

    #[serde(rename = "PosY")]
    pub pos_y: f32,

    #[serde(rename = "PosZ")]
    pub pos_z: f32,

    // View angles
    #[serde(rename = "ViewPitch")]
    pub view_pitch: f32,

    #[serde(rename = "ViewYaw")]
    pub view_yaw: f32,

    // Player identification (not included in CSV serialization by default)
    #[serde(skip)]
    pub steamid: u64,

    // Team information
    #[serde(rename = "Team")]
    pub team: String,

    // Weapon state
    #[serde(rename = "Ammo")]
    pub ammo: u32,

    #[serde(rename = "InReload")]
    pub in_reload: u32,

    #[serde(rename = "Scoped")]
    pub scoped: u32,

    #[serde(rename = "Inspecting")]
    pub inspecting: u32,

    // Movement data
    #[serde(rename = "Airborne")]
    pub airborne: u32,

    #[serde(rename = "Velocity")]
    pub velocity: f32,

    #[serde(rename = "VelocityX")]
    pub velocity_x: f32,

    #[serde(rename = "VelocityY")]
    pub velocity_y: f32,

    #[serde(rename = "VelocityZ")]
    pub velocity_z: f32,

    #[serde(rename = "MouseVelocity")]
    pub mouse_velocity: f32,

    // Movement states
    #[serde(rename = "Walking")]
    pub walking: u32,

    #[serde(rename = "Defusing")]
    pub defusing: u32,

    // Button inputs
    #[serde(rename = "FW")]
    pub fw: u32,

    #[serde(rename = "LF")]
    pub lf: u32,

    #[serde(rename = "RT")]
    pub rt: u32,

    #[serde(rename = "BK")]
    pub bk: u32,

    #[serde(rename = "FIRE")]
    pub fire: u32,

    // Player state (kept internal for death detection, not serialized to CSV)
    #[serde(skip_serializing)]
    pub alive: u32,

    // Vitals
    #[serde(rename = "Health")]
    pub health: u8,

    #[serde(rename = "Armor")]
    pub armor: u8,

    // Crouch state
    #[serde(rename = "Crouching")]
    pub crouching: u32,
}

impl Default for TickRecord {
    fn default() -> Self {
        Self {
            tick: 0,
            weapon: String::new(),
            weapon_id: "0".to_string(),
            pos_x: 0.0,
            pos_y: 0.0,
            pos_z: 0.0,
            view_pitch: 0.0,
            view_yaw: 0.0,
            steamid: 0,
            team: String::new(),
            ammo: 0,
            in_reload: 0,
            scoped: 0,
            inspecting: 0,
            airborne: 0,
            velocity: 0.0,
            velocity_x: 0.0,
            velocity_y: 0.0,
            velocity_z: 0.0,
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
        }
    }
}
