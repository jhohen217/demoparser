//! Batch processing utilities for handling in-memory collections
//!
//! Provides bulk insert functionality for master files and DuckDB metadata
//! recalculation for improved performance in batch scenarios.

use anyhow::Result;
use dashmap::DashMap;
use std::collections::{HashMap, HashSet};
use std::path::PathBuf;
use std::sync::{Arc, Mutex};

use crate::collection_buffer::CollectionBuffer;
use config::AppConfig;
use interface::models::collection::KillCollection;
use kill_collection_master::duckdb::DuckDBWriter;
use kill_collection_master::master_writer::MasterWriter;

// process_batch_collections_to_masters (CSV) removed.

/// Process a batch of in-memory collections to master files with bulk inserts
/// Returns a list of DuckDB files that were updated
pub fn process_batch_memory_collections_to_masters(
    collections_batch: Vec<Vec<KillCollection>>,
    config: &AppConfig,
    master_file_lock: &Arc<DashMap<PathBuf, Arc<Mutex<()>>>>,
    progress_callback: Option<&dyn Fn(usize, usize)>,
) -> Result<HashSet<PathBuf>> {
    if collections_batch.is_empty() {
        if let Some(callback) = progress_callback {
            callback(1, 1);
        }
        return Ok(HashSet::new());
    }

    // Load the kill_collection_master config
    let master_config = kill_collection_master::config::AppConfig::load()
        .map_err(|e| anyhow::anyhow!("Failed to load master config: {}", e))?;

    // Group collections by (collection_type, folder)
    let mut grouped_collections: HashMap<(String, String), Vec<KillCollection>> = HashMap::new();

    for demo_collections in collections_batch {
        for collection in demo_collections {
            let folder = collection.folder.clone();
            let key = (collection.collection_type.clone(), folder);
            grouped_collections
                .entry(key)
                .or_insert_with(Vec::new)
                .push(collection);
        }
    }

    process_grouped_collections(
        grouped_collections,
        config,
        master_file_lock,
        master_config,
        progress_callback,
    )
}

/// Helper function to process grouped collections to masters
fn process_grouped_collections(
    grouped_collections: HashMap<(String, String), Vec<KillCollection>>,
    config: &AppConfig,
    master_file_lock: &Arc<DashMap<PathBuf, Arc<Mutex<()>>>>,
    _master_config: kill_collection_master::config::AppConfig,
    progress_callback: Option<&dyn Fn(usize, usize)>,
) -> Result<HashSet<PathBuf>> {
    let mut updated_duckdb_files = HashSet::new();
    let total_groups = grouped_collections.len();
    let mut groups_processed = 0;

    // Process each group with a single bulk write
    for ((collection_type, folder), collections) in grouped_collections {
        let output_dir = config.paths.parser_output.join("KillCollectionMaster");
        let master_name = format!("{}_{}_Master.csv", collection_type, folder);
        let master_path = output_dir.join(master_name);

        let master_writer =
            MasterWriter::new(&master_path.to_string_lossy(), &collection_type, &folder)?;

        // Get lock for this master file
        let entry = master_file_lock
            .entry(master_path.clone())
            .or_insert_with(|| Arc::new(Mutex::new(())));
        let lock = Arc::clone(entry.value());

        // Bulk write all collections for this type/folder in one go (Actually just DuckDB now)
        println!(
            "  Bulk inserting {} {} collections to {}_{}...",
            collections.len(),
            collection_type,
            collection_type,
            folder
        );
        master_writer.write_master_csv(&collections, Some(&lock))?;

        // Track the updated DuckDB file
        let duckdb_path = output_dir.join(format!(
            "{}_{}.duckdb",
            collection_type.to_uppercase(),
            folder
        ));
        if duckdb_path.exists() {
            updated_duckdb_files.insert(duckdb_path);
        }

        groups_processed += 1;
        if let Some(callback) = progress_callback {
            callback(groups_processed, total_groups);
        }
    }

    Ok(updated_duckdb_files)
}

