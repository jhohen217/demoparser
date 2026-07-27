use clap::Parser;
use std::path::PathBuf;
use std::fs;
use anyhow::Result;

mod header_parser;
mod error;

use header_parser::DemoHeaderParser;

#[derive(Parser)]
#[command(name = "demoparser_header")]
#[command(about = "A simple CS2 demo header parser")]
#[command(version = "0.1.0")]
struct Cli {
    /// Path to the demo file
    #[arg(help = "Path to the CS2 demo file")]
    demo_file: PathBuf,
    
    /// Pretty print the JSON output
    #[arg(short, long, help = "Pretty print JSON output")]
    pretty: bool,
}

fn main() -> Result<()> {
    let cli = Cli::parse();
    
    // Read the demo file
    let demo_bytes = fs::read(&cli.demo_file)?;
    
    // Parse header
    let mut parser = DemoHeaderParser::new();
    let header = parser.parse_header(&demo_bytes)?;
    
    // Output JSON
    let json_output = if cli.pretty {
        serde_json::to_string_pretty(&header)?
    } else {
        serde_json::to_string(&header)?
    };
    
    println!("{}", json_output);
    Ok(())
}
