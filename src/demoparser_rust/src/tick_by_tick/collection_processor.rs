use super::cli::CliArgs;
use super::config_manager::AppConfig;
use super::data_processing::{ProcessingConfig, TickDataProcessor};
use super::demo_loader::{load_and_validate_demo, resolve_demo_path, DemoFile};
use super::kill_collection_parser::{Collection, KillCollectionData};
use super::parser_config::{create_multi_player_parser_settings, initialize_huffman_table};
use dashmap::DashMap;
use std::sync::{Arc, Mutex};
// use super::weapon_fire_detector; // DISABLED - functionality moved to backup
use super::data_types::TickRecord;
use super::weapon_inspect;
use crate::collection_buffer::CollectionBuffer;
use anyhow::{anyhow, Result};
use interface::models::tick_asset::{AssetFormat, AssetStatus, TickAsset};
use parser::parse_demo::Parser;
use std::collections::HashMap;
use std::path::PathBuf;

/// Represents a pending DuckDB update
#[derive(Debug, Clone)]
struct DuckDBUpdate {
    demo_name: String,
    collection_num: u32,
    util_thrown: String,
    traj_mode: u8,
    hits: u32,
    misses: u32,
    hit_rate: f32,
    weapons_formatted: String,
}

pub struct CollectionProcessor {
    config: AppConfig,
    cli_args: CliArgs,
    master_file_lock: Arc<DashMap<PathBuf, Arc<Mutex<()>>>>,
}

impl CollectionProcessor {
    pub fn new(
        config: AppConfig,
        cli_args: CliArgs,
        master_file_lock: Arc<DashMap<PathBuf, Arc<Mutex<()>>>>,
    ) -> Self {
        Self {
            config,
            cli_args,
            master_file_lock,
        }
    }

    /// Process all collections from kill collection data (backward compatibility)
    /// Uses the legacy DuckDB update approach
    pub fn process_collections(
        &self,
        collection_data: &KillCollectionData,
    ) -> Result<Vec<ProcessResult>> {
        self.process_collections_with_buffer(collection_data, None)
    }

    /// Process all collections from kill collection data with optional buffer
    /// If buffer is provided, updates are applied to RAM buffer instead of DuckDB
    pub fn process_collections_with_buffer(
        &self,
        collection_data: &KillCollectionData,
        buffer: Option<&CollectionBuffer>,
    ) -> Result<Vec<ProcessResult>> {
        let mut results = Vec::new();
        let mut duckdb_updates: HashMap<PathBuf, Vec<DuckDBUpdate>> = HashMap::new();
        let mut collection_times = Vec::new();

        // When ram_unzip is enabled, pass None for both resolve and load to trigger in-memory decompression
        let unzip_param = if self.config.ram_unzip {
            None
        } else {
            self.config.unzip_dir.as_deref()
        };

        // Resolve the actual demo path (check unzip_dir for existing decompressed file first, if disk mode)
        let demo_path = resolve_demo_path(&collection_data.demo_info.demo_path, unzip_param)?;

        // Optimisation: Load demo once for all collections to avoid re-extracting/re-loading
        let demo = load_and_validate_demo(&demo_path, unzip_param)
            .map_err(|e| anyhow!("Failed to load demo: {}", e))?;

        // Build once per demo, not per collection: this is a fixed 131k-entry table that
        // does not depend on the collection or the tick range.
        let huf = initialize_huffman_table();

        for collection in &collection_data.collections {
            // Skip collections based on type filters
            if !self.should_process_collection(collection) {
                continue;
            }

            // Skip collections based on collection number filters
            if let Some(collection_nums) = &self.cli_args.collection_nums {
                if !collection_nums.contains(&collection.collection_num) {
                    continue;
                }
            }

            let start_time = std::time::Instant::now();
            match self.process_single_collection(
                collection,
                &demo,
                collection_data,
                &huf,
                &mut duckdb_updates,
                buffer,
            ) {
                Ok(result) => {
                    let elapsed = start_time.elapsed().as_secs_f64();
                    collection_times.push(elapsed);
                    // Per-collection messages removed - now showing demo summary
                    results.push(result);
                }
                Err(e) => {
                    eprintln!(
                        "Failed to process collection {}: {}",
                        collection.collection_num, e
                    );
                    // Continue with other collections
                }
            }
        }

        // Print single summary per demo
        if !results.is_empty() {
            let demo_name = std::path::Path::new(&collection_data.demo_info.demo_path)
                .file_name()
                .and_then(|n| n.to_str())
                .unwrap_or("unknown");
            let total_time: f64 = collection_times.iter().sum();

            println!(
                "  ✓ Wrote {} tick files for {} ({:.2}s)",
                results.len(),
                demo_name.trim_end_matches(".dem"),
                total_time
            );
        }

        // Apply all batched DuckDB updates only if no buffer is provided
        if buffer.is_none() {
            self.apply_batched_duckdb_updates(duckdb_updates)?;
        }

        Ok(results)
    }

