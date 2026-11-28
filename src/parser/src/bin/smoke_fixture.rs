//! Whole-demo smoke voxel fixture extractor for controlled recordings without round_end events.
//!
//! Usage: cargo run --release --bin smoke_fixture -- <demo.dem> <output-directory> [map-name]

use ahash::AHashMap;
use memmap2::MmapOptions;
use parser::first_pass::parser_settings::{FirstPassParser, ParserInputs};
use parser::parse_demo::{Parser, ParsingMode};
use parser::second_pass::parser_settings::create_huffman_lookup_table;
use std::env;
use std::fmt::Write as _;
use std::fs::{self, File};
use std::path::{Path, PathBuf};

const SMOKE_PROPERTIES: &[&str] = &[
    "m_VoxelFrameData",
    "m_nVoxelFrameDataSize",
    "m_nVoxelUpdate",
    "m_nSmokeEffectTickBegin",
    "m_vSmokeColor",
    "m_vSmokeDetonationPos",
];

const RELEVANT_EVENTS: &[&str] = &[
    "smokegrenade_detonate",
    "smokegrenade_expired",
    "weapon_fire",
    "fire_bullets",
    "bullet_impact",
    "player_bullet_hit",
    "hegrenade_detonate",
    "flashbang_detonate",
    "inferno_startburn",
    "decoy_started",
];

fn settings<'a>(huffman: &'a Vec<(u8, u8)>) -> ParserInputs<'a> {
    ParserInputs {
        wanted_player_props: SMOKE_PROPERTIES.iter().map(|value| (*value).to_owned()).collect(),
        wanted_events: vec!["all".to_owned()],
        real_name_to_og_name: AHashMap::default(),
        wanted_other_props: vec![],
        parse_ents: true,
        wanted_players: vec![],
        wanted_ticks: vec![],
        parse_projectiles: true,
        parse_grenades: true,
        parse_weapons: false,
        vector_props_as_lists: false,
        only_header: false,
        list_props: true,
        only_convars: false,
        huffman_lookup_table: huffman,
        order_by_steamid: false,
        wanted_prop_states: AHashMap::default(),
        fallback_bytes: None,
    }
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let demo_path = env::args_os()
        .nth(1)
        .map(PathBuf::from)
        .ok_or("usage: smoke_fixture <demo.dem> <output-directory>")?;
    let output_directory = env::args_os()
        .nth(2)
        .map(PathBuf::from)
        .ok_or("usage: smoke_fixture <demo.dem> <output-directory> [map-name]")?;
    let explicit_map_name = env::args_os()
        .nth(3)
        .map(|value| value.to_string_lossy().into_owned())
        .filter(|value| !value.is_empty());
    fs::create_dir_all(&output_directory)?;

    let file = File::open(&demo_path)?;
    let mmap = unsafe { MmapOptions::new().map(&file)? };
    let huffman = create_huffman_lookup_table();
    {
        let first_settings = settings(&huffman);
        let mut first_parser = FirstPassParser::new(&first_settings);
        let first = first_parser.parse_demo(&mmap, false)?;
        for class in first.cls_by_id.iter().filter(|class| {
            let lower = class.name.to_ascii_lowercase();
            lower.contains("smoke") || lower.contains("grenade")
        }) {
            println!("class={}", class.name);
        }
    }
    let mut parser = Parser::new(settings(&huffman), ParsingMode::ForceSingleThreaded);
    let output = parser.parse_demo(&mmap)?;
    let map_name = explicit_map_name.unwrap_or_else(|| {
        output
            .header
            .as_ref()
            .and_then(|header| header.get("map_name"))
            .filter(|name| !name.is_empty())
            .cloned()
            .or_else(|| map_name_from_events(&output.game_events))
            .or_else(|| map_name_from_demo_bytes(&mmap))
            .unwrap_or_else(|| "unknown".to_owned())
    });

    println!("demo={} map={} smoke_tracks={}", demo_path.display(), map_name, output.smoke_voxels.len());
    for property in output.uniq_prop_names.iter().filter(|property| {
        let lower = property.to_ascii_lowercase();
        lower.contains("smoke") || lower.contains("voxel") || lower.contains("seed") || lower.contains("random")
    }) {
        println!("property={property}");
    }
    for event in output.game_events.iter().filter(|event| RELEVANT_EVENTS.contains(&event.name.as_str())) {
        println!("event tick={} name={} fields={:?}", event.tick, event.name, event.fields);
    }

    let relevant_events: Vec<_> = output
        .game_events
        .iter()
        .filter(|event| RELEVANT_EVENTS.contains(&event.name.as_str()))
        .collect();
    for track in &output.smoke_voxels {
        let path = output_directory.join(format!("smoke-entity-{}-life-{}.json", track.entity_id, track.life_index,));
        write_fixture(&path, &map_name, track, &relevant_events)?;
        println!(
            "track entity={} life={} ticks={}..{} frames={} fixture={}",
            track.entity_id,
            track.life_index,
            track.start_tick,
            track.end_tick,
            track.frames.len(),
            path.display(),
        );
    }

    Ok(())
}

fn map_name_from_events(events: &[parser::second_pass::game_events::GameEvent]) -> Option<String> {
    events.iter().flat_map(|event| &event.fields).find_map(|field| {
        let parser::second_pass::variants::Variant::String(value) = field.data.as_ref()? else {
            return None;
        };
        is_map_name(value).then(|| value.clone())
    })
}

