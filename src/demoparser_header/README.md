# Demo Header Parser

A simple Rust program that parses CS2 demo file headers and outputs the information as JSON.

## Features

- Parses CS2 demo file headers (PBDEMS2 format)
- Outputs header information as JSON
- Supports both regular and compressed demo frames
- Pretty-printing option for readable output

## Usage

```bash
# Parse a demo and output compact JSON
cargo run -- path/to/demo.dem

# Parse a demo and output pretty-formatted JSON
cargo run -- path/to/demo.dem --pretty
```

## Example Output

```json
{
  "header": {
    "client_name": "SourceTV Demo",
    "allow_clientside_entities": true,
    "map_name": "de_inferno",
    "server_name": "Valve Counter-Strike 2 us_east Server (srcds3007-iad1.123.218)",
    "allow_clientside_particles": true,
    "demo_file_stamp": "PBDEMS2\u0000",
    "demo_version_guid": "8e9d71ab-04a1-4c01-bb61-acfede27c046",
    "fullpackets_version": "2",
    "addons": "",
    "network_protocol": "14094",
    "demo_version_name": "valve_demo_2",
    "game_directory": "/opt/srcds/cs2/csgo_v2000587/csgo"
  }
}
```

## Building

```bash
cargo build --release
```

## Error Handling

The program handles various error conditions:
- Invalid demo file formats
- Corrupted or truncated files  
- Source 1 demo files (not supported)
- IO errors

## Dependencies

- `csgoproto` - Protocol buffer definitions for CS2 demo files
- `prost` - Protocol buffer support
- `serde` - Serialization framework
- `serde_json` - JSON serialization  
- `snap` - Snappy compression support
- `clap` - Command line argument parsing
