# Output Directory Pipeline — Design Plan

> **Status:** Planning / Not yet implemented  
> **Created:** 2026-05-05  
> **Related docs:** `documentation/S2R_FORMAT.md`, `documentation/progresslog_00.md`

---

## Overview

This document defines the planned output directory architecture for the demoparser pipeline. The goal is to make output location flexible and user-friendly while keeping the data model self-describing, merge-safe, and co-locatable with source demos.

---

## Output Directory Resolution (Priority Order)

The system resolves where to write output using the following priority chain:

```
1. "Save DB to Demo Dir" mode (if checkbox ticked)
   → Output goes beside the demo source directory
   
2. Custom path (if user specified a valid path via Browse)
   → Use exactly that path as the root output dir
   
3. AUTO / Default
   → C:/Users/{user}/Documents/DemoParser/
   
4. Fallback (Documents unavailable or path invalid)
   → Program executable directory
```

---

## UI Design

### Output Directory Field
- Placeholder text: **`AUTO`** (not an actual stored value — blank means auto-resolve)
- Browse button: opens file picker defaulting to the user's `Documents` folder first
- Field is **disabled/greyed** when "Save DB to Demo Dir" is active

### "Save DB to Demo Dir" Checkbox
- When ticked: output database root is created **adjacent to the demo directory being parsed**
- Allows a large multi-directory batch to output to **multiple roots simultaneously** (one per demo source dir)
- When unticked: single output root is used (custom or AUTO)

---

## Database Root Naming Convention

Each demo source directory maps to a uniquely named **database root folder**. The name is derived from the drive letter and the final folder segment of the demo path.

### Naming Rules

| Demo source path | DB root folder name | Folder label used inside |
|---|---|---|
| `E:\` (root drive only) | `E_database` | `E` |
| `E:\MyDemos\` | `E_MyDemos_database` | `MyDemos` |
| `D:\CS2\Ranked\` | `D_CS2_Ranked_database` | `Ranked` |
| `C:\Users\Name\AppData\demos\` | `C_demos_database` | `demos` |

> **Rule:** `{DriveLetter}_{FolderName}_database`  
> Root drives (no subfolder) use the drive letter as the folder label: `{DriveLetter}_database`  
> Multi-level paths: only the **last path segment** is used as the folder label, the drive letter prefixes it.

### Why This Naming
- **Merge-safe:** DuckDB filenames and S2R subfolders all include the folder label, so two database roots can be combined into one output directory with zero collisions
- **Self-describing:** The name immediately tells you which drive and folder the data came from
- **Short:** Avoids encoding the full path; only the terminal segment matters for most use cases

---

## Internal File Structure

Given demo source `E:\MyDemos\`:

```
E_MyDemos_database/
├── ACE_MyDemos.duckdb              ← DuckDB for ACE collections from MyDemos
├── 3k_MyDemos.duckdb               ← DuckDB for 3k collections from MyDemos
├── 4k_MyDemos.duckdb               ← etc.
│
├── ACE/
│   └── MyDemos/
│       ├── ACE_match001_1.s2r      ← S2R tick-by-tick replay
│       ├── ACE_match001_1.npz      ← (optional, if output_npz=true)
│       └── ACE_match002_3.s2r
│
└── 3k/
    └── MyDemos/
        └── 3k_match001_2.s2r
```

Given demo source at root `E:\`:

```
E_database/
├── ACE_E.duckdb
├── ACE/
│   └── E/
│       └── ACE_match001_1.s2r
└── ...
```

### File Naming Within Type Subfolders
```
{TYPE}_{DEMONAME_NO_EXT}_{COLLECTION_NUM}.s2r
```
All extensions are stripped from demo names (handles `.dem`, `.dem.gz`, `.dem.bz2`).

---

## DuckDB Schema Additions

Each DuckDB file should record its provenance so demos can be relinked if they move.

### New / Updated `manifest_info` Table
```sql
-- Existing columns (kept):
type, folder, total_demos, total_collections, unique_steam_ids

-- New columns to add:
demo_source_dir   TEXT    -- absolute path to the demo directory at parse time
db_root_dir       TEXT    -- absolute path to this database root folder
created_at        TEXT    -- ISO 8601 timestamp of first write
last_updated      TEXT    -- ISO 8601 timestamp of last append
```

This allows the CollectionBrowser to:
1. Warn the user if the stored `demo_source_dir` no longer exists
2. Offer a "Recalibrate" button to remap the demo path globally across the DB

---

## Scratch Disc Integration

The existing `scratch_dir` / `unzip_dir` concept maps onto this cleanly:

```
During processing:
  scratch_dir/
  └── {TYPE}_{demo}_{num}.s2r        ← write fast here first