    /// Process a single collection
    fn process_single_collection(
        &self,
        collection: &Collection,
        demo: &DemoFile,
        collection_data: &KillCollectionData,
        huf: &Vec<(u8, u8)>,
        duckdb_updates: &mut HashMap<PathBuf, Vec<DuckDBUpdate>>,
        buffer: Option<&CollectionBuffer>,
    ) -> Result<ProcessResult> {
        // Generate output paths
        // We still use generate_npz_output_path as a unique identifier/output path logic
        let npz_path = self.generate_npz_output_path(collection, collection_data)?;

        let s2r_path = npz_path.with_extension("s2r");

        // Decide per format. The old check consulted only the NPZ path whenever NPZ was
        // enabled, so an existing NPZ suppressed generation of a *missing* S2R. It also
        // could not tell a current S2R from one written by an older revision of the format.
        let need_npz = self.config.output_npz && (self.config.overwrite || !npz_path.exists());
        let need_s2r = self.config.output_s2r
            && (self.config.overwrite || !super::s2r_output::is_current_s2r(&s2r_path));

        if !need_npz && !need_s2r {
            println!(
                "Skipping TickByTick collection {} (outputs already current)",
                collection.collection_num
            );

            // Return dummy result for skipped collection
            return Ok(ProcessResult {
                collection_num: collection.collection_num,
                collection_type: collection.collection_type.clone(),
                output_path: npz_path,
                records_count: 0,
            });
        }

        // Calculate tick range based on padding configuration
        let (tick_start, tick_end) = self.calculate_tick_range(collection)?;

        // Determine which players to track
        let tracked_steamids = self.get_tracked_steamids(collection, collection_data);

        // TWO-PASS APPROACH: Parse player data and grenade data separately
        // Pass 1: Parse player entities (always, with parse_projectiles=false)
        let settings = create_multi_player_parser_settings(
            tick_start as i32,
            tick_end as i32,
            huf,
            false, // Never enable projectiles for player data pass
        );
        let mut parser = Parser::new(settings, parser::parse_demo::ParsingMode::Normal);

        // Parse demo for player data
        let output = parser
            .parse_demo(demo.data())
            .map_err(|e| anyhow!("Failed to parse demo: {}", e))?;

        // Pass 2: Always parse grenade/projectile data for weapon_fire and utility_thrown
        // (regardless of grenade_trajectory_mode setting)
        let grenade_settings = create_multi_player_parser_settings(
            tick_start as i32,
            tick_end as i32,
            huf,
            true, // Always enable projectiles for weapon fire and utility data
        );
        let mut grenade_parser =
            Parser::new(grenade_settings, parser::parse_demo::ParsingMode::Normal);
        let grenade_output = grenade_parser
            .parse_demo(demo.data())
            .map_err(|e| anyhow!("Failed to parse demo for grenades: {}", e))?;

        // Use grenade_output as the source for all grenade/weapon fire data
        let grenade_source = &grenade_output;

        let weapon_fire_events = super::grenade_processor::process_weapon_fire_events(
            grenade_source,
            collection.steam_id,
            tick_start,
            tick_end,
        )
        .unwrap_or_else(|e| {
            eprintln!("Warning: Failed to process weapon fire events: {}", e);
            Vec::new()
        });

        let utility_thrown = super::grenade_processor::process_utility_thrown(
            grenade_source,
            collection.steam_id,
            tick_start,
            tick_end,
        )
        .unwrap_or_else(|e| {
            eprintln!("Warning: Failed to process utility thrown: {}", e);
            Vec::new()
        });

        let grenade_trajectories = if self.config.grenade_trajectory_mode > 0 {
            let filter_steamids = if self.config.grenade_trajectory_mode == 1 {
                vec![collection.steam_id]
            } else {
                tracked_steamids.clone()
            };
            super::grenade_processor::process_grenade_trajectories(
                grenade_source,
                &filter_steamids,
                tick_start,
                tick_end,
            )
            .unwrap_or_else(|e| {
                eprintln!("Warning: Failed to process grenade trajectories: {}", e);
                Vec::new()
            })
        } else {
            Vec::new()
        };

        let grenade_stats =
            super::grenade_processor::calculate_grenade_stats(&weapon_fire_events, &utility_thrown);

        // Process data for all tracked players in memory
        let processing_config = ProcessingConfig::new(tracked_steamids[0]) // Use first player as reference
            .with_debug(false)
            .with_data_offset(0);

        let mut processor = TickDataProcessor::new(processing_config);
        let grouped_records = processor
            .process_demo_output_multi_player(&output, &tracked_steamids)
            .map_err(|e| anyhow!("Failed to process demo data: {}", e))?;

        // Detect weapon fire sequences for the killer
        let killer_records = grouped_records
            .get(&collection.steam_id)
            .map(|records| records.as_slice())
            .unwrap_or(&[]);

        // DISABLED: Weapon fire detection - will be redone later
        // let weapon_fire_sequences = weapon_fire_detector::detect_fire_sequences(
        //     killer_records,
        //     collection.steam_id,
        //     collection,
        // );

        // Detect weapon inspect sequences for the killer
        let weapon_inspect_sequences =
            weapon_inspect::detect_weapon_inspect_sequences(killer_records);

        // Detect weapon switch ticks for the killer
        let weapon_switch_ticks = detect_weapon_switches(killer_records);

        // Format util_thrown for master CSV
        let util_thrown = format!("[{}]", grenade_stats.util_thrown.join(";"));

        // CSV writing logic removed entirely as per request

        // Both outputs go through a temp file and an atomic rename, so an interrupted run
        // can never leave a truncated file that the skip check above would later accept.
        // Each write is described into `assets` so the database records what is actually on
        // disk, per format, rather than a single opaque TickData flag.
        let mut assets: Vec<TickAsset> = Vec::new();

        if need_npz {
            super::atomic_write::write_atomically(&npz_path, |temp| {
                super::npz_output::write_collection_npz(
                    temp,
                    &grouped_records,
                    collection,
                    collection_data,
                    &weapon_fire_events,
                    &utility_thrown,
                    &grenade_trajectories,
                    &grenade_stats,
                    &weapon_inspect_sequences,
                    &weapon_switch_ticks,
                    self.config.pad_ticks,
                )
            })?;
            assets.push(self.describe_asset(
                collection,
                &npz_path,
                AssetFormat::Npz,
                super::npz_output::NPZ_FORMAT_VERSION as i32,
            ));
        }

        // S2R is the flat binary format for the S2DVRMod s&box editor, written alongside
        // the NPZ with the same stem.
        if need_s2r {
            if let Err(e) = super::atomic_write::write_atomically(&s2r_path, |temp| {
                super::s2r_output::write_collection_s2r(
                    temp,
                    &grouped_records,
                    collection,
                    collection_data,
                    &utility_thrown,
                    &grenade_trajectories,
                    &weapon_fire_events,
                    &grenade_stats,
                    &weapon_switch_ticks,
                    self.config.pad_ticks,
                )
            }) {
                eprintln!(
                    "Warning: Failed to write S2R for collection {}: {}",
                    collection.collection_num, e
                );
                // Record the failure rather than leaving a silent gap: a missing row and a
                // failed row mean different things when reconciling the database to disk.
                assets.push(TickAsset {
                    demo_name: collection.demo_name.trim_end_matches(".dem").to_string(),
                    collection_num: collection.collection_num as i32,
                    collection_type: collection.collection_type.clone(),
                    folder: collection.folder.clone(),
                    format: AssetFormat::S2r,
                    format_version: super::s2r_output::S2R_VERSION as i32,
                    path: s2r_path.to_string_lossy().to_string(),
                    size_bytes: 0,
                    checksum: String::new(),
                    status: AssetStatus::Failed,
                    grenade_traj: self.config.grenade_trajectory_mode as i32,
                });
            } else {
                assets.push(self.describe_asset(
                    collection,
                    &s2r_path,
                    AssetFormat::S2r,
                    super::s2r_output::S2R_VERSION as i32,
                ));
            }
        }

        // Update buffer or queue DuckDB update based on whether buffer is provided
        if let Some(buffer) = buffer {
            // Update the collection in RAM buffer
            let weapons_formatted = if !grenade_stats.weapons_damaged.is_empty()
                && grenade_stats.weapons_damaged.len()
                    == grenade_stats.weapons_damaged_num_hits.len()
            {
                let formatted_parts: Vec<String> = grenade_stats
                    .weapons_damaged
                    .iter()
                    .zip(grenade_stats.weapons_damaged_num_hits.iter())
                    .map(|(w, h)| format!("{}({})", w, h))
                    .collect();
                format!("[{}]", formatted_parts.join(" - "))
            } else {
                String::new()
            };

            let updated = buffer.update_with_tickbytick(
                &collection.collection_type,
                &collection.folder,
                &collection.demo_name.trim_end_matches(".dem"),
                collection.collection_num,
                &util_thrown,
                self.config.grenade_trajectory_mode,
                grenade_stats.hits as u32,
                grenade_stats.misses as u32,
                grenade_stats.hit_rate,
                &weapons_formatted,
            );

            if !updated {
                eprintln!(
                    "Warning: Failed to update collection {} in buffer",
                    collection.collection_num
                );
            }

            buffer.record_assets(assets);
        } else {
            // Queue DuckDB update for batched processing (legacy path)
            self.queue_duckdb_update(collection, &util_thrown, &grenade_stats, duckdb_updates)?;

            // The legacy master CSV is only maintained on this path. It reads and rewrites
            // the entire file per collection, so running it in the buffered batch pipeline
            // made every collection pay an O(file) round trip for an artefact nothing in
            // this repository reads - DuckDB has been the system of record since
            // master_writer switched to "DuckDB only".
            self.update_master_file(collection, &grenade_stats)?;
        }

        Ok(ProcessResult {
            collection_num: collection.collection_num,
            collection_type: collection.collection_type.clone(),
            output_path: npz_path,
            records_count: grouped_records.values().map(|v| v.len()).sum(),
        })
    }

