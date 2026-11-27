//! Historical S2R v6 fixture source.
//!
//! Run from `src/demoparser_rust` with:
//! The v6 fixture is intentionally retained unchanged for compatibility tests.
//! Generate current cosmetic coverage with `generate_s2r_cosmetic_v2_fixture` instead.
//!
//! Do not run this binary: `write_collection_s2r` now emits container v11, so regenerating
//! this historical fixture would destroy the v6 compatibility oracle.

use anyhow::Result;
use demoparser::tick_by_tick::data_types::{
    GloveCosmeticObservation, StickerObservation, TickRecord, WeaponCosmeticObservation,
};
use demoparser::tick_by_tick::grenade_processor::GrenadeStats;
use demoparser::tick_by_tick::kill_collection_parser::{
    Collection, DemoInfo, KillCollectionData, PlayerInfo,
};
use demoparser::tick_by_tick::s2r_output::write_collection_s2r;
use std::collections::HashMap;
use std::path::PathBuf;

const STEAM_ID: u64 = 76561198000000001;

fn main() -> Result<()> {
    anyhow::bail!("v6 fixture is frozen; run generate_s2r_cosmetic_v2_fixture instead");
    #[allow(unreachable_code)]
    {
        let output = fixture_path();
        let mut records = HashMap::new();
        records.insert(
            STEAM_ID,
            vec![
                record(1000, 10.5, 1, weapon(180, 42, 0.125, Some(99)), glove()),
                record(1002, 30.5, 2, weapon(181, 7, 0.25, None), glove()),
            ],
        );

        write_collection_s2r(
            &output,
            &records,
            &collection(),
            &collection_data(),
            &[],
            &[],
            &[],
            &GrenadeStats::default(),
            &[],
            0,
            &[],
            &[],
            &[],
            &[],
            true,
            None,
        )?;
        println!("Wrote {}", output.display());
        Ok(())
    }
}

fn fixture_path() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("..")
        .join("..")
        .join("..")
        .join("S2DVR_av")
        .join("gui.Tests")
        .join("Fixtures")
        .join("s2r-v6-rust-writer.s2r")
}

fn record(
    tick: i32,
    x: f32,
    weapon_id: u16,
    weapon_cosmetic: WeaponCosmeticObservation,
    glove_cosmetic: GloveCosmeticObservation,
) -> TickRecord {
    TickRecord {
        tick,
        weapon: "ak47".to_string(),
        weapon_id: weapon_id.to_string(),
        pos_x: x,
        pos_y: 20.25,
        pos_z: 64.0,
        view_yaw: 90.0,
        view_pitch: 15.0,
        steamid: STEAM_ID,
        team: "CT".to_string(),
        ammo: 30,
        alive: 1,
        health: 100,
        armor: 100,
        weapon_cosmetic: Some(weapon_cosmetic),
        glove_cosmetic: Some(glove_cosmetic),
        ..Default::default()
    }
}

fn weapon(
    paint_kit_id: u32,
    paint_seed: u32,
    wear: f32,
    stattrak: Option<i32>,
) -> WeaponCosmeticObservation {
    WeaponCosmeticObservation {
        item_definition_index: Some(7),
        item_id: Some(0x0102_0304_0506_0708),
        paint_kit_id: Some(paint_kit_id),
        paint_seed: Some(paint_seed),
        wear: Some(wear),
        quality: Some(4),
        stattrak,
        custom_name: Some("Rust fixture AK".to_string()),
        stickers: vec![StickerObservation {
            sticker_id: 123,
            wear: Some(0.5),
            slot: Some(0),
            scale: Some(0.1),
            rotation: Some(0.2),
            offset_x: None,
            offset_y: None,
            schema: None,
        }],
        keychain: None,
    }
}

fn glove() -> GloveCosmeticObservation {
    GloveCosmeticObservation {
        item_definition_index: Some(5030),
        item_id: Some(99),
        paint_kit_id: Some(10018),
        paint_seed: Some(9),
        wear: Some(0.6),
        quality: Some(3),
    }
}

fn collection() -> Collection {
    Collection {
        collection_type: "FIXTURE".to_string(),
        collection_num: 1,
        tick_duration: 3,
        map_name: "de_fixture".to_string(),
        killer_index: 0,
        killer_team: "CT".to_string(),
        start_kill_tick: 1000,
        end_kill_tick: 1002,
        killer_name: "Rust Fixture".to_string(),
        steam_id: STEAM_ID,
        demo_name: "rust-writer-fixture.dem".to_string(),
        folder: "fixtures".to_string(),
        killer_radius: 0.0,
        victims_radius: 0.0,
        killer_move_distance: 0.0,
        victim_team: "T".to_string(),
        round_start_tick: 1000,
        round_end_tick: 1002,
        round_freeze_end: 1000,
        round: 1,
        weapons: "ak47".to_string(),
        weapons_id: "7".to_string(),
        kill_ticks: "[]".to_string(),
        victims_index: "[]".to_string(),
        tick_parsed: 1,
    }
}

fn collection_data() -> KillCollectionData {
    KillCollectionData {
        demo_info: DemoInfo {
            demo_path: "rust-writer-fixture.dem".to_string(),
            demo_name: "rust-writer-fixture.dem".to_string(),
            map_name: "de_fixture".to_string(),
            game_version: "fixture".to_string(),
            folder: "fixtures".to_string(),
            total_ticks: 1003,
            game_start_offset: 0.0,
            ace_count: 0,
            quad_count: 0,
            multi_count: 0,
            triple_count: 0,
            double_count: 0,
            single_count: 0,
        },
        rounds: vec![],
        players: vec![PlayerInfo {
            player_name: "Rust Fixture".to_string(),
            steam_id: STEAM_ID,
            killer_index: 0,
            team: "CT".to_string(),
        }],
        collections: vec![],
        collection_details: HashMap::new(),
    }
}
