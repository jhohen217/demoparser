# RAM Unzip Implementation

## Overview
The RAM Unzip feature allows decompressed demo files to be cached in memory and reused across both parsing phases (collection writing and tick-by-tick writing), eliminating redundant decompression operations.

## Problem Solved
Previously, with the initial RAM unzip implementation, demos were being decompressed **twice**:
1. Once during collection writing phase (DemoProcessor)
2. Once again during tick-by-tick writing phase (DemoFile)

This doubled the decompression overhead instead of providing the intended performance benefit.

## Solution Architecture

### 1. Thread-Safe Demo Cache (`src/demo_cache.rs`)
- Uses `DashMap` for lock-free concurrent access
- Stores decompressed data as `Arc<Vec<u8>>` for efficient sharing
- Provides global singleton instance via `Lazy` initialization
- Key operations:
  - `cache_demo()` - Store decompressed data
  - `get_cached_demo()` - Retrieve cached data
  - `clear_cache()` - Free memory between batches
  - `cache_stats()` - Monitor memory usage

### 2. DemoProcessor Integration
**File:** `interface/src/core/demo_processor/parser.rs`

```rust
// Check cache first
if let Some(cached) = demoparser::demo_cache::get_cached_demo(demo_path) {
    println!("Using cached decompressed demo: {}", demo_path);
    cached_demo = cached;
    &cached_demo
} else {
    // Decompress and cache
    demo_bytes = Self::decompress_to_memory(demo_path)?;
    cached_demo = demoparser::demo_cache::cache_demo(demo_path.to_string(), demo_bytes);
    &cached_demo
}
```

### 3. DemoFile Integration
**File:** `src/tick_by_tick/demo_loader.rs`

```rust
// Try cache before decompressing
if let Some(cached) = crate::demo_cache::get_cached_demo(&path_str) {
    println!("Using cached decompressed demo: {}", path.display());
    let buffer = (*cached).clone();
    // Use cached buffer
}
```

### 4. Memory Management
**File:** `src/lib.rs`

Cache is cleared after each batch completes:
```rust
if config.ram_unzip {
    let (count, size) = demo_cache::cache_stats();
    if count > 0 {
        println!("Clearing demo cache: {} entries, {:.2} MB", 
                 count, size as f64 / (1024.0 * 1024.0));
        demo_cache::clear_cache();
    }
}
```

## Configuration

### config.ini
```ini
[Paths]
ram_unzip = true
```

### UI
A checkbox labeled "RAM Unzip" is available in the CollectionBrowser UI below the scratch disc directory field.

## Performance Benefits

### When `ram_unzip = true`:
1. **Decompression happens once** per demo per batch
2. **Both phases reuse** the same in-memory data
3. **No disk I/O** for temporary decompressed files
4. **Memory is freed** between batches to prevent accumulation

### Expected Output:
```
RAM decompressing and caching: demo.dem.gz
Using cached decompressed demo: demo.dem.gz
Clearing demo cache: 12 entries, 450.25 MB
```

## Memory Footprint
- **During batch**: ~150-200 MB per demo (varies by demo size)
- **Between batches**: 0 MB (cache cleared)
- **Trade-off**: Higher peak memory vs. faster processing

## Dependencies Added
- `once_cell = "1.19"` - For lazy static initialization
- `dashmap = "5.5.3"` - For thread-safe concurrent map

## Files Modified
1. `src/demo_cache.rs` (new) - Cache implementation
2. `src/lib.rs` - Module registration and cleanup
3. `src/Cargo.toml` - Dependencies
4. `interface/src/core/demo_processor/parser.rs` - Cache integration
5. `src/tick_by_tick/demo_loader.rs` - Cache integration
6. `CollectionBrowser/src/control_panel.rs` - UI checkbox
7. `CollectionBrowser/src/message.rs` - Message variant
8. `CollectionBrowser/src/app.rs` - Message handler
9. `CollectionBrowser/src/config.rs` - Config field
10. `config/mod.rs` - Shared config field

## Usage
1. Enable via UI checkbox or set `ram_unzip = true` in config.ini
2. Process demos normally
3. Monitor console output for cache hits/misses
4. Observe that decompression only happens once per demo

## Testing
To test the implementation:
```bash
cd src\demoparser_rust
cargo build --release
```

Then run a parsing job with `ram_unzip=true` and verify:
- Console shows "RAM decompressing and caching" once per demo
- Console shows "Using cached decompressed demo" on second access
- Console shows "Clearing demo cache" between batches
- Demos parse successfully without "DemoEndsEarly" errors
