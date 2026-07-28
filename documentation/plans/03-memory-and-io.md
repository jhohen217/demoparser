# Plan 03 — Memory and I/O

> **STATUS: 3.1, 3.2 and 3.4 done** (commit `pipeline-upgrades`). **3.3 needs a decision
> from you** — see the item for the two options; the misleading documentation has been
> corrected in the meantime so the setting no longer claims to do something it doesn't.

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

## What was done

| Item | Resolution |
|------|------------|
| 3.1 | The mmap is bound to a local that outlives the parse instead of being `Box::leak`ed. |
| 3.2 | `DemoFile` now owns a `DemoBacking` enum (`Mapped`/`Shared`) and hands out a borrowed slice. Cached demos share the cache's `Arc`; `cache_demo` takes ownership and returns the handle, so the insert path no longer clones either. Two full-size copies per compressed load eliminated. |
| 3.3 | **Not implemented — needs a decision.** Documentation corrected in `config_manager.rs` and `config.ini` so it no longer claims to limit concurrency. |
| 3.4 | The master CSV rewrite now runs only on the legacy (non-buffered) path, off the batch hot path. |

## Definition of done

- [x] No `Box::leak` on demo data.
- [x] A cached compressed demo is parsed without any full-size copy.
- [x] No master CSV rewrite occurs on the buffered batch path.
- [ ] `max_concurrent_files` either demonstrably bounds concurrency or no longer exists.
- [ ] Peak RSS for a batch scales with concurrent demos, not with total demos processed —
      **still not measured.** The two copy/leak sources are gone by construction, and a full
      pipeline run over the 405 MB test demo completes successfully, but no before/after RSS
      comparison over a multi-demo batch has been taken.

## 3.3 resolved — memory-aware auto batch sizing

Neither wiring a semaphore nor deleting the setting. The batch size was already the real
concurrency control:

```rust
let batch_size = parsing_pool.current_num_threads().max(1);
```

Demos are processed one per parsing thread, so on a 24-core machine 24 decompressed demos
sit in RAM at once. That is a CPU-shaped answer to a question that is partly about memory:
a many-core, modest-RAM machine would swap, which is slower than using fewer threads.

`max_concurrent_files` now means *"how many demos in flight"*, with **0 = auto** (the new
default). `batch_sizing::choose_batch_size` takes the smaller of:

- the parsing pool size (P-core threads on hybrid CPUs), and
- `available_RAM × 0.6 / estimated_per_demo_bytes`

where the estimate uses the **largest** demo in the batch (a batch must fit even in the
worst case), assumes compressed demos expand ~4×, and adds 50% for parse working set.
Memory detection is `GlobalMemoryStatusEx`; where it is unavailable the CPU count stands.

Every run logs the decision and which constraint bound, so a surprising batch size is
diagnosable rather than mysterious. Verified on a 28-logical-processor / 63.8 GB machine:

```
auto           -> 16 demos in flight (one per parsing thread; memory is ample)
pinned to 3    -> 3 demos in flight (pinned by max_concurrent_files)
pinned to 500  -> 16 demos in flight (requested 500, reduced to the 16 parsing threads available)
```

Note 16, not 28: the parsing pool is built from P-core logical threads only, which is also
why a configured 96 previously appeared to be ignored.