    /// Describe a freshly written output file for the `tick_assets` table.
    ///
    /// Size and checksum are read back from the file that actually landed, so the recorded
    /// row describes disk rather than intent. If the file cannot be read the asset is
    /// marked failed rather than recorded as complete with unknown contents.
    fn describe_asset(
        &self,
        collection: &Collection,
        path: &std::path::Path,
        format: AssetFormat,
        format_version: i32,
    ) -> TickAsset {
        let (size_bytes, checksum, status) =
            match interface::models::tick_asset::checksum_file(path) {
                Ok((size, sum)) => (size, sum, AssetStatus::Complete),
                Err(e) => {
                    eprintln!(
                        "Warning: wrote {} but could not read it back: {}",
                        path.display(),
                        e
                    );
                    (0, String::new(), AssetStatus::Failed)
                }
            };

        TickAsset {
            demo_name: collection.demo_name.trim_end_matches(".dem").to_string(),
            collection_num: collection.collection_num as i32,
            collection_type: collection.collection_type.clone(),
            folder: collection.folder.clone(),
            format,
            format_version,
            path: path.to_string_lossy().to_string(),
            size_bytes,
            checksum,
            status,
            grenade_traj: self.config.grenade_trajectory_mode as i32,
        }
    }

    /// Determine if a collection should be processed based on type filters
    fn should_process_collection(&self, collection: &Collection) -> bool {
        self.config
            .should_process_collection_type(&collection.collection_type)
    }

