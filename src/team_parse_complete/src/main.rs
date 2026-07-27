//! Enhanced team parser for CS2 demo files
//! 
//! This parser extracts complete team information by parsing a single tick,
//! ensuring all players are captured regardless of their activity during the round.

use parser::parse_demo::Parser;
use parser::first_pass::read_bits::DemoParserError;
use parser::first_pass::parser_settings::ParserInputs;
use parser::first_pass::parser_settings::rm_user_friendly_names;
use parser::second_pass::parser_settings::create_huffman_lookup_table;
use std::fs;
use std::io::Write;
use ahash::AHashMap;

#[derive(Debug, Clone)]
struct PlayerTeamInfo {
    steamid: u64,
    nickname: String,
    team: String,
}

/// Create the properties we need for team parsing
fn create_team_properties() -> Vec<String> {
    vec![
        // Basic tick and player info
        "tick".to_string(),
        "player_steamid".to_string(), // This maps to CCSPlayerController.m_steamID
        "entity_id".to_string(),
        
        // Team information (tick-specific) - these are the exact properties that work in Python
        "CCSPlayerController.m_iTeamNum".to_string(),
        "CCSPlayerPawn.m_iTeamNum".to_string(),
        
        // Player name
        "player_name".to_string(), // This maps to CCSPlayerController.m_iszPlayerName
        
        // Additional useful info
        "is_alive".to_string(),
    ]
}

/// Create parser settings for team extraction
fn create_team_parser_settings<'a>(
    target_tick: i32,
    huffman_table: &'a Vec<(u8, u8)>,
) -> Result<ParserInputs<'a>, DemoParserError> {
    let wanted_props = create_team_properties();
    
    // Convert user-friendly names to real property names (like Python binding)
    let real_props = rm_user_friendly_names(&wanted_props)?;
    
    // Create reverse mapping for display purposes (like Python binding)
    let mut real_name_to_og_name = AHashMap::default();
    for (real_name, user_friendly_name) in real_props.iter().zip(&wanted_props) {
        real_name_to_og_name.insert(real_name.clone(), user_friendly_name.clone());
    }

    Ok(ParserInputs {
        wanted_players: vec![], // Empty = all players
        real_name_to_og_name,
        wanted_player_props: real_props, // Use real property names instead of user-friendly ones
        wanted_events: vec![],
        wanted_other_props: vec![],
        parse_ents: true,
        wanted_ticks: vec![target_tick],
        parse_projectiles: false,
        parse_grenades: false,
        only_header: false,
        list_props: false,
        only_convars: false,
        huffman_lookup_table: huffman_table,
        fallback_bytes: None,
        wanted_prop_states: AHashMap::default(),
        order_by_steamid: false, // Match working parser settings
    })
}

/// Helper function to get data length from a VarVec
fn get_data_length(data: &Option<parser::second_pass::variants::VarVec>) -> usize {
    match data {
        Some(parser::second_pass::variants::VarVec::U64(vec)) => vec.len(),
        Some(parser::second_pass::variants::VarVec::I32(vec)) => vec.len(),
        Some(parser::second_pass::variants::VarVec::U32(vec)) => vec.len(),
        Some(parser::second_pass::variants::VarVec::String(vec)) => vec.len(),
        Some(parser::second_pass::variants::VarVec::F32(vec)) => vec.len(),
        Some(parser::second_pass::variants::VarVec::Bool(vec)) => vec.len(),
        Some(parser::second_pass::variants::VarVec::StringVec(vec)) => vec.len(),
        Some(parser::second_pass::variants::VarVec::U64Vec(vec)) => vec.len(),
        Some(parser::second_pass::variants::VarVec::U32Vec(vec)) => vec.len(),
        Some(parser::second_pass::variants::VarVec::XYVec(vec)) => vec.len(),
        Some(parser::second_pass::variants::VarVec::XYZVec(vec)) => vec.len(),
        Some(parser::second_pass::variants::VarVec::Stickers(vec)) => vec.len(),
        Some(parser::second_pass::variants::VarVec::InputHistory(vec)) => vec.len(),
        None => 0,
    }
}

