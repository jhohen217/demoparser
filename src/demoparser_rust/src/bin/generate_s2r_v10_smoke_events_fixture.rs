//! Writes a deterministic v10 S2EX fixture with authoritative smoke/bullet events.
//!
//! Run from `src/demoparser_rust`:
//! `cargo run --release --bin generate_s2r_v10_smoke_events_fixture`

use anyhow::{ensure, Result};
use demoparser::tick_by_tick::data_types::TickRecord;
use demoparser::tick_by_tick::grenade_processor::GrenadeStats;
use demoparser::tick_by_tick::kill_collection_parser::{
    Collection, DemoInfo, KillCollectionData, PlayerInfo,
};
use demoparser::tick_by_tick::s2r_output::write_collection_s2r;
use parser::second_pass::game_events::{EventField, GameEvent};
use parser::second_pass::variants::Variant;
use std::collections::HashMap;
use std::path::PathBuf;

const STEAM_ID: u64 = 76561198000000001;

fn main() -> Result<()> {
    let mut records = HashMap::new();
    records.insert(
        STEAM_ID,
        vec![record(1000), record(1001), record(1002), record(1003)],
    );

    let output = fixture_path();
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
        &fixture_events(),
        true,
        None,
    )?;

    let bytes = std::fs::read(&output)?;
    ensure!(&bytes[0..4] == b"S2RF", "fixture is not S2R");
    ensure!(
        u16::from_le_bytes(bytes[4..6].try_into()?) == 9,
        "fixture is not v10"
    );
    let extension_offset = u32::from_le_bytes(bytes[54..58].try_into()?) as usize;
    let extension_length = u32::from_le_bytes(bytes[58..62].try_into()?) as usize;
    ensure!(
        extension_offset + extension_length == bytes.len(),
        "S2EX is not the final block"
    );
    ensure!(
        &bytes[extension_offset..extension_offset + 4] == b"S2EX",
        "missing S2EX"
    );
    let section_count =
        u16::from_le_bytes(bytes[extension_offset + 6..extension_offset + 8].try_into()?);
    ensure!(section_count == 8, "expected all eight v10 sections");
    validate_event_sections(&bytes[extension_offset..])?;

    println!("Wrote {}", output.display());
    Ok(())
}

fn extension_section(extension: &[u8], wanted_tag: u16) -> Result<(u32, &[u8])> {
    let section_count = u16::from_le_bytes(extension[6..8].try_into()?) as usize;
    for index in 0..section_count {
        let entry = 8 + index * 16;
        let tag = u16::from_le_bytes(extension[entry..entry + 2].try_into()?);
        if tag == wanted_tag {
            let offset = u32::from_le_bytes(extension[entry + 4..entry + 8].try_into()?) as usize;
            let length = u32::from_le_bytes(extension[entry + 8..entry + 12].try_into()?) as usize;
            let count = u32::from_le_bytes(extension[entry + 12..entry + 16].try_into()?);
            return Ok((count, &extension[offset..offset + length]));
        }
    }
    anyhow::bail!("missing S2EX tag {wanted_tag}")
}

