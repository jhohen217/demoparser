# CS2 Radar Alignment Guide

This document explains how radar coordinate transformation works in the CollectionBrowser, including how CS2's native radar format relates to player world coordinates and how it compares to other systems like Boltobserv.

## Overview

The radar system displays player positions from CS2 demo files on top of radar images. The challenge is correctly transforming **world coordinates** (where players exist in 3D space) to **radar pixel coordinates** (where they should be drawn on the 2D radar image).

## CS2 Radar Format

CS2 uses `.txt` configuration files for each map (e.g., `de_nuke.txt`) that define the radar parameters:

```
"de_nuke"
{
    "material"   "overviews/de_nuke"
    "pos_x"      "-3453"        // Upper-left corner X in world coordinates
    "pos_y"      "2887"         // Upper-left corner Y in world coordinates
    "scale"      "7"            // World units per pixel
    
    "verticalsections"          // For multi-level maps
    {
        "default"
        {
            "AltitudeMax" "10000"
            "AltitudeMin" "-495"
        }
        "lower"
        {
            "AltitudeMax" "-495"
            "AltitudeMin" "-10000"
        }
    }
}
```

### Key Parameters

- **`pos_x`, `pos_y`**: The world coordinates of the **upper-left corner** of the radar image
- **`scale`**: How many world units equal one pixel on the radar texture (resolution)
- **Radar Image Size**: CS2 radar images are always **1024×1024 pixels**

### Coordinate System

- **World Space**: CS2's 3D world uses a standard coordinate system where:
  - X increases to the right
  - Y increases forward/up (in 2D top-down view)
  - Z is altitude (vertical height)

- **Radar Space**: The radar image uses screen coordinates where:
  - X increases to the right (0 = left edge, 1024 = right edge)
  - Y increases downward (0 = top edge, 1024 = bottom edge)
  - Origin (0, 0) is at the top-left corner

## Transformation Formula

The transformation from world coordinates to radar pixels is:

```rust
// Step 1: Calculate position relative to upper-left corner (in world units)
let relative_x = world_x - pos_x;
let relative_y = pos_y - world_y;  // Note: Y is inverted!

// Step 2: Convert world units to radar texture pixels (0-1024 range)
let radar_pixel_x = relative_x / scale;
let radar_pixel_y = relative_y / scale;

// Step 3: Scale to canvas size (if displaying at different resolution)
let canvas_x = (radar_pixel_x / 1024.0) * canvas_size;
let canvas_y = (radar_pixel_y / 1024.0) * canvas_size;
```

### Why Y is Inverted

In CS2 world space, positive Y typically goes "up" or "north" on the map. However, in screen/image space, Y increases downward. Therefore:
- `pos_y` represents the **top** edge in world coordinates
- To go down the screen, we subtract world_y from pos_y

### Example with de_nuke

Given `pos_x = -3453`, `pos_y = 2887`, `scale = 7`:

**Upper-left corner** (pixel 0, 0):
- World coords: `(-3453, 2887)`
- `relative_x = -3453 - (-3453) = 0`
- `relative_y = 2887 - 2887 = 0`
- Radar pixel: `(0, 0)` ✓

**Center** (pixel 512, 512):
- World coords: `(-3453 + 512*7, 2887 - 512*7) = (131, -871)`
- `relative_x = 131 - (-3453) = 3584`
- `relative_y = 2887 - (-871) = 3758`
- Radar pixel: `(3584/7, 3758/7) ≈ (512, 537)` (approximately center)

**Bottom-right corner** (pixel 1024, 1024):
- World coords: `(-3453 + 1024*7, 2887 - 1024*7) = (3715, -4281)`
- `relative_x = 3715 - (-3453) = 7168`
- `relative_y = 2887 - (-4281) = 7168`
- Radar pixel: `(7168/7, 7168/7) = (1024, 1024)` ✓

## Multi-Level Maps (Vertical Sections)

Maps like de_nuke have multiple vertical levels (upper and lower sites). The `verticalsections` block defines altitude ranges:

```rust
// Check player altitude (Z coordinate)
if player_z >= -495.0 && player_z < 10000.0 {
    // Use "default" (upper) radar image
    use_radar_image("de_nuke_radar_psd.png");
} else if player_z >= -10000.0 && player_z < -495.0 {
    // Use "lower" radar image
    use_radar_image("de_nuke_lower_radar_psd.png");
}
```

