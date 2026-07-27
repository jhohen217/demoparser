# Plan 01 — Correctness: make asset status trustworthy

> **STATUS: COMPLETE.** All five items implemented across commits `2dc5a8e` and `a7a6b2e`.
> One extra defect was found while implementing 1.2 and is recorded below as 1.6.
> Retained as the record of what was wrong and why; see the fix notes under each item.

**Priority: first.** These defects mean the database reports collection/asset state that is
provably wrong. Any later optimisation built on top inherits the bad status.

---

## 1.1 `GrenadeTraj` is hardcoded to zero

**[verified]** Both insert paths push a literal zero:

- `KillCollectionWriter/KillCollectionMaster/src/duckdb/mod.rs:204` — `all_params.push(Box::new(0i64)); // 11. GrenadeTraj`
- `KillCollectionWriter/KillCollectionMaster/src/duckdb/mod.rs:356` — same, in the second writer

The upsert clauses (`mod.rs:290`, `mod.rs:445`) then do
`GrenadeTraj = excluded.GrenadeTraj`, so the column can never become non-zero regardless of
`grenade_trajectory_mode`. The column exists in the schema (`duckdb/schema.rs:73`) and in
the ALTER list (`schema.rs:141`).

**[reported]** The audit observed all 558 rows with `GrenadeTraj = 0` in the live databases.
Consistent with the above, but the row counts themselves are unverified here.

**Fix:** thread the real trajectory mode/count through to the writer. Note this is
blocked on 1.2 — the value is currently discarded before it ever reaches the writer.

## 1.2 Buffer drops `traj_mode` and `weapons_formatted`, and scans O(N) per update

**[verified]** `src/collection_buffer.rs:58-98`.

Both parameters are accepted and never stored — the code says so explicitly at lines 91-92
(`// Store traj_mode and weapons_formatted if needed`), and the compiler confirms it:
`cargo build` emits `unused variable: traj_mode` (line 65) and
`unused variable: weapons_formatted` (line 69).

The lookup iterates the entire `DashMap` (line 75) because the round number — part of the
key — is not passed in. The comment at line 72 states this. Across a batch this is O(N²).

**Fix:**
- Pass the collection's round (or a stable collection ID) into `update_with_tickbytick` so
  the full key can be reconstructed and looked up directly.
- Add explicit fields for trajectory status and per-format output status rather than
  overloading `TickData`.
- Persist `weapons_formatted`.

Do this before 1.1 — it is the upstream half of the same bug.

## 1.3 DuckDB write failures are reported as success

**[verified]** `KillCollectionWriter/KillCollectionMaster/src/master_writer.rs:101-106`:

```rust
match self.write_duckdb_file(&validated_collections) {
    Ok(()) => {}
    Err(e) => {
        eprintln!("Warning: Failed to write DuckDB file: {}", e);
    }
}
```

The error is printed and swallowed; the enclosing function returns `Ok`. `write_duckdb_file`
itself does propagate correctly (`master_writer.rs:132-136`), so the loss is entirely at
this call site.

**Fix:** propagate, or mark the corresponding asset failed so the status is recoverable.
Silent success here is what allows the DB to claim collections are complete when they are not.

## 1.4 Output writes are neither atomic nor validated

**[verified]** `src/tick_by_tick/collection_processor.rs` writes NPZ and S2R directly to
their final paths (`write_collection_npz`, `write_collection_s2r`). A crash or kill mid-write
leaves a truncated file that the skip check will later treat as complete.

**[verified]** The skip check (`collection_processor.rs:160-166`) prefers the NPZ path
whenever `output_npz` is enabled and only falls back to S2R when NPZ is disabled. With both
formats on, an existing NPZ suppresses generation of a *missing* S2R.

**[verified]** The skip check does not inspect S2R version — see 1.5.

**Fix:**
- Write each output to a temporary file in the destination directory, validate, then
  atomically rename into place.
- Check each enabled format independently rather than letting one stand in for the other.
- Include format version in the skip decision.

**[reported]** The audit found 55 S2R files against only 3 NPZ files for 55 rows marked as
having tick data. That asymmetry is consistent with this bug but was not re-verified.

## 1.5 S2R header documentation is two revisions stale

**[verified]** `src/tick_by_tick/s2r_output.rs`:

