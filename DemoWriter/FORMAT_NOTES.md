# CS2 demo format notes for DemoWriter

These notes are limited to facts observed in this repository and the three included test
demos. They are not a complete PBDEMS2 specification.

Labels:

- **[verified]** confirmed by reading repository code.
- **[measured]** observed by scanning included `.dem` files on 2026-07-27. The full frame
  census below was produced by a throwaway scanner that decodes every outer frame from byte
  16 and lands exactly on EOF in all three files, which is itself evidence that the framing
  model is correct.
- **[hypothesis]** requires an implementation experiment or CS2 playback test.

Fixture short names used throughout:

| Short name | Path | Size |
|---|---|---:|
| parser test | `src/parser/test_demo.dem` | 60,601,900 |
| grenade test | `src/ParseGrenades_rust/1-1f0c17dd-…​.dem` | 393,792,458 |
| demoparser test | `src/demoparser_rust/testdemo/1-1b284e17-…​.dem` | 424,563,984 |
| no-animation test | `src/demoparser_rust/testdemo/1-817db707-…-1-1.dem/…-1-1.dem` | 175,906,634 |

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

**[measured]** Scanning each fixture frame-by-frame from byte 16 consumes the file exactly:
the final frame ends on the last byte, with no trailing bytes and no invalid command IDs.
Frame counts: 60,445 (parser test), 188,875 (grenade test), 221,706 (demoparser test).

## Short header

**[verified]** Bytes `0..8` must contain `PBDEMS2\0` for Source 2 demos. The current parser
rejects `HL2DEMO\0` as Source 1.

**[measured]** All three demos use:

```text
0..8    magic: PBDEMS2\0
8..12   little-endian absolute byte offset to the DEM_FileInfo frame
12..16  little-endian absolute byte offset to the post-stop DEM_SpawnGroups frame
```

| Demo | Size | Header bytes 8..12 | Command at that offset | Header bytes 12..16 | Command at that offset |
|---|---:|---:|---|---:|---|
| parser test | 60,601,900 | 60,601,882 | `DEM_FileInfo` | 60,601,877 | `DEM_SpawnGroups` |
| grenade test | 393,792,458 | 393,792,440 | `DEM_FileInfo` | 393,785,123 | `DEM_SpawnGroups` |
| demoparser test | 424,563,984 | 424,563,966 | `DEM_FileInfo` | 424,556,353 | `DEM_SpawnGroups` |
| no-animation test | 175,906,634 | 175,906,616 | `DEM_FileInfo` | 175,906,611 | `DEM_SpawnGroups` |

Byte-level confirmation for the parser test demo — the final 28 bytes decode as three
complete frames, and both header pointers land exactly on a frame boundary:

```text
60601872  00 81 c5 03 00              DEM_Stop         tick 57985  size 0
60601877  0f 81 c5 03 00              DEM_SpawnGroups  tick 57985  size 0     <- bytes 12..16
60601882  02 81 c5 03 0d + 13 bytes   DEM_FileInfo     tick 57985  size 13    <- bytes 8..12
60601900  EOF
```

**[verified]** This repository's parser does not use either pointer.
`handle_short_header` reads bytes `8..12` into a variable named `_no_clue_what_this_is`,
never reads bytes `12..16`, and its file-length sanity check is commented out
(`src/parser/src/first_pass/parser.rs:335-376`). Its `+ 18` interpretation
(`bytes[8..12] + 18 == file length`) holds only because the `DEM_FileInfo` frame happens to
be exactly 18 bytes in all three fixtures. **A trimmed demo with wrong header pointers
would still parse cleanly here.** DemoWriter must verify these fields itself.

## Initialization sequence

**[measured]** The parser test demo begins with 15 frames / 89.6 KB:

```text
DEM_FileHeader       tick -1
DEM_SignonPacket...  tick -1   (6 frames, incl. two compressed)
DEM_SendTables       tick -1
DEM_ClassInfo        tick -1
DEM_StringTables     tick -1
DEM_SignonPacket...  tick -1   (4 frames)
DEM_SyncTick         tick -1
DEM_Packet           tick 1
DEM_FullPacket       tick 1
```

