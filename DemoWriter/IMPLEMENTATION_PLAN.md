# DemoWriter implementation plan

## 1. Objective

Build a Rust utility that creates a materially smaller CS2 `.dem` containing one round or
one contiguous set of rounds while preserving:

- the ability to parse the selected gameplay with this repository's parser;
- the selected range's entity, event, user-command, animation, voice, and string-table
  data;
- original player identities and game state at the selected range;
- a structurally valid demo header, stop record, spawn-group trailer, and file-info
  trailer; and
- playback in the current CS2 demo player, once playback compatibility is proven.

The implementation must never modify the source demo in place. It writes to a temporary
file beside the destination, validates it, and only then renames it to the requested
output.

## 2. What makes trimming possible

CS2 demos are streams of outer frames. Each frame has:

```text
command varint | tick varint | payload-size varint | payload bytes
```

Bit `64` in the command indicates that the payload is Snappy-compressed. The remaining
command value maps to `EDemoCommands`.

`DEM_Packet` frames are generally deltas from earlier state, so an arbitrary byte slice
is not independently decodable. Periodic `DEM_FullPacket` frames provide restart
checkpoints containing a full packet plus a string-table snapshot. The repository already
indexes these checkpoints in:

- `src/parser/src/first_pass/frameparser.rs`
- `src/parser/src/first_pass/parser.rs`
- `src/parser/src/second_pass/parser.rs`

The core trimming rule is therefore:

> Start from the last usable full-packet checkpoint at or before the requested round, then
> retain every state-changing frame through the requested end.

Frames between the checkpoint and the round cannot be discarded merely because they fall
before the visible selection; later packets may depend on their state changes.

### 2.1 Measured structure that changes the design

A full frame census of the three fixtures (see `FORMAT_NOTES.md` §"Frame census") turned up
four facts that the original plan did not account for. Each one has a design consequence:

1. **Animation data is the dominant cost, not packets-per-round.** Animation is 45% of
   `test_demo.dem` and 28% of the grenade demo. Any size claim that ignores it is wrong.
2. **Animation layout is not consistent between demos.** `test_demo.dem` ends with nine
   `DEM_AnimationData` frames totalling 17.1 MB, all tagged with the final tick and placed
   after the last `DEM_Packet` but *before* `DEM_Stop`. The grenade demo has no such block.
   A rule of "copy everything from the checkpoint to the physical end" sweeps that 17 MB
   into any selection that reaches the end of the match.
3. **The initialization region is not small and not fixed.** It is 89.6 KB in
   `test_demo.dem` and 5.25 MB in the grenade demo, where 5.1 MB of it is pre-roll
   `DEM_AnimationData`/`DEM_AnimationHeader`/`DEM_Recovery` at tick `-1`. A "copy
   everything before the first gameplay frame" bootstrap therefore carries a per-output
   fixed cost that can exceed the selected round itself.
4. **Tick `-1` is not a reliable marker for initialization frames.** In the grenade demo
   1,138 `DEM_AnimationData`, 369 `DEM_AnimationHeader` and 16 `DEM_Recovery` frames carry
   tick `-1`. Bootstrap membership must be decided by frame position and command class,
   never by tick value alone.

## 3. Version-one decisions

### Supported

- PBDEMS2/CS2 demos only.
- One round selected by match round number.
- One contiguous inclusive range of rounds.
- Optional explicit tick range for debugging and format research.
- Raw preservation of source payload bytes and compression.
- Original source tick numbers.
- Structural validation, then parser validation, before the output is accepted.
- An explicit bootstrap policy (`required` vs `full` pre-roll).
- An explicit animation policy (`keep`, `body-only`, `drop`).
- A dry-run mode reporting estimated output size, checkpoint padding, and the byte cost of
  the bootstrap and animation policies.

### Deferred

- Renumbering/rebasing the timeline to tick zero.
- Joining non-contiguous selections into one file.
- Source 1 `HL2DEMO` support.
- Editing individual events, players, network messages, or entity properties.
- Synthesizing a new full packet exactly at a round boundary.
- Destructive replacement of the source file.

### Reason for preserving ticks

The outer frame tick is not the only time value in a demo. Nested messages include network
ticks, command numbers, simulation times, event data, and animation ranges. Changing only
the outer tick would produce a misleading or inconsistent timeline. Version one keeps all
of those values unchanged and patches only metadata that must describe the new container.

## 4. Proposed crate layout

When implementation begins, this folder becomes a standalone binary crate:

