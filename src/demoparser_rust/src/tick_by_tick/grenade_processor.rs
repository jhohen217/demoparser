//! Grenade and weapon fire processing for CS2 demo parsing
//!
//! This module handles the processing of weapon fire events, utility thrown data,
//! and grenade trajectories from parsed demo data.

use super::data_extraction::{
    get_f32_value as get_f32, get_i32_value as get_i32, get_string_value as get_str,
};
use ahash::AHashMap;
use anyhow::Result;
use parser::first_pass::prop_controller::*;
use parser::parse_demo::DemoOutput;
use parser::second_pass::variants::{PropColumn, VarVec};

/// Represents a weapon fire event with hit detection
/// Supports multiple victims per event (e.g., grenade explosions)
#[derive(Debug, Clone)]
pub struct WeaponFireEvent {
    pub tick: i32,
    pub weapon: String,
    pub attacker_steamid: u64,
    pub hit_players: Vec<String>,
    pub victim_steamids: Vec<u64>,
    pub damages: Vec<i32>,
    pub kill_flags: Vec<bool>,
    pub impact_tick: Option<i32>,
}

/// Represents a utility grenade that was thrown
#[derive(Debug, Clone)]
pub struct UtilityThrown {
    pub tick_throw: i32,
    pub tick_land: i32,
    pub weapon: String,
    pub entity_id: i32,
    pub util_pos_x: f32,
    pub util_pos_y: f32,
    pub util_pos_z: f32,
    pub thrower_steamid: u64,
}

/// Represents a complete grenade trajectory
#[derive(Debug, Clone)]
pub struct GrenadeTrajectory {
    pub steamid: u64,
    pub grenade_type: String,
    pub entity_id: i32,
    pub trajectory_points: Vec<GrenadeTrajectoryPoint>,
}

/// A single point in a grenade's trajectory
#[derive(Debug, Clone)]
pub struct GrenadeTrajectoryPoint {
    pub tick: i32,
    pub pos_x: f32,
    pub pos_y: f32,
    pub pos_z: f32,
}

/// Compiled statistics from weapon fire and grenade usage
#[derive(Debug, Clone)]
pub struct GrenadeStats {
    pub hits: u32,
    pub misses: u32,
    pub hit_rate: f32,
    pub util_thrown: Vec<String>,
    pub util_thrown_ticks: Vec<i32>,
    pub util_land_ticks: Vec<i32>,
    pub weapons_damaged: Vec<String>,
    pub weapons_damaged_num_hits: Vec<u32>,
}

impl Default for GrenadeStats {
    fn default() -> Self {
        Self {
            hits: 0,
            misses: 0,
            hit_rate: 0.0,
            util_thrown: Vec::new(),
            util_thrown_ticks: Vec::new(),
            util_land_ticks: Vec::new(),
            weapons_damaged: Vec::new(),
            weapons_damaged_num_hits: Vec::new(),
        }
    }
}

type HurtByTick = AHashMap<i32, Vec<(usize, String, u64, i32)>>;
type DeathByTick = AHashMap<i32, Vec<u64>>;

fn event_string<'a>(event: &'a parser::second_pass::game_events::GameEvent, name: &str) -> Option<&'a str> {
    event
        .fields
        .iter()
        .find(|f| f.name == name)
        .and_then(|f| f.data.as_ref())
        .and_then(|d| {
            if let parser::second_pass::variants::Variant::String(s) = d {
                Some(s.as_str())
            } else {
                None
            }
        })
}

fn event_steamid(event: &parser::second_pass::game_events::GameEvent, name: &str) -> u64 {
    event_string(event, name)
        .and_then(|s| s.parse::<u64>().ok())
        .unwrap_or(0)
}

fn event_damage(event: &parser::second_pass::game_events::GameEvent) -> i32 {
    event
        .fields
        .iter()
        .find(|f| f.name == "dmg_health")
        .and_then(|f| f.data.as_ref())
        .and_then(|d| match d {
            parser::second_pass::variants::Variant::I32(i) => Some(*i),
            parser::second_pass::variants::Variant::U32(u) => Some(*u as i32),
            _ => None,
        })
        .unwrap_or(0)
}

