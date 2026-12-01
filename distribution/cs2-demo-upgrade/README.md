# cs2-demo-upgrade (Protocol 14201)

Self-contained pure-Rust CS2 demo upgrader and trimmer targeting CS2 protocol **14201** (build `10955`).

## Packaged Binaries

| Binary | Size (bytes) | Size (MB, SI) | SHA-256 |
| --- | ---: | ---: | --- |
| `cs2-demo-upgrade.exe` | 6932992 | 6.93 MB | `EBFB3344F2CDD914DDC7AAA36344E504BC3C414AE0E6494923538A212BE483D8` |
| `demo-writer.exe` | 10288640 | 10.29 MB | `702B97B68D2ED5D4A78FF01A03030D87E526E8752940D0DDD49F3947A0E2F3FE` |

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
