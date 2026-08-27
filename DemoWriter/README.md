# DemoWriter

Design and implementation plan for producing smaller, valid CS2 demo files that contain
only one selected round or one contiguous range of rounds.

**Status:** working end to end. Clips are structurally valid, reparse with this
repository's parser, and **play in CS2** — they load, start inside the selected round, and
seek, with no engine errors. Verified on CS2 build 10847 against two current Faceit demos,
one of which was held out while the playback fixes were developed.

Clips are rebased to start at tick 1, so a one-round clip reports itself as a ~2 minute
demo rather than inheriting the full match length.

Getting there needed four things parser validity never revealed; see
`IMPLEMENTATION_PLAN.md` §12.1 and `FORMAT_NOTES.md` for the engine output behind each.

```text
cargo build --release          # from this directory
target/release/demo-writer inspect <demo>          # frame census + structural check
target/release/demo-writer rounds  <demo>          # round list (needs a full parse)
target/release/demo-writer trim    <demo> --round 8 --output round_08.dem
target/release/demo-writer verify  <clip>          # structural check on its own
```

The shipped parser embeds this crate and exposes the production command through the single parser
binary:

```text
Demoparser.exe trim <demo> --round 8 --output round_08.dem
Demoparser.exe trim <demo.dem.gz> --round-list 3,7,12 \
  --output-directory <folder> --json-report-directory <folder>
```

`demo-writer.exe` remains a development/diagnostic target; S2DVR packages only
`Demoparser.exe`, whose `--capabilities` response includes `trim` and `trim-many`.

The batch form maps a raw `.dem`, or decompresses a `.dem.gz`/`.dem.zst`, once. It builds
the frame index and resolves every round boundary once, then emits a separate uncompressed
`<source>_r<N>.dem` and JSON report for every distinct requested round. Each output still
receives the normal structural and parser verification before it replaces its partial file.

Measured on the four fixtures, one round each, default policies:

| Source | Size | Clip | Share |
|---|---:|---:|---:|
| no-animation demo (`1-817db707…`) | 175.9 MB | 13.4 MB (round 8) | 7.6% |
| `test_demo.dem` | 60.6 MB | 4.6 MB (round 10) | 7.6% |
| grenade demo | 393.8 MB | 24.0 MB (round 5) | 6.1% |
| demoparser demo | 424.6 MB | 30.0 MB (round 12) | 7.1% |

`--bootstrap required --animation drop` takes the grenade clip from 24.0 MB to 13.7 MB.

## Documents

- [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) — architecture, algorithms, CLI,
  phased implementation, risks, and definition of done.
- [FORMAT_NOTES.md](FORMAT_NOTES.md) — repository-backed CS2 demo framing notes and
  measurements from the included test demos.
- [VALIDATION_PLAN.md](VALIDATION_PLAN.md) — parser, playback, fidelity, corruption, and
  size-reduction test matrix.

## Proposed result

The first supported operation will be:

```text
demo-writer trim input.dem --round 12 --output round_12.dem
demo-writer trim input.dem --rounds 12-14 --output rounds_12_14.dem
```

The writer will:

1. parse the source demo's round boundaries;
2. select the last `DEM_FullPacket` checkpoint at or before the requested range;
3. preserve the initialization records required to decode the checkpoint;
4. copy the checkpoint and every dependent frame through the requested end;
5. write a new stop/trailer and correct the offsets in the 16-byte short header; and
6. validate the output structurally, then by parsing it again, and separately by testing it
   in CS2 — in that order of authority, because the local parser reads neither the short
   header nor the trailer.

Two policies carry most of the size outcome and are version-one flags rather than later
work: `--animation keep|body-only|drop` (animation is 23–45% of every fixture) and
`--bootstrap full|required` (the tick `-1` pre-roll is 5.25 MB in one fixture and 90 KB in
another).

The initial implementation will preserve original tick numbers. Tick rebasing and
combining non-contiguous ranges are intentionally deferred because timestamps also occur
inside nested network messages.

## Scope boundary

The output is intended to remain a real `.dem`, not a video clip or an extracted analytics
file. For disconnected selections, the safe default will be one mini-demo per contiguous
range. Concatenating unrelated ranges into one playable timeline requires considerably
more state reconstruction and is not part of the first version.
