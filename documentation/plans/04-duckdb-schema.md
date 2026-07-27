# Plan 04 — DuckDB schema

> **STATUS: steps 1 and 2 done.**
>
> - **Step 1 — versioned migrations** (`1fb0b53`). `schema_migrations` table,
>   `SCHEMA_VERSION`, columns diffed against `information_schema` instead of ~24 blind
>   `ALTER`s with discarded errors on every connection.
> - **Step 2 — `tick_assets`** (migration v2), wired end to end: written by
>   `collection_processor`, carried through `CollectionBuffer`, flushed by
>   `batch_processor` into the same database under the same lock. Includes
>   `find_missing_or_changed()` for reconciling the database against disk.
>
> Steps 3–6 (normalised `demos`/`rounds`/`collections`/`kills`, compatibility view,
> collapsing the per-type files) remain. Note this plan's size figures were measured
> against databases written by the pre-fix code and should be re-measured.

Largest change here, and the least urgent. Depends on
[01-correctness.md](01-correctness.md) having established what truthful asset status means.

---

## Problems with the current design

**[verified] One database file per collection type per folder.**
`master_writer.rs:117-121` builds the path as `{TYPE}_{folder}.duckdb`, so ACE / DOUBLE /
TRIPLE / … each get their own file — even though `type` is already a column in
`kill_collections` (`duckdb/schema.rs`). The split buys nothing and multiplies fixed
per-database overhead.

**[reported]** The audit measured ~22.6 MB across four database files for 558 rows, with
the delimiter-encoded array fields accounting for only ~257,000 characters. So the overhead
is dominated by maintaining several small DuckDB files rather than by the array text.
Not re-verified here — it depends on local output directories.

**[verified] Wide, text-encoded schema.** `duckdb/schema.rs:62+` stores `weapons`,
`weapons_id`, `kill_ticks`, `victims_index` as delimiter-joined strings, forcing Rust-side
parsing of semicolon-separated values for any analysis.

**[verified] Weak column types.** Steam IDs as `TEXT`; `created_at` as `TEXT` with no
`updated_at`; completion flags as `INTEGER`; `hit_rate` stored alongside `hits`/`misses`
and free to disagree with them.

**[verified] Ad-hoc migrations.** `schema.rs:138-144` keeps a list of columns and attempts
`ALTER TABLE` for each, ignoring the resulting errors, on every connection. There is no
schema version.

**[verified] Hardcoded resource limits.** `schema.rs:4-18` sets
`PRAGMA memory_limit = '4GB'` and `PRAGMA threads = 4` on *every* connection, independent of
how many connections the batch pipeline opens concurrently or what the machine has.

---

## Target design

One database per dataset/folder, with `type` as a column. Normalised tables:

| Table | Contents |
|---|---|
| `demos` | map, game version, path, demo fingerprint, parser version |
| `rounds` | round number, start / freeze-end / end ticks |
| `collections` | killer, type, round, summary statistics |
| `kills` | one row per kill — victim, weapon, tick, positions, angles |
| `tick_assets` | format, version, path, size, checksum, completion status |

This removes the encoded arrays and the repeated per-collection values, and lets DuckDB
aggregate kills directly instead of Rust parsing strings.

### Type changes

- Steam IDs → `UBIGINT`
- `created_at` → `TIMESTAMP`, plus a separate `updated_at`
- completion flags → `BOOLEAN`, or a proper asset-status enum
- weapons / kill data → child rows, or DuckDB `LIST`/`STRUCT`
- `hit_rate` → derive from `hits`/`misses`, do not store
- add `schema_version`, parser git commit, S2R version, timing-semantics version

### Keep tick streams out of the database

Large NPZ/S2R payloads stay on disk. `tick_assets` stores path, checksum, size and version —
not blobs.

### Compatibility

Provide a view reproducing the current wide `kill_collections` shape so existing tools
(CollectionBrowser, Python scripts) keep working through the transition.

---

## Sequencing

1. Introduce `schema_version` and a real migration path — replaces the
   ignore-every-ALTER-error approach and is a prerequisite for everything else.
2. Add `tick_assets` (versioned, checksummed). This is the payoff item from plan 01: it
   makes NPZ/S2R/trajectory status trustworthy and independently queryable per format.
3. Add normalised `demos` / `rounds` / `collections` / `kills`, dual-writing alongside the
   wide table.
4. Move readers onto the compatibility view, then onto the normalised tables.
5. Collapse the per-type database files into one per folder.
6. Drop the wide table once nothing reads it directly.

Steps 1–2 are independently valuable and can ship well before the rest.

## Also worth fixing here

**[verified]** Metadata refresh parses weapon strings in Rust and inserts totals one row at
a time. Once `kills` exists this becomes a single SQL aggregation.

**[verified]** Replace the hardcoded pragmas with values derived from the application's
resource budget — this interacts with `max_concurrent_files` in
[03-memory-and-io.md](03-memory-and-io.md).

## Definition of done

- One database per folder; `type` queried as a column.
- `tick_assets` reports per-format, per-version status that matches what is on disk.
- Kill-level questions answerable in SQL with no Rust string parsing.
- Schema changes go through versioned migrations, not blind `ALTER TABLE`.
- Existing tools work unchanged via the compatibility view.
