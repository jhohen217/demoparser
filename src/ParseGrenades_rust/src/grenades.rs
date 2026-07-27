use ahash::AHashMap;
use parser::first_pass::prop_controller::*;
use std::fs::File;
use std::io::Write;
use crate::helpers::*;

#[derive(Debug, Clone)]
pub struct GrenadeData {
    pub tick: i32,
    pub entity_id: i32,
    pub grenade_type: String,
    pub thrower_steamid: u64,
    pub thrower_name: String,
    pub x: f32,
    pub y: f32,
    pub z: f32,
}

#[derive(Debug, Clone)]
pub struct ProjectileInfo {
    pub entity_id: i32,
    pub grenade_type: String,
    pub thrower_steamid: u64,
    pub thrower_name: String,
    pub throw_tick: i32,
    pub land_tick: i32,
    pub flight_duration_ticks: i32,
    pub flight_duration_seconds: f32,
    pub final_x: f32,
    pub final_y: f32,
    pub final_z: f32,
}

pub fn analyze_and_write_trajectories(
    output: &parser::parse_demo::DemoOutput,
    tick_start: i32,
    tick_end: i32,
) {
    println!("\nPROJECTILE TRAJECTORY ANALYSIS (ALL PLAYERS)");
    println!("{}", "=".repeat(80));

    let data_len = if let Some(tick_data) = output.df.get(&TICK_ID) {
        tick_data.len()
    } else {
        println!("No tick data found!");
        return;
    };

    println!("Total data points: {}", data_len);

    let mut grenades: Vec<GrenadeData> = Vec::new();

    for i in 0..data_len {
        if let Some(grenade_type) = get_string_value(&output.df, &GRENADE_TYPE_ID, i) {
            if !grenade_type.contains("Projectile") {
                continue;
            }
            
            if let Some(entity_id) = get_i32_value(&output.df, &ENTITY_ID_ID, i) {
                if let Some(tick) = get_i32_value(&output.df, &TICK_ID, i) {
                    if tick >= tick_start && tick <= tick_end {
                        let steamid = get_u64_value(&output.df, &STEAMID_ID, i).unwrap_or(0);
                        let name = get_string_value(&output.df, &NAME_ID, i).unwrap_or_else(|| "Unknown".to_string());
                        let x = get_f32_value(&output.df, &GRENADE_X, i).unwrap_or(0.0);
                        let y = get_f32_value(&output.df, &GRENADE_Y, i).unwrap_or(0.0);
                        let z = get_f32_value(&output.df, &GRENADE_Z, i).unwrap_or(0.0);

                        grenades.push(GrenadeData {
                            tick,
                            entity_id,
                            grenade_type: grenade_type.clone(),
                            thrower_steamid: steamid,
                            thrower_name: name,
                            x,
                            y,
                            z,
                        });
                    }
                }
            }
        }
    }

    if grenades.is_empty() {
        println!("No grenades found in tick range {} to {}", tick_start, tick_end);
        return;
    }

    println!("Found {} grenade trajectory points", grenades.len());
    
    let mut grenades_by_entity: AHashMap<i32, Vec<GrenadeData>> = AHashMap::default();
    for grenade in grenades {
        grenades_by_entity.entry(grenade.entity_id).or_insert_with(Vec::new).push(grenade);
    }

    println!("Total unique grenades: {}", grenades_by_entity.len());
    println!("{}", "=".repeat(80));

    write_projectile_trajectories(&grenades_by_entity);
}

