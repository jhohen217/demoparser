# DemoWriter validation plan

Validation is split into four independent claims:

1. **Structural validity:** framing, lengths, pointers, and trailer are internally
   consistent.
2. **Parser validity:** this repository can parse the output.
3. **Fidelity:** selected source state and events are unchanged.
4. **Playback validity:** CS2 can load, navigate, and display the output correctly.

Passing an earlier layer does not imply passing a later one.

**Parser validity is a weak claim, and deliberately so.** This repository's parser breaks
out of its frame loop on `DEM_Stop` in both passes
(`first_pass/parser.rs:127`, `second_pass/parser.rs:115`), never reads either short-header
pointer (`first_pass/parser.rs:335-376`), and skips `DEM_AnimationData` entirely
(`first_pass/parser.rs:161`, `second_pass/parser.rs:98`). A demo with wrong header offsets,
a malformed trailer, or no animation at all parses here without complaint. Structural
validity (layer 1) and playback validity (layer 4) are therefore the load-bearing gates;
layer 2 only proves the gameplay stream is decodable.

## 1. Fixtures

Start with the repository's three demos:

- `src/parser/test_demo.dem`
- `src/ParseGrenades_rust/1-1f0c17dd-3599-44cc-81d9-da9609cc3e9e.dem`
- `src/demoparser_rust/testdemo/1-1b284e17-e8de-4644-bf3d-19c705f5a08b.dem`
- `src/demoparser_rust/testdemo/1-817db707-…-1-1.dem/1-817db707-…-1-1.dem` — contains no
  animation frames at all, making it the control case for animation-policy tests

Add fixtures covering:

- Valve matchmaking and community-server demos;
- demos from at least two CS2 build/demo-version GUIDs;
- regulation, halftime, overtime, and match-end rounds;
- demos with animation data and demos without it;
- demos with voice data, grenades, disconnects/reconnects, and substitutions;
- a round beginning immediately after a checkpoint;
- a round beginning just before the next checkpoint;
- a truncated/corrupt demo;
- a demo whose SpawnGroups trailer is empty; and
- a demo whose SpawnGroups trailer is non-empty.

Known coverage gaps in the current four fixtures, each of which needs a new fixture before
the corresponding code path can be tested at all:

- none contains `CGameInfo` in `CDemoFileInfo`, so `round_start_ticks` rewriting is
  untested;
- none contains `DEM_UserCmd`, `DEM_ConsoleCmd`, `DEM_SaveGame`, `DEM_CustomData` or
  `DEM_CustomDataCallbacks`, so the raw-copy path for those commands is untested;
- only `test_demo.dem` has a tick-final trailing animation block;
- animation composition differs in all four (data+headers, data only, none at all), so
  every animation assertion must be written per fixture;
- only the grenade demo has `DEM_Recovery`, and only in its initialization region.

Record these gaps in the fixture manifest so a passing suite is not mistaken for coverage.

Large demo files must remain ignored by Git. Store fixture identities, hashes, sizes, build
numbers, and expected round metadata in a small checked-in manifest.

## 2. Unit tests

### Varints

- Encode/decode boundary values.
- Reject overlong and overflowing input.
- Reject truncated input.
- Confirm `u32::MAX` round-trips.

### Frame scanning

- Correctly split synthetic frames at every varint width.
- Preserve compressed-command bit separately from command identity.
- Detect payloads beyond EOF.
- Detect invalid commands.
- Detect trailer frames after `DEM_Stop`.
- Confirm scan → raw copy is byte-identical.

### Short header

- Reject bad magic.
- Reject pointers outside the file.
- Verify pointers land exactly on the expected command.
- Patch offsets correctly when payload sizes change.
- Reject output offsets greater than `u32::MAX`.

### Selection

- Pick the greatest full-packet tick not exceeding the logical start.
- Include every frame from checkpoint through physical end.
- Exclude the original stop and trailer.
- Handle exact-checkpoint starts.
- Reject a start before the first usable checkpoint.
- Resolve inclusive round ranges correctly.
- Cap default tail before the next round start.
- Start the body at the full-packet frame, not at the same-tick `DEM_Packet` preceding it.
- End the body at the last `DEM_Packet` in range, so a tick-final animation block is never
  pulled in by the end rule.