    /// Calculate the tick range for processing based on padding configuration.
    ///
    /// A full-round export begins at the authoritative `round_freeze_end`
    /// event. Stationary play after that tick is live gameplay and must not be
    /// discarded based on when an individual player first moves.
    ///
    /// The round bounds are read off the collection itself rather than looked up in
    /// `rounds`: both are populated from the same `RoundInfo` in `collection_converter`,
    /// so a lookup can only ever return the value already in hand - while adding a
    /// "round not found" path that would drop the whole collection.
    fn calculate_tick_range(&self, collection: &Collection) -> Result<(u32, u32)> {
        if self.config.pad_ticks == 0 {
            let tick_start = collection.round_freeze_end;

            // Modified: RoundEndTick + 450 - 3 (was -2, now -3 for 1 less tick)
            let tick_end = collection.round_end_tick.saturating_add(450).saturating_sub(3);

            Ok((tick_start, tick_end))
        } else {
            // Integer padding mode - parse 1 less tick than before
            let padding = self.config.pad_ticks as u32;
            let tick_start = collection.start_kill_tick.saturating_sub(padding);
            // Modified: EndKillTick + padding - 3 (was -2, now -3 for 1 less tick)
            let tick_end = collection
                .end_kill_tick
                .saturating_add(padding)
                .saturating_sub(3);

            Ok((tick_start, tick_end))
        }
    }

