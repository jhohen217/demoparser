# CS2 Demo Upgrade

The primary standalone upgrader is `cs2-demo-upgrade.exe` 1.2.0 from the [demoparser fork](https://github.com/jhohen217/cs2-demo-upgrade). The Windows executable was built from [`2bc5528`](https://github.com/jhohen217/cs2-demo-upgrade/commit/2bc5528c883f04f15c487524074da4cb130ec852) with `cargo build --release --locked -p cs2-demo-upgrade`.

| Binary | Size in bytes | SHA-256 |
| --- | ---: | --- |
| `cs2-demo-upgrade.exe` | 8,864,256 | `CFE67553031732934629F8A6940B073A356C620810B87061E29E0AA994AD071A` |
| `demo-writer.exe` | 10,523,136 | `B055A3994A9DBBDCA8ACB6A302603BA0EAB0AE48D67AF72342291533B55D8544` |

Use the default route to convert a pre-AG2 legacy demo to protocol 14201. Demos recorded at protocol 14155 or later pass through with their original bytes and protocol.

```powershell
.\cs2-demo-upgrade.exe match.dem -o upgraded.dem
.\cs2-demo-upgrade.exe match.dem --target 14155 -o upgraded-14155.dem
.\cs2-demo-upgrade.exe trim match.dem --round 1 --upgrade -o round1.dem
.\cs2-demo-upgrade.exe verify round1.dem --roundtrip-limit 2000
```

`--target 14155` selects ChetdeJong's streaming engine for the matching historical runtime. The fork accepts directories, multiple inputs, `-v` per-stage timings (`14201:` and `14155`), and NDJSON progress with `--json`. Asset override flags (`--profiles-dir`, `--target-reference`, `--game-dir`) work both in default `14201` conversion mode and with `--out <dir>` (`candidate.dem` and receipts, with optional `--audit-only` or `--no-hash`).

`demo-writer.exe` remains available for specialist DemoWriter inspection commands. Demoparser's catalog and trim commands use the in-process DemoWriter library.

See the fork's [benchmark results](https://github.com/jhohen217/cs2-demo-upgrade#performance) for the same-target timings and output comparisons.