/// Helper function to get U64 value from VarVec at index
fn get_u64_from_varvec(data: &Option<parser::second_pass::variants::VarVec>, index: usize) -> Option<u64> {
    if let Some(parser::second_pass::variants::VarVec::U64(vec)) = data {
        if let Some(Some(value)) = vec.get(index) {
            return Some(*value);
        }
    }
    None
}

/// Helper function to get I32 value from VarVec at index
fn get_i32_from_varvec(data: &Option<parser::second_pass::variants::VarVec>, index: usize) -> Option<i32> {
    if let Some(parser::second_pass::variants::VarVec::I32(vec)) = data {
        if let Some(Some(value)) = vec.get(index) {
            return Some(*value);
        }
    }
    None
}

/// Helper function to get U32 value from VarVec at index
fn get_u32_from_varvec(data: &Option<parser::second_pass::variants::VarVec>, index: usize) -> Option<u32> {
    if let Some(parser::second_pass::variants::VarVec::U32(vec)) = data {
        if let Some(Some(value)) = vec.get(index) {
            return Some(*value);
        }
    }
    None
}

/// Helper function to get String value from VarVec at index
fn get_string_from_varvec(data: &Option<parser::second_pass::variants::VarVec>, index: usize) -> Option<String> {
    if let Some(parser::second_pass::variants::VarVec::String(vec)) = data {
        if let Some(Some(value)) = vec.get(index) {
            return Some(value.clone());
        }
    }
    None
}

