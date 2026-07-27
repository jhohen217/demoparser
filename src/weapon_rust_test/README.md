# CS2 Weapon Skin Parser

A Rust-based parser for extracting weapon skin and sticker information from CS2 demo files. This tool analyzes demo files for specific players and tick ranges to identify unique weapon skins and their associated stickers.

## Features

- **Weapon Skin Detection**: Identifies weapon definition indices and paint kit IDs to determine weapon skins
- **Sticker Support**: Extracts sticker information attached to weapons
- **Tick Range Analysis**: Analyzes specific portions of demo files by tick range
- **Player-Specific Parsing**: Targets specific players by SteamID
- **CSV Output**: Exports results to CSV format for further analysis
- **Console Display**: Shows formatted table output in the terminal

## Usage

### Command Line Interface

```bash
# Basic usage with default values
cargo run --bin weapon_skin_parser

# Custom demo file and parameters
cargo run --bin weapon_skin_parser -- \
    --demo "path/to/demo.dem" \
    --steamid 76561198280387009 \
    --start-tick 146894 \
    --end-tick 154253 \
    --output "custom_output.csv"

# Quiet mode (no console table)
cargo run --bin weapon_skin_parser -- --quiet

# Help
cargo run --bin weapon_skin_parser -- --help
```

### Default Configuration

The parser comes with default values suitable for testing:
- **Demo file**: `D:\test4\1-1b284e17-e8de-4644-bf3d-19c705f5a08b.dem`
- **SteamID**: `76561198280387009`
- **Start tick**: `146894`
- **End tick**: `154253`
- **Output file**: `weapon_skins.csv`

## Library Usage

```rust
use weapon_skin_parser::{ParserConfig, WeaponSkinParser, SkinCsvWriter};

// Create configuration
let config = ParserConfig {
    demo_path: "path/to/demo.dem".to_string(),
    steamid: 76561198280387009,
    start_tick: 146894,
    end_tick: 154253,
    output_path: "output.csv".to_string(),
};

// Parse weapon skins
let parser = WeaponSkinParser::new(config);
let skins = parser.parse_weapon_skins()?;

// Write to CSV
let csv_writer = SkinCsvWriter::new("output.csv".to_string());
csv_writer.write_skins(&skins)?;
```

## Output Format

The parser generates a CSV file with the following columns:

| Column | Description |
|--------|-------------|
| Weapon | Weapon name (e.g., "AK-47", "M4A4") |
| PaintName | Skin name (e.g., "Redline", "Asiimov") |
| Stickers | Semicolon-separated list of stickers in brackets |

### Example Output

```csv
Weapon,PaintName,Stickers
AK-47,Redline,[Sticker_123;TeamLogo_456]
M4A4,Asiimov,[]
AWP,Dragon King,[Signature_789]
```

## Weapon Mappings

The parser includes mappings for common CS2 weapons:

### Weapon Definition IDs
- `1`: Deagle
- `2`: Dual Berettas  
- `4`: Glock
- `7`: AK-47
- `9`: AWP
- `10`: FAMAS
- `13`: Galil AR
- `16`: M4A4
- `32`: P2000
- `60`: M4A1-S
- `61`: USP-S

### Paint Kit IDs
- `44`: Fire Serpent
- `150`: Case Hardened
- `179`: Dragon King
- `255`: Asiimov
- `282`: Redline

*Note: Unmapped weapons/skins will be displayed as `Weapon_{ID}` or `Paint_{ID}`*

## Properties Parsed

The parser looks for these CS2 demo properties:

### Weapon Properties
- `m_iItemDefinitionIndex`
- `CCSPlayerPawn.m_iItemDefinitionIndex`
- `unItemDefIdx`

### Skin Properties
- `m_nFallbackPaintKit`
- `CCSPlayerPawn.m_nFallbackPaintKit`
- `paint_index`

### Sticker Properties
- `stickers`
- `m_stickers`
- `weapon_stickers`

### Player Properties
- `m_steamID`
- `CCSPlayerController.m_steamID`

## Building

```bash
# Check for compilation errors
cargo check

# Build the project
cargo build

# Build in release mode
cargo build --release

# Run tests
cargo test
```

## Dependencies

- `parser`: Core CS2 demo parsing library
- `ahash`: Fast hash map implementation
- `csv`: CSV file handling
- `serde`: Serialization framework
- `anyhow`: Error handling
- `clap`: Command line argument parsing

## Error Handling

The parser handles various error conditions:

- **Missing demo file**: Validates file existence before parsing
- **Invalid tick range**: Ensures start tick < end tick
- **Parsing errors**: Comprehensive error messages for demo parsing issues
- **Missing player data**: Graceful handling when SteamID not found
- **File I/O errors**: Proper error reporting for CSV writing

## Limitations

1. **Simplified Mappings**: Only includes mappings for common weapons and skins
2. **Player Detection**: Relies on SteamID matching in demo properties
3. **Sticker Names**: May show generic `Sticker_{ID}` for unmapped stickers
4. **Demo Format**: Designed for CS2 demo format only

## Extending

To add more weapon/skin mappings:

1. Update `weapon_def_to_name()` in `demo_parser.rs`
2. Update `paint_kit_to_name()` in `demo_parser.rs`
3. Rebuild the project

## Troubleshooting

### No Skins Found
- Verify the SteamID is correct
- Check that the tick range contains relevant gameplay
- Ensure the demo file contains the expected player

### Parsing Errors
- Verify demo file integrity
- Check demo file format compatibility
- Ensure sufficient disk space for parsing

### Missing Properties
- Demo might not contain expected property names
- Try expanding the tick range
- Check if player used any skinned weapons in the analyzed period