The X/Y transformation remains the same; only the image changes based on altitude.

## Comparison with Boltobserv Format

Boltobserv uses a different parameterization:

| Parameter | CS2 Format | Boltobserv Format |
|-----------|------------|-------------------|
| Origin Point | Upper-left corner | Bottom-left corner |
| X Offset | `pos_x` (upper-left world X) | `offset.x` (distance from bottom-left to origin) |
| Y Offset | `pos_y` (upper-left world Y) | `offset.y` (distance from bottom-left to origin) |
| Scale | `scale` (world units per pixel) | `resolution` (world units per pixel) |
| Output | Pixel coordinates | Percentage (0-100%) |

### Conversion Between Formats

To convert CS2 parameters to Boltobserv format:

```rust
// Calculate bottom-left corner in world coordinates
let bottom_left_x = pos_x;
let bottom_left_y = pos_y - (1024.0 * scale);

// Boltobserv offset is distance from bottom-left to world origin
let offset_x = -bottom_left_x;
let offset_y = -bottom_left_y;
let resolution = scale;  // Same as CS2 scale
```

**Example with de_nuke:**
- CS2: `pos_x = -3453`, `pos_y = 2887`, `scale = 7`
- Bottom-left: `(-3453, 2887 - 7168) = (-3453, -4281)`
- Boltobserv: `offset_x = 3453`, `offset_y = 4281`, `resolution = 7`

## Implementation

The transformation is implemented in `radar_config.rs`:

### Main Function: `world_to_radar()`

```rust
pub fn world_to_radar(&self, world_x: f32, world_y: f32, canvas_size: f32) -> (f32, f32)
```

Transforms world coordinates to canvas pixel coordinates.

### Helper Functions

1. **`world_to_radar_percent()`**: Returns percentage (0-100%) instead of pixels, useful for debugging
2. **`to_boltobserv_params()`**: Converts CS2 format to Boltobserv format for comparison
3. **`get_section_for_altitude()`**: Determines which radar layer to use based on Z coordinate

## Debugging Tips

If players appear misaligned on the radar:

1. **Check the scale**: Ensure `scale` value in the .txt file matches the actual radar image resolution
2. **Verify pos_x/pos_y**: These should match the upper-left corner of the playable area
3. **Test with known positions**: Use spawn points or bomb sites with known coordinates
4. **Use percentage output**: Call `world_to_radar_percent()` to get values that should be 0-100%
5. **Verify image dimensions**: Radar images must be 1024×1024 pixels

### Known Good Values

- **de_nuke**: `pos_x = -3453`, `pos_y = 2887`, `scale = 7`
- Center map position should appear near pixel (512, 512)

## Testing

The `radar_config.rs` file includes comprehensive tests:

```bash
cargo test --package collection_browser
```

Tests verify:
- Corner positions (upper-left, center, bottom-right)
- Percentage output (0%, 50%, 100%)
- Canvas scaling (512, 1024, 2048 pixel canvases)
- Boltobserv conversion
- Vertical section selection

## Technical Notes

### Why Not Use In-Game Radar Settings?

CS2's in-game radar settings (e.g., `cl_radar_scale`, `cl_hud_radar_scale`) only affect the built-in HUD radar display. They **do not** change the world coordinates exposed via demo files or GameState Integration. External radar systems like this one receive raw world positions and must do their own transformation.

### Autozoom vs. Alignment

The system has two separate concepts:
1. **Alignment**: The math that places players at correct positions on the radar (this document)
2. **Autozoom**: Visual scaling/panning of the already-aligned radar to follow action (separate feature)

Autozoom is applied **after** alignment in the rendering pipeline.

## References

- CS2 Map Overview Files: `C:\demoparser\src\demoparser_rust\release\radar\*.txt`
- Implementation: `src/demoparser_rust/CollectionBrowser/src/radar_config.rs`
- Rendering: `src/demoparser_rust/CollectionBrowser/src/radar_view.rs`
- Boltobserv Reference: [GitHub - LevelVisualization](https://gitee.com/mirrors_boltgolt/boltobserv)

---

*Last Updated: December 2025*
