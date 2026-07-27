use parser::parse_demo::Parser;
use parser::first_pass::read_bits::DemoParserError;
use parser::first_pass::parser_settings::ParserInputs;
use parser::second_pass::parser_settings::create_huffman_lookup_table;
use std::fs;
use std::io::Write;
use ahash::AHashMap;
use parser::second_pass::variants::Variant;

#[derive(Debug)]
struct Kill {
    tick: i32,
    victim_name: String,
    victim_steamid: u64,
    attacker_name: String,
    attacker_steamid: u64,
}

#[derive(Debug)]
struct TeamChange {
    tick: i32,
    user_steamid: u64,
    team_number: i32,
}

#[derive(Debug)]
enum GameEventEnum {
    Kill(Kill),
    TeamChange(TeamChange),
}

// We need a different approach to get the game_start_offset
// In Python, this is done using parser.parse_event("round_start", other=["game_time"])
// which explicitly requests the game_time field
fn get_game_start_offset(output: &parser::parse_demo::DemoOutput, file_handle: &mut std::fs::File) -> f32 {
    // Find any round_start events and check for the "game_time" field in each
    let mut found_round_start = false;
    let mut round_start_count = 0;
    let mut other_fields = Vec::new();
    
    for event in &output.game_events {
        if event.name == "round_start" {
            found_round_start = true;
            round_start_count += 1;
            
            // Debug: Print all fields in the round_start event
            writeln!(file_handle, "DEBUG: Found round_start event with fields:").unwrap();
            for field in &event.fields {
                writeln!(file_handle, "  Field: {}, Type: {:?}", field.name, field.data).unwrap();
                
                // Collect field names for debug purposes
                if !other_fields.contains(&field.name) {
                    other_fields.push(field.name.clone());
                }
                
                // Look for the game_time field
                if field.name == "game_time" {
                    if let Some(Variant::F32(time)) = &field.data {
                        writeln!(file_handle, "  Found game_time: {}", time).unwrap();
                        return *time; // Return the time value
                    }
                }
            }
        }
    }
    
    // Debug: Print summary info
    if !found_round_start {
        writeln!(file_handle, "DEBUG: No round_start events found").unwrap();
    } else {
        writeln!(file_handle, "DEBUG: Found {} round_start events but no game_time field", round_start_count).unwrap();
        writeln!(file_handle, "DEBUG: Available fields: {:?}", other_fields).unwrap();
    }
    
    // Instead, we need to properly calculate this value from tick and other data
    // For now, check the global convars for a map start time
    for (name, value) in &output.convars {
        if name == "game_start" || name == "game_time" {
            if let Ok(time) = value.parse::<f32>() {
                writeln!(file_handle, "DEBUG: Found game_start/game_time convar: {}", time).unwrap();
                return time;
            }
        }
    }
    
    // We need to calculate this from tick information
    // For now, returning 0.0 as default
    writeln!(file_handle, "DEBUG: Could not find or calculate game_start_offset, using default 0.0").unwrap();
    0.0
}

