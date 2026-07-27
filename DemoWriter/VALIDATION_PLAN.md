# DemoWriter validation plan

Validation is split into four independent claims:

1. **Structural validity:** framing, lengths, pointers, and trailer are internally
   consistent.
2. **Parser validity:** this repository can parse the output.
3. **Fidelity:** selected source state and events are unchanged.
4. **Playback validity:** CS2 can load, navigate, and display the output correctly.

Passing an earlier layer does not imply passing a later one.

## 1. Fixtures

Start with the repository's three demos:

- `src/parser/test_demo.dem`
- `src/ParseGrenades_rust/1-1f0c17dd-3599-44cc-81d9-da9609cc3e9e.dem`
- `src/demoparser_rust/testdemo/1-1b284e17-e8de-4644-bf3d-19c705f5a08b.dem`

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
- fixed bootstrap/trailer overhead;
- checkpoint-padding bytes;
- percentage reduction.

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
- metadata and SpawnGroups defaults are supported by recorded evidence;
- failures preserve source files and existing destinations.

Only then label the chosen output policy **playback-valid** for the tested CS2 builds.