fn write_projectile_trajectories(grenades_by_entity: &AHashMap<i32, Vec<GrenadeData>>) {
    let file_path = "projectile_trajectory.txt";
    let mut file = match File::create(file_path) {
        Ok(f) => f,
        Err(e) => {
            eprintln!("Error creating grenade trajectories output file: {}", e);
            return;
        }
    };

    writeln!(file, "=== CS2 Projectile Trajectories (All Players) ===").unwrap();
    writeln!(file, "Generated: {}", chrono::Utc::now().format("%Y-%m-%d %H:%M:%S UTC")).unwrap();
    writeln!(file, "Total unique grenades: {}", grenades_by_entity.len()).unwrap();
    writeln!(file, "").unwrap();

    let mut entity_ids: Vec<&i32> = grenades_by_entity.keys().collect();
    entity_ids.sort();

    for entity_id in entity_ids {
        if let Some(trajectory) = grenades_by_entity.get(entity_id) {
            if let Some(first_point) = trajectory.first() {
                writeln!(file, "{}", "=".repeat(100)).unwrap();
                writeln!(file, "GRENADE #{} - {}", entity_id, first_point.grenade_type).unwrap();
                writeln!(file, "Thrower: {} (SteamID: {})", first_point.thrower_name, first_point.thrower_steamid).unwrap();
                writeln!(file, "Total trajectory points: {}", trajectory.len()).unwrap();
                writeln!(file, "Tick range: {} to {}", trajectory.first().unwrap().tick, trajectory.last().unwrap().tick).unwrap();
                writeln!(file, "{}", "-".repeat(100)).unwrap();
                writeln!(file, "{:<10} {:<15} {:<15} {:<15}", "Tick", "X", "Y", "Z").unwrap();
                writeln!(file, "{}", "-".repeat(100)).unwrap();

                for point in trajectory {
                    writeln!(
                        file,
                        "{:<10} {:<15.2} {:<15.2} {:<15.2}",
                        point.tick, point.x, point.y, point.z
                    ).unwrap();
                }
                writeln!(file, "").unwrap();
            }
        }
    }

    writeln!(file, "{}", "=".repeat(100)).unwrap();
    writeln!(file, "Analysis complete!").unwrap();

    println!("\nProjectile trajectories written to: {}", file_path);
    println!("{}", "=".repeat(80));
}

pub fn analyze_and_write_resting_positions(
    output: &parser::parse_demo::DemoOutput,
    tick_start: i32,
    tick_end: i32,
    target_steamid: u64,
) {
    println!("\nRESTING POSITION ANALYSIS (TARGET STEAMID)");
    println!("{}", "=".repeat(80));

    let data_len = if let Some(tick_data) = output.df.get(&TICK_ID) {
        tick_data.len()
    } else {
        println!("No tick data found!");
        return;
    };

    println!("Total data points: {}", data_len);

    let mut projectiles: Vec<GrenadeData> = Vec::new();

    for i in 0..data_len {
        if let Some(grenade_type) = get_string_value(&output.df, &GRENADE_TYPE_ID, i) {
            if !grenade_type.contains("Projectile") {
                continue;
            }
            
            if let Some(entity_id) = get_i32_value(&output.df, &ENTITY_ID_ID, i) {
                if let Some(tick) = get_i32_value(&output.df, &TICK_ID, i) {
                    if tick >= tick_start && tick <= tick_end {
                        let steamid = get_u64_value(&output.df, &STEAMID_ID, i).unwrap_or(0);
                        
                        if steamid != target_steamid {
                            continue;
                        }
                        
                        let name = get_string_value(&output.df, &NAME_ID, i).unwrap_or_else(|| "Unknown".to_string());
                        let x = get_f32_value(&output.df, &GRENADE_X, i).unwrap_or(0.0);
                        let y = get_f32_value(&output.df, &GRENADE_Y, i).unwrap_or(0.0);
                        let z = get_f32_value(&output.df, &GRENADE_Z, i).unwrap_or(0.0);

                        projectiles.push(GrenadeData {
                            tick,
                            entity_id,
                            grenade_type: grenade_type.clone(),
                            thrower_steamid: steamid,
                            thrower_name: name,
                            x,
                            y,
                            z,
                        });
                    }
                }
            }
        }
    }

    if projectiles.is_empty() {
        println!("No projectiles found in tick range {} to {}", tick_start, tick_end);
        return;
    }

    println!("Found {} projectile trajectory points", projectiles.len());
    println!("{}", "=".repeat(80));

    let mut projectiles_by_entity: AHashMap<i32, Vec<GrenadeData>> = AHashMap::default();
    for projectile in projectiles {
        projectiles_by_entity.entry(projectile.entity_id).or_insert_with(Vec::new).push(projectile);
    }

    let mut projectile_infos: Vec<ProjectileInfo> = Vec::new();
    const TICKRATE: f32 = 64.0;
    
    for (entity_id, trajectory) in &projectiles_by_entity {
        if let (Some(first), Some(last)) = (trajectory.first(), trajectory.last()) {
            let flight_duration_ticks = last.tick - first.tick;
            let flight_duration_seconds = flight_duration_ticks as f32 / TICKRATE;
            
            projectile_infos.push(ProjectileInfo {
                entity_id: *entity_id,
                grenade_type: first.grenade_type.clone(),
                thrower_steamid: first.thrower_steamid,
                thrower_name: first.thrower_name.clone(),
                throw_tick: first.tick,
                land_tick: last.tick,
                flight_duration_ticks,
                flight_duration_seconds,
                final_x: last.x,
                final_y: last.y,
                final_z: last.z,
            });
        }
    }

    println!("Total unique projectiles: {}", projectile_infos.len());
    println!("{}", "=".repeat(80));

    display_projectile_summary_resting(&projectile_infos);
    write_projectile_data_resting(&projectile_infos);
}

