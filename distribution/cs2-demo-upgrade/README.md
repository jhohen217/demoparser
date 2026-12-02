# CS2 Demo Upgrade

The primary standalone upgrader is `VersionUpgrade.exe` 1.2.2 from the [demoparser fork](https://github.com/jhohen217/cs2-demo-upgrade) (renamed from `cs2-demo-upgrade.exe` to avoid confusion with upstream ChetdeJong builds, and merging upstream [ChetdeJong/cs2-demo-upgrade `v1.0.1`](https://github.com/ChetdeJong/cs2-demo-upgrade/commit/2b56b5e96d1e4637fa153a75422cf1eb75d3bfbd)). The Windows executable was built from [`06e3d74`](https://github.com/jhohen217/cs2-demo-upgrade/commit/06e3d7486f67b61702e37473f71151ce6aad98f3) with `cargo build --release --locked -p cs2-demo-upgrade`.

| Binary | Size in bytes | SHA-256 |
| --- | ---: | --- |
| `VersionUpgrade.exe` | 8,869,376 | `BB139F3A5154EAF9F85F7648F1F86B969A0B9B8D8C1B0B3B06047CEB0AA1384E` |
| `demo-writer.exe` | 10,537,984 | `B7988CAF782615A4B481DB723C7EB036271BD22D773EC553AC73F99260058192` |

Use the default route to convert a pre-AG2 legacy demo to protocol 14201. Demos recorded at protocol 14155 or later pass through with their original bytes and protocol.

```powershell
.\VersionUpgrade.exe match.dem -o upgraded.dem
.\VersionUpgrade.exe match.dem --target 14155 -o upgraded-14155.dem
.\VersionUpgrade.exe trim match.dem --round 1 --upgrade -o round1.dem
.\VersionUpgrade.exe verify round1.dem --roundtrip-limit 2000
```

`--target 14155` selects ChetdeJong's streaming engine for the matching historical runtime. The fork accepts directories, multiple inputs, `-v` per-stage timings (`14201:` and `14155`), and NDJSON progress with `--json`. Asset override flags (`--profiles-dir`, `--target-reference`, `--game-dir`) work both in default `14201` conversion mode and with `--out <dir>` (`candidate.dem` and receipts, also supporting `-v`, `-j`, `--audit-only`, and `--no-hash`).

`demo-writer.exe` remains available for specialist DemoWriter inspection commands. Demoparser's catalog and trim commands use the in-process DemoWriter library.

See the fork's [benchmark results](https://github.com/jhohen217/cs2-demo-upgrade#performance) for the same-target timings and output comparisons.
