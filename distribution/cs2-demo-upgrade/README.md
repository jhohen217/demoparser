# CS2 Demo Upgrade

The primary standalone upgrader is `cs2-demo-upgrade.exe` 1.2.1 from the [demoparser fork](https://github.com/jhohen217/cs2-demo-upgrade). The Windows executable was built from [`a9df9cf`](https://github.com/jhohen217/cs2-demo-upgrade/commit/a9df9cff53a5432143e421c7705d6b6842f60a86) with `cargo build --release --locked -p cs2-demo-upgrade`.

| Binary | Size in bytes | SHA-256 |
| --- | ---: | --- |
| `cs2-demo-upgrade.exe` | 8,868,864 | `BB6C46430E568408B30257F8F5BBC25384EFAF1F417CC4E9D0BD2A6A59949896` |
| `demo-writer.exe` | 10,537,984 | `B7988CAF782615A4B481DB723C7EB036271BD22D773EC553AC73F99260058192` |

Use the default route to convert a pre-AG2 legacy demo to protocol 14201. Demos recorded at protocol 14155 or later pass through with their original bytes and protocol.

```powershell
.\cs2-demo-upgrade.exe match.dem -o upgraded.dem
.\cs2-demo-upgrade.exe match.dem --target 14155 -o upgraded-14155.dem
.\cs2-demo-upgrade.exe trim match.dem --round 1 --upgrade -o round1.dem
.\cs2-demo-upgrade.exe verify round1.dem --roundtrip-limit 2000
```

`--target 14155` selects ChetdeJong's streaming engine for the matching historical runtime. The fork accepts directories, multiple inputs, `-v` per-stage timings (`14201:` and `14155`), and NDJSON progress with `--json`. Asset override flags (`--profiles-dir`, `--target-reference`, `--game-dir`) work both in default `14201` conversion mode and with `--out <dir>` (`candidate.dem` and receipts, also supporting `-v`, `-j`, `--audit-only`, and `--no-hash`).

`demo-writer.exe` remains available for specialist DemoWriter inspection commands. Demoparser's catalog and trim commands use the in-process DemoWriter library.

See the fork's [benchmark results](https://github.com/jhohen217/cs2-demo-upgrade#performance) for the same-target timings and output comparisons.