fn correlate_weapon_fires(
    target_steamid: u64,
    weapon_fires: &[(i32, String)],
    tick_start: Option<i32>,
    tick_end: Option<i32>,
    player_hurt_by_tick: Option<&HurtByTick>,
    player_death_by_tick: Option<&DeathByTick>,
) -> Vec<WeaponFireEvent> {
    let mut weapon_fire_events = Vec::new();
    let mut used_hurt_events: std::collections::HashSet<(i32, usize)> =
        std::collections::HashSet::new();

    for (tick_ref, weapon) in weapon_fires {
        let tick = *tick_ref;
        if let (Some(start), Some(end)) = (tick_start, tick_end) {
            if tick < start || tick > end {
                continue;
            }
        }

        let is_grenade = weapon.contains("grenade")
            || weapon.contains("molotov")
            || weapon.contains("incgrenade")
            || weapon.contains("flashbang")
            || weapon.contains("decoy")
            || weapon.contains("smokegrenade");
        let max_offset = if is_grenade { 200 } else { 3 };

        #[derive(Debug)]
        struct VictimInfo {
            hit_player: String,
            victim_steamid: u64,
            damage: i32,
            is_kill: bool,
            check_tick: i32,
            index: usize,
        }
        let mut victims: Vec<VictimInfo> = Vec::new();

        if let Some(hurt_map) = player_hurt_by_tick {
            for offset in 0..max_offset {
                let check_tick = tick + offset;
                if let Some(hurt_events) = hurt_map.get(&check_tick) {
                    for &(index, ref victim_name, victim_sid, damage) in hurt_events {
                        if used_hurt_events.contains(&(check_tick, index)) {
                            continue;
                        }
                        let is_kill = player_death_by_tick
                            .and_then(|deaths| deaths.get(&check_tick))
                            .map(|deaths| deaths.contains(&victim_sid))
                            .unwrap_or(false);

                        victims.push(VictimInfo {
                            hit_player: victim_name.clone(),
                            victim_steamid: victim_sid,
                            damage,
                            is_kill,
                            check_tick,
                            index,
                        });
                    }
                }
            }
        }

        if !victims.is_empty() {
            victims.sort_by(|a, b| match (b.is_kill, a.is_kill) {
                (true, false) => std::cmp::Ordering::Greater,
                (false, true) => std::cmp::Ordering::Less,
                _ => b.damage.cmp(&a.damage),
            });

            for victim in &victims {
                used_hurt_events.insert((victim.check_tick, victim.index));
            }

            let impact_tick = Some(victims[0].check_tick);
            weapon_fire_events.push(WeaponFireEvent {
                tick,
                weapon: weapon.clone(),
                attacker_steamid: target_steamid,
                hit_players: victims.iter().map(|v| v.hit_player.clone()).collect(),
                victim_steamids: victims.iter().map(|v| v.victim_steamid).collect(),
                damages: victims.iter().map(|v| v.damage).collect(),
                kill_flags: victims.iter().map(|v| v.is_kill).collect(),
                impact_tick,
            });
        } else {
            weapon_fire_events.push(WeaponFireEvent {
                tick,
                weapon: weapon.clone(),
                attacker_steamid: target_steamid,
                hit_players: Vec::new(),
                victim_steamids: Vec::new(),
                damages: Vec::new(),
                kill_flags: Vec::new(),
                impact_tick: None,
            });
        }
    }

    weapon_fire_events
}

/// Pre-indexed per-player view of `event_output.game_events` and projectile dataframe rows
/// so generating S2R files for dozens of collections/rounds avoids repeated full-match scans.
pub struct EventAuthorityIndex {
    player_hurt_by_attacker: AHashMap<u64, HurtByTick>,
    player_death_by_attacker: AHashMap<u64, DeathByTick>,
    weapon_fires_by_attacker: AHashMap<u64, Vec<(i32, String)>>,
    projectiles_by_thrower: AHashMap<u64, Vec<(i32, i32, String, f32, f32, f32)>>,
}

