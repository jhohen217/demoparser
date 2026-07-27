//! Utility functions for CLI interaction and file discovery
//!
//! Provides helper functions for user prompts, file discovery,
//! and argument parsing.

use std::collections::HashMap;
use std::fs;
use std::io::{self, Write};
use std::path::PathBuf;

/// Prompt user to resume previous job (CLI mode)
#[allow(dead_code)]
pub fn prompt_resume_job() -> bool {
    print!("Previous job found. Resume? [Y/n]: ");
    io::stdout().flush().unwrap();

    let mut input = String::new();
    io::stdin().read_line(&mut input).unwrap();

    let input = input.trim().to_lowercase();
    input.is_empty() || input == "y" || input == "yes"
}

/// Parse command line arguments into a map and list of input paths
pub fn parse_arguments(args: &[String]) -> (HashMap<String, String>, Vec<PathBuf>) {
    let mut arg_map = HashMap::new();
    let mut input_paths = Vec::new();

    let mut i = 1;
    while i < args.len() {
        if args[i].starts_with("--") {
            let key = args[i].trim_start_matches("--").to_string();
            if i + 1 < args.len() && !args[i + 1].starts_with("--") {
                arg_map.insert(key, args[i + 1].clone());
                i += 2;
            } else {
                arg_map.insert(key, "true".to_string());
                i += 1;
            }
        } else {
            // Positional argument (treat as a demo file or directory)
            input_paths.push(PathBuf::from(&args[i]));
            i += 1;
        }
    }

    (arg_map, input_paths)
}

/// Find all demo files from provided paths
pub fn find_demo_files(input_paths: &[PathBuf]) -> anyhow::Result<Vec<PathBuf>> {
    let mut entries = Vec::new();

    for path in input_paths {
        if !path.exists() {
            eprintln!("Warning: Path not found, skipping: {}", path.display());
            continue;
        }

        if path.is_dir() {
            let dir_entries = fs::read_dir(path)?
                .filter_map(|entry| entry.ok())
                .map(|entry| entry.path())
                .filter(|p| {
                    matches!(
                        p.extension().and_then(|s| s.to_str()),
                        Some("dem") | Some("gz") | Some("zst")
                    )
                });
            entries.extend(dir_entries);
        } else if path.is_file() {
            if matches!(
                path.extension().and_then(|s| s.to_str()),
                Some("dem") | Some("gz") | Some("zst")
            ) {
                entries.push(path.to_path_buf());
            } else {
                eprintln!(
                    "Warning: Unsupported file type, skipping: {}",
                    path.display()
                );
            }
        }
    }

    Ok(entries)
}

/// Print usage information
pub fn print_usage(program_name: &str) {
    eprintln!(
        "Usage: {} <demo_paths...> [--padding <number>]",
        program_name
    );
    eprintln!();
    eprintln!("Arguments:");
    eprintln!("  demo_paths...   One or more paths to demo files (.dem, .gz, .zst) or directories containing them.");
    eprintln!();
    eprintln!("Options:");
    eprintln!("  --padding <number>   Number of ticks to pad before and after the collection.");
    eprintln!();
    eprintln!("Master files will be created in the configured ParserOutput directory.");
}
