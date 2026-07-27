# Plan 02 — Parse once per demo

> **STATUS: DEMOTED — do not start without re-checking the premise below.**
>
> This plan was sized against 15 collections per demo. That figure was the number of
> collections *generated*, not the number that survive the type filters in `config.ini`
> and actually reach stage 2. In practice **1–2 collections per demo are worth processing**
> (project owner, 2026-07-27), which collapses the payoff:
>
> | collections reaching stage 2 | parses today | with this plan | saving |
> |---|---|---|---|
> | 1 | 1 overview + 2 | 1 + 2 | **none** |
> | 2 | 1 overview + 4 | 1 + 2 | ~40% of stage 2 |
> | 15 | 1 + 30 | 1 + 2 | ~12× |
>
> Average benefit at the real rate is roughly 20%, and zero for single-frag demos. The
> memory risk also shrinks to nothing (a 2-window union is ~6,000 ticks), so this is now a
> low-risk, low-reward item rather than the headline optimisation.
>
> **Before implementing, profile an actual batch run.** All numbers here are parse-stage
> microbenchmarks; nobody has measured where end-to-end wall-clock actually goes
> (decompression, DuckDB writes, NPZ/S2R serialisation).

Currently every collection triggers two complete parser passes over the entire demo.
Sharing those passes across a demo's collections removes the redundancy — the size of the
win depends entirely on how many collections reach stage 2.

---

## Current behaviour

**[verified]** `src/tick_by_tick/collection_processor.rs` — the per-collection loop
(`process_collections_with_buffer`) calls `process_single_collection`, which runs:

1. a player pass — `wanted_events: []`, `parse_projectiles: false`
2. a projectile/event pass — `wanted_events: [weapon_fire, player_hurt, player_death]`,
   `parse_projectiles: true`, `parse_grenades: true`

Each `parse_demo` call runs a full first pass *and* a full second pass over the whole demo.
For the 405 MB test demo with 15 collections that is **30 full parses**.

## Measurements

**[measured]** 405 MB demo (`testdemo/1-1b284e17-…dem`, patch 14055), release build:

| tick range | player pass | grenade pass | per collection |
|---|---|---|---|
| 1279–4312 (3,034 ticks) | 1.91s | 3.68s | **5.59s** |
| 124391–130187 (5,797 ticks) | 1.98s | 4.15s | **6.13s** |

15 collections ⇒ **~84s** spent re-decoding the same bytes.

### Two findings that shape the design

**Tick range does not affect parse cost.** Nearly doubling the range moved the player pass
by 0.07s. `wanted_ticks` only gates collection inside `collect_entities`
(`src/parser/src/second_pass/collect_data.rs:59-68`); decoding happens regardless.

⇒ There is no benefit in narrowing ranges, and no penalty for taking the union of them.
This is what makes this plan cheap: **one pass over the union costs the same as one pass
over any single collection's range.**

**The grenade pass already collects across the whole demo.**
`event_with_velocity = !wanted_events.is_empty() && needs_velocity`
(`src/parser/src/first_pass/prop_controller.rs:159`) is true for that pass, and it
*bypasses the `wanted_ticks` gate entirely* (`collect_data.rs:60`). Measured: 5,520
`weapon_fire` events returned for a single-round request. `process_weapon_fire_events`
then filters by tick afterwards. This explains why the grenade pass costs ~2× the player
pass, and is a further argument for sharing it.

## Plan

1. Compute the union of tick ranges across the demo's collections (after type/number
   filtering, so skipped collections do not widen it).
2. Run **one** player pass for the demo over that union.
3. Run **one** projectile/event pass for the demo over that union.
4. Slice both results per collection in memory, then run the existing per-collection
   processing (`TickDataProcessor`, grenade processing, NPZ/S2R writers) unchanged.

Expected: 30 parses → 2. On the test demo, ~84s → ~5.6s of parsing. Wall-clock gain will be
smaller because serialisation and output writing are unaffected.

## Keep two passes for now

**[verified]** They cannot be merged without changing upstream.
`collect_entities` (`collect_data.rs:59-68`) returns early in two places:

```rust
if !self.prop_controller.event_with_velocity {
    if !self.wanted_ticks.contains(&self.tick) && self.wanted_ticks.len() != 0
        || self.wanted_events.len() != 0 {
        return;                    // any wanted_events -> no player collection
    }
}
if self.parse_projectiles {
    self.collect_projectiles();
    return;                        // projectiles -> no player collection
}
```

A single pass therefore yields *either* the player dataframe *or* events+projectiles. The
existing `// Empty when not parsing grenades to avoid interfering with entity parsing`
comment in `parser_config.rs` is describing exactly this.

Merging would mean patching `collect_entities` to fall through instead of returning — an
upstream behaviour change affecting all consumers. Given how carefully this fork has stayed
on `origin/main`, that should be a separate, deliberate decision with equivalence tests,
not part of this refactor.

## Risks

**Memory is the real constraint.** Holding the union dataframe for a whole demo is
substantially more resident data than one collection's slice. Mitigation: chunk collections
into groups (4–5) and share passes within a group. Most of the win survives — 30 parses
becomes 6–8 rather than 2 — and peak memory stays bounded.

Do [03-memory-and-io.md](03-memory-and-io.md) first; the mmap leak and full-buffer clones
make peak memory worse than it needs to be and would compound here.

**Slicing must reproduce current per-collection semantics exactly.** Today each collection
gets a dataframe built from its own range. After the change it gets a filtered view of a
wider one. Verify identical NPZ/S2R bytes for a demo before and after.

## Definition of done

- A demo with N collections performs 2 parser passes (or 2 per chunk), not 2N.
- NPZ and S2R outputs are byte-identical to the pre-refactor outputs for a reference demo.
- Peak RSS for a 400 MB demo stays within an agreed budget.

## Related

A single property — `CCSPlayerPawn.CCSPlayer_MovementServices.m_bDucked` — forces every
parse single-threaded, worth a further ~5×. It is a data tradeoff, not a free win, and
matters much less once this plan lands. See [05-backlog.md](05-backlog.md).
