# VersionUpgrade 2.0 for Demoparser

Build [VersionUpgrade](https://github.com/jhohen217/cs2-demo-upgrade) from the pinned fork revision [c75126c1](https://github.com/jhohen217/cs2-demo-upgrade/tree/c75126c14f5263a05457d0debe5d882a64b7d817) with cargo build --release --locked -p cs2-demo-upgrade. Copy the executable here before running build_release.bat or build_fast.bat. Either script stages it next to Demoparser.exe. For direct Cargo builds place it next to the program that performs conversion or set S2DVR_VERSION_UPGRADE to an absolute executable path. Ordinary trimming and parsing are self-contained.

The MIT tools use a binary pipe to call the GPL converter. Include the corresponding source when distributing VersionUpgrade. Binaries remain outside Git. Local Windows build fingerprints are provided for comparison. Compiler and build settings may change the hashes.

| Executable | Bytes | SHA-256 |
| --- | ---: | --- |
| VersionUpgrade.exe | 7,897,088 | 4548F264E1CE56DB025549D5F3E9ED959CC6639F0220D71AD2702350FDDA8946 |
| demo-writer.exe | 8,037,888 | 1987F12F730C9BB361F37B6C6BDD246F87E25F01E31D4CE2E0F6E75ABB6E97C8 |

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
