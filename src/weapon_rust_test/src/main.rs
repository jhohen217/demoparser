//! Weapon skin parser CLI application
//! 
//! Extracts weapon skin and sticker information from CS2 demo files
//! for specific players and tick ranges.

use anyhow::Result;
use clap::Parser;
use weapon_skin_parser::{ParserConfig, WeaponSkinParser, SkinCsvWriter, print_skins_table};

#[derive(Parser)]
#[command(name = "weapon-skin-parser")]
#[command(about = "Extract weapon skins and stickers from CS2 demo files")]
#[command(version = "1.0")]
struct Args {
    /// Path to the demo file
    #[arg(short, long, default_value = r"D:\test4\1-1b284e17-e8de-4644-bf3d-19c705f5a08b.dem")]
    demo: String,

    /// Target player's SteamID
    #[arg(short, long, default_value = "76561198280387009")]
    steamid: u64,

    /// Start tick for analysis
    #[arg(long, default_value = "146894")]
    start_tick: i32,

    /// End tick for analysis
    #[arg(long, default_value = "154253")]
    end_tick: i32,

    /// Output CSV file path
    #[arg(short, long, default_value = "weapon_skins.csv")]
    output: String,

    /// Skip console table output
    #[arg(long, default_value = "false")]
    quiet: bool,
}

fn main() -> Result<()> {
    let args = Args::parse();

    // Print banner
    println!("🔫 CS2 Weapon Skin Parser v1.0");
    println!("═══════════════════════════════════");
    println!();

    // Create parser configuration
    let config = ParserConfig {
        demo_path: args.demo,
        steamid: args.steamid,
        start_tick: args.start_tick,
        end_tick: args.end_tick,
        output_path: args.output.clone(),
    };

    // Print configuration
    println!("Configuration:");
    println!("  📁 Demo file: {}", config.demo_path);
    println!("  👤 SteamID: {}", config.steamid);
    println!("  ⏱️  Tick range: {} - {} ({} ticks)", 
        config.start_tick, 
        config.end_tick, 
        config.end_tick - config.start_tick + 1
    );
    println!("  💾 Output: {}", config.output_path);
    println!();

    // Validate demo file exists
    if !std::path::Path::new(&config.demo_path).exists() {
        eprintln!("❌ Error: Demo file not found: {}", config.demo_path);
        eprintln!("   Please check the file path and try again.");
        std::process::exit(1);
    }

    // Validate tick range
    if config.start_tick >= config.end_tick {
        eprintln!("❌ Error: Start tick must be less than end tick");
        std::process::exit(1);
    }

    println!("🔍 Starting demo analysis...");
    println!();

    // Parse weapon skins
    let parser = WeaponSkinParser::new(config);
    let skins = match parser.parse_weapon_skins() {
        Ok(skins) => skins,
        Err(e) => {
            eprintln!("❌ Error parsing demo: {}", e);
            eprintln!("   This could be due to:");
            eprintln!("   • Corrupted or invalid demo file");
            eprintln!("   • Unsupported demo format");
            eprintln!("   • Missing player data for the specified SteamID");
            eprintln!("   • Invalid tick range");
            std::process::exit(1);
        }
    };

    // Check if any skins were found
    if skins.is_empty() {
        println!("⚠️  No weapon skins found for the specified parameters.");
        println!("   This could mean:");
        println!("   • The player didn't use any skinned weapons in the tick range");
        println!("   • The SteamID doesn't match any player in the demo");
        println!("   • The tick range doesn't contain relevant data");
        println!();
        println!("💡 Try:");
        println!("   • Verifying the SteamID is correct");
        println!("   • Expanding the tick range");
        println!("   • Checking the demo file contains the expected player");
        
        // Still create an empty CSV file
        let csv_writer = SkinCsvWriter::new(args.output);
        if let Err(e) = csv_writer.write_skins(&skins) {
            eprintln!("❌ Error writing CSV: {}", e);
            std::process::exit(1);
        }
        
        return Ok(());
    }

    // Display results
    println!("✅ Analysis complete! Found {} unique weapon skins:", skins.len());

    // Print table unless quiet mode
    if !args.quiet {
        print_skins_table(&skins);
    }

    // Write to CSV
    let csv_writer = SkinCsvWriter::new(args.output);
    if let Err(e) = csv_writer.write_skins(&skins) {
        eprintln!("❌ Error writing CSV: {}", e);
        std::process::exit(1);
    }

    println!("🎉 Successfully completed weapon skin analysis!");
    
    // Show some statistics
    let weapons_count = skins.iter().map(|s| &s.weapon).collect::<std::collections::HashSet<_>>().len();
    let skins_with_stickers = skins.iter().filter(|s| !s.stickers.is_empty()).count();
    
    println!();
    println!("📊 Statistics:");
    println!("  • {} unique weapon types", weapons_count);
    println!("  • {} weapon skins total", skins.len());
    println!("  • {} skins with stickers", skins_with_stickers);
    
    Ok(())
}