fn validate_event_sections(extension: &[u8]) -> Result<()> {
    let (impact_count, impact) = extension_section(extension, 6)?;
    ensure!(
        impact_count == 1 && impact.len() == 4 + 20,
        "unexpected tag 6 shape"
    );
    ensure!(
        u32::from_le_bytes(impact[0..4].try_into()?) == 1,
        "tag 6 payload count mismatch"
    );
    ensure!(
        impact[8] == 0,
        "tag 6 shooter was not mapped to player zero"
    );

    let (detonation_count, detonation) = extension_section(extension, 7)?;
    ensure!(
        detonation_count == 1 && detonation.len() == 4 + 24,
        "unexpected tag 7 shape"
    );
    ensure!(
        detonation[8] == 3,
        "tag 7 did not retain the smoke utility ID"
    );
    ensure!(detonation[9] == 0, "tag 7 unexpectedly claims an entity ID");
    ensure!(
        u32::from_le_bytes(detonation[12..16].try_into()?) == u32::MAX,
        "tag 7 unknown entity sentinel changed"
    );

    let (shot_count, shots) = extension_section(extension, 8)?;
    ensure!(
        shot_count == 2 && shots.len() == 4 + 2 * 152,
        "unexpected tag 8 shape"
    );
    let populated = 4;
    let missing = populated + 152;
    ensure!(
        u32::from_le_bytes(shots[populated + 4..populated + 8].try_into()?) == 1,
        "tag 8 first source order changed"
    );
    ensure!(
        u32::from_le_bytes(shots[missing + 4..missing + 8].try_into()?) == 3,
        "tag 8 second source order changed"
    );
    ensure!(
        u32::from_le_bytes(shots[missing + 8..missing + 12].try_into()?) == 0,
        "tag 8 missing-row presence is not zero"
    );
    ensure!(
        shots[missing + 12] == u8::MAX && shots[missing + 13] == 0,
        "tag 8 unknown shooter sentinel changed"
    );
    ensure!(
        u32::from_le_bytes(shots[missing + 16..missing + 20].try_into()?) == u32::MAX,
        "tag 8 u32 sentinel changed"
    );
    ensure!(
        u32::from_le_bytes(shots[missing + 48..missing + 52].try_into()?) == 0x7fc0_0000,
        "tag 8 f32 sentinel changed"
    );
    ensure!(
        shots[missing + 96] == u8::MAX,
        "tag 8 bool sentinel changed"
    );
    ensure!(
        i32::from_le_bytes(shots[missing + 100..missing + 104].try_into()?) == i32::MIN,
        "tag 8 i32 sentinel changed"
    );
    ensure!(
        u32::from_le_bytes(shots[missing + 144..missing + 148].try_into()?) == u32::MAX,
        "tag 8 trailing u32 sentinel changed"
    );
    Ok(())
}

fn fixture_path() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("..")
        .join("..")
        .join("..")
        .join("S2DVR_av")
        .join("gui.Tests")
        .join("Fixtures")
        .join("s2r-v10-smoke-events-rust-writer.s2r")
}

fn field(name: &str, value: Variant) -> EventField {
    EventField {
        name: name.to_owned(),
        data: Some(value),
    }
}