fn display_projectile_summary_resting(projectile_infos: &[ProjectileInfo]) {
    println!("\nPROJECTILE SUMMARY (RESTING POSITION):");
    println!("{}", "-".repeat(140));
    println!("{:<8} {:<25} {:<20} {:<18} {:<10} {:<10} {:<10} {:<12} {:<12} {:<12}", 
        "ID", "Type", "Thrower", "SteamID", "Throw", "Land", "Duration", "X", "Y", "Z");
    println!("{}", "-".repeat(140));

    let mut sorted_infos = projectile_infos.to_vec();
    sorted_infos.sort_by_key(|p| p.entity_id);

    for info in &sorted_infos {
        println!(
            "{:<8} {:<25} {:<20} {:<18} {:<10} {:<10} {:<10.2}s {:<12.2} {:<12.2} {:<12.2}",
            info.entity_id,
            truncate_string(&info.grenade_type, 25),
            truncate_string(&info.thrower_name, 20),
            info.thrower_steamid,
            info.throw_tick,
            info.land_tick,
            info.flight_duration_seconds,
            info.final_x,
            info.final_y,
            info.final_z
        );
    }

    println!("{}", "-".repeat(140));
}

fn write_projectile_data_resting(projectile_infos: &[ProjectileInfo]) {
    let file_path = "projectile_resting.txt";
    let mut file = match File::create(file_path) {
        Ok(f) => f,
        Err(e) => {
            eprintln!("Error creating output file: {}", e);
            return;
        }
    };

    writeln!(file, "=== CS2 Projectile Data (Resting Position) ===").unwrap();
    writeln!(file, "Generated: {}", chrono::Utc::now().format("%Y-%m-%d %H:%M:%S UTC")).unwrap();
    writeln!(file, "Total unique projectiles: {}", projectile_infos.len()).unwrap();
    writeln!(file, "").unwrap();

    let mut sorted_infos = projectile_infos.to_vec();
    sorted_infos.sort_by_key(|p| p.entity_id);

    for info in &sorted_infos {
        writeln!(file, "{}", "=".repeat(100)).unwrap();
        writeln!(file, "PROJECTILE #{} - {}", info.entity_id, info.grenade_type).unwrap();
        writeln!(file, "Thrower: {} (SteamID: {})", info.thrower_name, info.thrower_steamid).unwrap();
        writeln!(file, "").unwrap();
        writeln!(file, "Throw Tick: {}", info.throw_tick).unwrap();
        writeln!(file, "Land Tick: {}", info.land_tick).unwrap();
        writeln!(file, "Flight Duration: {} ticks ({:.2} seconds)", info.flight_duration_ticks, info.flight_duration_seconds).unwrap();
        writeln!(file, "").unwrap();
        writeln!(file, "Final Position:").unwrap();
        writeln!(file, "  X: {:.2}", info.final_x).unwrap();
        writeln!(file, "  Y: {:.2}", info.final_y).unwrap();
        writeln!(file, "  Z: {:.2}", info.final_z).unwrap();
        writeln!(file, "").unwrap();
    }

    writeln!(file, "{}", "=".repeat(100)).unwrap();
    writeln!(file, "Analysis complete!").unwrap();

    println!("\nDetailed projectile data written to: {}", file_path);
    println!("{}", "=".repeat(80));
}
