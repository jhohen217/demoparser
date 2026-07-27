# Progress Log — demoparser_rust

> **Format:** Rolling log, newest entries at the top.  
> Use this file to track decisions made, features shipped, and work in progress across sessions.  
> When this file gets long, archive it as `progresslog_01.md` and start a fresh `progresslog_00.md`.

---

## 2026-05-05

### Session Summary
Reviewed the S2R format implementation and current output directory architecture. Wrote two new documentation files.

### Completed
- **S2R format documented** → `documentation/S2R_FORMAT.md`  
  Full byte-level reference covering all 8 blocks (Header, Players, Meta JSON, Frames, Kill Events, Util Events, Trajectories, Weapon Fire), version history v2–v5, flags bitfield, and comparison to NPZ.

- **Output directory pipeline planned** → `documentation/pipelines/OUTPUT_DIRECTORY_PIPELINE.md`  
  Captures the new architecture: AUTO default → Documents folder, "Save DB to Demo Dir" mode, per-demo-directory database roots (`E_MyDemos_database/`), merge-safe naming, scratch disc integration, demo path relinking, and a 6-phase implementation roadmap.

### Key Decisions Made
- **S2R is the primary tick-by-tick format.** NPZ is optional (kept for Python tooling).
- **DuckDB is still the collection metadata database** — not replaced, but the write path was changed to buffered/batched in a prior session.
- **New DB root naming rule:** `{DriveLetter}_{FolderLabel}_database/` where `FolderLabel` is the last path segment of the demo directory (root drives use the drive letter itself).
- **Merge-safe by design:** Every DuckDB and every S2R subfolder path includes the folder label, so two database roots can be combined into one output directory with zero collisions.
- **Output field shows `AUTO` placeholder** (blank = system Documents folder).
- **"Save DB to Demo Dir" checkbox** routes output to sit beside the demo source, allowing multi-root batch output across drives simultaneously.

### Architecture Snapshot (current state)
```
{parser_output}/
├── KillCollectionMaster/
│   ├── {TYPE}_{folder}.duckdb
│   └── {TYPE}_{folder}_Master.csv   ← legacy, may deprecate
└── TickByTick/
    └── {folder}/
        └── {TYPE}/
            ├── {TYPE}_{demo}_{num}.s2r
            └── {TYPE}_{demo}_{num}.npz  ← optional
```

### Architecture Target (planned)
```
{DriveLetter}_{FolderLabel}_database/
├── {TYPE}_{FolderLabel}.duckdb
└── {TYPE}/
    └── {FolderLabel}/
        ├── {TYPE}_{demo}_{num}.s2r
        └── {TYPE}_{demo}_{num}.npz  ← optional
```

### In Progress / Next Steps
- [ ] Phase 1: Output directory UI changes (`AUTO` placeholder, "Save DB to Demo Dir" checkbox, Browse → Documents)
- [ ] Phase 2: `derive_db_root_name()` function + path construction updates
- [ ] Phase 3: DuckDB `manifest_info` provenance columns
- [ ] Phase 4: Scratch disc → final copy step in batch processor
- [ ] Decide: deprecate `KillCollections/` CSV files entirely?

---

## Log Archive Reference

| File | Session Range | Notes |
|------|--------------|-------|
| `progresslog_00.md` | 2026-05-05 → present | Current file |