impl EventAuthorityIndex {
    pub fn from_output(output: &DemoOutput) -> Self {
        let mut player_hurt_by_attacker: AHashMap<u64, HurtByTick> = AHashMap::default();
        let mut player_death_by_attacker: AHashMap<u64, DeathByTick> = AHashMap::default();
        let mut weapon_fires_by_attacker: AHashMap<u64, Vec<(i32, String)>> = AHashMap::default();

        for event in &output.game_events {
            match event.name.as_str() {
                "player_hurt" => {
                    let attacker_steamid = event_steamid(event, "attacker_steamid");
                    let victim_name = event_string(event, "user_name")
                        .unwrap_or("Unknown")
                        .to_string();
                    let victim_steamid = event_steamid(event, "user_steamid");
                    let damage = event_damage(event);
                    let entries = player_hurt_by_attacker
                        .entry(attacker_steamid)
                        .or_default()
                        .entry(event.tick)
                        .or_default();
                    let index = entries.len();
                    entries.push((index, victim_name, victim_steamid, damage));
                }
                "player_death" => {
                    let attacker_steamid = event_steamid(event, "attacker_steamid");
                    let victim_steamid = event_steamid(event, "user_steamid");
                    player_death_by_attacker
                        .entry(attacker_steamid)
                        .or_default()
                        .entry(event.tick)
                        .or_default()
                        .push(victim_steamid);
                }
                "weapon_fire" => {
                    let user_steamid = event_steamid(event, "user_steamid");
                    let weapon = event_string(event, "weapon")
                        .unwrap_or("unknown")
                        .to_string();
                    weapon_fires_by_attacker
                        .entry(user_steamid)
                        .or_default()
                        .push((event.tick, weapon));
                }
                _ => {}
            }
        }

        let mut projectiles_by_thrower: AHashMap<u64, Vec<(i32, i32, String, f32, f32, f32)>> =
            AHashMap::default();
        if let Some(data_len) = output.df.get(&TICK_ID).map(PropColumn::len) {
            for i in 0..data_len {
                let Some(grenade_type) = get_string_value(&output.df, &GRENADE_TYPE_ID, i) else {
                    continue;
                };
                if !grenade_type.contains("Projectile") {
                    continue;
                }
                let Some(entity_id) = get_i32_value(&output.df, &ENTITY_ID_ID, i) else {
                    continue;
                };
                let Some(tick) = get_i32_value(&output.df, &TICK_ID, i) else {
                    continue;
                };
                let steamid = get_u64_value(&output.df, &STEAMID_ID, i).unwrap_or(0);
                let x = get_f32_value(&output.df, &GRENADE_X, i).unwrap_or(0.0);
                let y = get_f32_value(&output.df, &GRENADE_Y, i).unwrap_or(0.0);
                let z = get_f32_value(&output.df, &GRENADE_Z, i).unwrap_or(0.0);
                projectiles_by_thrower
                    .entry(steamid)
                    .or_default()
                    .push((tick, entity_id, grenade_type, x, y, z));
            }
        }

        Self {
            player_hurt_by_attacker,
            player_death_by_attacker,
            weapon_fires_by_attacker,
            projectiles_by_thrower,
        }
    }

    pub fn weapon_fire_events(
        &self,
        target_steamid: u64,
        tick_start: u32,
        tick_end: u32,
    ) -> Vec<WeaponFireEvent> {
        let Some(fires) = self.weapon_fires_by_attacker.get(&target_steamid) else {
            return Vec::new();
        };
        correlate_weapon_fires(
            target_steamid,
            fires,
            Some(tick_start as i32),
            Some(tick_end as i32),
            self.player_hurt_by_attacker.get(&target_steamid),
            self.player_death_by_attacker.get(&target_steamid),
        )
    }

    pub fn utility_thrown(
        &self,
        target_steamid: u64,
        tick_start: u32,
        tick_end: u32,
    ) -> Vec<UtilityThrown> {
        let Some(rows) = self.projectiles_by_thrower.get(&target_steamid) else {
            return Vec::new();
        };
        let mut projectiles_by_entity: AHashMap<i32, Vec<(i32, &str, u64, f32, f32, f32)>> =
            AHashMap::default();
        for (tick, entity_id, grenade_type, x, y, z) in rows {
            if *tick >= tick_start as i32 && *tick <= tick_end as i32 {
                projectiles_by_entity
                    .entry(*entity_id)
                    .or_default()
                    .push((*tick, grenade_type.as_str(), target_steamid, *x, *y, *z));
            }
        }

        let mut utilities = Vec::with_capacity(projectiles_by_entity.len());
        for (entity_id, trajectory) in projectiles_by_entity {
            if let (Some(first), Some(last)) = (trajectory.first(), trajectory.last()) {
                utilities.push(UtilityThrown {
                    tick_throw: first.0,
                    tick_land: last.0,
                    weapon: first.1.to_string(),
                    entity_id,
                    util_pos_x: last.3,
                    util_pos_y: last.4,
                    util_pos_z: last.5,
                    thrower_steamid: first.2,
                });
            }
        }
        utilities.sort_by_key(|u| u.tick_throw);
        utilities
    }
}