On batch completion:
  Copy/move to final DB root:
  E_MyDemos_database/{TYPE}/MyDemos/{TYPE}_{demo}_{num}.s2r
```

- S2R files and temp decompressed demos both use the scratch dir during a parse run
- On success the batch mover copies files to their final position and removes scratch copies
- DuckDB writes go directly to the final location (they handle their own journaling)

---

## Multi-Directory Batch Output

When "Save DB to Demo Dir" is active and the user has multiple demo directories mounted:

```
Batch job: 3 demo directories
  E:\MyDemos\     → E_MyDemos_database/  (on E: drive)
  D:\OldDemos\    → D_OldDemos_database/ (on D: drive)
  C:\Downloads\   → C_Downloads_database/ (in C: user area or Documents)
```

- The batch processor maintains a map of `demo_source_dir → db_root_dir`
- Each demo parsed writes its output to the correct root
- DuckDB metadata recalculation runs once per affected DB root at end of batch

---

## Merging Databases

Because every DuckDB filename and every S2R subfolder path includes the folder label, two database roots can be **physically merged** into a single output directory:

```
Before merge:
  E_MyDemos_database/ACE_MyDemos.duckdb
  F_WorkDemos_database/ACE_WorkDemos.duckdb

After merge into shared_output/:
  shared_output/ACE_MyDemos.duckdb
  shared_output/ACE_WorkDemos.duckdb
  shared_output/ACE/MyDemos/...
  shared_output/ACE/WorkDemos/...
```

No file conflicts. The CollectionBrowser can load both DuckDB files from the same directory and present a unified collection list.

> Future work: a "Merge Databases" tool in CollectionBrowser that combines two DB roots into one and updates `manifest_info` accordingly.

---

## Demo Path Relinking

When demos are moved or the database is copied to a new machine:

1. CollectionBrowser detects that `demo_source_dir` in `manifest_info` no longer resolves
2. Shows a warning banner: *"Demo source directory not found — replay loading may fail"*
3. User clicks "Recalibrate" → picks the new demo directory
4. All `demo_name` references in `kill_collections` are validated against the new path
5. `manifest_info.demo_source_dir` is updated

S2R files themselves contain `demo_name` in their embedded meta JSON — this is the primary link. The DuckDB path is advisory.

---

## Implementation Phases

### Phase 1 — Output Directory UI + Logic
- [ ] Change output directory field placeholder to `AUTO`
- [ ] Add "Save DB to Demo Dir" checkbox to settings panel
- [ ] Implement `resolve_output_root(demo_source_dir, config) -> PathBuf` function
- [ ] Update `AppConfig` / `CollectionBrowser` config to store new output mode enum
- [ ] Browse button defaults to `Documents/DemoParser/`

### Phase 2 — Database Root Naming
- [ ] Implement `derive_db_root_name(demo_source_dir) -> (root_name, folder_label)` function
- [ ] Update all path construction code to use new structure
- [ ] Update CollectionBrowser scanner to discover `*_database/` roots and scan within them
- [ ] Update S2R/NPZ path generation in `collection_processor.rs`

### Phase 3 — DuckDB Provenance
- [ ] Add `demo_source_dir`, `db_root_dir`, `created_at`, `last_updated` to `manifest_info`
- [ ] Populate on first write and on each append
- [ ] Add schema migration for existing databases

### Phase 4 — Scratch Disc + Batch Move
- [ ] Integrate scratch-dir write → final-move step for S2R files in batch processor
- [ ] Add completion hook to batch that moves scratch files to their final DB root positions

### Phase 5 — Demo Path Relinking
- [ ] Add warning detection in CollectionBrowser when `demo_source_dir` is missing
- [ ] Implement "Recalibrate" flow

### Phase 6 — Database Merging Tool (Future)
- [ ] UI for selecting two DB roots and merging them
- [ ] Merge DuckDB tables with dedup by primary key
- [ ] Move/copy S2R subtrees

---

## Open Questions

- Should `KillCollections/{folder}/` CSV files be kept inside the new DB root, or deprecated entirely in favour of DuckDB as the sole source of truth?
- For the "custom path" mode, should we still derive per-demo-dir subfolders inside that custom path (so merging still works), or flat output everything into one pool?
- Scratch disc: should the batch mover run as a background thread or block on completion before the UI reports success?
