# Radar Test App - iced 0.14

This is a standalone test application for the CS:GO replay radar viewer using iced 0.14.

## Setup

The app expects the following directory structure:

```
radar_iced14_test/
├── radar/              # Radar images and config files
│   ├── de_nuke_radar_psd.png
│   └── de_nuke.txt
├── data/               # NPZ replay files
│   └── *.npz
└── src/
```

## Creating Sample Data

Since there are no NPZ files in the main project, you need to create or copy one:

1. Copy any NPZ file from your demoparser_rust output to `data/ACE_1-0acee85c-0fa6-4689-b3ea-1785c1c006dd_4.npz`
2. Or use the demoparser_rust to generate a new NPZ file

## Building

```bash
cargo build --release
```

Or use the fast build script:
```bash
.\build_fast.bat
```

## Running

```bash
.\target\release\radar_test.exe
```

## Features

- Player position visualization
- Team colors (CT=blue, T=orange)
- Timeline scrubbing
- Play/pause controls
- Speed adjustment (0.5x, 1x, 2x, 4x)
- Shot visualization

## Note

Currently the radar background image is not displayed - only player markers are shown. This is a known limitation that will be addressed.