/// Process weapon fire events with hit detection and kill correlation
/// Supports multiple victims per event (e.g., grenade explosions)
pub fn process_weapon_fire_events(
    output: &DemoOutput,
    target_steamid: u64,
    tick_start: u32,
    tick_end: u32,
) -> Result<Vec<WeaponFireEvent>> {
    // Collect player_hurt, player_death, and target weapon_fire events in a single pass
    let mut player_hurt_by_tick: HurtByTick = AHashMap::default();
    let mut player_death_by_tick: DeathByTick = AHashMap::default();
    let mut weapon_fires: Vec<(i32, String)> = Vec::new();

    for event in &output.game_events {
        match event.name.as_str() {
            "player_hurt" => {
                if event_steamid(event, "attacker_steamid") == target_steamid {
                    let victim_name = event_string(event, "user_name")
                        .unwrap_or("Unknown")
                        .to_string();
                    let victim_steamid = event_steamid(event, "user_steamid");
                    let damage = event_damage(event);
                    let entries = player_hurt_by_tick.entry(event.tick).or_insert_with(Vec::new);
                    let index = entries.len();
                    entries.push((index, victim_name, victim_steamid, damage));
                }
            }
            "player_death" => {
                if event_steamid(event, "attacker_steamid") == target_steamid {
                    let victim_steamid = event_steamid(event, "user_steamid");
                    player_death_by_tick
                        .entry(event.tick)
                        .or_insert_with(Vec::new)
                        .push(victim_steamid);
                }
            }
            "weapon_fire" => {
                let tick = event.tick;
                if tick < tick_start as i32 || tick > tick_end as i32 {
                    continue;
                }
                if event_steamid(event, "user_steamid") != target_steamid {
                    continue;
                }
                let weapon = event_string(event, "weapon")
                    .unwrap_or("unknown")
                    .to_string();
                weapon_fires.push((tick, weapon));
            }
            _ => {}
        }
    }

    Ok(correlate_weapon_fires(
        target_steamid,
        &weapon_fires,
        None,
        None,
        Some(&player_hurt_by_tick),
        Some(&player_death_by_tick),
    ))
}

/// Process utility grenades thrown by a specific player
pub fn process_utility_thrown(
    output: &DemoOutput,
    target_steamid: u64,
    tick_start: u32,
    tick_end: u32,
) -> Result<Vec<UtilityThrown>> {
    let mut utilities = Vec::new();

    // Extract projectile data from the demo output
    let data_len = if let Some(tick_data) = output.df.get(&TICK_ID) {
        tick_data.len()
    } else {
        return Ok(utilities);
    };

    // Collect all projectile data points
    let mut projectile_data: Vec<(i32, i32, String, u64, f32, f32, f32)> = Vec::new();

    for i in 0..data_len {
        if let Some(grenade_type) = get_string_value(&output.df, &GRENADE_TYPE_ID, i) {
            if !grenade_type.contains("Projectile") {
                continue;
            }

            if let Some(entity_id) = get_i32_value(&output.df, &ENTITY_ID_ID, i) {
                if let Some(tick) = get_i32_value(&output.df, &TICK_ID, i) {
                    if tick >= tick_start as i32 && tick <= tick_end as i32 {
                        let steamid = get_u64_value(&output.df, &STEAMID_ID, i).unwrap_or(0);

                        // Filter by target steamid
                        if steamid != target_steamid {
                            continue;
                        }

                        let x = get_f32_value(&output.df, &GRENADE_X, i).unwrap_or(0.0);
                        let y = get_f32_value(&output.df, &GRENADE_Y, i).unwrap_or(0.0);
                        let z = get_f32_value(&output.df, &GRENADE_Z, i).unwrap_or(0.0);

                        projectile_data.push((
                            tick,
                            entity_id,
                            grenade_type.clone(),
                            steamid,
                            x,
                            y,
                            z,
                        ));
                    }
                }
            }
        }
    }

    // Group by entity_id to track individual grenades
    let mut projectiles_by_entity: AHashMap<i32, Vec<(i32, String, u64, f32, f32, f32)>> =
        AHashMap::default();
    for (tick, entity_id, grenade_type, steamid, x, y, z) in projectile_data {
        projectiles_by_entity
            .entry(entity_id)
            .or_insert_with(Vec::new)
            .push((tick, grenade_type, steamid, x, y, z));
    }

    // Process each grenade to determine throw and land ticks
    for (entity_id, trajectory) in projectiles_by_entity.iter() {
        if let (Some(first), Some(last)) = (trajectory.first(), trajectory.last()) {
            let tick_throw = first.0;
            let tick_land = last.0;
            let weapon = first.1.clone();
            let thrower_steamid = first.2;
            let util_pos_x = last.3;
            let util_pos_y = last.4;
            let util_pos_z = last.5;

            utilities.push(UtilityThrown {
                tick_throw,
                tick_land,
                weapon,
                entity_id: *entity_id,
                util_pos_x,
                util_pos_y,
                util_pos_z,
                thrower_steamid,
            });
        }
    }

    // Sort utilities by tick_throw in ascending order
    utilities.sort_by_key(|u| u.tick_throw);

    Ok(utilities)
}

