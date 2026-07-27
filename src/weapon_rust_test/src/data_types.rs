//! Data types for weapon skin parsing

use serde::Serialize;
use std::hash::{Hash, Hasher};

/// Represents a weapon skin entry with stickers
#[derive(Debug, Clone, Serialize)]
pub struct WeaponSkinData {
    pub weapon: String,
    pub paint_name: String,
    pub stickers: Vec<String>,
}

impl WeaponSkinData {
    pub fn new(weapon: String, paint_name: String, stickers: Vec<String>) -> Self {
        Self {
            weapon,
            paint_name,
            stickers,
        }
    }

    /// Format stickers as semicolon-separated string in brackets
    pub fn format_stickers(&self) -> String {
        if self.stickers.is_empty() {
            "[]".to_string()
        } else {
            format!("[{}]", self.stickers.join(";"))
        }
    }
}

// Implement Hash and PartialEq for deduplication
impl Hash for WeaponSkinData {
    fn hash<H: Hasher>(&self, state: &mut H) {
        self.weapon.hash(state);
        self.paint_name.hash(state);
        self.stickers.hash(state);
    }
}

impl PartialEq for WeaponSkinData {
    fn eq(&self, other: &Self) -> bool {
        self.weapon == other.weapon 
            && self.paint_name == other.paint_name 
            && self.stickers == other.stickers
    }
}

impl Eq for WeaponSkinData {}

/// Configuration for the weapon skin parser
#[derive(Debug)]
pub struct ParserConfig {
    pub demo_path: String,
    pub steamid: u64,
    pub start_tick: i32,
    pub end_tick: i32,
    pub output_path: String,
}

impl Default for ParserConfig {
    fn default() -> Self {
        Self {
            demo_path: r"D:\test4\1-1b284e17-e8de-4644-bf3d-19c705f5a08b.dem".to_string(),
            steamid: 76561198280387009,
            start_tick: 146894,
            end_tick: 154253,
            output_path: "weapon_skins.csv".to_string(),
        }
    }
}

/// Represents a sticker on a weapon
#[derive(Debug, Clone)]
pub struct Sticker {
    pub id: u32,
    pub name: String,
    pub wear: f32,
    pub x: f32,
    pub y: f32,
}

impl Sticker {
    pub fn format_name(&self) -> String {
        if self.name.is_empty() {
            format!("Sticker_{}", self.id)
        } else {
            self.name.clone()
        }
    }
}
