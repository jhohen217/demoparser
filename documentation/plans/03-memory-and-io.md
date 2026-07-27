# Plan 03 — Memory and I/O

Two unbounded-memory defects plus some I/O waste. Worth doing before
[02-parse-once-per-demo.md](02-parse-once-per-demo.md), which increases resident data.

---

## 3.1 Every uncompressed demo mmap is leaked

**[verified]** `interface/src/core/demo_processor/parser.rs:70-71`:

```rust
// Leak the mmap to get a static reference - this is safe because we process one demo at a time
Box::leak(Box::new(mmap))
```

The mapping lives until process exit. The justification in the comment ("we process one
demo at a time") does not hold for the batch pipeline, which processes demos concurrently
via Rayon. Each leaked mapping is the full demo size.

## 3.2 Cached demos are cloned back into full buffers

**[verified]** `src/tick_by_tick/demo_loader.rs:118-134`:

```rust
if let Some(cached) = interface::demo_cache::get_cached_demo(&path_str) {
    // Convert Arc<Vec<u8>> to Vec<u8> by cloning the data
    let buffer = (*cached).clone();          // full copy of the decompressed demo
```

and, on a cache miss:

```rust
interface::demo_cache::cache_demo(path_str, buffer.clone());   // second full copy
```

So a compressed demo costs two full-size allocations: one in the cache, one in the
`DemoFile`. The whole point of the `Arc` is defeated.

For a 400 MB decompressed demo this adds hundreds of megabytes per concurrent demo, on top
of 3.1.

**Fix (covers both):** have `DemoFile` own its backing and hand out a borrowed slice:

```rust
enum DemoBacking {
    Mmap(Mmap),
    Shared(Arc<Vec<u8>>),
}
```

`data(&self) -> &[u8]` matches on the variant. No leak, no full-buffer clone, and the
cached `Arc` is shared rather than copied. The same enum should replace the
`_file` / `mmap` / `buffer` / `temp_path` combination currently carried by `DemoFile`.

## 3.3 `max_concurrent_files` does not control concurrency

**[verified]** The value is parsed (`src/tick_by_tick/config_manager.rs:185-186`, default
16) and copied into config structs (`src/demo_processor.rs:43`,
`KillCollectionWriter/KillCollectionMaster/src/config.rs:46`, `config/mod.rs:52`), but no
consumer was found that uses it to gate concurrency. Actual parallelism comes from the
Rayon thread pool.

**[reported]** The audit notes a configured value of 96, which would be badly misleading if
it appears to bound memory but does not.

**Fix:** either wire it into a real memory/concurrency budget (a semaphore around demo
loading is the natural place, and becomes more important after plan 02 raises per-demo
residency), or remove it and document that Rayon governs concurrency. Leaving a setting
that looks like a safety limit but is not is the worst of the three options.

## 3.4 Legacy master CSV is rewritten per collection

**[verified]** `src/tick_by_tick/collection_processor.rs` calls `update_master_file` for
every collection (in `process_single_collection`, before the buffer/DuckDB update). When a
master CSV exists this reads and rewrites the whole file — per collection, inside the loop.

**Fix:** disable entirely on the buffered/DuckDB path. Retain behind an explicit legacy flag
only if something still consumes the CSV; the codebase already describes DuckDB as the
default (`master_writer.rs:55` — *"We default to DuckDB only now."*).

---

## Definition of done

- Peak RSS for a batch scales with concurrent demos, not with total demos processed.
- No `Box::leak` on demo data.
- A cached compressed demo is parsed without any full-size copy.
- `max_concurrent_files` either demonstrably bounds concurrency or no longer exists.
- No master CSV rewrite occurs on the DuckDB path.