**[measured]** The grenade test demo's initialization region is 1,538 frames / **5.25 MB**
before its first gameplay `DEM_Packet` (tick 0). The extra bulk is animation and recovery
data, all carrying tick `-1`:

| Command | Frames at tick `-1` | Payload bytes |
|---|---:|---:|
| `DEM_AnimationData` | 1,138 | 4,318,422 |
| `DEM_AnimationHeader` | 369 | 807,829 |
| `DEM_Recovery` | 16 | 15,583 |
| `DEM_SignonPacket` | 10 | 35,787 |
| `DEM_SendTables` | 1 | 40,774 |
| `DEM_StringTables` | 1 | 15,485 |
| `DEM_ClassInfo` | 1 | 3,130 |
| `DEM_FileHeader` | 1 | 167 |
| `DEM_SyncTick` | 1 | 0 |

Two consequences for DemoWriter:

1. Bootstrap cost is not a constant. It ranges from 90 KB to 5.25 MB across three fixtures,
   so "copy everything before the first gameplay frame" needs an opt-out.
2. **Tick `-1` is not a marker for "initialization record".** `DEM_AnimationData`,
   `DEM_AnimationHeader` and `DEM_Recovery` all use it. Frame classification must be by
   position and command type.

Bootstrap discovery must therefore inspect commands and positions rather than copy a fixed
number of bytes or filter on tick.

## Frame census

**[measured]** Frames and payload bytes per command. "tail" means after the last
`DEM_Packet` in the file.

### parser test — 60,601,900 bytes, 60,445 frames, last tick 57,985

| Command | Group | Frames | Payload bytes | Tick range |
|---|---|---:|---:|---|
| `DEM_Packet` | body | 57,970 | 32,127,500 | 1 … 57,985 |
| `DEM_AnimationData` | body | 2,432 | 10,201,850 | 22 … 57,676 |
| `DEM_AnimationData` | **tail** | **9** | **17,143,738** | all 57,985 |
| `DEM_FullPacket` | body | 16 | 696,115 | 1 … 57,601 |
| `DEM_SignonPacket` | body | 10 | 33,369 | -1 |
| `DEM_SendTables` | body | 1 | 39,198 | -1 |
| `DEM_StringTables` | body | 1 | 13,428 | -1 |
| `DEM_ClassInfo` | body | 1 | 3,274 | -1 |
| `DEM_FileHeader` | body | 1 | 201 | -1 |
| `DEM_SyncTick` | body | 1 | 0 | -1 |
| `DEM_Stop` / `DEM_SpawnGroups` / `DEM_FileInfo` | tail | 1 each | 0 / 0 / 13 | 57,985 |

### grenade test — 393,792,458 bytes, 188,875 frames, last tick 149,384

| Command | Group | Frames | Payload bytes | Tick range |
|---|---|---:|---:|---|
| `DEM_Packet` | body | 149,344 | 281,501,428 | 0 … 149,384 |
| `DEM_AnimationData` | body | 27,692 | 79,933,578 | -1 … 141,697 |
| `DEM_AnimationHeader` | body | 11,766 | 29,282,772 | -1 … 132,194 |
| `DEM_FullPacket` | body | 39 | 1,841,037 | 0 … 145,920 |
| `DEM_Recovery` | body | 16 | 15,583 | -1 |
| `DEM_SignonPacket` | body | 10 | 35,787 | -1 |
| `DEM_Stop` / `DEM_SpawnGroups` / `DEM_FileInfo` | tail | 1 each | 0 / 7,311 / 13 | 149,384 |

### no-animation test — 175,906,634 bytes, 96,353 frames, last tick 96,317

