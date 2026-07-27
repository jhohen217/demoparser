# Improvement plans

Planning docs for work identified during the 2026-07-27 upstream-integration review and
the follow-up pipeline audit. Nothing here is implemented yet.

## Verification status

Each finding is tagged so implementers know what has actually been checked against the
code and what is still a report:

- **[verified]** — confirmed by reading the code at the cited location, or by a measurement
  recorded in the plan.
- **[measured]** — a number produced by running against a real demo this session.
- **[reported]** — carried over from the audit but *not* independently confirmed, usually
  because it depends on local output/data directories. Re-check before relying on it.

## Recommended order

The order is driven by trust before speed: the database currently reports asset status
that is provably wrong, so fixing that comes before making the pipeline faster.

| # | Plan | Status | Why this position |
|---|------|--------|-------------------|
| 0 | [05-backlog.md](05-backlog.md) § 5.1 — test suite | **done** | `cargo test --workspace` compiles and passes (58 tests). Everything below is now regression-testable. |
| 1 | [01-correctness.md](01-correctness.md) | **done** | The DB reported incomplete/incorrect asset status. Everything downstream inherited that. |
| 2 | [03-memory-and-io.md](03-memory-and-io.md) | **mostly done** | Leaks and full-buffer clones removed. 3.3 (`max_concurrent_files`) awaits a wire-or-remove decision. |
| 3 | [04-duckdb-schema.md](04-duckdb-schema.md) | **next** | Normalized schema + versioned `tick_assets`. Value does not depend on collection count, unlike the parse work. |
| 4 | [05-backlog.md](05-backlog.md) | partial | 5.1 done. Remaining items are smaller and independent. |
| 5 | [02-parse-once-per-demo.md](02-parse-once-per-demo.md) | **demoted** | Re-sized against the real rate of 1–2 collections per demo: ~20% average, zero for single-frag demos. See the plan header. |

This preserves the audit's own ordering (correctness → memory → parse refactor → assets →
schema). Two changes to it:

- The audit's items 4 (versioned `tick_assets`) and 5 (normalised schema) are merged into
  plan 04 as a single sequenced migration, since `tick_assets` needs the migration
  machinery anyway.
- **Repairing the workspace test suite (5.1) is recommended before all of the above.** It
  is ~30 minutes of mechanical work, and `cargo test --workspace` currently fails to
  compile in three crates — so none of this work can be regression-tested until it is done.

## Context worth knowing before starting

Two facts discovered during the review change how several of these should be approached:

**Tick ranges do not affect parse cost.** `wanted_ticks` only gates collection inside
`collect_entities`; the parser decodes the whole demo regardless. Measured: a 3,034-tick
request and a 5,797-tick request on the same 405 MB demo took 1.91s and 1.98s
respectively. Consequences: narrowing ranges buys nothing, widening them (the recent
`round_freeze_end` change) costs nothing, and the only way to win is to stop re-parsing.

**The two passes cannot currently be merged into one.** `collect_entities` returns early
both when `wanted_events` is non-empty and when `parse_projectiles` is set, so a single
pass produces *either* the player dataframe *or* events+projectiles, never both. This is
upstream behaviour, not a local design choice. See
[02-parse-once-per-demo.md](02-parse-once-per-demo.md).

**Parse cost is flat only up to a point.** Measured on a 405 MB demo: 3k ticks 2.28s,
11k 2.01s, 38k 2.51s — then 178k ticks 9.47s. Decode dominates until the collected
dataframe gets large, so "the requested tick range is free" holds for round-sized windows
and breaks at match scale. An earlier version of these docs over-generalised from two
narrow samples; do not reuse that claim without checking the width involved.

**Only 1–2 collections per demo reach stage 2.** The pipeline is deliberately two-stage: a
cheap overview parse finds and types the frags, then `should_process_collection_type` gates
which ones are worth the expensive tick-by-tick work. Any optimisation whose payoff scales
with collections-per-demo is therefore worth far less than a naive count of *generated*
collections suggests. This is what demoted plan 02.

**No end-to-end profile exists.** Every performance number in these docs is a parse-stage
microbenchmark. Nobody has measured where batch wall-clock actually goes — decompression,
the overview parse, tick-by-tick parses, DuckDB writes, NPZ/S2R serialisation. Do that
before investing in any further speed work.

## Repository state at time of writing

`HEAD` is `ba39cc4`, identical to `origin/main` — there are no unpulled upstream commits.
Local uncommitted divergence exists in `src/csgoproto/` and `src/parser/` (regenerated
protobufs, rustfmt, `#[allow(dead_code)]`), plus `stash@{0}` from before the upstream
update, plus all of `src/demoparser_rust/` untracked. Committing before starting any of
this work is strongly advised.
