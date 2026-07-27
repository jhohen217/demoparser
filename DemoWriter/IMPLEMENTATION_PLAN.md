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

## 3. Version-one decisions

### Supported

- PBDEMS2/CS2 demos only.
- One round selected by match round number.
- One contiguous inclusive range of rounds.
- Optional explicit tick range for debugging and format research.
- Raw preservation of source payload bytes and compression.
- Original source tick numbers.
- Parser validation before the output is accepted.
- A dry-run mode reporting estimated output size and checkpoint padding.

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

Initial CLI defaults:

```text
--tail-ticks 256
--checkpoint before
--preserve-ticks
```

The exact default tail should be finalized from playback tests. It must be reported in the
output manifest so downstream users know the retained semantic range.

Explicit `--ticks START-END` is an expert/debug option. It still expands the physical
start backward to a checkpoint and does not promise a complete logical round.

## 7. Checkpoint selection

Given the requested start tick:

1. Select the greatest `DEM_FullPacket.tick <= requested_start_tick`.
2. Reject the operation if no usable checkpoint exists.
3. Set `body_first_frame` to that full packet.
4. Set `body_last_frame` to the last complete frame at or before the physical end.
5. Include all outer-frame command types in this interval unless a command is proven safe
   to omit.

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
`DEM_Stop`, post-stop trailer frames, and any frame specifically rejected after testing.

## 8. Bootstrap construction

The new file must begin with the 16-byte PBDEMS2 short header followed by the initialization
records needed to interpret later packets.

The conservative first bootstrap is the source's ordered pre-game initialization sequence,
ending before the first ordinary gameplay `DEM_Packet`/`DEM_FullPacket`. In the included
test demo this contains:

- `DEM_FileHeader`
- `DEM_SignonPacket` records
- `DEM_SendTables`
- `DEM_ClassInfo`
- `DEM_StringTables`
- `DEM_SyncTick`

Bootstrap selection must be semantic, not based on a hardcoded byte offset or number of
frames. Preserve unknown initialization command types encountered before the first
gameplay frame and report them.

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

All three included demos follow this layout. Recalculate both offsets after writing the
new body and trailer. Reject outputs larger than `u32::MAX` until the format's large-file
behavior is explicitly understood.

### `DEM_FileHeader`

Start by preserving the source message exactly. Investigate whether CS2 requires
`server_start_tick` to match the retained checkpoint. Only patch it if playback testing
demonstrates a need, and preserve unknown fields when re-encoding.

### `DEM_FileInfo`

Decode the source `CDemoFileInfo`, clone it, and update fields whose meaning is confirmed:

- `playback_ticks`
- `playback_frames`
- `playback_time`
- `game_info.cs.round_start_ticks`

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
- retained frame counts by command;
- short-header offsets;
- metadata policy;
- parser-validation results;
- playback-validation status (`not tested` for normal automated runs);
- source and output hashes.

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

## 13. Implementation phases

### Phase 0 — Characterize the format

- Add a read-only `inspect` command.
- Confirm short-header pointers and trailer ordering across all test demos.
- Dump frame counts, full-packet ticks, round ticks, and byte spans.
- Decode the source FileHeader, FileInfo, and SpawnGroups messages.
- Record CS2 build/demo-version information with each fixture.

Exit criterion: the inspector describes every frame without an out-of-bounds read and
agrees with the current parser on full-packet and round locations.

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
- Reparse the output using the local parser.

Exit criterion: a selected round's events and player/entity values match the same ticks in
the source parse.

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
| Animation frames dominate size near match end | poor size reduction | report command-byte breakdown; trim only selected interval |
| A new command type is dropped | silent loss of data | raw-copy by default; never restrictive allowlist |
| Parser passes but CS2 rejects output | false confidence | separate parser-valid and playback-valid status |
| Tick padding includes unwanted prior action | confusing clip start | report checkpoint tick; seek to logical start where possible |
| Source is already corrupt/truncated | unsafe output | strict index bounds and trailer validation |

## 15. Definition of done for version one

Version one is complete when:

- single-round and contiguous-round CLI selections work;
- output is written atomically and source files are never changed;
- all retained source payloads are byte-identical;
- short-header offsets point to the output's actual FileInfo and SpawnGroups frames;
- a valid stop and trailer are present;
- the local parser parses the output without error;
- selected round events and sampled player/entity properties match the source;
- CS2 loads and plays fixtures from multiple match positions;
- dry-run size estimates are within one frame/header of actual output size;
- unsupported or ambiguous inputs fail with actionable errors; and
- measured size reduction is reported rather than promised.

## 16. Recommended first milestone

Implement `inspect` plus a deliberately conservative `trim --round`:

- copy semantic bootstrap frames;
- retain from the preceding full packet through `round_officially_ended`;
- preserve all command types in that body;
- preserve original ticks;
- raw-copy SpawnGroups;
- rewrite FileInfo using the absolute-tick policy;
- patch the two short-header pointers; and
- require a successful local-parser reparse.

This milestone answers the highest-risk question—whether a checkpoint-spliced demo is
independently usable—without first taking on nested packet rewriting.