| Command | Group | Frames | Payload bytes | Tick range |
|---|---|---:|---:|---|
| `DEM_Packet` | body | 96,309 | 174,317,978 | 1 … 96,317 |
| `DEM_FullPacket` | body | 26 | 913,070 | 1 … 96,001 |
| `DEM_SignonPacket` | body | 10 | 44,594 | -1 |
| `DEM_SendTables` | body | 1 | 40,521 | -1 |
| `DEM_StringTables` | body | 1 | 25,377 | -1 |
| `DEM_ClassInfo` | body | 1 | 3,243 | -1 |
| `DEM_FileHeader` | body | 1 | 167 | -1 |
| `DEM_SyncTick` | body | 1 | 0 | -1 |
| `DEM_Stop` / `DEM_SpawnGroups` / `DEM_FileInfo` | tail | 1 each | 0 / 0 / 13 | 96,317 |

This demo contains **no animation frames of any kind** — no `DEM_AnimationData`, no
`DEM_AnimationHeader`. `DEM_Packet` is 99.1% of the file, the initialization region is 15
frames / ~114 KB, and the trailer is the minimal three frames with an empty
`DEM_SpawnGroups`. It is the cleanest possible case for trimming: output size is essentially
linear in the selected duration, and the animation policy is a no-op.

### demoparser test — 424,563,984 bytes, 221,706 frames, last tick 188,322

| Command | Group | Frames | Payload bytes | Tick range |
|---|---|---:|---:|---|
| `DEM_Packet` | body | 188,222 | 324,851,856 | 0 … 188,322 |
| `DEM_AnimationData` | body | 26,664 | 83,542,605 | -1 … 180,637 |
| `DEM_AnimationHeader` | body | 6,752 | 12,795,662 | -1 … 171,107 |
| `DEM_FullPacket` | body | 50 | 1,964,867 | 0 … 188,160 |
| `DEM_SignonPacket` | body | 10 | 36,037 | -1 |
| `DEM_Stop` / `DEM_SpawnGroups` / `DEM_FileInfo` | tail | 1 each | 0 / 7,607 / 13 | 188,322 |

Notes:

- No fixture contains `DEM_UserCmd`, `DEM_ConsoleCmd`, `DEM_SaveGame`, `DEM_CustomData` or
  `DEM_CustomDataCallbacks`. The plan's retention list for those commands is precautionary,
  not observed.
- Animation composition varies wildly across four demos of the same format: 45% of the
  parser test, 28% of the grenade test, 23% of the demoparser test, and **0% of the
  no-animation test**. The parser test has `DEM_AnimationData` but no `DEM_AnimationHeader`;
  the middle two have thousands of both; the fourth has neither. Nothing about animation
  presence, pairing, or placement can be assumed — it must be measured per demo.
- Only four command types are present in every fixture: `DEM_Packet`, `DEM_FullPacket`,
  and the initialization records. Everything else is optional in practice.

## The tick-final animation block

**[measured]** The parser test demo places **nine `DEM_AnimationData` frames totalling
17.14 MB** after its last `DEM_Packet` (offset 43,457,939) and before `DEM_Stop` (offset
60,601,872). Every one carries the final tick, 57,985, and individual payloads run
1.4–2.5 MB:

```text
60432  off=43457939   DEM_Packet         tick=57985  size=129
60433  off=43458068   DEM_AnimationData  tick=57985  size=2143400
…      (7 more)
60441  off=58950022   DEM_AnimationData  tick=57985  size=1651843
60442  off=60601872   DEM_Stop           tick=57985  size=0
```

The other two fixtures have **no** such block — their tails are exactly
`DEM_Stop`, `DEM_SpawnGroups`, `DEM_FileInfo`.

**[hypothesis]** This is buffered animation flushed at the end of recording rather than
data belonging to the final tick. Until that is settled, a tick-based "keep everything up
to the physical end" rule will silently absorb 28% of that file into any final-round clip,
which is why the end rule is expressed in frame indices (`IMPLEMENTATION_PLAN.md` §7.2).

## Checkpoints

**[verified]** The parser treats `DEM_FullPacket` specially and uses its byte offsets as
parallel parsing boundaries. `CDemoFullPacket` contains:

- an optional `CDemoStringTables`; and
- an optional `CDemoPacket`.

