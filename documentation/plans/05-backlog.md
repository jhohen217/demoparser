# Plan 05 — Backlog

Independent items, roughly in value order. None block the other plans.

---

## 5.1 Repair the workspace test suite — **DONE** (commit `896a7fc`)

**[verified]** `cargo test --workspace` did not merely fail — it failed to *compile* in
three crates, so the suite had been unrunnable.

Resolved: all five compilation breakages fixed as listed below. Two tests turned out to be
wrong once actually running — `test_load_valid_file` asserted that 2 KB of zeros is a valid
demo, when `validate()` gates on the Source 2 magic; and the `DemoFile::load` doctest
imported a crate path that does not exist. Suite now passes at 58 tests, exit 0.

This session found three kill flags (`attackerblind`, `thrusmoke`, `noscope`) that had been
silently `false` because the parser matched separated spellings that CS2 never emits. They
surfaced only by dumping raw event field names from a real demo. Nothing in the repo could
have caught that, and nothing can catch the next one either.

Scope (all mechanical, ~30 minutes):

- No `[dev-dependencies]` section exists in either `Cargo.toml`; `tempfile` was never added
  (`KillCollectionMaster/src/cleanup.rs:555`, `src/tick_by_tick/demo_loader.rs:459`)
- `KillCollection` has no `Default` impl but `src/collection_buffer.rs:181` uses
  `..Default::default()`
- `src/collection_buffer.rs:174-175` — `u32` where `i32` is expected
- `col_total` missing from three `KillCollection` initialisers in
  `KillCollectionMaster/src/validation.rs` (lines 677, 725, 773)
- `src/tick_by_tick/data_processing.rs:438,448` reference `ProcessingConfig.target_steamid`,
  now `debug_output` / `data_offset`

~~**Recommendation: do this first, before any plan.**~~ Done first, as recommended. Every
subsequent plan is now regression-testable.

## 5.2 `m_bDucked` forces every parse single-threaded

**[verified + measured]** `CCSPlayerPawn.CCSPlayer_MovementServices.m_bDucked` is in
upstream's `NON_MULTITHREADABLE_PROPS` (`src/parser/src/maps.rs:1161+`), so
`check_multithreadability` returns `false` and `ParsingMode::Normal` silently falls through
to the single-threaded second pass. It is the **only** prop of the 42 in
`create_wanted_properties()` that trips this — confirmed by evaluating the real (post
`rm_user_friendly_names`) list.

| prop list | player | grenade | total |
|---|---|---|---|
| current (mt=false) | 1.91s | 3.68s | 5.59s |
| without `m_bDucked` (mt=true) | 0.24s | 0.84s | **1.08s** |

Not free: it feeds `TickRecord.crouching` → S2R bit 11
(`src/tick_by_tick/data_processing.rs:379`, `s2r_output.rs:610`). All other crouch props are
also in the exclusion set, so there is no drop-in substitute.

Options:
- Derive crouch from the button mask already collected (IN_DUCK bit) — that is *input*
  rather than resulting state, so approximate.
- Keep it and accept single-threaded parses.

Note this matters far less after [02-parse-once-per-demo.md](02-parse-once-per-demo.md),
which reduces it from a per-collection cost to a per-demo one. It also partly overlaps with
batch-level Rayon: per-parse threading wins most on single-demo runs and at the tail of a
batch. **Recommendation: defer until after plan 02, then re-measure.**

## 5.3 Retire the velocity-offset search

**[verified]** `src/tick_by_tick/velocity_processing.rs` is still used by
`data_processing.rs` (mouse velocity). The audit's objection is to searching neighbouring
positions in an interleaved global dataframe rather than accessing velocity per
SteamID/tick.

**Fix:** derive or index velocity per player-tick sequence. Easier after plan 02, which
already restructures how per-collection slices are produced.

## 5.4 Upstream data already decoded but discarded

**[verified]** Field names confirmed against real demos on patches 13984 and 14055. The
`player_death` event carries these, all currently dropped:

`hitgroup`, `dmg_health`, `dmg_armor`, `distance`, `assister_name`, `assister_steamid`,
`assister_team_num`, `assistedflash`, `dominated`, `revenge`

Purely additive — new `Kill` fields, no behaviour change. `hitgroup` is the most likely to
be wanted for collection filtering.

Note `attackerinair` is present on 14055 but **not** on 13984, so treat it as optional.

## 5.5 `round_start_tick` warmup artifact

**[verified]** On the test demo, round 1 has `start_tick = 0` because no `round_start` event
exists between tick 0 and the first `round_end` at 3865 — that first round is the knife
round. Anchoring exports to `round_freeze_end` sidestepped this for the export *start*, but
`round_start_tick` is still written as `0` into NPZ, S2R and DuckDB, so consumers reading
round bounds from the output still see the artifact.

## 5.6 `PlayerInfo.index` ordering differs between metadata paths

**[verified]** `player_md` is scoreboard order; the `roster` fallback is steamid-sorted
(upstream builds it from a `BTreeMap`). So `index` → player differs on demos that use the
fallback. Matching is by steamid/name so it is mostly cosmetic, but the index is written
into collections.

## 5.7 `csgoproto/build.rs` is not reproducible

**[reported]** Clones GameTracking-CS2 on every rebuild and requires `PROTOC` configured
externally. Affects anyone doing a clean build.

## 5.8 Unguarded `as u32` casts on tick values

**[verified]** `src/collection_converter.rs:59-61,110-112` cast `i32` tick values to `u32`
without checking. `build_rounds` cannot currently produce negatives, so there is no live
defect — but a negative would wrap to ~4 billion and request an enormous tick range rather
than failing.