/// Recalculate metadata for all updated DuckDB files
pub fn recalculate_duckdb_metadata(
    duckdb_files: &HashSet<PathBuf>,
    master_file_lock: &Arc<DashMap<PathBuf, Arc<Mutex<()>>>>,
) -> Result<()> {
    if duckdb_files.is_empty() {
        return Ok(());
    }

    use crate::crash_logger;

    crash_logger::log_info(&format!(
        "Recalculating metadata for {} DuckDB files...",
        duckdb_files.len()
    ));
    println!(
        "Recalculating metadata for {} DuckDB files...",
        duckdb_files.len()
    );

    let mut errors = Vec::new();

    for duckdb_path in duckdb_files {
        // Extract collection type and folder from filename
        // Format: ACE_foldername.duckdb
        if let Some(filename) = duckdb_path.file_name().and_then(|n| n.to_str()) {
            let name_without_ext = filename.trim_end_matches(".duckdb");
            if let Some(underscore_pos) = name_without_ext.rfind('_') {
                let collection_type = &name_without_ext[..underscore_pos];
                let folder = &name_without_ext[underscore_pos + 1..];

                crash_logger::log_debug(&format!("Metadata recalc START: {}", filename));

                // Lock the DuckDB file for thread-safe metadata recalculation
                let entry = master_file_lock
                    .entry(duckdb_path.clone())
                    .or_insert_with(|| Arc::new(Mutex::new(())));
                let lock = Arc::clone(entry.value());
                let _guard = lock.lock().unwrap();

                let writer =
                    DuckDBWriter::new(duckdb_path.to_str().unwrap(), collection_type, folder);

                match writer.recalculate_metadata() {
                    Ok(_) => {
                        println!("  ✓ Metadata updated: {}", filename);
                        crash_logger::log_debug(&format!("Metadata recalc SUCCESS: {}", filename));
                    }
                    Err(e) => {
                        let error_msg =
                            format!("Failed to update metadata for {}: {}", filename, e);
                        eprintln!("  ✗ {}", error_msg);
                        crash_logger::log_error(&error_msg);
                        errors.push(error_msg);
                    }
                }
            }
        }
    }

    if !errors.is_empty() {
        crash_logger::log_warning(&format!(
            "Metadata recalculation completed with {} errors",
            errors.len()
        ));
        // Don't fail the entire batch for metadata errors - just log them
    }

    Ok(())
}

/// Add batch collections to the RAM buffer instead of writing to DuckDB immediately
/// This is the new approach for better performance with tickbytick processing
pub fn add_batch_collections_to_buffer(
    collections_batch: Vec<Vec<KillCollection>>,
    buffer: &CollectionBuffer,
    progress_callback: Option<&dyn Fn(usize, usize)>,
) -> Result<()> {
    if collections_batch.is_empty() {
        if let Some(callback) = progress_callback {
            callback(1, 1);
        }
        return Ok(());
    }

    let total_demos = collections_batch.len();
    let mut processed_demos = 0;

    for demo_collections in collections_batch {
        buffer.add_collections(demo_collections);
        processed_demos += 1;

        if let Some(callback) = progress_callback {
            callback(processed_demos, total_demos);
        }
    }

    let total_collections = buffer.len();
    println!("Added {} collections to RAM buffer", total_collections);

    Ok(())
}

/// Write all buffered collections to DuckDB at batch completion
/// This is called after tickbytick processing is complete
pub fn write_buffered_collections_to_duckdb(
    buffer: &CollectionBuffer,
    config: &AppConfig,
    master_file_lock: &Arc<DashMap<PathBuf, Arc<Mutex<()>>>>,
    progress_callback: Option<&dyn Fn(usize, usize)>,
) -> Result<HashSet<PathBuf>> {
    if buffer.is_empty() {
        if let Some(callback) = progress_callback {
            callback(1, 1);
        }
        return Ok(HashSet::new());
    }

    // Get completion stats
    let (completed, total) = buffer.get_completion_stats();
    println!(
        "Writing {} collections to DuckDB ({} with tickbytick data, {} without)...",
        total,
        completed,
        total - completed
    );

    // Get grouped collections from buffer
    let grouped_collections = buffer.get_grouped_collections();
    let mut grouped_assets = buffer.get_grouped_assets();

    // Load the kill_collection_master config (for potential future use)
    let _master_config = kill_collection_master::config::AppConfig::load()
        .map_err(|e| anyhow::anyhow!("Failed to load master config: {}", e))?;

    let mut updated_duckdb_files = HashSet::new();
    let total_groups = grouped_collections.len();
    let mut groups_processed = 0;

    // Write each group to DuckDB
    for ((collection_type, folder), collections) in grouped_collections {
        let output_dir = config.paths.parser_output.join("KillCollectionMaster");
        let master_name = format!("{}_{}_Master.csv", collection_type, folder);
        let master_path = output_dir.join(master_name);

        let master_writer =
            MasterWriter::new(&master_path.to_string_lossy(), &collection_type, &folder)?;

        // Get lock for this master file
        let entry = master_file_lock
            .entry(master_path.clone())
            .or_insert_with(|| Arc::new(Mutex::new(())));
        let lock = Arc::clone(entry.value());

        // Write all collections for this type/folder to DuckDB
        println!(
            "  Writing {} {} collections to DuckDB: {}_{}...",
            collections.len(),
            collection_type,
            collection_type,
            folder
        );
        master_writer.write_master_csv(&collections, Some(&lock))?;

        // Record which tick-data files were written for this group, into the same database
        // and under the same lock.
        if let Some(assets) = grouped_assets.remove(&(collection_type.clone(), folder.clone())) {
            println!("  Recording {} tick assets...", assets.len());
            master_writer.write_tick_assets(&assets, Some(&lock))?;
        }

        // Track the updated DuckDB file
        let duckdb_path = output_dir.join(format!(
            "{}_{}.duckdb",
            collection_type.to_uppercase(),
            folder
        ));
        if duckdb_path.exists() {
            updated_duckdb_files.insert(duckdb_path);
        }

        groups_processed += 1;
        if let Some(callback) = progress_callback {
            callback(groups_processed, total_groups);
        }
    }

    Ok(updated_duckdb_files)
}