**[measured]** Checkpoint statistics:

| Demo | Full packets | First tick | Interval | Last checkpoint tick |
|---|---:|---:|---:|---:|
| parser test | 16 | 1 | 3,840 | 57,601 |
| grenade test | 39 | 0 | 3,840 | 145,920 |
| demoparser test | 50 | 0 | 3,840 | 188,160 |
| no-animation test | 26 | 1 | 3,840 | 96,001 |

The interval is exactly 3,840 ticks with no irregular gaps in any fixture. At 64 ticks/s
that is 60 seconds, so checkpoint-based trimming may retain up to about one minute before
the selected round. Because the first checkpoint is at tick 0 or 1, "no usable checkpoint
before the requested round" is effectively unreachable — the realistic failure is padding,
not absence.

**[measured]** A `DEM_FullPacket` at tick `T` always appears **immediately after** the
`DEM_Packet` for tick `T`, in every checkpoint inspected in both large fixtures:

```text
50970  off=112689391  DEM_Packet      tick=38400  size=2580
50971  off=112691977  DEM_FullPacket  tick=38400  size=41247
50972  off=112733231  DEM_Packet      tick=38401  size=2157
```

So a body that starts at the full packet omits that tick's `DEM_Packet` and any game events
it carried. Starting one frame earlier is not an option: that packet is a delta.

Initialization ticks encoded as `0xffffffff` must not be mistaken for a very large normal
tick when computing maxima; a naive varint accumulate into `i32` yields `-1`, which is the
intended reading.

**[hypothesis]** A later full packet plus the original initialization sequence is
sufficient to start an independently playable demo. The parser design supports this — the
second pass starts at an arbitrary full-packet offset and parses it with entities enabled
when it is the thread's first (`src/parser/src/second_pass/parser.rs:159`) — but only
output reparse and CS2 playback tests can establish it for the game client.

## Trailer ordering

**[measured]** All included demos end in this order:

```text
... gameplay frames (and, in the parser test demo, a 17 MB animation block)
DEM_Stop
DEM_SpawnGroups
DEM_FileInfo
EOF
```

`DEM_Stop` has a zero-length payload in all four files. `DEM_SpawnGroups` is empty in the
parser test and no-animation test demos, 7,311 bytes in the grenade test demo and 7,607
bytes in the demoparser test demo. `DEM_FileInfo` has a 13-byte payload in all four, but
the writer must not rely on that size.

**[verified]** Neither parser pass ever reads the trailer: both break out of their frame
loop on `DEM_Stop` (`first_pass/parser.rs:127`, `second_pass/parser.rs:115`). Separately,
`slice_packet_bytes` rejects any frame whose payload ends at or past EOF (`>=`, not `>`),
so the final `DEM_FileInfo` frame could not be read even without the early break. A
successful local parse says nothing about the trailer's correctness.

## FileInfo

**[verified]** `CDemoFileInfo` contains:

- `playback_time: float`
- `playback_ticks: int32`
- `playback_frames: int32`
- optional `CGameInfo`

The CS-specific game info contains repeated `round_start_ticks`.

**[measured]** The parser test demo's 13-byte payload decodes completely as:

```text
0d 00 81 62 44   field 1, fixed32   playback_time   = 906.0
10 81 c5 03      field 2, varint    playback_ticks  = 57985
18 f2 c4 03      field 3, varint    playback_frames = 57970
                 field 4 (game_info) absent
```

Decoded across all four fixtures:

| Demo | `playback_time` | `playback_ticks` | `playback_frames` | `DEM_Packet` count | `ticks / 64` |
|---|---:|---:|---:|---:|---:|
| parser test | 906.015625 | 57,985 | 57,970 | 57,970 | 906.015625 |
| grenade test | 2334.125 | 149,384 | 149,344 | 149,344 | 2334.125 |
| demoparser test | 2942.53125 | 188,322 | 188,222 | 188,222 | 2942.53125 |
| no-animation test | 1504.953125 | 96,317 | 96,309 | 96,309 | 1504.953125 |

