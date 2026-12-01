# CS2 Demo Upgrade

The primary standalone upgrader is `cs2-demo-upgrade.exe` 1.1.0 from the [demoparser fork](https://github.com/jhohen217/cs2-demo-upgrade). The Windows executable was built from [`29eeab2`](https://github.com/jhohen217/cs2-demo-upgrade/commit/29eeab2fa9175b58a36af5744706ebe9e9c5630d) with `cargo build --release --locked -p cs2-demo-upgrade`.

| Binary | Size in bytes | SHA-256 |
| --- | ---: | --- |
| `cs2-demo-upgrade.exe` | 8,633,856 | `E5DD1F027D619E2E855571233D2F59743B91F24045C84F2E2B1C750E97AD49E0` |
| `demo-writer.exe` | 10,336,256 | `918804CC07DC6F3C4CC38A877565E510A79AED33C7D02D3034D64DEC1A57E5AD` |

Use the default route to convert a pre-AG2 legacy demo to protocol 14201. Demos recorded at protocol 14155 or later pass through with their original bytes and protocol.

```powershell
.\cs2-demo-upgrade.exe match.dem -o upgraded.dem
.\cs2-demo-upgrade.exe match.dem --target 14155 -o upgraded-14155.dem
.\cs2-demo-upgrade.exe trim match.dem --round 1 --upgrade -o round1.dem
.\cs2-demo-upgrade.exe verify round1.dem --roundtrip-limit 2000
```

`--target 14155` selects ChetdeJong's streaming engine for the matching historical runtime. The fork also accepts directories, multiple inputs, and NDJSON with `--json`. Use `--out <dir>` for the existing `candidate.dem` and receipt interface, with optional `--audit-only`, `--no-hash`, or profile overrides.

`demo-writer.exe` remains available for specialist DemoWriter inspection commands. Demoparser's catalog and trim commands use the in-process DemoWriter library.

See the fork's [benchmark results](https://github.com/jhohen217/cs2-demo-upgrade#performance) for the same-target timings and output comparisons.
