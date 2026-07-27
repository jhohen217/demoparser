//! Main binary for the demoparser_rust project
//!
//! This binary provides a command-line interface for processing CS2 demo files
//! and generating master files (DuckDB) and tick-by-tick data (NPZ/DuckDB).

use std::collections::HashMap;
use std::env;
use std::process;
use std::sync::{Arc, Mutex};

use anyhow::Result;
use indicatif::{ProgressBar, ProgressStyle};

use config::AppConfig;
use demoparser::{run_parsing, utils, ProgressEvent};

#[tokio::main]
async fn main() -> Result<()> {
    let args: Vec<String> = env::args().collect();

    // Parse command line arguments
    let (arg_map, input_paths) = utils::parse_arguments(&args);

    // Check for required input paths
    if input_paths.is_empty() {
        utils::print_usage(&args[0]);
        process::exit(1);
    }

    println!("Processing {} input paths...", input_paths.len());

    // Load configuration
    let mut config = AppConfig::load()?;

    // Apply command line arguments to override config
    if let Some(padding) = arg_map.get("padding") {
        if let Ok(padding_value) = padding.parse::<i32>() {
            println!("Using padding value from command line: {}", padding_value);
            config.parser.pad_ticks = padding_value;
        } else if padding == "all" {
            println!("Using full round padding (from freeze time end to round end)");
            config.parser.pad_ticks = 0;
        }
    }
    if arg_map.contains_key("overwrite") {
        config.parser.overwrite = true;
        println!("Overwrite mode enabled from command line.");
    }
    if arg_map.contains_key("no-s2r") {
        config.parser.output_s2r = false;
        println!("S2R output disabled from command line (--no-s2r).");
    }

    let thread_count = config.get_optimal_threads();
    let parser_output = &config.paths.parser_output;

    println!("Using {} threads for parallel processing", thread_count);
    println!("Output directory: {}", parser_output.display());

    // Progress bar management
    let progress_bar = Arc::new(Mutex::new(None::<ProgressBar>));
    let pb_clone = progress_bar.clone();

    // Stats tracking for final print
    let stats = Arc::new(Mutex::new(HashMap::new()));

    let stats_clone = stats.clone();

    let (batch_results, tbt_results) = run_parsing(
        input_paths,
        config.clone(),
        move |event| {
            match event {
                ProgressEvent::Started { total_files, total_batches: _ } => {
                    println!("Found {} demo files to process", total_files);
                    // Handle unarchived demos logic printing is inside run_parsing/helper mostly
                    // We can print more if needed
                },
                ProgressEvent::BatchStarted { batch_num, total_batches, file_count: _ } => {
                    // Initialize progress bar for batch
                     let pb = ProgressBar::new(total_batches as u64);
                     pb.set_style(
                        ProgressStyle::default_bar()
                            .template("[{elapsed_precise}] {bar:40.cyan/blue} {pos:>3}/{len:3} batches {msg}")
                            .unwrap()
                            .progress_chars("##-")
                    );
                    pb.set_position((batch_num - 1) as u64);
                    pb.set_message("processing");
                    
                    if let Ok(mut lock) = pb_clone.lock() {
                        *lock = Some(pb);
                    }
                },
                ProgressEvent::BatchCompleted { batch_num, total_batches, demos_count, collections_count, elapsed } => {
                    if let Ok(lock) = pb_clone.lock() {
                         if let Some(ref pb) = *lock {
                             pb.inc(1);
                             pb.set_message(format!("batch {}/{}", batch_num, total_batches));
                             if batch_num == total_batches {
                                 pb.finish_with_message("completed");
                             }
                         }
                    }
                    
                    println!("Batch {} completed in {:.2}s - {} demos, {} collections", 
                        batch_num, elapsed, demos_count, collections_count);
                },
                ProgressEvent::DemoProcessed { filename: _ } => {
                     // Could update a spinner or sub-bar if we wanted complex UI, 
                     // but CLI implementation in main.rs was simpler: just single bar for batches
                     // and printing individual checks inside batch which is hard to replicate exactly 
                     // unless we pass a sub-bar.
                     // The library emits this event per demo.
                     // For now, we skip printing per-demo to avoid spamming unless we use a MultiProgress
                },
                ProgressEvent::Error { path, error } => {
                    eprintln!("Error processing {}: {}", path.display(), error);
                },
                ProgressEvent::Finished { total_successful, total_failed, elapsed } => {
                    println!();
                    println!("=== PROCESSING COMPLETED ===");
                    println!("Total processing time: {:.2}s", elapsed);
                    println!("Demos processed successfully: {}", total_successful);
                    println!("Demos failed: {}", total_failed);
                    
                    let mut s = stats_clone.lock().unwrap();
                    s.insert("successful", total_successful);
                    s.insert("failed", total_failed);
                },
                // Ignore granular events for CLI (or could implement detailed progress bars but simplified for now)
                ProgressEvent::UnzippedFile { .. } | 
                ProgressEvent::CollectionWritingProgress { .. } | 
                ProgressEvent::TickWritingProgress { .. } => {}
            }
        },
        None, // No collection filter for CLI full processing
        None  // No cancellation token for CLI
    ).await?;

    // Print extended stats from results (since callback doesn't carry full results structs)
    if batch_results.total_aces > 0 || batch_results.total_quads > 0 {
        // Check any stats
        println!("\n--- Kill Collection Processing Complete ---");
        println!(
            "Total Collections Found [+{} ACES][+{} QUAD][+{} TRIPLE][+{} MULTI][+{} DOUBLE]",
            batch_results.total_aces,
            batch_results.total_quads,
            batch_results.total_triples,
            batch_results.total_multis,
            batch_results.total_doubles
        );
    }

    if !tbt_results.is_empty() {
        let mut tbt_counts = HashMap::new();
        for result in &tbt_results {
            *tbt_counts
                .entry(result.collection_type.as_str())
                .or_insert(0) += 1;
        }
        println!("Tick-by-tick processing summary: {} ACEs, {} QUADs, {} TRIPLES, {} MULTIs, {} DOUBLES, {} SINGLES",
            tbt_counts.get("ACE").unwrap_or(&0),
            tbt_counts.get("QUAD").unwrap_or(&0),
            tbt_counts.get("TRIPLE").unwrap_or(&0),
            tbt_counts.get("MULTI").unwrap_or(&0),
            tbt_counts.get("DOUBLE").unwrap_or(&0),
            tbt_counts.get("SINGLE").unwrap_or(&0)
        );
    }

    if !batch_results.errors.is_empty() {
        println!();
        println!("=== ERRORS ===");
        for (path, error) in &batch_results.errors {
            println!("❌ {}: {}", path.display(), error);
        }
    }

    // Auto-close check
    if config.batch.autoclose {
        println!("\nAuto-closing application...");
    } else {
        println!("\nPress Enter to exit...");
        let mut input = String::new();
        let _ = std::io::stdin().read_line(&mut input);
    }

    Ok(())
}