/// Extract team information from parsed output
fn extract_team_info(output: &parser::parse_demo::DemoOutput, target_tick: i32, file_handle: &mut std::fs::File) -> Vec<PlayerTeamInfo> {
    let mut players = Vec::new();
    
    // Debug: print available data
    writeln!(file_handle, "=== Debug: Parser Output Info ===").unwrap();
    writeln!(file_handle, "Player metadata count: {}", output.player_md.len()).unwrap();
    writeln!(file_handle, "Df columns count: {}", output.df.len()).unwrap();
    writeln!(file_handle, "Target tick: {}", target_tick).unwrap();
    writeln!(file_handle).unwrap();
    
    // Check what properties we actually got
    writeln!(file_handle, "=== Available Properties ===").unwrap();
    for (prop_id, column) in &output.df {
        let data_len = get_data_length(&column.data);
        let prop_name = output.prop_controller.id_to_name.get(prop_id)
            .map(|s| s.as_str())
            .unwrap_or("Unknown");
        
        // Debug: Check if unknown properties contain steamid-like data
        if prop_name == "Unknown" {
            if let Some(parser::second_pass::variants::VarVec::U64(vec)) = &column.data {
                if let Some(Some(first_val)) = vec.first() {
                    writeln!(file_handle, "Property ID {}: {} (len: {}) - Sample U64: {}", 
                            prop_id, prop_name, data_len, first_val).unwrap();
                } else {
                    writeln!(file_handle, "Property ID {}: {} (len: {})", 
                            prop_id, prop_name, data_len).unwrap();
                }
            } else {
                writeln!(file_handle, "Property ID {}: {} (len: {})", 
                        prop_id, prop_name, data_len).unwrap();
            }
        } else {
            writeln!(file_handle, "Property ID {}: {} (len: {})", 
                    prop_id, prop_name, data_len).unwrap();
        }
    }
    writeln!(file_handle).unwrap();
    
    // PRIORITY: Try to extract tick-specific team data from df first
    writeln!(file_handle, "Attempting to extract tick-specific team data...").unwrap();
    
    // Find property IDs for the data we need
    let mut steamid_prop_id = None;
    let mut team_prop_id = None;
    let mut name_prop_id = None;
    
    for (prop_id, column) in &output.df {
        if let Some(prop_name) = output.prop_controller.id_to_name.get(prop_id) {
            writeln!(file_handle, "Examining property {}: '{}'", prop_id, prop_name).unwrap();
            match prop_name.as_str() {
                "CCSPlayerController.m_steamID" => {
                    steamid_prop_id = Some(*prop_id);
                    writeln!(file_handle, "✓ Found mapped steamid property: {}", prop_name).unwrap();
                },
                "steamid" => {
                    if steamid_prop_id.is_none() { // Use as fallback
                        steamid_prop_id = Some(*prop_id);
                        writeln!(file_handle, "✓ Found explicit steamid property").unwrap();
                    }
                },
                "CCSPlayerController.m_iTeamNum" | "CCSPlayerPawn.m_iTeamNum" => {
                    team_prop_id = Some(*prop_id);
                    writeln!(file_handle, "✓ Found tick-specific team property: {}", prop_name).unwrap();
                },
                "m_iTeamNum" | "team_number" | "team" => {
                    if team_prop_id.is_none() { // Only use as fallback
                        team_prop_id = Some(*prop_id);
                    }
                },
                "CCSPlayerController.m_iszPlayerName" => {
                    name_prop_id = Some(*prop_id);
                    writeln!(file_handle, "✓ Found mapped player name property: {}", prop_name).unwrap();
                },
                "name" => {
                    if name_prop_id.is_none() { // Use as fallback
                        name_prop_id = Some(*prop_id);
                    }
                },
                "m_iszPlayerName" | "player_name" | "m_szPlayerName" => {
                    if name_prop_id.is_none() { // Only use as fallback
                        name_prop_id = Some(*prop_id);
                    }
                },
                _ => {
                    // Check if this "Unknown" property contains steamid-like data
                    writeln!(file_handle, "Checking if '{}' is Unknown and steamid_prop_id.is_none(): {}", prop_name, steamid_prop_id.is_none()).unwrap();
                    if prop_name == "Unknown" && steamid_prop_id.is_none() {
                        writeln!(file_handle, "Investigating Unknown property {} for steamid data", prop_id).unwrap();
                        if let Some(parser::second_pass::variants::VarVec::U64(vec)) = &column.data {
                            writeln!(file_handle, "Property {} has U64 data with {} entries", prop_id, vec.len()).unwrap();
                            if let Some(Some(first_val)) = vec.first() {
                                writeln!(file_handle, "Checking U64 property {} with value: {}", prop_id, first_val).unwrap();
                                // SteamIDs are typically large numbers starting with 765611...
                                if *first_val > 76500000000000000 {
                                    steamid_prop_id = Some(*prop_id);
                                    writeln!(file_handle, "✓ Found steamid data in property ID {} (value: {})", prop_id, first_val).unwrap();
                                } else {
                                    writeln!(file_handle, "  - Value {} too small for steamid", first_val).unwrap();
                                }
                            }
                        } else {
                            writeln!(file_handle, "Property {} does not contain U64 data", prop_id).unwrap();
                        }
                    }
                }
            }
        } else {
            writeln!(file_handle, "Property {} has no name mapping", prop_id).unwrap();
        }
    }
    
    writeln!(file_handle, "Found property IDs - steamid: {:?}, team: {:?}, name: {:?}", 
            steamid_prop_id, team_prop_id, name_prop_id).unwrap();
    
    // If we have the required properties, extract the tick-specific data
    if let (Some(steamid_id), Some(team_id)) = (steamid_prop_id, team_prop_id) {
        let steamid_column = &output.df[&steamid_id];
        let team_column = &output.df[&team_id];
        let name_column = name_prop_id.and_then(|id| output.df.get(&id));
        
        // Find the data length (should be consistent across columns)
        let steamid_len = get_data_length(&steamid_column.data);
        let team_len = get_data_length(&team_column.data);
        let data_len = steamid_len.min(team_len);
        
        writeln!(file_handle, "Processing {} data points (steamid: {}, team: {})", 
                data_len, steamid_len, team_len).unwrap();
        
        // Extract data for each player at the target tick
        let mut seen_steamids = std::collections::HashSet::new();
        
        for i in 0..data_len {
            // Try to extract steamid
            if let Some(steamid) = get_u64_from_varvec(&steamid_column.data, i) {
                if seen_steamids.contains(&steamid) {
                    continue; // Skip duplicate players
                }
                seen_steamids.insert(steamid);
                
                // Try to extract team number (try both i32 and u32)
                let team_name = if let Some(team_num) = get_i32_from_varvec(&team_column.data, i) {
                    match team_num {
                        2 => "T".to_string(),
                        3 => "CT".to_string(),
                        _ => format!("Team{}", team_num),
                    }
                } else if let Some(team_num) = get_u32_from_varvec(&team_column.data, i) {
                    match team_num {
                        2 => "T".to_string(),
                        3 => "CT".to_string(),
                        _ => format!("Team{}", team_num),
                    }
                } else {
                    "Unknown".to_string()
                };
                
                // Try to extract player name (fallback to metadata if not available in tick data)
                let nickname = if let Some(name_col) = name_column {
                    get_string_from_varvec(&name_col.data, i)
                        .unwrap_or_else(|| format!("Player_{}", steamid))
                } else {
                    // Fallback to player metadata for name
                    output.player_md.iter()
                        .find(|md| md.steamid == Some(steamid))
                        .and_then(|md| md.name.clone())
                        .unwrap_or_else(|| format!("Player_{}", steamid))
                };
                
                players.push(PlayerTeamInfo {
                    steamid,
                    nickname,
                    team: team_name,
                });
            }
        }
        
        if !players.is_empty() {
            writeln!(file_handle, "Successfully extracted {} players from tick-specific data", players.len()).unwrap();
            return players;
        }
    }
    
    // Fallback: Try to extract team info from player metadata (static data)
    writeln!(file_handle, "Falling back to player metadata (static team assignments)...").unwrap();
    for player_md in &output.player_md {
        if let (Some(steamid), Some(team_number)) = (player_md.steamid, player_md.team_number) {
            let team_name = match team_number {
                2 => "T".to_string(),
                3 => "CT".to_string(),
                _ => format!("Team{}", team_number),
            };
            
            let nickname = player_md.name.clone().unwrap_or_else(|| format!("Player_{}", steamid));
            
            players.push(PlayerTeamInfo {
                steamid,
                nickname,
                team: team_name,
            });
        }
    }
    
    if !players.is_empty() {
        writeln!(file_handle, "Warning: Using static team assignments from player metadata - teams may not reflect changes during the match").unwrap();
    }
    
    players
}

