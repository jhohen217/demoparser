# CS2 demo format notes for DemoWriter

These notes are limited to facts observed in this repository and the three included test
demos. They are not a complete PBDEMS2 specification.

Labels:

- **[verified]** confirmed by reading repository code.
- **[measured]** observed by scanning included `.dem` files on 2026-07-27.
- **[hypothesis]** requires an implementation experiment or CS2 playback test.

## Outer file structure

**[verified]** The parser begins outer-frame parsing at byte 16. Each outer frame contains
three varints followed by a payload:

```text
command | tick | payload size | payload
```

The parser strips bit `64` from `command` to obtain `EDemoCommands`; bit `64` means the
payload is Snappy-compressed.

Relevant implementation:

- `src/parser/src/first_pass/parser.rs`
- `src/parser/src/first_pass/frameparser.rs`
- `src/parser/src/second_pass/parser.rs`
- `src/csgoproto/src/protobuf.rs`

## Short header

**[verified]** Bytes `0..8` must contain `PBDEMS2\0` for Source 2 demos. The current parser
rejects `HL2DEMO\0` as Source 1.

**[measured]** All three included demos use:

```text
0..8    magic: PBDEMS2\0
8..12   little-endian absolute byte offset to DEM_FileInfo
12..16  little-endian absolute byte offset to post-stop DEM_SpawnGroups
```

Measured pointers:

| Demo | Size | Header FileInfo offset | Actual command | Header SpawnGroups offset | Actual command |
|---|---:|---:|---|---:|---|
| `src/parser/test_demo.dem` | 60,601,900 | 60,601,882 | `DEM_FileInfo` | 60,601,877 | `DEM_SpawnGroups` |
| `src/ParseGrenades_rust/1-1f0c17dd-3599-44cc-81d9-da9609cc3e9e.dem` | 393,792,458 | 393,792,440 | `DEM_FileInfo` | 393,785,123 | `DEM_SpawnGroups` |
| `src/demoparser_rust/testdemo/1-1b284e17-e8de-4644-bf3d-19c705f5a08b.dem` | 424,563,984 | 424,563,966 | `DEM_FileInfo` | 424,556,353 | `DEM_SpawnGroups` |

The existing `handle_short_header` comments are uncertain about these fields, so
DemoWriter should add explicit tests before changing parser documentation.

## Initialization sequence

**[measured]** `src/parser/test_demo.dem` begins with:

```text
DEM_FileHeader       tick -1
DEM_SignonPacket...  tick -1
DEM_SendTables       tick -1
DEM_ClassInfo        tick -1
DEM_StringTables     tick -1
DEM_SignonPacket...  tick -1
DEM_SyncTick         tick -1
DEM_Packet           tick 1
DEM_FullPacket       tick 1
```

The exact number of signon frames and whether individual payloads are compressed varies.
Bootstrap discovery must therefore inspect commands and ticks rather than copy a fixed
number of bytes.

## Checkpoints

**[verified]** The parser treats `DEM_FullPacket` specially and uses its byte offsets as
parallel parsing boundaries. `CDemoFullPacket` contains:

- an optional `CDemoStringTables`; and
- an optional `CDemoPacket`.

**[measured]** Checkpoint statistics:

| Demo | Size (MiB) | Max normal tick (approx.) | Full packets | Observed interval |
|---|---:|---:|---:|---:|
| grenade test | 375.5 | 149,384 | 39 | 3,840 ticks |
| parser test | 57.8 | 57,985 | 16 | 3,840 ticks |
| demoparser test | 404.9 | 188,322 | 50 | 3,840 ticks |

Initialization ticks encoded as `0xffffffff` must not be mistaken for a very large normal
tick when computing maxima.

At 64 ticks/second, 3,840 ticks are 60 seconds. Consequently, checkpoint-based trimming
may retain as much as about one minute before the selected round.

**[hypothesis]** A later full packet plus the original initialization sequence is
sufficient to start an independently playable demo. The parser design strongly supports
this, but only output reparse and CS2 playback tests can establish it.

## Trailer ordering

**[measured]** All included demos end in this order:

```text
... gameplay/animation frames
DEM_Stop
DEM_SpawnGroups
DEM_FileInfo
EOF
```

`DEM_Stop` has a zero-length payload in the measured files. `DEM_SpawnGroups` varies from
empty to several kilobytes. `DEM_FileInfo` has a 13-byte payload in all three measured
files, but the writer must not rely on that size.

## FileInfo

**[verified]** `CDemoFileInfo` contains:

- `playback_time: float`
- `playback_ticks: int32`
- `playback_frames: int32`
- optional `CGameInfo`

The CS-specific game info contains repeated `round_start_ticks`.

**[measured]** In `src/parser/test_demo.dem`, `playback_ticks` matches the stop/trailer
tick (`57,985`), while `playback_frames` is close to the number of ordinary packet frames,
not necessarily the number of all outer frames.

**[hypothesis]** `playback_time` is derived from playback ticks and tick interval, and
`playback_ticks` may be interpreted either as the final absolute tick or the duration of
the recording. The metadata test matrix must resolve this for trimmed demos that begin at
a nonzero tick.

## Round boundaries

**[verified]** The application already builds rounds from non-warmup:

- `round_start`
- `round_freeze_end`
- `round_end`

in `src/demoparser_rust/interface/src/core/demo_processor/round_parser.rs`.

DemoWriter should reuse this behavior so that the round a user selects matches the round
reported elsewhere in the project. `round_officially_ended`, when available, is useful for
retaining the post-round tail but is not currently part of the `RoundInfo` structure.

## Unknowns that must remain explicit

- Whether a full packet is independently playable with only the initial bootstrap.
- Whether a mid-demo send-table/class/schema update ever occurs in supported CS2 demos.
- Which FileHeader and FileInfo time fields CS2 uses for initial position and seek range.
- Whether the post-stop SpawnGroups payload may safely refer to removed animation data.
- Whether the CS2 demo player tolerates absolute frame ticks whose first gameplay tick is
  far above zero.
- Whether full-packet behavior changes across demo version GUIDs or CS2 builds.

None of these should be hidden behind an unconditional “valid demo” claim. Reports should
distinguish structural validity, local-parser validity, and CS2 playback validity.
