mod helpers;
mod grenades;
mod weapon_fire;
mod weapon_mapper;

use ahash::AHashMap;
use memmap2::MmapOptions;
use parser::first_pass::parser_settings::ParserInputs;
use parser::parse_demo::Parser;
use parser::second_pass::parser_settings::create_huffman_lookup_table;
use std::fs::File;
use std::time::Instant;

fn main() {
    println!("=== CS2 Projectile & Weapon Fire Parser ===\n");

    // Configuration
    let demo_path = r"D:\test3\1-1b6fdb50-b6ff-470d-9998-33d766679f52.dem";
    let tick_start = 8460;
    let tick_end = 24117;
    let target_steamid: u64 = 76561198161305261;
    let trajectory_enabled = true;

    println!("Demo: {}", demo_path);
    println!("Tick Range: {} to {}", tick_start, tick_end);
    println!("Target SteamID (for resting output): {}", target_steamid);
    println!("Trajectory Output: {}", if trajectory_enabled { "Enabled (All Players)" } else { "Disabled" });
    println!("{}", "=".repeat(80));

    let parse_start = Instant::now();
    let huf = create_huffman_lookup_table();
    
    let file = match File::open(demo_path) {
        Ok(f) => f,
        Err(e) => {
            eprintln!("Error opening demo file: {}", e);
            return;
        }
    };

    let mmap = unsafe {
        match MmapOptions::new().map(&file) {
            Ok(m) => m,
            Err(e) => {
                eprintln!("Error mapping demo file: {}", e);
                return;
            }
        }
    };

    // PASS 1: Parse for projectile trajectories (all users)
    if trajectory_enabled {
        println!("PASS 1: Parsing projectile trajectories (all users)...");
    } else {
        println!("PASS 1: Skipping trajectory parsing (disabled)...");
    }
    
    let grenade_props = vec![
        "tick".to_string(),
        "steamid".to_string(),
        "name".to_string(),
        "grenade_type".to_string(),
        "X".to_string(),
        "Y".to_string(),
        "Z".to_string(),
        "grenade_entity_id".to_string(),
    ];

    let settings_grenades = ParserInputs {
        wanted_players: vec![],
        real_name_to_og_name: AHashMap::default(),
        wanted_player_props: grenade_props.clone(),
        wanted_events: vec![],
        wanted_other_props: vec![],
        parse_ents: true,
        wanted_ticks: vec![],
        parse_projectiles: true,
        parse_grenades: false,
        only_header: false,
        list_props: false,
        only_convars: false,
        huffman_lookup_table: &huf,
        fallback_bytes: None,
        wanted_prop_states: AHashMap::default(),
        order_by_steamid: false,
    };

    let output_grenades = if trajectory_enabled {
        let mut parser_grenades = Parser::new(settings_grenades, parser::parse_demo::ParsingMode::Normal);
        match parser_grenades.parse_demo(&mmap) {
            Ok(o) => {
                println!("Pass 1 complete!");
                Some(o)
            }
            Err(e) => {
                eprintln!("Error parsing demo for trajectories: {}", e);
                return;
            }
        }
    } else {
        println!("Pass 1 skipped!");
        None
    };

    println!("{}", "=".repeat(80));

    // PASS 2: Parse projectiles AND events (combined pass)
    println!("\nPASS 2: Parsing projectiles + weapon_fire/player_hurt events (combined)...");
    
    let settings_combined = ParserInputs {
        wanted_players: vec![],
        real_name_to_og_name: AHashMap::default(),
        wanted_player_props: grenade_props,  // Includes steamid, name, and grenade-specific props
        wanted_events: vec!["weapon_fire".to_string(), "player_hurt".to_string(), "player_death".to_string()],
        wanted_other_props: vec![],
        parse_ents: true,  // Required for both projectiles and event player properties
        wanted_ticks: vec![],
        parse_projectiles: true,
        parse_grenades: false,
        only_header: false,
        list_props: false,
        only_convars: false,
        huffman_lookup_table: &huf,
        fallback_bytes: None,
        wanted_prop_states: AHashMap::default(),
        order_by_steamid: false,
    };

    let mut parser_combined = Parser::new(settings_combined, parser::parse_demo::ParsingMode::Normal);
    let output_combined = match parser_combined.parse_demo(&mmap) {
        Ok(o) => o,
        Err(e) => {
            eprintln!("Error parsing demo for combined pass: {}", e);
            return;
        }
    };
    
    println!("Pass 2 complete!");
    println!("{}", "=".repeat(80));
    
    let parse_duration = parse_start.elapsed();
    
    println!("Total parse time: {:.2}s", parse_duration.as_secs_f64());
    println!("{}", "=".repeat(80));

    let analysis_start = Instant::now();
    
    // Analyze trajectory for ALL players (if enabled)
    if trajectory_enabled {
        if let Some(ref grenades_output) = output_grenades {
            grenades::analyze_and_write_trajectories(grenades_output, tick_start, tick_end);
        }
    }
    
    // Analyze projectiles (filtered by steamid) - using combined output
    grenades::analyze_and_write_resting_positions(&output_combined, tick_start, tick_end, target_steamid);
    
    // Analyze weapon fire events (filtered by steamid) - using combined output
    weapon_fire::analyze_weapon_fire(&output_combined, target_steamid, tick_start, tick_end);
    
    let analysis_duration = analysis_start.elapsed();
    let total_duration = parse_start.elapsed();
    
    println!("\nTiming Summary:");
    println!("  Parse time: {:.2}s", parse_duration.as_secs_f64());
    println!("  Analysis time: {:.2}s", analysis_duration.as_secs_f64());
    println!("  Total time: {:.2}s", total_duration.as_secs_f64());
}