/// Parse and display team information for a specific tick
fn parse_tick_teams(tick: i32, demo_path: &str, file: &[u8], huffman_lookup_table: &Vec<(u8, u8)>, file_handle: &mut std::fs::File) -> Result<Vec<PlayerTeamInfo>, DemoParserError> {
    writeln!(file_handle, "\n=== Parsing Tick: {} ===", tick).unwrap();
    
    let parser_settings = create_team_parser_settings(tick, huffman_lookup_table)?;
    
    let mut parser = Parser::new(
        parser_settings,
        parser::parse_demo::ParsingMode::Normal,
    );
    
    // Parse the demo
    let output = parser.parse_demo(file)?;
    
    // Extract team information
    let players = extract_team_info(&output, tick, file_handle);
    
    // Output the results
    writeln!(file_handle, "=== Team Information (Tick: {}) ===", tick).unwrap();
    
    if players.is_empty() {
        writeln!(file_handle, "No players found! This might indicate:").unwrap();
        writeln!(file_handle, "1. The tick {} doesn't have player data", tick).unwrap();
        writeln!(file_handle, "2. Players haven't spawned yet at this tick").unwrap();
        writeln!(file_handle, "3. The demo format doesn't include the expected properties").unwrap();
    } else {
        // Sort players by team for better readability
        let mut ct_players = Vec::new();
        let mut t_players = Vec::new();
        let mut other_players = Vec::new();
        
        for player in &players {
            match player.team.as_str() {
                "CT" => ct_players.push(player),
                "T" => t_players.push(player),
                _ => other_players.push(player),
            }
        }
        
        writeln!(file_handle, "Counter-Terrorist Team:").unwrap();
        for player in &ct_players {
            writeln!(file_handle, "  SteamID: {} | Nickname: {} | Team: {}", 
                    player.steamid, player.nickname, player.team).unwrap();
        }
        
        writeln!(file_handle).unwrap();
        writeln!(file_handle, "Terrorist Team:").unwrap();
        for player in &t_players {
            writeln!(file_handle, "  SteamID: {} | Nickname: {} | Team: {}", 
                    player.steamid, player.nickname, player.team).unwrap();
        }
        
        if !other_players.is_empty() {
            writeln!(file_handle).unwrap();
            writeln!(file_handle, "Other/Spectators:").unwrap();
            for player in &other_players {
                writeln!(file_handle, "  SteamID: {} | Nickname: {} | Team: {}", 
                        player.steamid, player.nickname, player.team).unwrap();
            }
        }
        
        writeln!(file_handle).unwrap();
        writeln!(file_handle, "Total players found: {}", ct_players.len() + t_players.len() + other_players.len()).unwrap();
    }
    
    Ok(players)
}