/// Process grenade trajectories for specified players
pub fn process_grenade_trajectories(
    output: &DemoOutput,
    filter_steamids: &[u64],
    tick_start: u32,
    tick_end: u32,
) -> Result<Vec<GrenadeTrajectory>> {
    if output.utility.captured {
        return Ok(super::utility::trajectories(&output.utility, filter_steamids, tick_start, tick_end));
    }
    let mut trajectories = Vec::new();

    // Extract projectile data from the demo output
    let data_len = if let Some(tick_data) = output.df.get(&TICK_ID) {
        tick_data.len()
    } else {
        return Ok(trajectories);
    };

    // Collect all projectile data points
    let mut projectile_data: Vec<(i32, i32, String, u64, f32, f32, f32)> = Vec::new();

    for i in 0..data_len {
        if let Some(grenade_type) = get_string_value(&output.df, &GRENADE_TYPE_ID, i) {
            if !grenade_type.contains("Projectile") {
                continue;
            }

            if let Some(entity_id) = get_i32_value(&output.df, &ENTITY_ID_ID, i) {
                if let Some(tick) = get_i32_value(&output.df, &TICK_ID, i) {
                    if tick >= tick_start as i32 && tick <= tick_end as i32 {
                        let steamid = get_u64_value(&output.df, &STEAMID_ID, i).unwrap_or(0);

                        // Filter by steamids
                        if !filter_steamids.contains(&steamid) {
                            continue;
                        }

                        let x = get_f32_value(&output.df, &GRENADE_X, i).unwrap_or(0.0);
                        let y = get_f32_value(&output.df, &GRENADE_Y, i).unwrap_or(0.0);
                        let z = get_f32_value(&output.df, &GRENADE_Z, i).unwrap_or(0.0);

                        projectile_data.push((
                            tick,
                            entity_id,
                            grenade_type.clone(),
                            steamid,
                            x,
                            y,
                            z,
                        ));
                    }
                }
            }
        }
    }

    // Group by entity_id to track individual grenade trajectories
    let mut projectiles_by_entity: AHashMap<i32, Vec<(i32, String, u64, f32, f32, f32)>> =
        AHashMap::default();
    for (tick, entity_id, grenade_type, steamid, x, y, z) in projectile_data {
        projectiles_by_entity
            .entry(entity_id)
            .or_insert_with(Vec::new)
            .push((tick, grenade_type, steamid, x, y, z));
    }

    // Build trajectory structures with resting position pruning
    for (entity_id, trajectory_data) in projectiles_by_entity {
        if let Some(first) = trajectory_data.first() {
            let steamid = first.2;
            let grenade_type = first.1.clone();

            // Convert to trajectory points and prune resting positions
            let mut trajectory_points: Vec<GrenadeTrajectoryPoint> = trajectory_data
                .iter()
                .map(|(tick, _, _, x, y, z)| GrenadeTrajectoryPoint {
                    tick: *tick,
                    pos_x: *x,
                    pos_y: *y,
                    pos_z: *z,
                })
                .collect();
            trajectory_points.sort_by_key(|point| point.tick);

            // Prune duplicate resting positions (when grenade has settled)
            prune_resting_positions(&mut trajectory_points);

            // Only add trajectory if it has meaningful data
            if !trajectory_points.is_empty() {
                trajectories.push(GrenadeTrajectory {
                    steamid,
                    grenade_type,
                    entity_id,
                    trajectory_points,
                });
            }
        }
    }

    trajectories.sort_by(|left, right| {
        left.trajectory_points
            .first()
            .map(|point| point.tick)
            .cmp(&right.trajectory_points.first().map(|point| point.tick))
            .then_with(|| left.entity_id.cmp(&right.entity_id))
            .then_with(|| left.steamid.cmp(&right.steamid))
            .then_with(|| left.grenade_type.cmp(&right.grenade_type))
    });

    Ok(trajectories)
}