fn main() -> Result<(), DemoParserError> {
    let mut file_handle = fs::File::create("c:/demoparser/src/team_parse/rust_output.txt").unwrap();
    let file = fs::read("D:/test4/1-1b284e17-e8de-4644-bf3d-19c705f5a08b.dem").unwrap();
    let huffman_lookup_table = create_huffman_lookup_table();

    let mut parser = Parser::new(
        ParserInputs {
            real_name_to_og_name: AHashMap::new(),
            wanted_players: vec![],
            wanted_player_props: vec![],
            // Request "game_time" specifically as an other prop to match Python's behavior
            wanted_other_props: vec!["game_time".to_string()],
            wanted_prop_states: AHashMap::new(),
            wanted_ticks: vec![],
            wanted_events: vec!["player_death".to_string(), "player_team".to_string(), "round_start".to_string()],
            parse_ents: true,
            parse_projectiles: false,
            parse_grenades: false,
            only_header: false,
            only_convars: false,
            huffman_lookup_table: &huffman_lookup_table,
            order_by_steamid: false,
            list_props: false,
            fallback_bytes: None,
        },
        parser::parse_demo::ParsingMode::Normal,
    );

    // Parse the demo first
    let output = parser.parse_demo(&file)?;
    
    // Get the GameStartOffset value with debug info
    let game_start_offset = get_game_start_offset(&output, &mut file_handle);
    
    // Write the GameStartOffset at the beginning of the output (again, for clarity)
    writeln!(file_handle, "GameStartOffset: {:.4}", game_start_offset).unwrap();
    writeln!(file_handle).unwrap(); // Add a blank line for readability

    let mut steamid_to_team: AHashMap<u64, String> = AHashMap::new();

    for player in &output.player_md {
        if let (Some(steamid), Some(team_number)) = (player.steamid, player.team_number) {
            let team_name = if team_number == 2 { "T" } else { "CT" }.to_string();
            steamid_to_team.insert(steamid, team_name);
        }
    }

    let mut game_events: Vec<GameEventEnum> = vec![];

    for event in output.game_events {
        if event.name == "player_death" {
            let mut tick = None;
            let mut victim_name = None;
            let mut victim_steamid = None;
            let mut attacker_name = None;
            let mut attacker_steamid = None;

            for field in &event.fields {
                match field.name.as_str() {
                    "tick" => tick = field.data.clone(),
                    "user_name" => victim_name = field.data.clone(),
                    "user_steamid" => {
                        if let Some(parser::second_pass::variants::Variant::String(s)) = &field.data {
                            if let Ok(id) = s.parse::<u64>() {
                                victim_steamid = Some(id);
                            }
                        }
                    }
                    "attacker_name" => attacker_name = field.data.clone(),
                    "attacker_steamid" => {
                        if let Some(parser::second_pass::variants::Variant::String(s)) = &field.data {
                            if let Ok(id) = s.parse::<u64>() {
                                attacker_steamid = Some(id);
                            }
                        }
                    }
                    _ => {}
                }
            }

            if let (Some(parser::second_pass::variants::Variant::I32(t)), Some(parser::second_pass::variants::Variant::String(v_name)), Some(v_sid), Some(parser::second_pass::variants::Variant::String(a_name)), Some(a_sid)) = (tick, victim_name, victim_steamid, attacker_name, attacker_steamid) {
                if v_sid != a_sid {
                    game_events.push(GameEventEnum::Kill(Kill {
                        tick: t,
                        victim_name: v_name,
                        victim_steamid: v_sid,
                        attacker_name: a_name,
                        attacker_steamid: a_sid,
                    }));
                }
            }
        } else if event.name == "player_team" {
            let mut tick = None;
            let mut user_steamid = None;
            let mut team_number = None;

            for field in &event.fields {
                match field.name.as_str() {
                    "tick" => tick = field.data.clone(),
                    "user_steamid" => {
                        if let Some(parser::second_pass::variants::Variant::String(s)) = &field.data {
                            if let Ok(id) = s.parse::<u64>() {
                                user_steamid = Some(id);
                            }
                        }
                    }
                    "team" => {
                        if let Some(parser::second_pass::variants::Variant::I32(t)) = &field.data {
                            team_number = Some(*t);
                        }
                    }
                    _ => {}
                }
            }
            if let (Some(parser::second_pass::variants::Variant::I32(t)), Some(sid), Some(team)) = (tick, user_steamid, team_number) {
                game_events.push(GameEventEnum::TeamChange(TeamChange {
                    tick: t,
                    user_steamid: sid,
                    team_number: team,
                }));
            }
        }
    }

    game_events.sort_by_key(|e| match e {
        GameEventEnum::Kill(k) => k.tick,
        GameEventEnum::TeamChange(tc) => tc.tick,
    });

    for event in game_events {
        match event {
            GameEventEnum::Kill(kill) => {
                let victim_team = steamid_to_team.get(&kill.victim_steamid).cloned();
                let attacker_team = steamid_to_team.get(&kill.attacker_steamid).cloned();

                if let (Some(v_team), Some(a_team)) = (victim_team, attacker_team) {
                    writeln!(
                        file_handle,
                        "Tick {}: ({}){} killed ({}){}",
                        kill.tick, a_team, kill.attacker_name, v_team, kill.victim_name
                    ).unwrap();
                }
            }
            GameEventEnum::TeamChange(tc) => {
                let team_name = if tc.team_number == 2 { "T" } else { "CT" }.to_string();
                steamid_to_team.insert(tc.user_steamid, team_name);
            }
        }
    }

    Ok(())
}