```text
DemoWriter/
  Cargo.toml
  README.md
  IMPLEMENTATION_PLAN.md
  FORMAT_NOTES.md
  VALIDATION_PLAN.md
  src/
    main.rs             CLI entry point
    error.rs            typed errors and user-facing context
    frame.rs            outer-frame decoder/encoder
    index.rs            streaming frame index and structural checks
    rounds.rs           adapter to existing round detection
    selection.rs        round/tick selection and checkpoint planning
    bootstrap.rs        initialization-frame selection
    metadata.rs         FileHeader/FileInfo edits and trailer construction
    writer.rs           atomic raw-splice writer
    validate.rs         structural and parser-based validation
    report.rs           dry-run/JSON reports
  tests/
    frame_roundtrip.rs
    selection.rs
    trim_integration.rs
```

Prefer depending on the local `parser` and `csgoproto` crates rather than copying protobuf
types or round-detection logic. If workspace integration is undesirable initially, expose
the minimum required parsing functions from those crates behind a small stable adapter.

Placement note: there is no workspace manifest at the repository root — the workspace lives
at `src/demoparser_rust/Cargo.toml` and its members are `interface`,
`KillCollectionWriter`, `config` and `CollectionBrowser`. A `DemoWriter/` crate at the root
is therefore standalone, reaching `parser` and `csgoproto` by relative path. Reusing
`round_parser` means depending on `interface`, which is a member of that workspace; decide
deliberately whether to pull `interface` in, lift `round_parser` into a shared crate, or
re-derive rounds from `DemoOutput` game events inside DemoWriter.

## 5. Data model

### Frame index

Scan the demo once and record compact metadata, not payload copies:

```rust
struct FrameRef {
    frame_offset: u64,
    payload_offset: u64,
    end_offset: u64,
    command: EDemoCommands,
    compressed: bool,
    tick_raw: u32,
    payload_len: u32,
}
```

`tick_raw` is retained as `u32` because initialization frames use encoded `0xffffffff`
for tick `-1`. Provide an `i32` interpretation where event/round comparisons need it.

The index also contains:

```rust
struct DemoIndex {
    file_len: u64,
    file_info_offset_from_header: u32,
    spawn_groups_offset_from_header: u32,
    frames: Vec<FrameRef>,
    full_packets: Vec<usize>,
    stop_frame: Option<usize>,
    spawn_groups_frame: Option<usize>,
    file_info_frame: Option<usize>,
}
```

For very large demos, the frame index remains small relative to the source. If necessary,
replace `Vec<FrameRef>` with a packed representation after correctness is established.

### Selection plan

Separate planning from writing so `--dry-run` and tests can inspect every decision:

```rust
struct TrimPlan {
    requested_start_tick: i32,
    requested_end_tick: i32,
    checkpoint_tick: i32,
    checkpoint_frame: usize,
    bootstrap_frames: Vec<usize>,
    body_first_frame: usize,
    body_last_frame: usize,
    retained_original_bytes: u64,
    estimated_output_bytes: u64,
    warnings: Vec<String>,
}
```

The report must disclose how many ticks and bytes before the selected round are retained
because of checkpoint dependency.

## 6. Round-range resolution

Use the repository's existing event-based round parser rather than trusting only
`CDemoFileInfo.game_info.cs.round_start_ticks`. The existing implementation already:

- filters warmup round starts and freeze ends;
- associates `round_start`, `round_freeze_end`, and `round_end`;
- extracts the match round number; and
- handles current and older round-end representations.

For `--round N`:

1. Resolve the authoritative round start.
2. Resolve the round end.
3. Prefer `round_officially_ended` as the natural tail when it exists.
4. Otherwise use `round_end + --tail-ticks`.
5. Cap the tail before the next round's start unless `--include-next-freeze` is explicitly
   requested.

For `--rounds A-B`, use round A's start and round B's end/tail.

Two constraints on reuse that the round parser imposes:

- `round_parser` consumes a fully built `parser::parse_demo::DemoOutput`, so resolving
  round boundaries costs a **complete parse of the source demo**, which dominates runtime
  and peak memory — far more than the frame scan or the byte copy. Request only the four
  round events and no player properties, and report parse time separately from write time.