    /// Get the list of SteamIDs to track for this collection
    fn get_tracked_steamids(
        &self,
        collection: &Collection,
        collection_data: &KillCollectionData,
    ) -> Vec<u64> {
        let mut steamids = Vec::new();

        // Always track the killer
        steamids.push(collection.steam_id);

        if self.config.track_all_players {
            // Track all players
            for player in &collection_data.players {
                if !steamids.contains(&player.steam_id) {
                    steamids.push(player.steam_id);
                }
            }
        } else {
            // Track only killer and victims
            if let Some(details) = collection_data
                .collection_details
                .get(&collection.collection_num)
            {
                for detail in details {
                    if !steamids.contains(&detail.victim_steamid) {
                        steamids.push(detail.victim_steamid);
                    }
                }
            }
        }

        steamids
    }

    /// Generate the NPZ output file path using a shortened naming convention
    /// Format: {TYPE}_{DEMONAME}_{COLLECTIONNUM}.npz
    /// Outputs to the same directory as CSV files
    fn generate_npz_output_path(
        &self,
        collection: &Collection,
        _collection_data: &KillCollectionData,
    ) -> Result<PathBuf> {
        // Strip ALL extensions from demo_name (e.g., "file.dem.gz" -> "file")
        use std::path::Path;
        let mut demo_name = collection.demo_name.as_str();
        while let Some(stem) = Path::new(demo_name).file_stem().and_then(|s| s.to_str()) {
            if stem == demo_name {
                break; // No more extensions
            }
            demo_name = stem;
        }

        // Format: {TYPE}_{DEMONAME}_{COLLECTIONNUM}.npz
        let filename = format!(
            "{}_{}_{}.npz",
            collection.collection_type, demo_name, collection.collection_num
        );

        // Use output directory from CLI or config, otherwise use current directory
        let base_output_dir = if let Some(dir) = &self.cli_args.output_dir {
            dir.clone()
        } else if let Some(dir) = &self.config.parser_output {
            dir.clone()
        } else {
            PathBuf::from(".")
        };

        // Construct the full path: {ParserOutput}/TickByTick/{Folder}/{Type}/
        let final_path = base_output_dir
            .join("TickByTick")
            .join(&collection.folder)
            .join(&collection.collection_type)
            .join(filename);

        Ok(final_path)
    }