/// Compare team compositions between two ticks
fn compare_teams(tick1: i32, players1: &[PlayerTeamInfo], tick2: i32, players2: &[PlayerTeamInfo], file_handle: &mut std::fs::File) {
    writeln!(file_handle, "\n=== TEAM COMPARISON ===").unwrap();
    writeln!(file_handle, "Comparing teams between tick {} and tick {}", tick1, tick2).unwrap();
    writeln!(file_handle).unwrap();
    
    // Create maps for easier comparison
    let mut tick1_teams: std::collections::HashMap<u64, String> = std::collections::HashMap::new();
    let mut tick2_teams: std::collections::HashMap<u64, String> = std::collections::HashMap::new();
    
    for player in players1 {
        tick1_teams.insert(player.steamid, player.team.clone());
    }
    
    for player in players2 {
        tick2_teams.insert(player.steamid, player.team.clone());
    }
    
    // Find team changes
    let mut team_changes = Vec::new();
    let mut same_teams = Vec::new();
    
    for player in players1 {
        if let Some(new_team) = tick2_teams.get(&player.steamid) {
            if &player.team != new_team {
                team_changes.push((player.clone(), new_team.clone()));
            } else {
                same_teams.push(player.clone());
            }
        }
    }
    
    if team_changes.is_empty() {
        writeln!(file_handle, "✅ NO TEAM CHANGES DETECTED").unwrap();
        writeln!(file_handle, "All {} players remained on the same teams between ticks {} and {}", 
                same_teams.len(), tick1, tick2).unwrap();
    } else {
        writeln!(file_handle, "🔄 TEAM CHANGES DETECTED!").unwrap();
        writeln!(file_handle, "The following players changed teams:").unwrap();
        for (player, new_team) in &team_changes {
            writeln!(file_handle, "  {} (SteamID: {}) changed from {} to {}", 
                    player.nickname, player.steamid, player.team, new_team).unwrap();
        }
        writeln!(file_handle).unwrap();
        writeln!(file_handle, "Players who stayed on the same team: {}", same_teams.len()).unwrap();
        writeln!(file_handle, "Players who changed teams: {}", team_changes.len()).unwrap();
    }
    
    writeln!(file_handle).unwrap();
}

fn main() -> Result<(), DemoParserError> {
    let mut file_handle = fs::File::create("c:/demoparser/src/team_parse_complete/team_output.txt").unwrap();
    
    // Load the demo file
    let demo_path = "D:/test4/1-1b284e17-e8de-4644-bf3d-19c705f5a08b.dem";
    let file = fs::read(demo_path).unwrap();
    let huffman_lookup_table = create_huffman_lookup_table();
    
    // Test two different ticks to check for team changes
    let tick1 = 14268;  // First half
    let tick2 = 112760; // Second half
    
    writeln!(file_handle, "=== Enhanced Team Parser - Multi-Tick Comparison ===").unwrap();
    writeln!(file_handle, "Demo: {}", demo_path).unwrap();
    writeln!(file_handle, "Testing team changes between tick {} (first half) and tick {} (second half)", tick1, tick2).unwrap();
    writeln!(file_handle).unwrap();
    
    // Parse first tick
    let players1 = parse_tick_teams(tick1, demo_path, &file, &huffman_lookup_table, &mut file_handle)?;
    
    // Parse second tick
    let players2 = parse_tick_teams(tick2, demo_path, &file, &huffman_lookup_table, &mut file_handle)?;
    
    // Compare the results
    compare_teams(tick1, &players1, tick2, &players2, &mut file_handle);
    
    Ok(())
}