- `round_officially_ended` is a synthesized event
  ([game_events.rs:912](../src/parser/src/second_pass/game_events.rs#L912)) that is **not**
  carried on `RoundInfo`
  ([types.rs:51](../src/demoparser_rust/interface/src/core/demo_processor/types.rs#L51)).
  Step 3 above therefore requires either extending `RoundInfo` or reading the raw game
  event list alongside it. Pick one and state it; do not assume the field is available.

Initial CLI defaults:

```text
--tail-ticks 447
--checkpoint before
--preserve-ticks
```

The 447-tick default matches the parser's full-round S2R window (`round_end + 450 - 3`). It must be reported in the
output manifest so downstream users know the retained semantic range.

Explicit `--ticks START-END` is an expert/debug option. It still expands the physical
start backward to a checkpoint and does not promise a complete logical round.

## 7. Checkpoint selection

Given the requested start tick:

1. Select the greatest `DEM_FullPacket.tick <= requested_start_tick`.
2. Reject the operation if no usable checkpoint exists.
3. Set `body_first_frame` to that full packet.
4. Set `body_last_frame` by the frame-index rule in §7.2, not by tick alone.
5. Include all outer-frame command types in this interval unless a command is proven safe
   to omit, or excluded by the animation policy in §7.3.

Version one must retain, among others:

- `DEM_Packet`
- `DEM_FullPacket`
- `DEM_UserCmd`
- `DEM_AnimationHeader`
- `DEM_AnimationData`
- `DEM_Recovery`
- `DEM_ConsoleCmd`
- `DEM_SaveGame`
- `DEM_SpawnGroups` occurring inside the retained body

Do not use an allowlist that silently loses newly introduced command types. The safer rule
is raw-copy everything in the selected physical body except the source's terminal
`DEM_Stop`, post-stop trailer frames, frames excluded by the animation policy, and any
frame specifically rejected after testing.

`DEM_UserCmd`, `DEM_ConsoleCmd` and `DEM_SaveGame` do not occur in any of the three
fixtures, and `DEM_Recovery` occurs only in the grenade demo's initialization region. The
list above is therefore a statement of intent, not of observed content; the raw-copy
default is what actually protects those commands.

### 7.1 The checkpoint follows the packet of its own tick

Measured in all three fixtures: a `DEM_FullPacket` at tick `T` is always emitted
*immediately after* the `DEM_Packet` for tick `T`, never before it. Two consequences:

- `body_first_frame` must be the full-packet frame itself. Starting one frame earlier
  would place a delta `DEM_Packet` ahead of any established entity state.
- Therefore the trimmed demo **loses the game events carried in the `DEM_Packet` at the
  checkpoint tick**. This is a one-tick gap that always lands 0–60 s before the selected
  round, so it is harmless in practice, but the fidelity comparison in
  `VALIDATION_PLAN.md` §4 must expect it rather than report it as a defect.

### 7.2 Physical end and the trailing animation block

"Last complete frame at or before the physical end" is not sufficient by itself.
`test_demo.dem` places nine `DEM_AnimationData` frames (17.1 MB, 28% of the file) after the
last `DEM_Packet` and before `DEM_Stop`, all tagged with the final tick. Selecting the last
round of that demo therefore drags in the entire block, because those frames satisfy both
"tick within range" and "before the physical end".

The end rule must be expressed in frame-index terms, not tick terms:

- `body_last_frame` is the last frame whose tick lies within the physical range **and**
  whose index is at or before the last `DEM_Packet` in that range;
- any tick-final animation block is then admitted or dropped by the animation policy alone,
  never by accident of the end rule; and
- the report must state the block's size separately, since it can be the single largest
  line item in the output.

### 7.3 Animation policy

Animation is the largest single lever on output size, and it is the one part of the stream
this repository's parser ignores entirely — both passes skip `DEM_AnimationData`
([first_pass/parser.rs:161](../src/parser/src/first_pass/parser.rs#L161),
[second_pass/parser.rs:98](../src/parser/src/second_pass/parser.rs#L98)). Parser validation
can therefore say nothing about whether dropping animation is safe; only CS2 playback can.

Measured animation share of each fixture:

| Fixture | `AnimationData` | `AnimationHeader` | Combined share of file |
|---|---:|---:|---:|
| `test_demo.dem` | 2,441 frames / 27.4 MB | none | 45% |
| grenade demo | 27,692 frames / 79.9 MB | 11,766 frames / 29.3 MB | 28% |
| demoparser demo | 26,664 frames / 83.5 MB | 6,752 frames / 12.8 MB | 23% |
| no-animation demo | none | none | 0% |

A fourth fixture contains no animation frames at all, so the policy must degrade to a no-op
cleanly rather than assuming animation exists.

Version one exposes three policies:

- `keep` — copy every animation frame in the physical body plus any tick-final block.
  Maximum fidelity, worst size, and the default until playback testing says otherwise.
- `body-only` — copy animation frames inside the physical body, drop the tick-final
  trailing block. This is what makes a last-round selection behave like every other round.
- `drop` — omit all animation frames. Produces the smallest possible parser-valid output
  and must be labeled as such; it cannot be called playback-valid without evidence.

`test_demo.dem` contains no `DEM_AnimationHeader` at all while the other two fixtures
contain thousands, so header/data pairing rules must be derived per demo, not assumed. If a
policy would drop `DEM_AnimationHeader` frames while retaining `DEM_AnimationData` that may
reference them, treat that combination as unsupported.

## 8. Bootstrap construction

The new file must begin with the 16-byte PBDEMS2 short header followed by the initialization
records needed to interpret later packets.

The conservative first bootstrap is the source's ordered pre-game initialization sequence,
ending before the first ordinary gameplay `DEM_Packet`/`DEM_FullPacket`. In
`test_demo.dem` this is 15 frames and 89.6 KB:

- `DEM_FileHeader`
- `DEM_SignonPacket` records
- `DEM_SendTables`
- `DEM_ClassInfo`
- `DEM_StringTables`
- `DEM_SyncTick`

Bootstrap selection must be semantic, not based on a hardcoded byte offset or number of
frames. Preserve unknown initialization command types encountered before the first
gameplay frame and report them.

### 8.1 The pre-roll is not always small

The same rule applied to the grenade demo yields **1,538 frames and 5.25 MB**, because that
demo's initialization region also contains 1,138 `DEM_AnimationData`, 369
`DEM_AnimationHeader` and 16 `DEM_Recovery` frames — 5.1 MB of the 5.25 MB. For a
single-round output that fixed cost is comparable to the round itself, so "copy the whole
pre-roll" cannot be the only option. Split the region into two classes:

| Class | Commands | Policy |
|---|---|---|
| Required init | `DEM_FileHeader`, `DEM_SignonPacket`, `DEM_SendTables`, `DEM_ClassInfo`, `DEM_StringTables`, `DEM_SyncTick`, any unknown command type | always copied |
| Pre-roll bulk | `DEM_AnimationData`, `DEM_AnimationHeader`, `DEM_Recovery` at tick `-1` | `--bootstrap full` copies, `--bootstrap required` drops |

Default to `full` while compatibility is unproven, and measure `required` in the playback
matrix. `required` is the difference between a ~5 MB and a ~150 KB floor on the grenade
demo, so it is worth an explicit experiment rather than a guess.

### 8.2 Tick `-1` must not drive the classification

`DEM_AnimationData`, `DEM_AnimationHeader` and `DEM_Recovery` frames carry tick `-1`
(`0xffffffff`) in the initialization region of two fixtures. Any implementation that
selects bootstrap frames by "tick is `-1`", or that filters body frames by "tick is within
range", will mis-handle them. Classification is by frame index relative to the first
gameplay frame, plus command type; tick is a reporting field only.

Potential duplication is acceptable during the compatibility-first phase: the bootstrap
may establish initial tables and the selected full packet may immediately replace them
with its checkpoint snapshot.

Before release, validate that:

- the selected full packet can be decoded after this bootstrap;
- entity baselines referenced by the full packet exist;
- its string-table snapshot reconstructs the correct player/userinfo state; and
- no frame between initial setup and the checkpoint contains a schema change that must
  also be retained.

If any demo requires mid-stream schema state, expand the bootstrap with the relevant
schema-changing frames or fall back to retaining from the first full packet. Never emit an
output known to be undecodable.

## 9. Writing strategy

### Raw splice first

Avoid decoding and re-encoding packet payloads. For retained source frames, copy the exact
outer frame header and payload bytes. This:

- preserves unknown protobuf fields;
- preserves Snappy compression exactly;
- avoids expensive packet recompression;
- reduces the chance of changing gameplay data; and
- makes byte-level fidelity tests straightforward.

Only synthesize or re-encode records that must change:

- the 16-byte short header;
- optionally `DEM_FileHeader` metadata;
- `DEM_Stop`;
- the post-stop `DEM_SpawnGroups` frame, if required;
- `DEM_FileInfo`.

### Output order

```text
16-byte PBDEMS2 short header (placeholder offsets)
bootstrap frames
checkpoint frame
all retained dependent frames through physical end
synthetic DEM_Stop
DEM_SpawnGroups trailer
rewritten DEM_FileInfo trailer
seek back and patch the two short-header offsets
flush and fsync
validate
atomic rename to destination
```

Do not copy the source `DEM_Stop` or its trailer at their original positions.

### Varint encoding

Implement and unit-test the inverse of the parser's `read_varint` for unsigned 32-bit
values. Tests must cover:

- `0`
- `1`
- `63`
- `64`
- `127`
- `128`
- selected round ticks
- `u32::MAX` (`-1` when interpreted as an initialization tick)

Frame-size values must be checked for overflow before conversion to `u32`.

### Atomic output

Write `<destination>.partial-<random>` in the destination directory. On success:

1. flush userspace buffers;
2. sync file contents;
3. run validation from the temporary path;
4. fail if the final destination already exists unless `--force` was supplied;
5. rename the temporary file atomically where the filesystem supports it.

On failure, retain the partial file only with `--keep-failed`; otherwise remove that exact
validated temporary path.

## 10. Header and trailer rewriting

### 16-byte short header

The observed PBDEMS2 short header is:

```text
bytes 0..8   "PBDEMS2\0"
bytes 8..12  little-endian offset of DEM_FileInfo
bytes 12..16 little-endian offset of post-stop DEM_SpawnGroups
```

All three included demos follow this layout, verified byte-for-byte (see
`FORMAT_NOTES.md`). Recalculate both offsets after writing the new body and trailer. Reject
outputs larger than `u32::MAX` until the format's large-file behavior is explicitly
understood.

Note that this repository's parser will **not** catch a mistake here. `handle_short_header`
reads bytes `8..12` into an unused variable, never reads bytes `12..16`, and its
file-length sanity check is commented out
([first_pass/parser.rs:335-376](../src/parser/src/first_pass/parser.rs#L335-L376)). Getting
the offsets wrong produces a demo that this project parses happily and CS2 may not open at
all. The structural verifier, not the parser, is the gate for this field.

### `DEM_FileHeader`

Start by preserving the source message exactly. Investigate whether CS2 requires
`server_start_tick` to match the retained checkpoint. Only patch it if playback testing
demonstrates a need, and preserve unknown fields when re-encoding.

### `DEM_FileInfo`

Decode the source `CDemoFileInfo`, clone it, and update fields whose meaning is confirmed:

- `playback_ticks`
- `playback_frames`
- `playback_time`
- `game_info.cs.round_start_ticks`, **if present**

All four fixtures carry an identical 13-byte `CDemoFileInfo` with **no `CGameInfo`
submessage at all**, so `round_start_ticks` filtering is dead code on every demo currently
available. Implement it defensively — decode, edit if the field exists, re-encode preserving
unknown fields — and do not make the writer depend on it. Getting a fixture that actually
contains `game_info` is a prerequisite for testing that path.

Decoded from all four fixtures (see `FORMAT_NOTES.md` for the table), each rule holding
4/4:

- `playback_frames` **exactly equals the number of retained `DEM_Packet` frames** — not the
  total frame count, not the tick count. Use that definition.
- `playback_ticks` equals the final frame tick.
- `playback_time` is exactly `playback_ticks / 64`, bit-for-bit. Compute it that way.

There are two candidate metadata policies to test:

1. **Absolute-tick policy:** retain original outer ticks and set the final tick to the
   retained source end. This maximizes internal consistency but may leave the playback UI
   showing the original match-length timeline.
2. **Window-duration policy:** retain packet ticks but describe only the retained
   duration. This produces a better UI if CS2 treats file info as a duration, but must be
   proven not to break seeking.

Do not silently choose between these based on appearance. Record the selected policy in a
sidecar report and gate the default on the playback test matrix.

`round_start_ticks` should contain only starts present in the retained logical selection
unless testing shows that CS2 expects original absolute round-start metadata.

### `DEM_SpawnGroups`

Observed demos place `DEM_SpawnGroups` after `DEM_Stop` and immediately before
`DEM_FileInfo`. Its precise playback role is not yet established. Test these variants:

1. raw-copy the source trailer payload;
2. emit an empty `CDemoSpawnGroups`;
3. omit it and use a zero/absent header offset, if accepted by the format.

Start with raw copy because it preserves the most information and adds little size in the
observed demos. Promote another policy only after parser and CS2 playback testing.

## 11. CLI and reports

Proposed commands:

```text
demo-writer inspect input.dem
demo-writer trim input.dem --round 12 --output round_12.dem
demo-writer trim input.dem --rounds 12-14 --output rounds_12_14.dem
demo-writer trim input.dem --ticks 45000-51000 --output ticks.dem
demo-writer verify output.dem
```

Useful options:

```text
--dry-run
--tail-ticks N
--force
--keep-failed
--json-report PATH
--metadata-policy absolute|window
--spawn-groups preserve|empty|omit
--animation keep|body-only|drop
--bootstrap full|required
--parser-only
```

`--parser-only` may allow an output that passes this repository's parser but has not met
the CS2 playback compatibility bar. Such outputs must be clearly labeled in both console
output and the JSON report.

The trim report should include:

- source and destination paths;
- source and output byte sizes;
- requested rounds and logical tick range;
- physical checkpoint and end ticks;
- checkpoint padding ticks/bytes;
- bootstrap policy and its byte cost;
- animation policy, animation bytes kept, and animation bytes dropped (body vs tick-final
  block, reported separately);
- retained frame counts by command;
- short-header offsets;
- metadata policy;
- parser-validation results;
- playback-validation status (`not tested` for normal automated runs);
- source and output hashes.

### 11.1 Expected output size

Output size is `bootstrap(policy) + checkpoint padding + selected body + trailer`, and it
is dominated by the source's byte rate, not by the round count. Measured per-second rates:

| Fixture | Duration | `DEM_Packet` rate | Animation rate | Bootstrap (`full` / `required`) |
|---|---:|---:|---:|---:|
| `test_demo.dem` | 906 s | 35.5 KB/s | 11.3 KB/s | 90 KB / 90 KB |
| grenade demo | 2,334 s | 120.6 KB/s | 46.8 KB/s | 5.25 MB / ~150 KB |
| demoparser demo | 2,942 s | 110.4 KB/s | 32.7 KB/s | ~5 MB / ~160 KB |
| no-animation demo | 1,505 s | 115.8 KB/s | 0 | 114 KB / 114 KB |

Estimated single-round output, assuming a ~2-minute round plus up to 60 s of checkpoint
padding (180 s retained), with `--bootstrap full --animation keep`:

| Fixture | Source | Estimated output | Share |
|---|---:|---:|---:|
| `test_demo.dem` | 57.8 MiB | ~8.5 MB | ~14% |
| grenade demo | 375.5 MiB | ~35 MB | ~9% |
| demoparser demo | 404.9 MiB | ~31 MB | ~8% |
| no-animation demo | 167.8 MiB | ~21 MB | ~12% |

On the grenade demo, `--bootstrap required` saves ~5 MB and `--animation drop` saves a
further ~8 MB, i.e. the two policies together roughly halve the output. That is why they
are version-one flags rather than phase-6 work. These are projections from measured rates,
not results — replace them with actuals as soon as `trim` runs.

## 12. Error handling and corruption checks

Reject rather than guess when:

- magic is not `PBDEMS2\0`;
- either short-header pointer is outside the file;
- a varint is truncated or overflows;
- a payload end exceeds the source file;
- frame scanning fails to land exactly on the next frame;
- commands are invalid;
- no rounds match the requested number;
- the range is reversed or discontiguous;
- no preceding full packet exists;
- a selected frame overlaps the source trailer unexpectedly;
- output pointers exceed 32 bits;
- the output cannot be parsed after writing.

Warnings, not automatic failures, may be appropriate for:

- unknown command types that can be raw-copied safely;
- absent `round_officially_ended`;
- selection padding that includes part or all of an earlier round;
- source files with no animation data;
- source metadata inconsistent with the observed last tick.

## 12.1 Implementation status

Phases 0–3 are built and exercised on all four fixtures; phase 4 is the open question.

| Phase | State | Evidence |
|---|---|---|
| 0 — characterize | done | `inspect` reproduces the census and passes every structural check on all four fixtures |
| 1 — outer-frame codec | done | scanner lands exactly on EOF in all four; varint and framing unit tests pass |
| 2 — parser-valid output | done | clips from all four fixtures reparse; round boundaries inside a clip match the source exactly |
| 3 — metadata | done | FileInfo rewritten from measured rules; header pointers verified in the output |
| 4 — CS2 playback | **works** | clips load, play from the round, and seek in CS2 build 10847 with zero engine errors — see below |
| 5 — hardening/batch | not started | no batch mode, no fuzzing yet |

### Three things CS2 needed that parser validity never revealed

Each was found by driving the game over its net console port and reading the engine's own
errors. All three are now on by default; each has an escape hatch for experiments.

| Mechanism | Flag to disable | What happens without it |
|---|---|---|
| Copy the opening gameplay burst | `--no-startup` | hangs forever on "waiting for first spawn group" |
| Re-emit checkpoint string tables | `--no-string-table-sync` | `FATAL ERROR: GetClassBaseline` on reaching the checkpoint, engine dies |
| Relabel the burst's outer tick | `--no-align-startup` | ten minutes of dead air before the clip's content |
| Rebase the timeline to tick 1 | `--no-rebase` | clip reports the whole match as its duration; the scrub bar covers 11:56 for two minutes of content |

The startup burst and the string tables are copied verbatim; the alignment rewrites only a
tick varint in the frame header. No nested packet re-encoding was needed after all.

Two placement rules fell out of testing and are load-bearing:

- The startup burst stops **before** the demo's first `DEM_FullPacket`. Copying that full
  packet too would make it, rather than the checkpoint, the first snapshot in the output —
  which leaves the clip's entity state at the opening tick. The spawn-group load CS2 needs
  is in the opening `DEM_Packet`, so one frame is enough.
- The synthetic `DEM_StringTables` goes at the **end of the signon block**, before any
  gameplay frame. Placed after the burst it is skipped: seeking enters the stream *at* the
  checkpoint full packet, so anything between the burst and the checkpoint is never read.

The structural verifier asserts the invariant that ties these together: **the first
`DEM_FullPacket` in the output is the checkpoint**.

### Rebasing the timeline

§3 deferred "renumbering the timeline to tick zero" as needing nested-message analysis.
That turned out to be wrong for the outer timeline, and the reason is a single header
field. CS2 maps demo tick onto game tick through `DEM_FileHeader.server_start_tick`, so
subtracting `checkpoint - 1` from every outer frame tick and adding the same amount to
`server_start_tick` leaves the mapping intact — the payloads still resolve to the server
ticks they were recorded with. Nothing inside a packet is touched.

Verified on a round-8 clip: outer ticks now run 0…7413 instead of 38401…45813,
`server_start_tick` reads 51342 instead of 12942, and the engine reports
`playback_ticks: 7413, playback_time: 115.83` — a 1:56 demo rather than an 11:56 one.
Entity state at the same moment (source tick 45377, clip tick 6977) is identical, and both
parser paths agree.

This rebases the *container's* timeline only. Timestamps inside network messages are
untouched and still carry original values, which is why `--metadata-policy window` and any
attempt to renumber nested data remain separate, unsolved problems.

### One change outside DemoWriter

`second_pass_single_threaded` could not read a clip at all — it failed with
`EntityNotFound`, because that path parses `DEM_FullPacket` for string tables only and
builds entity state purely from deltas. A demo starting at a mid-match checkpoint has
deltas with nothing to apply to. Since `interface` forces that mode, clips were unreadable
by this project's own pipeline.

The fix in `second_pass/parser.rs` is to establish entity state from the **first** full
packet in the stream. For an ordinary demo that lands at the opening tick and agrees with
the delta beside it, so the 333-test e2e suite is unchanged. Applying *every* snapshot is
not equivalent — it overwrites accumulated values like `m_flSimulationTime` and reserve
ammo, and fails 8 of those tests. That is why the writer must not put the demo's opening
full packet in the startup burst: it would claim the "first full packet" slot the
checkpoint needs.

Still outstanding: `NET_SetConVar` updates broadcast between the opening tick and the
checkpoint are lost, so a clip inherits warmup-era convars (`mp_startmoney = 0` rather than
`800`). Entity state is unaffected. Fixing it means synthesising a packet, which is the
nested-rewriting work §3 deliberately deferred.

What the implementation confirmed, beyond the plan:

- Round boundaries survive the splice exactly. Trimming round 8 of the no-animation demo
  and reparsing the clip returns `start 39447, freeze_end 40727, end 45557, T,
  bomb_exploded` — identical to the source.
- Every clip contains one extra partial round at the front, because checkpoint padding
  reaches back into the previous round. Its `round_start` is missing, so the round parser
  reports `start_tick 0` for it. Expected, and worth surfacing in the report.
- `round_officially_ended` was **absent for every round in all four fixtures**, even when
  explicitly requested from the parser. The tail therefore always falls back to
  `round_end + --tail-ticks`. §6's preference for the officially-ended tick is currently
  theoretical.
- Round resolution turned out to be fast, not slow: 0.1–0.2 s for a 400 MB demo when only
  the four round events and no player props are requested. The plan's warning that it would
  dominate runtime was wrong — writing and verifying dominate, and both are also fast.

## 13. Implementation phases

### Phase 0 — Characterize the format

Partly complete: a throwaway scanner has produced a full frame census, short-header
verification and trailer decode for all three fixtures (recorded in `FORMAT_NOTES.md`).
Remaining work:

- Add a read-only `inspect` command that reproduces that census as a supported tool.
- Decode the source FileHeader and SpawnGroups messages (FileInfo is already decoded).
- Record CS2 build/demo-version information with each fixture.
- Obtain at least one fixture whose `CDemoFileInfo` actually contains `CGameInfo`, since
  none of the current three do.

Exit criterion: the inspector describes every frame without an out-of-bounds read, lands
exactly on EOF, and agrees with the current parser on full-packet and round locations.

### Phase 1 — Outer-frame codec

- Implement streaming frame scanning.
- Implement checked varint encoding.
- Implement raw frame copy and synthetic frame writing.
- Add malformed-input and round-trip tests.

Exit criterion: scanning and raw-copying an entire demo produces identical bytes.

### Phase 2 — Parser-valid single-round output

- Integrate round resolution.
- Implement checkpoint planning.
- Build the conservative bootstrap.
- Append a synthetic stop and preserved trailer.
- Patch short-header offsets.
- Run the structural verifier, then reparse the output using the local parser.

Exit criterion: the structural verifier passes and a selected round's events and
player/entity values match the same ticks in the source parse, except for the known
one-tick checkpoint gap described in §7.1.

### Phase 3 — Metadata correctness

- Rewrite FileInfo.
- Decide the FileHeader `server_start_tick` policy.
- Filter round-start metadata.
- Emit the detailed JSON report.

Exit criterion: output structure, ticks, duration fields, pointers, and report agree.

### Phase 4 — CS2 playback compatibility

- Test loading from the console and demo browser.
- Test start, pause, resume, speed changes, and seeking.
- Test POV switching, free camera, x-ray, HUD, audio, and animations.
- Compare preserve/empty/omit SpawnGroups policies.
- Compare `keep`/`body-only`/`drop` animation policies — this is the largest size lever and
  the one the local parser cannot evaluate at all.
- Compare `full`/`required` bootstrap policies on a demo with a large tick `-1` pre-roll.
- Test rounds near match start, halftime, overtime, and match end.

Exit criterion: the supported policy plays the selected range without a crash, long blank
period, broken state, or invalid seek behavior.

### Phase 5 — Hardening and batch use

- Add batch trimming and collision-safe naming.
- Add progress reporting and cancellation-safe cleanup.
- Add fuzz/property tests for the outer-frame scanner.
- Benchmark memory, time, and size savings.
- Document compatibility by CS2 demo version/build.

Exit criterion: batch runs are bounded-memory, recoverable, deterministic, and never
overwrite inputs.

### Phase 6 — Optional advanced work

- Synthesize a checkpoint exactly at the requested start to remove checkpoint padding.
- Investigate complete tick rebasing.
- Investigate one output containing multiple disconnected clips.

Each advanced feature requires a separate fidelity specification. None should weaken the
raw-splice path.

## 14. Main risks and mitigations

| Risk | Consequence | Mitigation |
|---|---|---|
| Full packet is not independently playable after bootstrap | load failure or corrupt state | conservative bootstrap, parser comparison, CS2 test |
| Required schema/table update occurred mid-demo | missing baselines or names | detect relevant commands; fall back to earlier retention |
| FileInfo semantics are misunderstood | wrong duration/seeking | test both metadata policies; keep original ticks |
| SpawnGroups trailer references removed data | playback-end or seek issue | test preserve/empty/omit variants |
| Animation is 23–45% of every fixture | poor size reduction | explicit animation policy; report animation bytes kept/dropped |
| Tick-final animation block swept into last-round selections | 17 MB of unrelated data in a one-round clip | frame-index end rule (§7.2), not a tick comparison |
| Large tick `-1` pre-roll copied into every output | 5 MB fixed cost per clip | `--bootstrap required`; measure before defaulting |
| Local parser accepts wrong header offsets and never reads the trailer | false "valid" verdict | structural verifier is the gate, not the parser |
| CS2 playback needs animation the parser ignores | dropping animation looks safe but is not | animation policies decided only by playback tests |
| A new command type is dropped | silent loss of data | raw-copy by default; never restrictive allowlist |
| Parser passes but CS2 rejects output | false confidence | separate parser-valid and playback-valid status |
| Tick padding includes unwanted prior action | confusing clip start | report checkpoint tick; seek to logical start where possible |
| Source is already corrupt/truncated | unsafe output | strict index bounds and trailer validation |

## 15. Definition of done for version one

Version one is complete when:

- single-round and contiguous-round CLI selections work;
- output is written atomically and source files are never changed;
- all retained source payloads are byte-identical;
- short-header offsets point to the output's actual FileInfo and SpawnGroups frames,
  proven by DemoWriter's own structural verifier rather than by a successful parse;
- a valid stop and trailer are present;
- the local parser parses the output without error;
- selected round events and sampled player/entity properties match the source, allowing for
  the one-tick checkpoint gap in §7.1;
- the bootstrap and animation policies in effect are reported, with their byte costs;
- CS2 loads and plays fixtures from multiple match positions;
- dry-run size estimates are within one frame/header of actual output size;
- unsupported or ambiguous inputs fail with actionable errors; and
- measured size reduction is reported rather than promised.

## 16. Recommended first milestone

Implement `inspect` plus a deliberately conservative `trim --round`:

- copy semantic bootstrap frames (`--bootstrap full`);
- retain from the preceding full packet through `round_officially_ended`;
- preserve all command types in that body (`--animation keep`);
- apply the frame-index end rule so a last-round selection does not absorb a tick-final
  animation block;
- preserve original ticks;
- raw-copy SpawnGroups;
- rewrite FileInfo using the absolute-tick policy, with `playback_frames` defined as the
  number of retained `DEM_Packet` frames;
- patch the two short-header pointers; and
- require the structural verifier to pass **and** a successful local-parser reparse.

This milestone answers the highest-risk question—whether a checkpoint-spliced demo is
independently usable—without first taking on nested packet rewriting. Note that it
deliberately produces the *largest* correct output; the size work is the policy experiments
in Phase 4, not this milestone.