Findings, each holding 4/4:

- **No fixture contains `CGameInfo`**, and therefore none contains `round_start_ticks` —
  all four have the identical 13-byte payload. Any plan step that rewrites round-start
  metadata is currently untestable and must be written defensively.
- `playback_frames` **exactly equals the `DEM_Packet` frame count**, in every fixture. It is
  neither the total frame count nor the tick count. Use that definition.
- `playback_ticks` equals the final frame tick.
- `playback_time` is exactly `playback_ticks / 64`, bit-for-bit, in every fixture. Compute
  it that way. (An earlier hand-decode of the parser test demo suggested an off-by-one
  relationship; that was a decode error, and the plain formula is correct.)

**[hypothesis]** `playback_ticks` may be read by CS2 as either the final absolute tick or
the duration of the recording. The metadata test matrix must resolve this for trimmed demos
that begin at a nonzero tick.

## Round boundaries

**[verified]** The application already builds rounds from non-warmup:

- `round_start`
- `round_freeze_end`
- `round_end`

in `src/demoparser_rust/interface/src/core/demo_processor/round_parser.rs`.

DemoWriter should reuse this behavior so that the round a user selects matches the round
reported elsewhere in the project. Two constraints come with it:

- `round_parser` operates on a fully built `parser::parse_demo::DemoOutput`, so round
  resolution requires a **complete parse of the source demo**, which costs far more than
  the frame scan and the byte copy combined.
- `round_officially_ended` is a synthesized event
  (`src/parser/src/second_pass/game_events.rs:912`) and is **not** a field on `RoundInfo`
  (`…/demo_processor/types.rs:51`), which carries only `round`, `start_tick`, `end_tick`,
  `freeze_end`, `winner`, `win_reason`. Using it for the round tail means extending
  `RoundInfo` or reading raw game events alongside it.

## What CS2 requires that the local parser does not

**[verified by playback]** Measured by driving CS2 over its net console port
(`-insecure -dev -console -netconport 31338`) and reading the engine's own output. Each of
these produced a clip that this repository's parser read perfectly and that CS2 would not
play.

1. **The opening gameplay burst is mandatory.** A clip of signon records plus a mid-match
   checkpoint reaches `CLoadSpawnGroupsPrerequisite: waiting for first spawn group` and
   hangs on the loading screen forever. The message that makes the client load the map's
   spawn group is in the demo's first `DEM_Packet`/`DEM_FullPacket`, not in the signon
   block. Copying those two frames (≈40 KB) fixes the hang:
   `LOADINGSCREEN -> INGAME`, `[1: de_cache | main lump | mapload] AsyncLoadSpawnGroup`.

2. **`instancebaseline` must be present at the checkpoint, and full packets often do not
   carry it.** Without it the engine emits
   `FATAL ERROR: GetClassBaseline: FindStringIndex(191-CWeaponMAC10) failed` on reaching or
   seeking to the checkpoint, then terminates. Measured presence of `string_table` in each
   full packet is irregular — it is populated on some checkpoints and empty on others, with
   no visible pattern:

   | Demo | checkpoint ticks carrying tables | ticks carrying none |
   |---|---|---|
   | no-animation test | 3841, 7681, 11521, 15361, 19201, 23041 | 1, 26881, 38401, … |
   | parser test | 3841, 7681, 11521, 19201, 34561, 49921 | 15361, 23041, 26881, 30721, 38401, … |

   Emitting the most recent non-empty snapshot as a synthetic `DEM_StringTables` frame
   before the checkpoint resolves it. An older snapshot is sufficient — it still names every
   class seen up to that point, which is what `GetClassBaseline` looks up.

3. **The outer frame tick drives the playback clock.** The engine plays from the first
   frame's tick, so a clip whose startup burst is labelled tick 1 and whose content starts
   at tick 38401 plays ten minutes of frozen opening-tick state first. Measured directly:
   with the burst left at tick 1 the client's first reported position was game tick 11143;
   relabelled to the checkpoint it was 30341, inside the selected round. Rewriting only the
   outer tick varint of those frames — payload untouched — removes the dead air.

