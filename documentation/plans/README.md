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
| 2 | [03-memory-and-io.md](03-memory-and-io.md) | next | Leaks and full-buffer clones bound how much concurrency is safe; fixing them de-risks the parse refactor. |
| 3 | [02-parse-once-per-demo.md](02-parse-once-per-demo.md) | pending | Largest available speedup (~15× fewer parser passes). Wants the memory work done first. |
| 4 | [04-duckdb-schema.md](04-duckdb-schema.md) | pending | Normalized schema + versioned `tick_assets`. Large, and easier once #1 defines what truthful status looks like. |
| 5 | [05-backlog.md](05-backlog.md) | partial | 5.1 done. Remaining items are smaller and independent. |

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

## Repository state at time of writing

`HEAD` is `ba39cc4`, identical to `origin/main` — there are no unpulled upstream commits.
Local uncommitted divergence exists in `src/csgoproto/` and `src/parser/` (regenerated
protobufs, rustfmt, `#[allow(dead_code)]`), plus `stash@{0}` from before the upstream
update, plus all of `src/demoparser_rust/` untracked. Committing before starting any of
this work is strongly advised.
