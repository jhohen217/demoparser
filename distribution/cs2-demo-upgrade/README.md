# VersionUpgrade 2.0 for Demoparser

Build [VersionUpgrade](https://github.com/jhohen217/cs2-demo-upgrade) from the pinned fork revision [cdc141aa](https://github.com/jhohen217/cs2-demo-upgrade/tree/cdc141aa410ee792f34ba345661595352f643b71) with cargo build --release --locked -p cs2-demo-upgrade. Copy the executable here before running build_release.bat or build_fast.bat. Either script stages it next to Demoparser.exe. For direct Cargo builds place it next to the program that performs conversion or set S2DVR_VERSION_UPGRADE to an absolute executable path. Ordinary trimming and parsing are self-contained.

The MIT tools use a binary pipe to call the GPL converter. Include the corresponding source when distributing VersionUpgrade. Binaries remain outside Git. Local Windows build fingerprints are provided for comparison. Compiler and build settings may change the hashes.

| Executable | Bytes | SHA-256 |
| --- | ---: | --- |
| VersionUpgrade.exe | 7,883,776 | C6EAD3B2C6CD2A24E5A85721684F6C146D064E8FB92C884313200EBFCF85A304 |
| demo-writer.exe | 8,036,352 | 8E72D13BE80E0490A2491E06CE0B12797C434A1B5BB2694512D2A4D59F8FA8EC |

Inputs 13948–14141 convert to 14155. Inputs 14155 and newer retain their original protocol. Unsupported versions fail before replacement. Remove old target, profile and game directory overrides. For earlier 14201 conversions, repair-inspects is a separate recovery tool. Preserve normal conversions before generating Workshop playback copies.

~~~powershell
.\VersionUpgrade.exe match.dem -o converted.dem --verify
.\VersionUpgrade.exe trim match.dem --round 12 -o clip.dem
.\VersionUpgrade.exe trim match.dem --round-list 12,13,14 --output-directory clips --upgrade
.\VersionUpgrade.exe verify clip.dem --roundtrip-limit 2000
.\VersionUpgrade.exe repair-inspects earlier-14201.dem -o repaired.dem
.\VersionUpgrade.exe map-version repaired.dem --source match.dem -o playback.dem
.\VersionUpgrade.exe verify playback.dem --map-compat
.\Demoparser.exe upgrade clip.dem --out checked
~~~

Catalog and trim round numbers exclude non-live rounds after match restarts. Check older ordinal selections with trim --dry-run. Batch --skip-existing requires matching input and candidate hashes. Hashless receipts are regenerated. Only request --in-place when replacing the supplied recording is intended.