    /// Update the master file (preserved for compatibility with external scripts that might read it,
    /// but we can deprecate or remove if using pure DuckDB)
    /// Current state: Updates MASTER CSV if it exists.
    fn update_master_file(
        &self,
        collection: &Collection,
        grenade_stats: &super::grenade_processor::GrenadeStats,
    ) -> Result<()> {
        // Get the master file path
        let base_output_dir = if let Some(dir) = &self.cli_args.output_dir {
            dir.clone()
        } else if let Some(dir) = &self.config.parser_output {
            dir.clone()
        } else {
            PathBuf::from(".")
        };

        let master_file_path = base_output_dir.join("KillCollectionMaster").join(format!(
            "{}_{}_Master.csv",
            collection.collection_type, collection.folder
        ));

        // Only update if the master file exists
        if !master_file_path.exists() {
            // Master file doesn't exist yet, skip update
            return Ok(());
        }

        // Lock the master file for thread-safe writing
        let entry = self
            .master_file_lock
            .entry(master_file_path.clone())
            .or_insert_with(|| Arc::new(Mutex::new(())));
        let lock = Arc::clone(entry.value());
        let _guard = lock.lock().unwrap();

        use std::fs::OpenOptions;
        use std::io::{BufRead, BufReader, Seek, SeekFrom, Write};

        let mut file = OpenOptions::new()
            .read(true)
            .write(true)
            .open(&master_file_path)?;
        let reader = BufReader::new(&mut file);

        let mut lines: Vec<String> = reader.lines().collect::<Result<_, _>>()?;
        let mut found_collection = false;
        let mut header_line_idx = None;
        let mut in_kill_collections = false;

        for (idx, line) in lines.iter_mut().enumerate() {
            if line == "[KILL_COLLECTIONS]" {
                in_kill_collections = true;
                continue;
            }

            if in_kill_collections && line.starts_with("Type,") {
                header_line_idx = Some(idx);
                continue;
            }

            if in_kill_collections && header_line_idx.is_some() {
                let fields: Vec<&str> = line.split(',').collect();
                if fields.len() >= 10 {
                    let steamid = fields.get(9).unwrap_or(&"");
                    let demo_name = fields.get(10).unwrap_or(&"");
                    let round_str = fields.get(18).unwrap_or(&"");

                    if *steamid == collection.steam_id.to_string()
                        && demo_name.trim_end_matches(".dem")
                            == collection.demo_name.trim_end_matches(".dem")
                        && *round_str == collection.round.to_string()
                    {
                        found_collection = true;

                        // Convert fields to owned Strings to avoid borrow issues
                        let mut new_fields: Vec<String> =
                            fields.iter().map(|s| s.to_string()).collect();

                        while new_fields.len() < 33 {
                            new_fields.push(String::new());
                        }

                        // Format util_thrown
                        let util_thrown_str = format!("[{}]", grenade_stats.util_thrown.join(";"));
                        let weapons_damaged_str =
                            format!("[{}]", grenade_stats.weapons_damaged.join(";"));
                        let weapons_damaged_num_hits_str = format!(
                            "[{}]",
                            grenade_stats
                                .weapons_damaged_num_hits
                                .iter()
                                .map(|h| h.to_string())
                                .collect::<Vec<_>>()
                                .join(";")
                        );

                        new_fields[24] = "1".to_string(); // Parsed
                        new_fields[25] = self.config.grenade_trajectory_mode.to_string(); // TrajMode
                                                                                          // new_fields[26] is Tag (keep existing)
                        new_fields[27] = grenade_stats.hits.to_string(); // Hits
                        new_fields[28] = grenade_stats.misses.to_string(); // Misses
                        new_fields[29] = format!("{:.3}", grenade_stats.hit_rate); // HitRate
                        new_fields[30] = util_thrown_str; // UtilThrown
                        new_fields[31] = weapons_damaged_str; // WeaponsDamaged
                        new_fields[32] = weapons_damaged_num_hits_str; // WeaponsDamagedNumHits

                        *line = new_fields.join(",");
                        break;
                    }
                }
            }
        }

        if found_collection {
            file.seek(SeekFrom::Start(0))?;
            file.set_len(0)?;
            for line in lines {
                writeln!(file, "{}", line)?;
            }
            file.flush()?;
        }

        Ok(())
    }

