# Radar Test App - egui

This is a CS:GO replay radar viewer using **egui** with full zoom, pan, and rotation support.

## Why egui?

The iced version had difficulty with coordinate transformations for zoom/pan. **egui provides native 2D transform support** that makes these operations straightforward and performant.

## Features

✅ **Working zoom and pan** - Scroll wheel to zoom, middle mouse or Shift+drag to pan
✅ **Player lock** - Follow the killer's position automatically
✅ **Camera rotation lock** - Rotate view so killer always faces "up"
✅ Player position visualization with team colors (CT=blue, T=orange)
✅ Timeline scrubbing with play/pause
✅ Speed adjustment (0.5x, 1x, 2x, 4x)
✅ Shot visualization with decay effects
✅ Radar background image overlay

## Controls

- **Mouse wheel**: Zoom in/out (0.5x to 10x)
- **Middle mouse drag** or **Shift + Left drag**: Pan the view
- **Player Lock checkbox**: Auto-center on killer
- **Cam Lock checkbox**: Rotate view so killer faces up
- **Reset View button**: Reset zoom and pan to defaults
- **Timeline slider**: Scrub through the replay
- **Play/Pause button**: Start/stop playback
- **Speed buttons**: Adjust playback speed

## Setup

The app expects the following directory structure:

```
radar_egui_test/
├── radar/              # Radar images and config files
│   ├── de_nuke_radar_psd.png
│   └── de_nuke.txt
├── data/               # NPZ replay files
│   └── ACE_*.npz
└── src/
```

### Creating Sample Data

Copy any NPZ file from your demoparser_rust output to:
```
data/ACE_1-0acee85c-0fa6-4689-b3ea-1785c1c006dd_4.npz
```

Or use demoparser_rust to generate a new NPZ file.

## Building

Fast debug build:
```bash
.\build_fast.bat
```

Or manually:
```bash
cargo build --release
```

## Running

```bash
.\target\debug\radar_test.exe
```

Or for release build:
```bash
.\target\release\radar_test.exe
```

## Technical Details

### Transform System

egui's native coordinate transform support allows us to easily apply:
1. **Zoom**: Scale the entire scene from center point
2. **Pan**: Translate the view (disabled when player lock is active)
3. **Rotation**: Rotate around killer position (cam lock feature)

The transform pipeline:
```
World coords → Radar coords → Apply rotation → Apply zoom → Apply pan → Screen coords
```

### File Structure

- `main.rs` - Entry point, creates eframe window
- `app.rs` - Main application loop and state management
- `radar_view.rs` - Radar rendering with egui Painter and transforms
- `playbar.rs` - Timeline and control widgets
- `npz_loader.rs` - NPZ data loading (copied from iced version)
- `radar_config.rs` - Radar config parser (copied from iced version)

## Comparison with iced Version

| Feature | iced 0.14 | egui 0.29 |
|---------|-----------|-----------|
| Zoom | ❌ Manual math, buggy | ✅ Native transforms |
| Pan | ❌ Manual math, buggy | ✅ Native transforms |
| Rotation | ❌ Manual math, buggy | ✅ Native transforms |
| Performance | Good | Excellent |
| Code complexity | High | Low |
| Mouse handling | Complex | Simple |

## Dependencies

- `eframe 0.29` - egui framework with windowing
- `egui 0.29` - Immediate mode GUI
- `image 0.24` - Image loading
- `ndarray 0.15` - Array operations
- `ndarray-npy 0.8` - NPZ file loading
- `anyhow 1.0` - Error handling
- `serde 1.0` + `serde_json 1.0` - JSON parsing

## Known Limitations

- Requires NPZ file with specific structure (from demoparser_rust)
- Hardcoded data path (can be changed in app.rs)
- No timeline playback tick subscription yet (implemented via manual timing)

## Future Enhancements

- [ ] Add zoom to cursor position instead of center
- [ ] Add minimap overview
- [ ] Add player name labels
- [ ] Add weapon information display
- [ ] Export replay as video/GIF