/// Calculate statistics from weapon fire events and utility usage
pub fn calculate_grenade_stats(
    weapon_fire_events: &[WeaponFireEvent],
    utility_thrown: &[UtilityThrown],
) -> GrenadeStats {
    let mut stats = GrenadeStats::default();

    // Calculate hits and misses
    for event in weapon_fire_events {
        if !event.hit_players.is_empty() {
            stats.hits += 1;
        } else {
            stats.misses += 1;
        }
    }

    // Calculate hit rate (as decimal fraction 0.0-1.0, not percentage)
    let total_shots = stats.hits + stats.misses;
    if total_shots > 0 {
        stats.hit_rate = stats.hits as f32 / total_shots as f32;
    }

    // Collect utility information with clean names
    for util in utility_thrown {
        let clean_util = clean_projectile_name(&util.weapon);
        stats.util_thrown.push(clean_util);
        stats.util_thrown_ticks.push(util.tick_throw);
        stats.util_land_ticks.push(util.tick_land);
    }

    // Calculate weapon damage statistics with clean names
    let mut weapon_hits: AHashMap<String, u32> = AHashMap::default();
    for event in weapon_fire_events {
        if !event.hit_players.is_empty() {
            let clean_weapon = clean_weapon_name(&event.weapon);
            *weapon_hits.entry(clean_weapon).or_insert(0) += 1;
        }
    }

    let mut weapon_hits: Vec<_> = weapon_hits.into_iter().collect();
    weapon_hits.sort_by(|left, right| left.0.cmp(&right.0));
    for (weapon, hits) in weapon_hits {
        stats.weapons_damaged.push(weapon);
        stats.weapons_damaged_num_hits.push(hits);
    }

    stats
}

/// Helper function to get string value from dataframe (uses existing data_extraction function)
fn get_string_value(df: &AHashMap<u32, PropColumn>, prop_id: &u32, index: usize) -> Option<String> {
    get_str(df, prop_id, index)
}

/// Helper function to get i32 value from dataframe (uses existing data_extraction function)
fn get_i32_value(df: &AHashMap<u32, PropColumn>, prop_id: &u32, index: usize) -> Option<i32> {
    get_i32(df, prop_id, index)
}

/// Helper function to get u64 value from dataframe
fn get_u64_value(df: &AHashMap<u32, PropColumn>, prop_id: &u32, index: usize) -> Option<u64> {
    if let Some(column) = df.get(prop_id) {
        if let Some(VarVec::U64(values)) = &column.data {
            if let Some(Some(value)) = values.get(index) {
                return Some(*value);
            }
        }
    }
    None
}

/// Helper function to get f32 value from dataframe (uses existing data_extraction function)
fn get_f32_value(df: &AHashMap<u32, PropColumn>, prop_id: &u32, index: usize) -> Option<f32> {
    get_f32(df, prop_id, index)
}

/// Clean weapon name by removing common prefixes
///
/// Strips "weapon_" prefix to get clean weapon names (e.g., "weapon_ak47" -> "ak47")
pub fn clean_weapon_name(weapon: &str) -> String {
    weapon.strip_prefix("weapon_").unwrap_or(weapon).to_string()
}

/// Clean projectile type name to canonical grenade name
///
/// Maps CS2 projectile class names to canonical weapon names from weapon_mapper.rs:
/// - CHEGrenadeProjectile -> hegrenade
/// - CFlashbangProjectile -> flashbang
/// - CSmokeGrenadeProjectile -> smokegrenade
/// - CMolotovProjectile -> molotov
/// - CIncendiaryGrenade -> incgrenade
/// - CDecoyProjectile -> decoy
pub fn clean_projectile_name(projectile_type: &str) -> String {
    match projectile_type {
        "CHEGrenadeProjectile" => "hegrenade".to_string(),
        "CFlashbangProjectile" => "flashbang".to_string(),
        "CSmokeGrenadeProjectile" => "smokegrenade".to_string(),
        "CMolotovProjectile" => "molotov".to_string(),
        "CIncendiaryGrenade" => "incgrenade".to_string(),
        "CDecoyProjectile" => "decoy".to_string(),
        _ => projectile_type.to_string(), // Fallback to original if unknown
    }
}