    /// Queue a DuckDB update for batched processing
    fn queue_duckdb_update(
        &self,
        collection: &Collection,
        util_thrown: &str,
        grenade_stats: &super::grenade_processor::GrenadeStats,
        duckdb_updates: &mut HashMap<PathBuf, Vec<DuckDBUpdate>>,
    ) -> Result<()> {
        // Get the DuckDB file path
        let base_output_dir = if let Some(dir) = &self.cli_args.output_dir {
            dir.clone()
        } else if let Some(dir) = &self.config.parser_output {
            dir.clone()
        } else {
            PathBuf::from(".")
        };

        let duckdb_file_path = base_output_dir.join("KillCollectionMaster").join(format!(
            "{}_{}.duckdb",
            collection.collection_type, collection.folder
        ));

        // Only queue if the DuckDB file exists
        if !duckdb_file_path.exists() {
            return Ok(());
        }

        // Format weapons damaged hits
        // weapons_damaged: [ak47, glock]
        // weapons_damaged_num_hits: [8, 2]
        // Output: [ak47(8) - glock(2)]
        let mut weapons_formatted = String::new();
        if !grenade_stats.weapons_damaged.is_empty()
            && grenade_stats.weapons_damaged.len() == grenade_stats.weapons_damaged_num_hits.len()
        {
            let formatted_parts: Vec<String> = grenade_stats
                .weapons_damaged
                .iter()
                .zip(grenade_stats.weapons_damaged_num_hits.iter())
                .map(|(w, h)| format!("{}({})", w, h))
                .collect();
            weapons_formatted = format!("[{}]", formatted_parts.join(" - "));
        }

        // Create update record
        let update = DuckDBUpdate {
            demo_name: collection.demo_name.trim_end_matches(".dem").to_string(),
            collection_num: collection.collection_num,
            util_thrown: util_thrown.to_string(),
            traj_mode: self.config.grenade_trajectory_mode,
            hits: grenade_stats.hits as u32,
            misses: grenade_stats.misses as u32,
            hit_rate: grenade_stats.hit_rate,
            weapons_formatted,
        };

        // Add to batch for this DuckDB file
        duckdb_updates
            .entry(duckdb_file_path)
            .or_insert_with(Vec::new)
            .push(update);

        Ok(())
    }

