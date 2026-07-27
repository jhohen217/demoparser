use ahash::AHashMap;
use memmap2::MmapOptions;
use parser::first_pass::parser_settings::ParserInputs;
use parser::first_pass::prop_controller::*;
use parser::parse_demo::Parser;
use parser::second_pass::parser_settings::create_huffman_lookup_table;
use parser::second_pass::variants::{Variant, VarVec};
use std::fs::File;
use std::io::Write;

fn main() {
    println!("=== CS2 Button Parsing Demonstration ===");
    println!("This example shows how button states are extracted from a single bitmask value.\n");

    // Target specifications
    let demo_path = r"D:\test3\1-0e7a1ebb-901e-4606-a6cf-623d71e6a79c.dem";
    let target_steamid = 76561198353670394u64;
    let tick_start = 74970;
    let tick_end = 74980;

    println!("Demo: {}", demo_path);
    println!("Target SteamID: {}", target_steamid);
    println!("Tick Range: {} to {}", tick_start, tick_end);
    println!("{}", "=".repeat(60));

    let huf = create_huffman_lookup_table();

    // Define button-related properties we want to extract
    let wanted_props = vec![
        // Core properties
        "tick".to_string(),
        "steamid".to_string(),
        
        // Primary button mask (the main source)
        "CCSPlayerPawn.CCSPlayer_MovementServices.m_nButtonDownMaskPrev".to_string(),
        "m_nButtonDownMaskPrev".to_string(),
        
        // Alternative button sources
        "CCSPlayer_MovementServices.m_nToggleButtonDownMask".to_string(),
        "m_nToggleButtonDownMask".to_string(),
        
        // UserCmd button states (fallback)
        "usercmd_buttonstate_1".to_string(),
        "usercmd_buttonstate_2".to_string(),
        "usercmd_buttonstate_3".to_string(),
        
        // Individual button properties (derived from the mask)
        "FORWARD".to_string(),
        "LEFT".to_string(),
        "RIGHT".to_string(),
        "BACK".to_string(),
        "FIRE".to_string(),
        "RIGHTCLICK".to_string(),
        "RELOAD".to_string(),
        "INSPECT".to_string(),
        "USE".to_string(),
        "ZOOM".to_string(),
        "SCOREBOARD".to_string(),
        "WALK".to_string(),
    ];

    let settings = ParserInputs {
        wanted_players: vec![target_steamid],
        real_name_to_og_name: AHashMap::default(),
        wanted_player_props: wanted_props,
        wanted_events: vec![],
        wanted_other_props: vec![],
        parse_ents: true,
        wanted_ticks: (tick_start..=tick_end).collect(),
        parse_projectiles: false,
        parse_grenades: false,
        only_header: false,
        list_props: false,
        only_convars: false,
        huffman_lookup_table: &huf,
        fallback_bytes: None,
        wanted_prop_states: AHashMap::default(),
        order_by_steamid: false,
    };

    let mut parser = Parser::new(settings, parser::parse_demo::ParsingMode::Normal);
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

    let output = match parser.parse_demo(&mmap) {
        Ok(o) => o,
        Err(e) => {
            eprintln!("Error parsing demo: {}", e);
            return;
        }
    };

    println!("Demo parsed successfully!");
    println!("{}", "=".repeat(60));

    // Analyze the button parsing
    analyze_button_parsing(&output, target_steamid, tick_start, tick_end);
}

