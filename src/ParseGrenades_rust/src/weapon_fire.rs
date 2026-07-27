use ahash::AHashMap;
use std::fs::File;
use std::io::Write;
use crate::helpers::*;
use crate::weapon_mapper;

#[derive(Debug, Clone)]
pub struct WeaponFireEvent {
    pub tick: i32,
    pub weapon: String,
    pub weapon_itemid: Option<i32>,
    pub user_steamid: u64,
    pub user_name: String,
    pub hit_player: Option<String>,
    pub hit_player_steamid: Option<u64>,
    pub hit_player_userid: Option<i32>,
    pub damage: i32,
    pub is_kill: bool,
}

/// Main analysis function for weapon_fire events
/// 
/// Reads player properties (steamid, name) directly from parsed event data
/// Filters to only show events for the target SteamID
pub fn analyze_weapon_fire(
    output: &parser::parse_demo::DemoOutput, 
    target_steamid: u64,
    tick_start: i32, 
    tick_end: i32
) {
    println!("\nWEAPON FIRE ANALYSIS");
    println!("{}", "=".repeat(80));

    // First, collect all player_death events where our target player was the attacker
    let mut player_death_events: Vec<(i32, String, u64)> = Vec::new(); // (tick, victim_name, victim_steamid)
    
    for event in &output.game_events {
        if event.name == "player_death" {
            let tick = event.tick;
            
            // Check if attacker is our target player
            let attacker_steamid = event.fields.iter()
                .find(|f| f.name == "attacker_steamid")
                .and_then(|f| f.data.as_ref())
                .and_then(|d| {
                    if let parser::second_pass::variants::Variant::String(s) = d {
                        s.parse::<u64>().ok()
                    } else {
                        None
                    }
                })
                .unwrap_or(0);
            
            if attacker_steamid == target_steamid {
                let victim_name = event.fields.iter()
                    .find(|f| f.name == "user_name")
                    .and_then(|f| f.data.as_ref())
                    .and_then(|d| {
                        if let parser::second_pass::variants::Variant::String(s) = d {
                            Some(s.clone())
                        } else {
                            None
                        }
                    })
                    .unwrap_or_else(|| "Unknown".to_string());
                
                let victim_steamid = event.fields.iter()
                    .find(|f| f.name == "user_steamid")
                    .and_then(|f| f.data.as_ref())
                    .and_then(|d| {
                        if let parser::second_pass::variants::Variant::String(s) = d {
                            s.parse::<u64>().ok()
                        } else {
                            None
                        }
                    })
                    .unwrap_or(0);
                
                player_death_events.push((tick, victim_name, victim_steamid));
            }
        }
    }
    
    println!("Found {} player_death events from target player", player_death_events.len());
    
    // Collect all player_hurt events where our target player was the attacker
    let mut player_hurt_events: Vec<(i32, String, u64, i32, i32)> = Vec::new(); // (tick, victim_name, victim_steamid, userid, damage)
    
    for event in &output.game_events {
        if event.name == "player_hurt" {
            let tick = event.tick;
            
            // Check if attacker is our target player
            let attacker_steamid = event.fields.iter()
                .find(|f| f.name == "attacker_steamid")
                .and_then(|f| f.data.as_ref())
                .and_then(|d| {
                    if let parser::second_pass::variants::Variant::String(s) = d {
                        s.parse::<u64>().ok()
                    } else {
                        None
                    }
                })
                .unwrap_or(0);
            
            if attacker_steamid == target_steamid {
                let victim_name = event.fields.iter()
                    .find(|f| f.name == "user_name")
                    .and_then(|f| f.data.as_ref())
                    .and_then(|d| {
                        if let parser::second_pass::variants::Variant::String(s) = d {
                            Some(s.clone())
                        } else {
                            None
                        }
                    })
                    .unwrap_or_else(|| "Unknown".to_string());
                
                let victim_steamid = event.fields.iter()
                    .find(|f| f.name == "user_steamid")
                    .and_then(|f| f.data.as_ref())
                    .and_then(|d| {
                        if let parser::second_pass::variants::Variant::String(s) = d {
                            s.parse::<u64>().ok()
                        } else {
                            None
                        }
                    })
                    .unwrap_or(0);
                
                let victim_userid = event.fields.iter()
                    .find(|f| f.name == "userid")
                    .and_then(|f| f.data.as_ref())
                    .and_then(|d| {
                        match d {
                            parser::second_pass::variants::Variant::I32(i) => Some(*i),
                            parser::second_pass::variants::Variant::U32(u) => Some(*u as i32),
                            _ => None
                        }
                    })
                    .unwrap_or(0);
                
                let damage = event.fields.iter()
                    .find(|f| f.name == "dmg_health")
                    .and_then(|f| f.data.as_ref())
                    .and_then(|d| {
                        match d {
                            parser::second_pass::variants::Variant::I32(i) => Some(*i),
                            parser::second_pass::variants::Variant::U32(u) => Some(*u as i32),
                            _ => None
                        }
                    })
                    .unwrap_or(0);
                
                player_hurt_events.push((tick, victim_name, victim_steamid, victim_userid, damage));
            }
        }
    }
    
    println!("Found {} player_hurt events from target player", player_hurt_events.len());

    // Collect weapon fire events directly from game_events
    let mut all_weapon_fire_events: Vec<WeaponFireEvent> = Vec::new();
    
    for event in &output.game_events {
        if event.name != "weapon_fire" {
            continue;
        }
        
        let tick = event.tick;
        
        // Filter by tick range
        if tick < tick_start || tick > tick_end {
            continue;
        }
        
        // Extract weapon name from event fields
        let weapon = event.fields.iter()
            .find(|f| f.name == "weapon")
            .and_then(|f| f.data.as_ref())
            .and_then(|d| {
                if let parser::second_pass::variants::Variant::String(s) = d {
                    Some(s.clone())
                } else {
                    None
                }
            })
            .unwrap_or_else(|| "unknown".to_string());
        
        // Note: weapon itemid is not available in weapon_fire events
        // Available fields: weapon (String), silenced (Bool), tick, user_name, user_steamid
        let weapon_itemid: Option<i32> = None;
        
        // Extract steamid - parser adds "user_steamid" field as a String
        let user_steamid = event.fields.iter()
            .find(|f| f.name == "user_steamid")
            .and_then(|f| f.data.as_ref())
            .and_then(|d| {
                if let parser::second_pass::variants::Variant::String(s) = d {
                    s.parse::<u64>().ok()
                } else {
                    None
                }
            })
            .unwrap_or(0);
        
        // Extract player name - parser adds "user_name" field
        let user_name = event.fields.iter()
            .find(|f| f.name == "user_name")
            .and_then(|f| f.data.as_ref())
            .and_then(|d| {
                if let parser::second_pass::variants::Variant::String(s) = d {
                    Some(s.clone())
                } else {
                    None
                }
            })
            .unwrap_or_else(|| "Unknown".to_string());

        // Only include events from the target player
        if user_steamid == target_steamid {
            // Look for player_hurt events within 2 ticks after this weapon_fire
            let (hit_player, hit_player_steamid, hit_player_userid, damage) = player_hurt_events.iter()
                .find(|(hurt_tick, _, _, _, _)| *hurt_tick >= tick && *hurt_tick <= tick + 2)
                .map(|(_, victim, victim_sid, userid, dmg)| (Some(victim.clone()), Some(*victim_sid), Some(*userid), *dmg))
                .unwrap_or((None, None, None, 0));
            
            // Check if this shot resulted in a kill (player_death within 2 ticks, matching by steamid)
            let is_kill = if let Some(victim_sid) = hit_player_steamid {
                player_death_events.iter()
                    .any(|(death_tick, _, death_victim_sid)| {
                        *death_tick >= tick && *death_tick <= tick + 2 &&
                        *death_victim_sid == victim_sid
                    })
            } else {
                false
            };
            
            all_weapon_fire_events.push(WeaponFireEvent {
                tick,
                weapon,
                weapon_itemid,
                user_steamid,
                user_name,
                hit_player,
                hit_player_steamid,
                hit_player_userid,
                damage,
                is_kill,
            });
        }
    }

    println!("Found {} weapon fire events in tick range [{}, {}]", 
             all_weapon_fire_events.len(), tick_start, tick_end);
    println!("{}", "=".repeat(80));

    all_weapon_fire_events.sort_by_key(|e| e.tick);

    display_weapon_fire_summary(&all_weapon_fire_events);
    write_weapon_fire_data_all(&all_weapon_fire_events);
}