    /// Apply all batched DuckDB updates efficiently with graceful error handling
    fn apply_batched_duckdb_updates(
        &self,
        duckdb_updates: HashMap<PathBuf, Vec<DuckDBUpdate>>,
    ) -> Result<()> {
        if duckdb_updates.is_empty() {
            return Ok(());
        }

        use duckdb::Connection;

        for (duckdb_file_path, updates) in duckdb_updates {
            if updates.is_empty() {
                continue;
            }

            // Lock the DuckDB file for thread-safe writing
            let entry = self
                .master_file_lock
                .entry(duckdb_file_path.clone())
                .or_insert_with(|| Arc::new(Mutex::new(())));
            let lock = Arc::clone(entry.value());
            let _guard = lock.lock().unwrap();

            // Open connection once for all updates to this file
            let conn = match Connection::open(&duckdb_file_path) {
                Ok(c) => c,
                Err(e) => {
                    eprintln!(
                        "Warning: Failed to open DuckDB file {}: {}",
                        duckdb_file_path.display(),
                        e
                    );
                    continue;
                }
            };

            // Begin transaction for batch update
            if let Err(e) = conn.execute("BEGIN TRANSACTION", []) {
                eprintln!("Warning: Failed to begin transaction: {}", e);
                continue;
            }

            // Prepare update statement using correct column names (TickData and GrenadeTraj)
            let mut stmt = match conn.prepare(
                "UPDATE kill_collections 
                 SET TickData = ?, GrenadeTraj = ?, util_thrown = ?,
                     hits = ?, misses = ?, hit_rate = ?, weapons_formatted = ?
                 WHERE demo_name = ? AND collection_num = ?",
            ) {
                Ok(s) => s,
                Err(e) => {
                    eprintln!("Warning: Failed to prepare DuckDB statement: {}", e);
                    let _ = conn.execute("ROLLBACK", []);
                    continue;
                }
            };

            let mut total_updated = 0;
            let mut failed_updates = 0;

            // Execute all updates
            for update in &updates {
                let result = stmt.execute(duckdb::params![
                    1i64,                    // TickData = 1 (Parsed)
                    update.traj_mode as i64, // GrenadeTraj
                    &update.util_thrown,
                    update.hits,
                    update.misses,
                    update.hit_rate,
                    &update.weapons_formatted,
                    &update.demo_name,
                    update.collection_num as i64,
                ]);

                match result {
                    Ok(rows) => {
                        if rows > 0 {
                            total_updated += 1;
                        } else {
                            failed_updates += 1;
                        }
                    }
                    Err(e) => {
                        eprintln!(
                            "Warning: Error updating collection {}: {}",
                            update.collection_num, e
                        );
                        failed_updates += 1;
                    }
                }
            }

            drop(stmt);

            // Commit transaction
            if let Err(e) = conn.execute("COMMIT", []) {
                eprintln!("Warning: Failed to commit transaction: {}", e);
                continue;
            }

            println!(
                "✓ DuckDB update: {} - {}/{} collections updated",
                duckdb_file_path.file_name().unwrap().to_string_lossy(),
                total_updated,
                updates.len()
            );

            if failed_updates > 0 {
                eprintln!(
                    "  Note: {} updates didn't match existing collections",
                    failed_updates
                );
            }
        }

        Ok(())
    }
}

#[allow(dead_code)]
#[derive(Debug)]
pub struct ProcessResult {
    pub collection_num: u32,
    pub collection_type: String,
    pub output_path: PathBuf,
    pub records_count: usize,
}

/// Detect ticks where the killer switched weapons.
/// Only includes switches where the previous weapon was held for at least 8 ticks.
pub fn detect_weapon_switches(records: &[TickRecord]) -> Vec<i32> {
    if records.is_empty() {
        return Vec::new();
    }

    let mut switch_ticks = Vec::new();
    let mut current_weapon = &records[0].weapon;
    let mut weapon_tick_count = 1;

    for record in records.iter().skip(1) {
        if record.weapon == *current_weapon {
            // Same weapon, increment count
            weapon_tick_count += 1;
        } else {
            // Weapon changed - check if previous weapon was held for at least 8 ticks
            if weapon_tick_count >= 8 {
                switch_ticks.push(record.tick);
            }

            // Start tracking new weapon
            current_weapon = &record.weapon;
            weapon_tick_count = 1;
        }
    }

    switch_ticks
}
