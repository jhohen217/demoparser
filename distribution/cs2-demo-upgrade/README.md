# cs2-demo-upgrade (Protocol 14201)

Self-contained pure-Rust CS2 demo upgrader and trimmer targeting CS2 protocol **14201** (build `10955`).

## Packaged Binaries

| Binary | Size (bytes) | Size (MB, SI) | SHA-256 |
| --- | ---: | ---: | --- |
| `cs2-demo-upgrade.exe` | 6974976 | 6.97 MB | `26D9AFCA397762768FE26706D0B14151692F06EC59F6DF5912F1619F91501278` |
| `demo-writer.exe` | 10336256 | 10.34 MB | `918804CC07DC6F3C4CC38A877565E510A79AED33C7D02D3034D64DEC1A57E5AD` |

## Pass 4 Throughput Optimizations

- Hardware-accelerated SHA-256 via `ring` (AVX2/SHA-NI) in `wire.rs` + chunked Snappy verification (`par_chunks(256)` reusing `Decoder`) in `pipeline.rs`.
- Parallel 12-byte key sorting (`(tick, entity_id, orig_idx)`) with zero-copy shared scheduled writes (`ScheduledWritesStore::Shared`) and `ScheduledWriteIndex::from_presorted_keys`, eliminating per-chunk `ScheduledFieldWrite` copies and single-threaded hash maps.
- Reused per-worker scratch buffers across `bitwriter::splice_packet_entities_into`, `EntityEditor::packet_entities_slice_with_packet_end_into`, direct `fields_arena` merge, zero-copy aligned `read_payload_slice`, hoisted `entities.get` lookups, and direct `file.set_len` + `write_all` output.
- Measured warm wall-clock times (i9-9900K, 16 threads): `13984` `2.67s` (`2.34s` `--no-hash`), `14055` `10.21s` (`10.19s` `--no-hash`), `14082` `9.15s` (`8.72s` `--no-hash`), 3-demo parallel `batch3` `14.65s`.

## Usage

Upgrade a single pre-AnimGraph2 demo (`13948..14154` -> `14201`, `14155+` passthrough) with zero external profile/VPK flags:

```powershell
.\cs2-demo-upgrade.exe path\to\match.dem --out out_dir
```

Upgrade a directory of demos in parallel (skipping SHA-256 receipt hashing for maximum throughput with `--no-hash`):

```powershell
.\cs2-demo-upgrade.exe path\to\demos_dir --out out_dir --no-hash
```

Verify structure, header/ServerInfo protocol (`14201`), and bitwriter roundtrip:

```powershell
.\cs2-demo-upgrade.exe verify out_dir\candidate.dem
```

Trim a round and upgrade in one pass:

```powershell
.\demo-writer.exe trim path\to\match.dem --round 1 --upgrade -o clip_r1_14201.dem
```