fn display_weapon_fire_summary(events: &[WeaponFireEvent]) {
    println!("\nWEAPON FIRE SUMMARY:");
    println!("{}", "-".repeat(120));
    println!("{:<10} {:<20} {:<20} {:<25} {:<6}", "Tick", "Weapon", "User", "Hit Player", "Damage");
    println!("{}", "-".repeat(120));

    for event in events.iter().take(20) {
        let weapon_display = if let Some(itemid) = event.weapon_itemid {
            format!("{}({})", event.weapon, itemid)
        } else {
            event.weapon.clone()
        };
        
        let hit_info = if let Some(player) = &event.hit_player {
            if event.is_kill {
                format!("{} ({}) [KILL]", truncate_string(player, 14), event.damage)
            } else {
                format!("{} ({})", truncate_string(player, 18), event.damage)
            }
        } else {
            "MISS".to_string()
        };
        
        println!(
            "{:<10} {:<20} {:<20} {:<25}",
            event.tick,
            truncate_string(&weapon_display, 20),
            truncate_string(&event.user_name, 20),
            hit_info
        );
    }

    if events.len() > 20 {
        println!("... ({} more events)", events.len() - 20);
    }

    println!("{}", "-".repeat(120));

    // Calculate hit statistics
    let total_shots = events.len();
    let hits = events.iter().filter(|e| e.hit_player.is_some()).count();
    let kills = events.iter().filter(|e| e.is_kill).count();
    let total_damage: i32 = events.iter().map(|e| e.damage).sum();
    
    println!("\nAccuracy Statistics:");
    println!("{}", "-".repeat(50));
    println!("  Total Shots:  {}", total_shots);
    println!("  Hits:         {}", hits);
    println!("  Kills:        {}", kills);
    println!("  Misses:       {}", total_shots - hits);
    println!("  Hit Rate:     {:.1}%", if total_shots > 0 { (hits as f64 / total_shots as f64) * 100.0 } else { 0.0 });
    println!("  Kill Rate:    {:.1}%", if total_shots > 0 { (kills as f64 / total_shots as f64) * 100.0 } else { 0.0 });
    println!("  Total Damage: {}", total_damage);
    println!("{}", "-".repeat(50));

    let mut weapon_counts: AHashMap<String, usize> = AHashMap::default();
    for event in events {
        *weapon_counts.entry(event.weapon.clone()).or_insert(0) += 1;
    }

    println!("\nWeapon Usage Statistics:");
    println!("{}", "-".repeat(50));
    let mut weapon_stats: Vec<_> = weapon_counts.iter().collect();
    weapon_stats.sort_by(|a, b| b.1.cmp(a.1));
    
    for (weapon, count) in weapon_stats {
        println!("  {:<30} {}", weapon, count);
    }
    println!("{}", "-".repeat(50));
}

