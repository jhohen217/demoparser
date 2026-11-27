//! Writes the deterministic v7 raw-audio fixture for a future C# reader.
//!
//! Run from `src/demoparser_rust`:
//! `cargo run --bin generate_s2r_v7_audio_fixture --release`

use anyhow::Result;
use demoparser::tick_by_tick::data_types::TickRecord;
use demoparser::tick_by_tick::grenade_processor::GrenadeStats;
use demoparser::tick_by_tick::kill_collection_parser::{
    Collection, DemoInfo, KillCollectionData, PlayerInfo,
};
use demoparser::tick_by_tick::s2r_output::{audio_block_from_s2r_bytes, write_collection_s2r};
use parser::second_pass::audio::{AudioEvent, AudioEventOrder, AudioEventPayload, SvcSoundEntry};
use std::collections::HashMap;
use std::path::PathBuf;

const STEAM_ID: u64 = 76561198000000001;

fn main() -> Result<()> {
    let mut records = HashMap::new();
    records.insert(
        STEAM_ID,
        vec![TickRecord {
            tick: 1000,
            steamid: STEAM_ID,
            team: "CT".to_string(),
            alive: 1,
            health: 100,
            weapon: "ak47".to_string(),
            weapon_id: "7".to_string(),
            ..Default::default()
        }],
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
        &fixture_events(),
        &[],
        &[],
        &[],
        true,
        None,
    )?;
    let bytes = std::fs::read(&output)?;
    let audio_offset = u32::from_le_bytes(bytes[46..50].try_into().unwrap()) as usize;
    let audio = audio_block_from_s2r_bytes(&bytes)?.expect("v7 fixture has audio");
    assert_eq!(
        audio_offset + audio.len(),
        bytes.len(),
        "audio starts at legacy section end"
    );
    assert_eq!(u32::from_le_bytes(audio[0..4].try_into().unwrap()), 7);
    println!("Wrote {}", output.display());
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
        .join("s2r-v7-audio-rust-writer.s2r")
}

fn event(index: u32, payload: AudioEventPayload) -> AudioEvent {
    AudioEvent {
        // All variants share a tick intentionally: consumers must use source
        // provenance, not tick/vector order, to replay within-tick messages.
        tick: 1000,
        order: AudioEventOrder {
            demo_frame_offset: 0x1_0000 + index as u64,
            network_message_index: index,
        },
        payload,
    }
}

fn fixture_events() -> Vec<AudioEvent> {
    vec![
        event(
            0,
            AudioEventPayload::SvcSounds {
                reliable_sound: Some(true),
                sounds: vec![SvcSoundEntry {
                    origin_x: Some(-10),
                    origin_y: None,
                    origin_z: Some(3),
                    volume: Some(255),
                    delay_value: Some(0.25),
                    sequence_number: None,
                    entity_index: Some(42),
                    channel: Some(2),
                    pitch: None,
                    flags: Some(1),
                    sound_num: Some(7),
                    sound_num_handle: None,
                    speaker_entity: Some(9),
                    random_seed: Some(-3),
                    sound_level: Some(75),
                    is_sentence: Some(false),
                    is_ambient: Some(true),
                    guid: Some(0xAABBCCDD),
                    sound_resource_id: Some(0x0102_0304_0506_0708),
                }],
            },
        ),
        event(1, AudioEventPayload::SvcStopSound { guid: None }),
        event(
            2,
            AudioEventPayload::SosStartSoundEvent {
                soundevent_guid: Some(-7),
                soundevent_hash: Some(0x11223344),
                source_entity_index: Some(18),
                seed: Some(99),
                packed_params: Some(vec![0, 1, 2, 255]),
                start_time: Some(1.5),
            },
        ),
        event(
            3,
            AudioEventPayload::SosStopSoundEvent {
                soundevent_guid: Some(-7),
            },
        ),
        event(
            4,
            AudioEventPayload::SosStopSoundEventHash {
                soundevent_hash: Some(0x11223344),
                source_entity_index: Some(18),
            },
        ),
        event(
            5,
            AudioEventPayload::SosSetSoundEventParams {
                soundevent_guid: Some(-7),
                packed_params: Some(vec![9, 8, 7]),
            },
        ),
        event(
            6,
            AudioEventPayload::SosSetLibraryStackFields {
                stack_hash: Some(0xD00DFEED),
                packed_fields: Some(vec![4, 5, 6]),
            },
        ),
    ]
}

fn collection() -> Collection {
    Collection {
        collection_type: "FIXTURE".to_string(),
        collection_num: 7,
        tick_duration: 1,
        map_name: "de_fixture".to_string(),
        killer_index: 0,
        killer_team: "CT".to_string(),
        start_kill_tick: 1000,
        end_kill_tick: 1000,
        killer_name: "Rust Fixture".to_string(),
        steam_id: STEAM_ID,
        demo_name: "rust-writer-fixture.dem".to_string(),
        folder: "fixtures".to_string(),
        killer_radius: 0.0,
        victims_radius: 0.0,
        killer_move_distance: 0.0,
        victim_team: "T".to_string(),
        round_start_tick: 1000,
        round_end_tick: 1000,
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
            total_ticks: 1001,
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
