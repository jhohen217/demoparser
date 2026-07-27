//! Parser configuration utilities for CS2 demo parsing
//!
//! This module handles the setup and configuration of the CS2 demo parser,
//! including property definitions and parser settings.

use super::button_press::ButtonParser;
use super::team_parser;
use ahash::AHashMap;
use parser::first_pass::parser_settings::{rm_user_friendly_names, ParserInputs};
use parser::second_pass::parser_settings::create_huffman_lookup_table;

/// Create the list of wanted properties for demo parsing
///
/// This function defines all the properties we want to extract from the demo,
/// including player position, weapon data, movement states, and button inputs.
///
/// # Returns
/// * A vector of property names to be extracted during parsing
pub fn create_wanted_properties() -> Vec<String> {
    let mut wanted_props = vec![
        // Basic tick and player info
        "tick".to_string(),
        "steamid".to_string(),
        "entity_id".to_string(),
        // Weapon information
        "weapon_name".to_string(),
        "weapon_itemid".to_string(),          // WeaponID
        "item_def_idx".to_string(),           // Alternative WeaponID
        "m_iItemDefinitionIndex".to_string(), // Another WeaponID option
        // Position and orientation
        "X".to_string(),
        "Y".to_string(),
        "Z".to_string(),
        "pitch".to_string(),
        "yaw".to_string(),
        // Weapon state
        "m_iClip1".to_string(), // Ammo
        "m_bInReload".to_string(),
        "CCSPlayerPawn.m_bIsScoped".to_string(),
        "INSPECT".to_string(),
        // Movement and physics
        "is_airborne".to_string(),
        "velocity".to_string(),
        "velocity_X".to_string(),
        "velocity_Y".to_string(),
        "velocity_Z".to_string(),
        "mouse_dx".to_string(),
        // Player states
        "CCSPlayerPawn.m_bIsWalking".to_string(),
        "CCSPlayerPawn.m_bIsDefusing".to_string(),
        "is_alive".to_string(),
        // Vitals
        "CCSPlayerPawn.m_iHealth".to_string(),
        "CCSPlayerPawn.m_ArmorValue".to_string(),
        // Crouch state (full path required)
        "CCSPlayerPawn.CCSPlayer_MovementServices.m_bDucked".to_string(),
    ];

    // Add button-related properties from our dedicated module
    wanted_props.extend(ButtonParser::get_button_property_names());

    // Add team-related properties from our team parser module
    wanted_props.extend(team_parser::get_team_properties());

    wanted_props
}

/// Create multi-player parser settings for demo parsing
///
/// Sets up parser configuration to extract data for all players in the specified
/// tick range, allowing for efficient single-pass parsing followed by in-memory filtering.
///
/// # Arguments
/// * `tick_start` - Starting tick for parsing
/// * `tick_end` - Ending tick for parsing
/// * `huffman_table` - Reference to the huffman lookup table
/// * `parse_projectiles` - Whether to parse projectile/grenade entities
///
/// # Returns
/// * Configured `ParserInputs` struct ready for multi-player parsing
pub fn create_multi_player_parser_settings<'a>(
    tick_start: i32,
    tick_end: i32,
    huffman_table: &'a Vec<(u8, u8)>,
    parse_projectiles: bool,
) -> ParserInputs<'a> {
    // ParserInputs is a core API and expects raw sendtable property names.
    // Keep the output names raw here because the tick processor's cache already
    // looks up those canonical names.
    let wanted_props = rm_user_friendly_names(&create_wanted_properties())
        .expect("the parser's friendly-name mapping is infallible");
    let tick_range: Vec<i32> = (tick_start..=tick_end).collect();

    ParserInputs {
        wanted_players: vec![], // Empty vector = get all players
        real_name_to_og_name: AHashMap::default(),
        wanted_player_props: wanted_props,
        wanted_events: if parse_projectiles {
            vec![
                "weapon_fire".to_string(),
                "player_hurt".to_string(),
                "player_death".to_string(),
            ]
        } else {
            vec![] // Empty when not parsing grenades to avoid interfering with entity parsing
        },
        wanted_other_props: vec![],
        parse_ents: true,
        wanted_ticks: tick_range,
        parse_projectiles,
        parse_grenades: parse_projectiles, // Must match parse_projectiles for proper parsing
        only_header: false,
        list_props: false,
        only_convars: false,
        huffman_lookup_table: huffman_table,
        fallback_bytes: None,
        wanted_prop_states: AHashMap::default(),
        order_by_steamid: false,
    }
}

/// Initialize the huffman lookup table
///
/// Creates and returns the huffman lookup table required for demo parsing.
///
/// # Returns
/// * The huffman lookup table for efficient parsing
pub fn initialize_huffman_table() -> Vec<(u8, u8)> {
    create_huffman_lookup_table()
}