/// Prune duplicate resting positions from grenade trajectory
///
/// When a grenade comes to rest, it reports the same position for many ticks.
/// This function detects when positions stop changing and keeps only the first
/// resting position, removing all duplicate entries.
fn prune_resting_positions(trajectory: &mut Vec<GrenadeTrajectoryPoint>) {
    if trajectory.len() < 3 {
        return; // Need at least 3 points to detect resting
    }

    // Find where the grenade stops moving (position becomes constant)
    let mut last_different_idx = trajectory.len() - 1;

    for i in (1..trajectory.len()).rev() {
        let current = &trajectory[i];
        let previous = &trajectory[i - 1];

        // Check if position is identical (grenade at rest)
        let position_same = (current.pos_x - previous.pos_x).abs() < 0.01
            && (current.pos_y - previous.pos_y).abs() < 0.01
            && (current.pos_z - previous.pos_z).abs() < 0.01;

        if !position_same {
            // Found last point where grenade was still moving
            last_different_idx = i;
            break;
        }
    }

    // Keep trajectory up to and including the first resting point
    // (last_different_idx + 1 gives us one resting position for reference)
    if last_different_idx + 1 < trajectory.len() {
        trajectory.truncate(last_different_idx + 2);
    }
}

#[cfg(test)]
mod index_tests {
    use super::*;
    use parser::first_pass::parser_settings::rm_user_friendly_names;
    use parser::parse_demo::{Parser, ParsingMode};
    use parser::second_pass::parser_settings::create_huffman_lookup_table;

    #[test]
    fn event_authority_index_matches_linear_processors_on_test_demo() {
        let demo_path = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../parser/test_demo.dem");
        let demo = std::fs::read(demo_path).unwrap();
        let huf = create_huffman_lookup_table();
        let props = rm_user_friendly_names(&vec![
            "is_airborne".into(),
            "velocity".into(),
            "game_time".into(),
        ])
        .unwrap();
        let settings = parser::first_pass::parser_settings::ParserInputs {
            wanted_players: vec![],
            real_name_to_og_name: AHashMap::default(),
            wanted_player_props: props,
            wanted_events: vec![
                "weapon_fire".into(),
                "player_hurt".into(),
                "player_death".into(),
            ],
            wanted_other_props: vec![],
            parse_ents: true,
            wanted_ticks: vec![],
            parse_projectiles: true,
            parse_grenades: true,
            parse_weapons: false,
            vector_props_as_lists: false,
            only_header: false,
            list_props: false,
            only_convars: false,
            huffman_lookup_table: &huf,
            fallback_bytes: None,
            wanted_prop_states: AHashMap::default(),
            order_by_steamid: false,
        };
        let output = Parser::new(settings.clone(), ParsingMode::ForceSingleThreaded)
            .parse_demo(&demo)
            .unwrap();
        let index = EventAuthorityIndex::from_output(&output);

        for sid in output.df.get(&STEAMID_ID).and_then(|c| match &c.data {
            Some(VarVec::U64(v)) => Some(v.iter().flatten().copied().collect::<std::collections::BTreeSet<_>>()),
            _ => None,
        }).unwrap_or_default() {
            let expected_fire = process_weapon_fire_events(&output, sid, 0, 50_000).unwrap();
            let actual_fire = index.weapon_fire_events(sid, 0, 50_000);
            assert_eq!(actual_fire.len(), expected_fire.len());
            for (a, e) in actual_fire.iter().zip(&expected_fire) {
                assert_eq!((a.tick, &a.weapon, a.impact_tick, &a.damages, &a.kill_flags),
                           (e.tick, &e.weapon, e.impact_tick, &e.damages, &e.kill_flags));
            }
            let expected_util = process_utility_thrown(&output, sid, 0, 50_000).unwrap();
            let actual_util = index.utility_thrown(sid, 0, 50_000);
            assert_eq!(actual_util.len(), expected_util.len());
            for (a, e) in actual_util.iter().zip(&expected_util) {
                assert_eq!((a.tick_throw, a.tick_land, a.entity_id, &a.weapon),
                           (e.tick_throw, e.tick_land, e.entity_id, &e.weapon));
            }
        }
    }
}
