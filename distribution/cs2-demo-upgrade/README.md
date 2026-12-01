# CS2 Demo Upgrade

The primary standalone upgrader is `VersionUpgrade.exe` 1.2.1 from the [demoparser fork](https://github.com/jhohen217/cs2-demo-upgrade) (renamed from `cs2-demo-upgrade.exe` to avoid confusion with upstream ChetdeJong builds). The Windows executable was built from [`f5fb7b2`](https://github.com/jhohen217/cs2-demo-upgrade/commit/f5fb7b25e4239e862565608473cb210db2e4ceab) with `cargo build --release --locked -p cs2-demo-upgrade`.

| Binary | Size in bytes | SHA-256 |
| --- | ---: | --- |
| `VersionUpgrade.exe` | 8,868,864 | `972F9610ABB24D858CB1323F0FE22360B3179BFB1A614289623B3199BE62DF48` |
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
