# DemoWriter

Design and implementation plan for producing smaller, valid CS2 demo files that contain
only one selected round or one contiguous range of rounds.

**Status:** planning and format investigation only. No demo-writing code has been
implemented yet.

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
6. validate the output by parsing it again and, separately, testing it in CS2.

The initial implementation will preserve original tick numbers. Tick rebasing and
combining non-contiguous ranges are intentionally deferred because timestamps also occur
inside nested network messages.

## Scope boundary

The output is intended to remain a real `.dem`, not a video clip or an extracted analytics
file. For disconnected selections, the safe default will be one mini-demo per contiguous
range. Concatenating unrelated ranges into one playable timeline requires considerably
more state reconstruction and is not part of the first version.
