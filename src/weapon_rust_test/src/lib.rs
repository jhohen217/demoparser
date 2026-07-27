//! Weapon skin parser library for CS2 demo files
//! 
//! This library provides functionality to extract weapon skin and sticker information
//! from CS2 demo files for specific players and tick ranges.

pub mod data_types;
pub mod demo_parser;
pub mod csv_writer;
pub mod skin_data;

pub use data_types::{ParserConfig, WeaponSkinData, Sticker};
pub use demo_parser::WeaponSkinParser;
pub use csv_writer::{SkinCsvWriter, print_skins_table};