fn write_weapon_fire_data_all(events: &[WeaponFireEvent]) {
    let file_path = "weapon_fire.txt";
    let mut file = match File::create(file_path) {
        Ok(f) => f,
        Err(e) => {
            eprintln!("Error creating weapon fire output file: {}", e);
            return;
        }
    };

    writeln!(file, "=== CS2 Weapon Fire Events with Hit Detection ===").unwrap();
    writeln!(file, "Generated: {}", chrono::Utc::now().format("%Y-%m-%d %H:%M:%S UTC")).unwrap();
    writeln!(file, "Note: Hit detection based on player_hurt events within 2 ticks of weapon_fire").unwrap();
    writeln!(file, "Total weapon fire events: {}", events.len()).unwrap();
    writeln!(file, "").unwrap();
    writeln!(file, "Note: UserID and ItemID fields not available in weapon_fire events").unwrap();
    writeln!(file, "").unwrap();
    writeln!(file, "{}", "=".repeat(140)).unwrap();
    writeln!(file, "{:<10} {:<25} {:<20} {:<30} {:<20} {:<10} {:<10}", "Tick", "Weapon", "User", "Hit Player", "Victim SteamID", "Damage", "Kill").unwrap();
    writeln!(file, "{}", "=".repeat(140)).unwrap();

    for event in events {
        let weapon_display = if let Some(itemid) = event.weapon_itemid {
            format!("{}({})", event.weapon, itemid)
        } else {
            event.weapon.clone()
        };
        
        let hit_info = if let Some(player) = &event.hit_player {
            player.clone()
        } else {
            "MISS".to_string()
        };
        
        let victim_steamid_str = if let Some(sid) = event.hit_player_steamid {
            sid.to_string()
        } else {
            "-".to_string()
        };
        
        let damage_str = if event.damage > 0 {
            event.damage.to_string()
        } else {
            "-".to_string()
        };
        
        let kill_str = if event.is_kill {
            "YES"
        } else {
            "NO"
        };
        
        writeln!(
            file,
            "{:<10} {:<25} {:<20} {:<30} {:<20} {:<10} {:<10}",
            event.tick,
            weapon_display,
            event.user_name,
            hit_info,
            victim_steamid_str,
            damage_str,
            kill_str
        ).unwrap();
    }

    writeln!(file, "{}", "=".repeat(120)).unwrap();
    writeln!(file, "").unwrap();

    // Calculate hit statistics
    let total_shots = events.len();
    let hits = events.iter().filter(|e| e.hit_player.is_some()).count();
    let kills = events.iter().filter(|e| e.is_kill).count();
    let total_damage: i32 = events.iter().map(|e| e.damage).sum();
    
    writeln!(file, "ACCURACY STATISTICS:").unwrap();
    writeln!(file, "{}", "-".repeat(60)).unwrap();
    writeln!(file, "Total Shots:  {}", total_shots).unwrap();
    writeln!(file, "Hits:         {}", hits).unwrap();
    writeln!(file, "Kills:        {}", kills).unwrap();
    writeln!(file, "Misses:       {}", total_shots - hits).unwrap();
    writeln!(file, "Hit Rate:     {:.1}%", if total_shots > 0 { (hits as f64 / total_shots as f64) * 100.0 } else { 0.0 }).unwrap();
    writeln!(file, "Kill Rate:    {:.1}%", if total_shots > 0 { (kills as f64 / total_shots as f64) * 100.0 } else { 0.0 }).unwrap();
    writeln!(file, "Total Damage: {}", total_damage).unwrap();
    writeln!(file, "{}", "-".repeat(60)).unwrap();
    writeln!(file, "").unwrap();

    let mut weapon_counts: AHashMap<String, usize> = AHashMap::default();
    for event in events {
        *weapon_counts.entry(event.weapon.clone()).or_insert(0) += 1;
    }

    writeln!(file, "WEAPON USAGE STATISTICS:").unwrap();
    writeln!(file, "{}", "-".repeat(60)).unwrap();
    let mut weapon_stats: Vec<_> = weapon_counts.iter().collect();
    weapon_stats.sort_by(|a, b| b.1.cmp(a.1));
    
    for (weapon, count) in weapon_stats {
        writeln!(file, "{:<40} {:>5} shots", weapon, count).unwrap();
    }
    writeln!(file, "{}", "-".repeat(60)).unwrap();

    println!("\nWeapon fire data written to: {}", file_path);
    println!("{}", "=".repeat(80));
}