4. **Convar updates broadcast mid-match are lost.** `mp_startmoney` reads `0` in a clip
   versus `800` in the source, because `NET_SetConVar` messages sent when the match left
   warmup are inside dropped packets. Same for `mp_halftime`, `mp_give_player_c4` and the
   rest of that batch. Entity state is unaffected — a clip and its source return identical
   values for balance, health, armor, team and position at the same tick.

**[verified by playback]** CS2 also refuses demos from older builds outright, trimmed or
not: `NETWORK_DISCONNECT_REPLAY_INCOMPATIBLE (Network version 13984 is incompatible.)`. The
parser test and grenade test demos fail this check untrimmed, so they are useful for parser
work but cannot be used for playback validation on a current client.

## Map identity, and swapping it

**[verified by playback]** Which map a demo loads is written in three places, and only the
last one actually loads anything:

| Where | Field | Effect |
|---|---|---|
| `DEM_FileHeader` | `map_name` | metadata; what `demo_info` and the UI show |
| `svc_ServerInfo` | `map_name`, `game_session_config.s1_mapname`, `game_session_manifest` | session metadata, loading-screen title, `maps/<name>_camera_nodes.kv3` lookup |
| `CNETMsg_SpawnGroup_Load` | `worldname`, `entitylumpname`, `spawngroupmanifest` | **loads the world** |

**[verified]** There is no map version or checksum anywhere in CS2's protobufs — no
`map_crc`, which Source 1 had. The client loads whatever copy of the map it has installed,
which is why an old demo renders against updated geometry silently. Workshop maps are the
exception: `addon_name` names the addon, and the client will fetch that addon, which is
what pins a version in practice.

**[verified by playback]** Rewriting all three makes CS2 load a different world: a de_cache
clip retargeted to de_nuke reports `[1: de_nuke | main lump | mapload] AsyncLoadSpawnGroup`,
goes in-game, and plays with zero engine errors. Two things fell out of doing it:

- Prefab spawn groups do not follow a naming convention. de_cache ships
  `maps/prefabs/de_cache/de_cache_sky`; nuke ships `maps/prefabs/de_nuke/de_nuke_skybox02`.
  A substring rename produces a path that does not exist, so the replacement has to be
  given explicitly (or the prefab dropped).
- Clearing `game_session_manifest` costs every material and model:
  `ERROR: RESOURCE_TYPE_MODEL … requested but not resident` and a magenta world. Keeping it
  renders correctly even on the new map, so the manifest is about shared game resources
  rather than the map itself.

**Retargeting cannot make a demo meaningful on a different map.** Entity positions are
coordinates in the original map's space; on de_nuke the de_cache players end up outside the
world, with the camera under the map looking at the skybox. The honest use is pointing a
demo at a *different copy of the same map* — an official map instead of a delisted or
unsubscribed workshop addon.

## Unknowns that must remain explicit

- Whether a full packet is independently playable with only the initial bootstrap.
- Whether the tick `-1` animation/recovery pre-roll is required for later animation frames
  to decode in CS2, or is safely droppable.
- Whether the trailing tick-final animation block in the parser test demo is required for
  playback of any part of that demo, or only of its end.
- Whether CS2 tolerates `DEM_AnimationData` being absent entirely.
- Whether a mid-demo send-table/class/schema update ever occurs in supported CS2 demos.
- Which FileHeader and FileInfo time fields CS2 uses for initial position and seek range.
- Whether the post-stop SpawnGroups payload may safely refer to removed animation data.
- Whether the CS2 demo player tolerates absolute frame ticks whose first gameplay tick is
  far above zero.
- Whether full-packet behavior changes across demo version GUIDs or CS2 builds — the parser
  test demo has no `DEM_AnimationHeader` while the newer two do, so version drift in frame
  composition is already observable.

None of these should be hidden behind an unconditional "valid demo" claim. Reports should
distinguish structural validity, local-parser validity, and CS2 playback validity.