fn is_map_name(value: &str) -> bool {
    ["de_", "cs_", "ar_"].iter().any(|prefix| value.starts_with(prefix)) && value.chars().all(|character| character.is_ascii_alphanumeric() || character == '_')
}

fn map_name_from_demo_bytes(bytes: &[u8]) -> Option<String> {
    let mut candidates = AHashMap::<String, usize>::default();
    for offset in 0..bytes.len().saturating_sub(3) {
        let tail = &bytes[offset..];
        if ![b"de_", b"cs_", b"ar_"].iter().any(|prefix| tail.starts_with(*prefix)) {
            continue;
        }
        if offset > 0 && (bytes[offset - 1].is_ascii_alphanumeric() || bytes[offset - 1] == b'_') {
            continue;
        }
        let length = tail.iter().take_while(|byte| byte.is_ascii_alphanumeric() || **byte == b'_').count();
        let Ok(candidate) = std::str::from_utf8(&tail[..length]) else {
            continue;
        };
        if is_map_name(candidate) {
            *candidates.entry(candidate.to_owned()).or_default() += 1;
        }
    }
    candidates
        .into_iter()
        .max_by(|(left_name, left_count), (right_name, right_count)| left_count.cmp(right_count).then_with(|| right_name.cmp(left_name)))
        .map(|(name, _)| name)
}

fn write_fixture(
    path: &Path,
    map_name: &str,
    track: &parser::second_pass::smoke_voxels::SmokeVoxelTrack,
    events: &[&parser::second_pass::game_events::GameEvent],
) -> Result<(), Box<dyn std::error::Error>> {
    let mut json = String::new();
    writeln!(json, "{{")?;
    writeln!(json, "  \"schema\": \"kajiya.smoke_replay.v1\",")?;
    writeln!(
        json,
        "  \"source\": {{ \"map_name\": \"{}\", \"entity_id\": {}, \"life_index\": {}, \"start_tick\": {}, \"end_tick\": {} }},",
        map_name, track.entity_id, track.life_index, track.start_tick, track.end_tick,
    )?;
    writeln!(json, "  \"frames\": [")?;
    for (index, frame) in track.frames.iter().enumerate() {
        let comma = if index + 1 == track.frames.len() { "" } else { "," };
        writeln!(
            json,
            "    {{ \"tick\": {}, \"voxel_update\": {}, \"frame_data_size\": {}, \"frame_data_hex\": \"{}\", \"smoke_effect_tick_begin\": {}, \"detonation_position_cs2\": [{},{},{}], \"smoke_color_rgb8\": [{},{},{}] }}{}",
            frame.tick,
            frame.update,
            frame.payload.len(),
            hex(&frame.payload),
            frame.effect_tick_begin,
            frame.detonation_position[0], frame.detonation_position[1], frame.detonation_position[2],
            frame.color[0], frame.color[1], frame.color[2],
            comma,
        )?;
    }
    writeln!(json, "  ],")?;
    writeln!(json, "  \"events\": [")?;
    for (index, event) in events.iter().enumerate() {
        let comma = if index + 1 == events.len() { "" } else { "," };
        write!(json, "    {{ \"tick\": {}, \"name\": \"{}\"", event.tick, event.name)?;
        if let Some(weapon) = string_field(event, "weapon") {
            write!(json, ", \"weapon\": \"{}\"", weapon)?;
        }
        if let (Some(x), Some(y), Some(z)) = (f32_field(event, "x"), f32_field(event, "y"), f32_field(event, "z")) {
            write!(json, ", \"position_cs2\": [{x},{y},{z}]")?;
        }
        if let Some(entity_id) = i32_field(event, "entityid") {
            write!(json, ", \"entity_id\": {entity_id}")?;
        }
        writeln!(json, " }}{comma}")?;
    }
    writeln!(json, "  ]")?;
    writeln!(json, "}}")?;
    fs::write(path, json)?;
    Ok(())
}

fn string_field<'a>(event: &'a parser::second_pass::game_events::GameEvent, name: &str) -> Option<&'a str> {
    event.fields.iter().find_map(|field| match (&*field.name, field.data.as_ref()) {
        (field_name, Some(parser::second_pass::variants::Variant::String(value))) if field_name == name => Some(value.as_str()),
        _ => None,
    })
}

fn f32_field(event: &parser::second_pass::game_events::GameEvent, name: &str) -> Option<f32> {
    event.fields.iter().find_map(|field| match (&*field.name, field.data.as_ref()) {
        (field_name, Some(parser::second_pass::variants::Variant::F32(value))) if field_name == name => Some(*value),
        _ => None,
    })
}

fn i32_field(event: &parser::second_pass::game_events::GameEvent, name: &str) -> Option<i32> {
    event.fields.iter().find_map(|field| match (&*field.name, field.data.as_ref()) {
        (field_name, Some(parser::second_pass::variants::Variant::I32(value))) if field_name == name => Some(*value),
        _ => None,
    })
}

fn hex(bytes: &[u8]) -> String {
    let mut output = String::with_capacity(bytes.len() * 2);
    for byte in bytes {
        write!(output, "{byte:02X}").expect("writing to String cannot fail");
    }
    output
}
