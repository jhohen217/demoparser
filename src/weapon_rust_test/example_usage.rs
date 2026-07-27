//! Example usage of the weapon skin parser
//! 
//! This demonstrates how to use the weapon skin parser library
//! to extract weapon skin and sticker information from CS2 demo files.

use weapon_skin_parser::{ParserConfig, WeaponSkinParser, SkinCsvWriter, print_skins_table};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    println!("🔫 CS2 Weapon Skin Parser Example");
    println!("=================================");
    
    // Create a custom configuration
    let config = ParserConfig {
        demo_path: r"D:\test4\1-1b284e17-e8de-4644-bf3d-19c705f5a08b.dem".to_string(),
        steamid: 76561198280387009,
        start_tick: 146894,
        end_tick: 154253,
        output_path: "example_weapon_skins.csv".to_string(),
    };
    
    println!("Configuration:");
    println!("  Demo: {}", config.demo_path);
    println!("  SteamID: {}", config.steamid);
    println!("  Ticks: {} - {}", config.start_tick, config.end_tick);
    println!();
    
    // Parse weapon skins
    println!("Parsing demo file...");
    let parser = WeaponSkinParser::new(config);
    
    match parser.parse_weapon_skins() {
        Ok(skins) => {
            println!("✅ Found {} unique weapon skins!", skins.len());
            
            // Display results in a table
            print_skins_table(&skins);
            
            // Write to CSV
            let csv_writer = SkinCsvWriter::new("example_output.csv".to_string());
            csv_writer.write_skins(&skins)?;
            
            // Show some example skin data
            if !skins.is_empty() {
                println!("Example weapon skin data:");
                for (i, skin) in skins.iter().take(3).enumerate() {
                    println!("  {}. {} | {} | Stickers: {}", 
                        i + 1, 
                        skin.weapon, 
                        skin.paint_name, 
                        skin.format_stickers()
                    );
                }
            }
        }
        Err(e) => {
            println!("❌ Error parsing demo: {}", e);
            println!("This is expected if the demo file doesn't exist at the specified path.");
        }
    }
    
    Ok(())
}