fn analyze_button_parsing(
    output: &parser::parse_demo::DemoOutput,
    target_steamid: u64,
    tick_start: i32,
    tick_end: i32,
) {
    println!("BUTTON PARSING ANALYSIS");
    println!("{}", "=".repeat(60));

    // Create a mapping of property names to their IDs
    let mut name_to_id = std::collections::HashMap::new();
    for (id, name) in &output.prop_controller.id_to_name {
        name_to_id.insert(name.clone(), *id);
    }

    // Find the data for our target player
    let data_len = if let Some(tick_data) = output.df.get(&TICK_ID) {
        tick_data.len()
    } else {
        println!("No tick data found!");
        return;
    };

    println!("Found {} data points", data_len);

    // Find all indices for our target steamid in the tick range
    let mut target_indices = Vec::new();
    for i in 0..data_len {
        if let Some(steamid_data) = output.df.get(&STEAMID_ID) {
            if let Some(VarVec::U64(steamids)) = &steamid_data.data {
                if let Some(Some(steamid)) = steamids.get(i) {
                    if *steamid == target_steamid {
                        // Check if this tick is in our range
                        if let Some(tick_data) = output.df.get(&TICK_ID) {
                            if let Some(VarVec::I32(ticks)) = &tick_data.data {
                                if let Some(Some(tick)) = ticks.get(i) {
                                    if *tick >= tick_start && *tick <= tick_end {
                                        target_indices.push(i);
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    if target_indices.is_empty() {
        println!("Could not find data for steamid {} in tick range {}-{}", target_steamid, tick_start, tick_end);
        println!("\nAvailable data:");
        for i in 0..std::cmp::min(5, data_len) {
            if let Some(steamid) = get_u64_value(&output.df, &STEAMID_ID, i) {
                if let Some(tick) = get_i32_value(&output.df, &TICK_ID, i) {
                    println!("  Index {}: SteamID={}, Tick={}", i, steamid, tick);
                }
            }
        }
        return;
    }

    println!("Found {} data points for target steamid in tick range", target_indices.len());

    // Write detailed button analysis for each tick to a file
    write_button_analysis_to_file(&output.df, &name_to_id, &target_indices, tick_start, tick_end);

    // Also show a summary on console
    println!("\nButton Summary for Tick Range {}..{}:", tick_start, tick_end);
    println!("{}", "-".repeat(80));
    
    let button_mappings = vec![
        ("FIRE", 1u64 << 0, 0),
        ("FORWARD", 1u64 << 3, 3),
        ("BACK", 1u64 << 4, 4),
        ("USE", 1u64 << 5, 5),
        ("LEFT", 1u64 << 9, 9),
        ("RIGHT", 1u64 << 10, 10),
        ("RIGHTCLICK", 1u64 << 11, 11),
        ("RELOAD", 1u64 << 13, 13),
        ("SCOREBOARD", 1u64 << 16, 16),
        ("WALK", 1u64 << 18, 18),
        ("ZOOM", 1u64 << 24, 24),
        ("INSPECT", 1u64 << 35, 35),  // Correct: bit 35 for INSPECT
    ];

    for (_i, &index) in target_indices.iter().enumerate() {
        let tick = get_i32_value(&output.df, &TICK_ID, index).unwrap_or(0);
        let button_mask_64 = find_button_mask_64bit(&output.df, &name_to_id, index).unwrap_or(0);
        
        let mut pressed_buttons = Vec::new();
        for (button_name, bit_value, _) in &button_mappings {
            if (button_mask_64 & bit_value) != 0 {
                pressed_buttons.push(*button_name);
            }
        }
        
        println!("Tick {}: Mask=0x{:016X} Buttons=[{}]", 
            tick,
            button_mask_64,
            if pressed_buttons.is_empty() { 
                "none".to_string() 
            } else { 
                pressed_buttons.join(", ") 
            }
        );
    }

    println!("{}", "=".repeat(80));
    println!("Detailed analysis written to: button_analysis_output.txt");
    println!("{}", "=".repeat(80));
}

fn find_button_mask(
    df: &AHashMap<u32, parser::second_pass::variants::PropColumn>,
    name_to_id: &std::collections::HashMap<String, u32>,
    index: usize,
) -> Option<u32> {
    // Try different possible button mask property names
    let possible_names = vec![
        "CCSPlayerPawn.CCSPlayer_MovementServices.m_nButtonDownMaskPrev",
        "m_nButtonDownMaskPrev",
        "CCSPlayer_MovementServices.m_nToggleButtonDownMask",
        "m_nToggleButtonDownMask",
    ];
    
    for name in &possible_names {
        if let Some(id) = name_to_id.get(*name) {
            if let Some(mask) = get_u32_value(df, id, index) {
                return Some(mask);
            }
        }
    }
    
    // Fallback: try to combine UserCmd button states
    let usercmd1 = name_to_id.get("usercmd_buttonstate_1")
        .and_then(|id| get_u32_value(df, id, index))
        .unwrap_or(0);
    let usercmd2 = name_to_id.get("usercmd_buttonstate_2")
        .and_then(|id| get_u32_value(df, id, index))
        .unwrap_or(0);
    let usercmd3 = name_to_id.get("usercmd_buttonstate_3")
        .and_then(|id| get_u32_value(df, id, index))
        .unwrap_or(0);
        
    let combined = usercmd1 | usercmd2 | usercmd3;
    if combined > 0 {
        Some(combined)
    } else {
        None
    }
}

fn find_button_mask_64bit(
    df: &AHashMap<u32, parser::second_pass::variants::PropColumn>,
    name_to_id: &std::collections::HashMap<String, u32>,
    index: usize,
) -> Option<u64> {
    // Try different possible button mask property names for 64-bit
    let possible_names = vec![
        "CCSPlayerPawn.CCSPlayer_MovementServices.m_nButtonDownMaskPrev",
        "m_nButtonDownMaskPrev",
        "CCSPlayer_MovementServices.m_nToggleButtonDownMask",
        "m_nToggleButtonDownMask",
    ];
    
    for name in &possible_names {
        if let Some(id) = name_to_id.get(*name) {
            if let Some(mask) = get_u64_value(df, id, index) {
                return Some(mask);
            }
        }
    }
    
    // Try UserCmd as 64-bit
    let usercmd1 = name_to_id.get("usercmd_buttonstate_1")
        .and_then(|id| get_u64_value(df, id, index))
        .unwrap_or(0);
    let usercmd2 = name_to_id.get("usercmd_buttonstate_2")
        .and_then(|id| get_u64_value(df, id, index))
        .unwrap_or(0);
    let usercmd3 = name_to_id.get("usercmd_buttonstate_3")
        .and_then(|id| get_u64_value(df, id, index))
        .unwrap_or(0);
        
    let combined = usercmd1 | usercmd2 | usercmd3;
    if combined > 0 {
        Some(combined)
    } else {
        None
    }
}

// Helper functions
fn get_i32_value(df: &AHashMap<u32, parser::second_pass::variants::PropColumn>, prop_id: &u32, index: usize) -> Option<i32> {
    if let Some(column) = df.get(prop_id) {
        if let Some(VarVec::I32(values)) = &column.data {
            if let Some(Some(value)) = values.get(index) {
                return Some(*value);
            }
        }
    }
    None
}

fn get_u32_value(df: &AHashMap<u32, parser::second_pass::variants::PropColumn>, prop_id: &u32, index: usize) -> Option<u32> {
    if let Some(column) = df.get(prop_id) {
        if let Some(data) = &column.data {
            match data {
                VarVec::U32(values) => {
                    if let Some(Some(value)) = values.get(index) {
                        return Some(*value);
                    }
                }
                VarVec::F32(values) => {
                    if let Some(Some(value)) = values.get(index) {
                        return Some(*value as u32);
                    }
                }
                VarVec::I32(values) => {
                    if let Some(Some(value)) = values.get(index) {
                        return Some(*value as u32);
                    }
                }
                VarVec::U64(values) => {
                    if let Some(Some(value)) = values.get(index) {
                        return Some(*value as u32);
                    }
                }
                _ => {}
            }
        }
    }
    None
}

fn get_u64_value(df: &AHashMap<u32, parser::second_pass::variants::PropColumn>, prop_id: &u32, index: usize) -> Option<u64> {
    if let Some(column) = df.get(prop_id) {
        if let Some(VarVec::U64(values)) = &column.data {
            if let Some(Some(value)) = values.get(index) {
                return Some(*value);
            }
        }
    }
    None
}

fn get_bool_value(df: &AHashMap<u32, parser::second_pass::variants::PropColumn>, prop_id: &u32, index: usize) -> Option<bool> {
    if let Some(column) = df.get(prop_id) {
        if let Some(data) = &column.data {
            match data {
                VarVec::Bool(values) => {
                    if let Some(Some(value)) = values.get(index) {
                        return Some(*value);
                    }
                }
                VarVec::U32(values) => {
                    if let Some(Some(value)) = values.get(index) {
                        return Some(*value > 0);
                    }
                }
                VarVec::I32(values) => {
                    if let Some(Some(value)) = values.get(index) {
                        return Some(*value > 0);
                    }
                }
                _ => {}
            }
        }
    }
    None
}

fn get_raw_value(df: &AHashMap<u32, parser::second_pass::variants::PropColumn>, prop_id: &u32, index: usize) -> Option<String> {
    if let Some(column) = df.get(prop_id) {
        if let Some(data) = &column.data {
            match data {
                VarVec::Bool(values) => {
                    if let Some(value) = values.get(index) {
                        return Some(format!("{:?}", value));
                    }
                }
                VarVec::U32(values) => {
                    if let Some(value) = values.get(index) {
                        return Some(format!("{:?}", value));
                    }
                }
                VarVec::I32(values) => {
                    if let Some(value) = values.get(index) {
                        return Some(format!("{:?}", value));
                    }
                }
                VarVec::F32(values) => {
                    if let Some(value) = values.get(index) {
                        return Some(format!("{:?}", value));
                    }
                }
                VarVec::U64(values) => {
                    if let Some(value) = values.get(index) {
                        return Some(format!("{:?}", value));
                    }
                }
                VarVec::String(values) => {
                    if let Some(value) = values.get(index) {
                        return Some(format!("{:?}", value));
                    }
                }
                _ => {}
            }
        }
    }
    None
}

fn write_button_analysis_to_file(
    df: &AHashMap<u32, parser::second_pass::variants::PropColumn>,
    name_to_id: &std::collections::HashMap<String, u32>,
    target_indices: &[usize],
    tick_start: i32,
    tick_end: i32,
) {
    let file_path = "button_analysis_output.txt";
    let mut file = match File::create(file_path) {
        Ok(f) => f,
        Err(e) => {
            eprintln!("Error creating output file: {}", e);
            return;
        }
    };

    let button_mappings = vec![
        ("FIRE", 1u64 << 0, 0),
        ("FORWARD", 1u64 << 3, 3),
        ("BACK", 1u64 << 4, 4),
        ("USE", 1u64 << 5, 5),
        ("LEFT", 1u64 << 9, 9),
        ("RIGHT", 1u64 << 10, 10),
        ("RIGHTCLICK", 1u64 << 11, 11),
        ("RELOAD", 1u64 << 13, 13),
        ("SCOREBOARD", 1u64 << 16, 16),
        ("WALK", 1u64 << 18, 18),
        ("ZOOM", 1u64 << 24, 24),
        ("INSPECT", 1u64 << 35, 35),
    ];

    // Write header
    writeln!(file, "=== CS2 Button Analysis - Tick Range {} to {} ===", tick_start, tick_end).unwrap();
    writeln!(file, "Generated: {}", chrono::Utc::now().format("%Y-%m-%d %H:%M:%S UTC")).unwrap();
    writeln!(file, "Total ticks analyzed: {}", target_indices.len()).unwrap();
    writeln!(file, "").unwrap();

    writeln!(file, "Button Bit Mapping:").unwrap();
    for (button_name, bit_value, bit_pos) in &button_mappings {
        writeln!(file, "  {:<12} bit {:2} (value {:>12})", button_name, bit_pos, bit_value).unwrap();
    }
    writeln!(file, "").unwrap();

    writeln!(file, "{}", "=".repeat(100)).unwrap();
    writeln!(file, "DETAILED TICK-BY-TICK BUTTON ANALYSIS (64-BIT MASKS)").unwrap();
    writeln!(file, "{}", "=".repeat(100)).unwrap();

    for &index in target_indices {
        let tick = get_i32_value(df, &TICK_ID, index).unwrap_or(0);
        let button_mask_32 = find_button_mask(df, name_to_id, index).unwrap_or(0);
        let button_mask_64 = find_button_mask_64bit(df, name_to_id, index).unwrap_or(0);

        writeln!(file, "").unwrap();
        writeln!(file, "Tick {}: 32-bit Mask = 0x{:08X}, 64-bit Mask = 0x{:016X}", tick, button_mask_32, button_mask_64).unwrap();
        writeln!(file, "{}", "-".repeat(80)).unwrap();

        // Show binary representation of 64-bit mask
        writeln!(file, "64-bit Binary: 0b{:064b}", button_mask_64).unwrap();
        writeln!(file, "32-bit Binary: 0b{:032b}", button_mask_32).unwrap();
        writeln!(file, "").unwrap();

        // Analyze each button using 64-bit mask
        let mut any_pressed = false;
        for (button_name, bit_value, bit_pos) in &button_mappings {
            let is_pressed = (button_mask_64 & bit_value) != 0;
            if is_pressed {
                any_pressed = true;
            }
            
            writeln!(file, "{:<12} bit {:2}: {} {} (64-bit mask & 0x{:X} = 0x{:X})",
                button_name,
                bit_pos,
                if is_pressed { "✓" } else { "✗" },
                if is_pressed { "PRESSED  " } else { "not pressed" },
                bit_value,
                button_mask_64 & bit_value
            ).unwrap();
        }

        if !any_pressed {
            writeln!(file, "").unwrap();
            writeln!(file, ">>> NO BUTTONS PRESSED THIS TICK <<<").unwrap();
        } else {
            writeln!(file, "").unwrap();
            let pressed_buttons: Vec<&str> = button_mappings.iter()
                .filter(|(_, bit_value, _)| (button_mask_64 & bit_value) != 0)
                .map(|(name, _, _)| *name)
                .collect();
            writeln!(file, ">>> ACTIVE BUTTONS: {} <<<", pressed_buttons.join(", ")).unwrap();
        }

        // Show detailed bitwise operations for pressed buttons
        let pressed_buttons: Vec<_> = button_mappings.iter()
            .filter(|(_, bit_value, _)| (button_mask_64 & bit_value) != 0)
            .collect();

        if !pressed_buttons.is_empty() {
            writeln!(file, "").unwrap();
            writeln!(file, "Detailed Bitwise Operations (64-bit):").unwrap();
            for (button_name, bit_value, bit_pos) in pressed_buttons {
                writeln!(file, "  {} (bit {}):", button_name, bit_pos).unwrap();
                writeln!(file, "    64-bit mask: 0b{:064b}", button_mask_64).unwrap();
                writeln!(file, "    {} flag:     0b{:064b}", button_name, *bit_value).unwrap();
                writeln!(file, "    AND result:  0b{:064b} = {} ({})",
                    button_mask_64 & bit_value,
                    button_mask_64 & bit_value,
                    if (button_mask_64 & bit_value) != 0 { "true" } else { "false" }
                ).unwrap();
                writeln!(file, "").unwrap();
            }
        }
    }

    writeln!(file, "{}", "=".repeat(100)).unwrap();
    writeln!(file, "SUMMARY").unwrap();
    writeln!(file, "{}", "=".repeat(100)).unwrap();

    // Count button presses across all ticks using 64-bit masks
    let mut button_counts = std::collections::HashMap::new();
    for &index in target_indices {
        let button_mask_64 = find_button_mask_64bit(df, name_to_id, index).unwrap_or(0);
        for (button_name, bit_value, _) in &button_mappings {
            if (button_mask_64 & bit_value) != 0 {
                *button_counts.entry(*button_name).or_insert(0) += 1;
            }
        }
    }

    writeln!(file, "Button press counts across {} ticks (using 64-bit masks):", target_indices.len()).unwrap();
    for (button_name, _, _) in &button_mappings {
        let count = button_counts.get(button_name).unwrap_or(&0);
        writeln!(file, "  {:<12}: {} times", button_name, count).unwrap();
    }

    writeln!(file, "").unwrap();
    writeln!(file, "Analysis complete!").unwrap();

    println!("Detailed button analysis written to: {}", file_path);
}