### Policies

- `--animation keep|body-only|drop` selects exactly the expected frame set on a fixture
  with a trailing block and on one without.
- `--bootstrap full|required` keeps required init records under both settings and drops
  only tick `-1` animation/recovery frames under `required`.
- Frames carrying tick `-1` outside the initialization region (if any fixture ever has
  them) are classified by position, not by tick.
- Each policy's reported byte cost equals the measured difference in output size.

### Metadata

- Decode/re-encode FileInfo while preserving unmodified fields.
- Filter round-start ticks predictably.
- Calculate frame counts using a documented definition.
- Exercise absolute and window-duration policies.

## 3. Structural verification

After every write:

1. Check `PBDEMS2\0`.
2. Read the two short-header offsets.
3. Scan all frames without recovery heuristics.
4. Confirm every payload range is within EOF.
5. Confirm exactly one terminal `DEM_Stop`.
6. Confirm the header SpawnGroups pointer lands on the post-stop `DEM_SpawnGroups`.
7. Confirm the header FileInfo pointer lands on `DEM_FileInfo`.
8. Confirm FileInfo is the last complete frame.
9. Confirm there are no unexplained trailing bytes.
10. Confirm the first body frame is the planned full packet.

The verifier should emit machine-readable results for CI.

## 4. Parser verification

Parse both source and trimmed demo using equivalent settings.

Required checks:

- output parses without an error;
- selected round start/freeze/end events exist;
- the only permitted event loss is the `DEM_Packet` at the checkpoint tick, which is
  structurally unavoidable (see `IMPLEMENTATION_PLAN.md` §7.1); assert that gap explicitly
  rather than tolerating unexplained differences;
- no event outside the intended physical retained range is unexpectedly exposed;
- all selected kills match by tick, attacker, victim, weapon, and position;
- player Steam IDs/names and teams match;
- sampled entity properties match at the same original ticks;
- weapon-fire, hurt, death, grenade, and projectile events match;
- user-command/button data match where requested;
- voice-frame tick/count match if voice is retained;
- output ends at the planned tick.

Compare values, not merely row counts. Float comparisons should use the same exact/tolerant
policy used by current analytics outputs.

For raw-copied frames, also hash each retained payload and confirm equality with its source
payload.

### Playback results (CS2 build 10847)

Driving the game over `-netconport 31338` makes this layer automatable: load a clip, seek
into it, and grep the engine's own output for `FATAL`, `GetClassBaseline` and
`Demo Skipping finished`. `scratchpad/playtest.ps1` does exactly that and prints one line
per clip.

| Clip | Load | Seek into content | Engine errors |
|---|---|---|---|
| no-animation demo, round 8 | ok | ok | none |
| second Faceit demo, round 5 | ok | ok | none |

Linear playback starts inside the selected round and advances at 64 ticks/s. The second
demo was never used while developing the fixes, so it is a genuine held-out case.

Two fixtures cannot be tested this way at all: CS2 rejects `test_demo.dem` and the grenade
demo untrimmed with `NETWORK_DISCONNECT_REPLAY_INCOMPATIBLE (Network version 13984)`. Check
that a source demo plays before blaming a clip built from it.

### Results so far

Layers 1–3 pass on all four fixtures. Negative tests behave: a truncated demo, random
bytes, a reversed range, a missing round, `destination == source`, and an existing
destination without `--force` all fail with an actionable message and no output written.
The source hash is unchanged after every failure.

Not yet covered, and worth building before calling layer 3 complete: per-frame payload hash
comparison between source and clip, and a kill-by-kill event comparison. Round boundaries
matching exactly is good evidence, but it is not the whole fidelity claim.

## 5. Playback verification in CS2

For each representative fixture:

- load from the console;
- load from the demo browser if applicable;
- verify time to first visible selected gameplay;
- pause and resume;
- change playback speed;
- seek backward and forward within the retained range;
- seek to logical round start;
- switch player POV;
- use free camera;
- toggle x-ray and HUD;
- verify player names, teams, scores, weapons, economy, and kill feed;
- verify grenade effects and trajectories;
- verify animations and ragdolls;
- verify audio/voice behavior;
- play through the synthetic stop;
- return to UI without a crash or hang.