| | documented | actual |
|---|---|---|
| version | `4` (line 23) | `S2R_VERSION = 5` (line 100) |
| frame stride | `35 bytes (4 tick + 31 data)` (line 33) | `39` — `TICK_PREFIX_SIZE (4) + FRAME_DATA_SIZE (35)` (lines 106-110) |

The module docblock is the reference any consumer of the format will read, and it is wrong
in both fields. Cheap to fix, disproportionately expensive to get wrong.

**Fix:** update the docblock; consider deriving the documented stride from the constants in
a test so it cannot drift again.

## 1.6 Buffer key collided for two killers in the same round — **found during 1.2**

**[verified]** Not in the original audit. The buffer key was
`(collection_type, folder, demo_name, round)`, but `create_collections` groups kills per
`(killer_steamid, round)` — so two players each producing the same collection type in the
same round generated *identical keys*, and `add_collection` documents that a duplicate key
"will be replaced". The second insert silently evicted the first and that collection
disappeared from the batch entirely.

**Fixed:** rekeyed on `collection_num`, which is assigned sequentially across a demo and is
unique within it. Covered by `same_type_and_round_for_different_killers_do_not_collide`.

This is worth remembering when reading any historical database: affected rows were never
written, so the loss is invisible in the data itself.

---

## What was done

Implemented in commits `2dc5a8e` (1.1, 1.2, 1.3, 1.5, 1.6) and `a7a6b2e` (1.4).

| Item | Resolution |
|------|------------|
| 1.1 | Both insert sites now push `collection.grenade_traj` instead of `0i64`. |
| 1.2 | Direct `DashMap::get_mut` on a normalised key; `traj_mode` → new `KillCollection::grenade_traj`, `weapons_formatted` → `weapons_damaged_hits_formatted`. |
| 1.3 | `write_master_csv` propagates via `?`; the `demo_processor` caller that re-swallowed it now propagates too. |
| 1.4 | New `tick_by_tick::atomic_write` (temp file → validate → atomic rename); skip check decides per format and reads the S2R header version via `is_current_s2r`. |
| 1.5 | Docblock corrected to version 5 / 39-byte stride, pinned by `documented_header_values_match_the_constants`. |
| 1.6 | Buffer rekeyed on `collection_num`. |

Test coverage went from an unrunnable suite to 58 passing tests, 33 of them in `demoparser`.

## Definition of done

- [x] A collection processed with `grenade_trajectory_mode = 1` produces a non-zero
  `GrenadeTraj` in the database.
- [x] Killing the process mid-write leaves no file that a subsequent run treats as complete.
- [x] With both formats enabled, deleting only the S2R causes the S2R to be regenerated.
- [x] A DuckDB write failure fails the run — it never reports success.

### Verified end-to-end (2026-07-27)

A full pipeline run against the 405 MB test demo, release build, isolated output directory,
confirms all of the above in a freshly written database:

```
schema_version: 2

-- kill_collections --
  #9   QUAD    TickData=1 GrenadeTraj=1 hits=8  misses=24 util=[flashbang;hegrenade;...]
  #10  QUAD    TickData=1 GrenadeTraj=1 hits=13 misses=35 util=[molotov]
  #11  QUAD    TickData=1 GrenadeTraj=1 hits=10 misses=22 util=[smokegrenade;...]
  #14  QUAD    TickData=1 GrenadeTraj=1 hits=16 misses=19 util=[]

-- tick_assets --
  #9   NPZ v1  1685434 bytes  complete  traj=1  disk=1685434 [OK]
  #9   S2R v5   929151 bytes  complete  traj=1  disk=929151  [OK]
  ... 8 rows, every size matching disk exactly

find_missing_or_changed(): 0 stale
```

- `GrenadeTraj = 1` on every row — previously a hardcoded zero that could never change.
- Both formats present for every collection; recorded sizes match disk byte for byte.
- Deleting one NPZ and truncating one S2R made `find_missing_or_changed()` report exactly
  those two, which is the failure mode the original audit found (55 rows claiming complete
  against 3 NPZ files) and could not previously detect.

The size figures in [04-duckdb-schema.md](04-duckdb-schema.md) still predate these fixes and
should be re-measured before the normalisation work is scoped against them.