fn fixture_events() -> Vec<GameEvent> {
    vec![
        // Tag 6: exact authoritative endpoint with an attributable shooter.
        GameEvent {
            name: "bullet_impact".to_owned(),
            tick: 1000,
            fields: vec![
                field("x", Variant::F32(10.25)),
                field("y", Variant::F32(-20.5)),
                field("z", Variant::F32(30.75)),
                field("user_steamid", Variant::String(STEAM_ID.to_string())),
            ],
        },
        // Tag 8 row 0. Its source_order remains 1 (the source event-list index).
        GameEvent {
            name: "fire_bullets".to_owned(),
            tick: 1001,
            fields: vec![
                field("player", Variant::U32(0x0012_3456)),
                field("user_steamid", Variant::String(STEAM_ID.to_string())),
                field("origin_x", Variant::F32(1.0)),
                field("origin_y", Variant::F32(2.0)),
                field("origin_z", Variant::F32(3.0)),
                field("angles_x", Variant::F32(4.0)),
                field("angles_y", Variant::F32(5.0)),
                field("angles_z", Variant::F32(6.0)),
                field("ent_origin_x", Variant::F32(7.0)),
                field("ent_origin_y", Variant::F32(8.0)),
                field("ent_origin_z", Variant::F32(9.0)),
                field("weapon_id", Variant::U32(0x000A_BCDE)),
                field("item_def_index", Variant::U32(61)),
                field("mode", Variant::U32(1)),
                field("attack_type", Variant::U32(2)),
                field("seed", Variant::U32(0xDEAD_BEEF)),
                field("num_bullets_remaining", Variant::U32(12)),
                field("message_tick", Variant::I32(999)),
                field("inaccuracy", Variant::F32(0.0125)),
                field("recoil_index", Variant::F32(1.25)),
                field("spread", Variant::F32(0.0025)),
                field("player_inair", Variant::Bool(true)),
                field("player_scoped", Variant::Bool(false)),
                field("extra_type", Variant::I32(-7)),
                field("attack_tick_count", Variant::I32(998)),
                field("attack_tick_fraction", Variant::F32(0.25)),
                field("render_tick_count", Variant::I32(997)),
                field("render_tick_fraction", Variant::F32(0.5)),
                field("inaccuracy_move", Variant::F32(0.75)),
                field("inaccuracy_air", Variant::F32(1.0)),
                field("aim_punch_x", Variant::F32(-1.0)),
                field("aim_punch_y", Variant::F32(-2.0)),
                field("aim_punch_z", Variant::F32(-3.0)),
                field("sound_type", Variant::I32(10)),
                field("sound_dsp_effect", Variant::U32(0x1122_3344)),
            ],
        },
        // Tag 7: an authoritative smoke detonation with unknown entity ID.
        GameEvent {
            name: "smokegrenade_detonate".to_owned(),
            tick: 1002,
            fields: vec![
                field("x", Variant::F32(-100.0)),
                field("y", Variant::F32(200.0)),
                field("z", Variant::F32(300.0)),
            ],
        },
        // Tag 8 row 1 deliberately omits every optional input. The writer must
        // emit presence=0 plus canonical u32/i32/f32/bool unknown sentinels.
        GameEvent {
            name: "fire_bullets".to_owned(),
            tick: 1003,
            fields: vec![],
        },
    ]
}

fn record(tick: i32) -> TickRecord {
    TickRecord {
        tick,
        steamid: STEAM_ID,
        team: "CT".to_owned(),
        alive: 1,
        health: 100,
        weapon: "usp_silencer".to_owned(),
        weapon_id: "61".to_owned(),
        ..Default::default()
    }
}

fn collection() -> Collection {
    Collection {
        collection_type: "FIXTURE".to_owned(),
        collection_num: 9,
        tick_duration: 4,
        map_name: "de_fixture".to_owned(),
        killer_index: 0,
        killer_team: "CT".to_owned(),
        start_kill_tick: 1000,
        end_kill_tick: 1003,
        killer_name: "Rust Fixture".to_owned(),
        steam_id: STEAM_ID,
        demo_name: "rust-writer-v10-smoke-events.dem".to_owned(),
        folder: "fixtures".to_owned(),
        killer_radius: 0.0,
        victims_radius: 0.0,
        killer_move_distance: 0.0,
        victim_team: "T".to_owned(),
        round_start_tick: 1000,
        round_end_tick: 1003,
        round_freeze_end: 1000,
        round: 1,
        weapons: "usp_silencer".to_owned(),
        weapons_id: "61".to_owned(),
        kill_ticks: "[]".to_owned(),
        victims_index: "[]".to_owned(),
        tick_parsed: 1,
    }
}

fn collection_data() -> KillCollectionData {
    KillCollectionData {
        demo_info: DemoInfo {
            demo_path: "rust-writer-v10-smoke-events.dem".to_owned(),
            demo_name: "rust-writer-v10-smoke-events.dem".to_owned(),
            map_name: "de_fixture".to_owned(),
            game_version: "fixture".to_owned(),
            folder: "fixtures".to_owned(),
            total_ticks: 1004,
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
            player_name: "Rust Fixture".to_owned(),
            steam_id: STEAM_ID,
            killer_index: 0,
            team: "CT".to_owned(),
        }],
        collections: vec![],
        collection_details: HashMap::new(),
    }
}