Record console warnings and errors. A visually plausible clip with repeated entity-delta or
string-table errors is not a pass.

### Metadata experiment matrix

Test combinations on the same source selection:

| Variant | Frame ticks | FileInfo | FileHeader start | SpawnGroups |
|---|---|---|---|---|
| A | original | absolute final tick | unchanged | preserved |
| B | original | retained duration | unchanged | preserved |
| C | original | retained duration | checkpoint tick | preserved |
| D | original | winning policy | winning policy | empty |
| E | original | winning policy | winning policy | omitted |

### Animation and bootstrap experiment matrix

Run on the same source selection, after a metadata variant has won. These decide the two
largest size levers and cannot be evaluated by the local parser at all, since it skips
`DEM_AnimationData` and never reads the trailer.

| Variant | Animation | Bootstrap | What it answers |
|---|---|---|---|
| A1 | keep | full | baseline; largest correct output |
| A2 | body-only | full | is the tick-final block needed for mid-match clips? |
| A3 | body-only | required | is the tick `-1` pre-roll needed at all? |
| A4 | drop | full | does CS2 play a demo with no animation frames? |
| A5 | drop | required | smallest possible output; expected to be parser-valid only |

For each variant record: output size, load success, visible animation quality, ragdolls,
and any console spew about animation or sequence data. A variant that loads but shows
T-posed or frozen models is a fail, not a partial pass.

Only after these tests should a default be declared playback-compatible.

Tick-rebased variants belong to a later experiment because they require nested-message
analysis, not just different metadata.

## 6. Round-position matrix

For each compatible demo type, trim:

- first regulation round;
- a middle regulation round;
- halftime transition round;
- final regulation round;
- first overtime round, if present;
- a middle overtime round;
- final match round;
- two adjacent rounds;
- three adjacent rounds.

This catches assumptions about initial signon, side swaps, score state, overtime rules, and
end-of-match messages.

## 7. Negative tests

The tool must fail safely for:

- Source 1 magic;
- random input;
- files shorter than 16 bytes;
- invalid header pointers;
- truncated frame-header varints;
- truncated payloads;
- absent full packets;
- absent requested rounds;
- reversed ranges;
- destination equal to source;
- existing destination without `--force`;
- unwritable destination;
- output over the supported pointer range;
- parser-validation failure.

Confirm the source hash is unchanged after every failure.

## 8. Performance and size tests

Measure:

- scan time;
- round-parse time;
- write time;
- validation time;
- peak resident memory;
- source size;
- planned size;
- actual output size;
- bytes by retained command type;
- fixed bootstrap/trailer overhead, per bootstrap policy;
- animation bytes retained and dropped, split into body and tick-final block;
- checkpoint-padding bytes;
- percentage reduction.

Round resolution is expected to dominate total runtime, because it requires a full
`parse_demo` of the source. Report it as its own line item so that a slow run is not
mistaken for slow writing.

Targets for the raw-splice implementation:

- memory should be bounded by frame index plus copy buffers, not demo size;
- no payload should be decompressed merely to copy it;
- dry-run estimate should exactly match actual output after metadata sizes stabilize;
- output size should be proportional to bootstrap + checkpoint padding + selected body,
  not total match length.

Do not set a universal percentage-reduction requirement: a long selected range or
animation-heavy tail can legitimately retain much more data. Report the measured result.

## 9. Determinism and recovery

- Repeating the same trim with the same policy should produce identical bytes.
- Interrupting a write must leave the source untouched and no final destination file.
- A failed validation must not promote the temporary file.
- Batch mode must identify which outputs succeeded without retrying completed outputs
  blindly.

## 10. Release gate

Label the utility **experimental/parser-valid** until all of these are true:

- structural test suite passes;
- fidelity comparisons pass on every fixture;
- at least the round-position matrix passes in CS2 on two demo versions/builds;
- no unresolved console errors indicate state corruption;
- metadata, SpawnGroups, animation and bootstrap defaults are each supported by recorded
  evidence, not by the fact that a clip looked fine once;
- failures preserve source files and existing destinations.

Only then label the chosen output policy **playback-valid** for the tested CS2 builds.
