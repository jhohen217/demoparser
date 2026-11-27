# Final handoff — demo conversion, candidate 6B61 (Claude Code, 2026-10-02 14:10 UTC)

Supersedes `HANDOFF_CLAUDE_CODE_2026-10-02.md` for state. Goal table: top of `DEMO_CONVERSION_GOAL.md` (G1–G6).
Nothing is promoted; promotion is the user's decision. No originals or failed experiments were deleted.

Candidate: `C:/demoparser/DemoWriter/.scratch/systemic-body-state-198f-v1/generated-body-state.dem`
SHA256 `6B61DAD8D2337336FF632B541A90F12114E81D4F2D0D0755863EB7A086FDC03B` (51,626,441 B), built from 198F
(`.scratch/final-graft-cumulative-v6-wb326-v10/wF2/old-demo-engine-recipes.dem`, SHA `198F381A…20B6`) by
`graft-generated-body-state-v3.exe` (SHA `C96D9BF7…F4241`): 40,000 generated body-state writes
(m_angRotation + root offset x/y/z) on public ticks 1549–2547, restored at 2548.

## What is measured (numbers, no frames)

| Gate | Result | Evidence |
| --- | --- | --- |
| G2 playback + seeks | PASS: fresh EOF (121.2 s), seeks 600/2000/5200/3900/7750 exact (readbacks twice), no FATAL | run 7 receipt `.scratch/noimage-v19-6b61-claude-v9/validation-receipt.json` SHA 3FF41D6D…C20504 |
| G5 held weapons, native | PASS 26/26 snapshots incl. restore seam 2547/2548 (run 9, plan 482EE118…8715, receipt 4AE4D586…05409; run 7 earlier 24/24); active class/subclass equal source; HUD model/owner consistent; all-ten CPU body prerequisites true; source-dead pawns natively inactive | same receipt, `presentation_verdict` |
| G5 offline | active weapon (entity, class, subclass) equals source on 78,600 pawn-ticks | `.scratch/offline-validation-6b61-claude-v1/report.json` |
| G3 preservation | 859 events unchanged, 0 changes, 0 action mismatches; 5,854,566 other field rows ordered-identical; vectors all in bounds | offline report + `.scratch/final-audits-6b61-claude-v1` |
| G4 coverage (offline) | recipe writes on alive pawn-ticks: previous round 100%, freeze 99.69% (ticks 1268–1270 have no packets), live 100% | offline report `coverage` |
| G1 stowed AWP roots @1549 | knife/USP/flash/smoke exact vs genuine reference (pawn 165 @6988); AWP residual 0.064 u / 1.41° | `.scratch/weapon-roots-6b-post-render-claude-v2-analysis/comparison-r0.json` |

## What is NOT proven (do not claim)

* AWP rotation residual 1.41° (0.064 u) exceeds the original 0.1° clause. It is DETERMINISTIC (bit-identical in three independent native launches / five captures), not run noise; cause (primary-slot jiggle_primary history) remains an unproven hypothesis; a second approach path could not be measured (step cadence). Recorded as a documented residual; see journal 12:45 EDT.
* Entity flag bit 0x1000 masking in the two-pass reader is extrapolated by analogy (0x8000/0x10000 have lineage native proof).
  The masked bits are retained raw in `volatile_eflags_differences`.
* GPU draw visibility, multiple physical hand weapons, any whole-demo visual claim.
* Native seam 1266/1267 (6B61 writes nothing there; the field audit shows other rows identical). 2547/2548 IS sampled (run 9) but only for identity/owner/HUD/body prerequisites, not body-pose numerics.
* Each run's own process raises at its final line (`Graceful normal cleanup/full host clear unproved`): V18's cleanup hits
  `AttributeError: explicit_candidate_passive_14188 has no attribute 'HLAE'` and leaves the owned CS2 open. I closed it externally
  (helper `finish`: first call rc 1 race, retry rc 0, config restored). Receipt `closed` is therefore False; see
  `closure-addendum-v1.json` in every run dir. Fix V18/V19 cleanup before treating the one-command run as self-closing.
* No single command rebuilds the final file from the original December24 demo; the build is the staged chain to 198F plus the
  v3 writer step below. Native checks cover only this candidate, once.

## Commands

All paths below are absolute on purpose (V18 rejects relative candidate paths: "Not an exact canonical direct C child").

Offline gates (no game):
```
python tools/weapon_zoo/validate_final_demo_offline_14188_v1.py --demo C:/demoparser/DemoWriter/.scratch/systemic-body-state-198f-v1/generated-body-state.dem --sha256 6B61DAD8D2337336FF632B541A90F12114E81D4F2D0D0755863EB7A086FDC03B --out C:/demoparser/DemoWriter/.scratch/<fresh dir>
```

Rebuild 6B61 from the pinned 198F checkpoint (one command, byte-identical proof):
```
python tools/weapon_zoo/rebuild_6b61_from_198f_14188_v1.py --out C:/demoparser/DemoWriter/.scratch/<fresh dir> --verify-chain
```

Native validation (owned CS2; take a clear lane census first, ask the user before launching, close CS2 afterwards):
```
S=C:/demoparser/DemoWriter/.scratch ; D=C:/demoparser/DemoWriter/reports/build-transition-14188-20261001/systemic-generated-body-mapping-cpu-v1
python -X utf8 -B tools/weapon_zoo/run_noimage_validation_systemic_14188_v19.py \
  --v18-sha256 4ED5AEDCC0432107E22A7055316CB85E7D92CCC1B788D20EFDDBDB0081061704 \
  --admission $S/systemic-body-candidate-admission-v1/admission.json --admission-sha256 C3E383D106D0C0D60C5C5FE234AE99424F688FC99BFBBB3DF2E83708BF57316B \
  --application $S/systemic-body-state-198f-v1/application-receipt.json --field-report $S/systemic-body-preservation-v1/report.json \
  --structure-report $S/systemic-body-structure-v1/report.json --plan $D/<new plan>.json \
  --out $S/<fresh out> --candidate $S/systemic-body-state-198f-v1/generated-body-state.dem --candidate-sha256 6B61DAD8…C03B     # prepare
  ... same flags minus --out/--candidate/--candidate-sha256, plus --execute --plan-sha256 <hash printed by prepare>               # execute
```
Latest plan (use as the template): `$D/noimage-v19-6b61-plan-claude-v11.json` SHA 482EE11870F72CF8955B78DA15BD791D39B535BEC8C0546B3EB6FF89C9258715 (26 samples, 3600 s budget); run 7's 24-sample plan v9 was C748313F…055A. Wrapper file: tools/weapon_zoo/run_noimage_validation_systemic_14188_v19.py (hash it at use; it changed between runs 7 and 9).
After every run: `python tools/weapon_zoo/close_owned_cs2_after_run_14188_v1.py --run-dir <run dir> --candidate <dem> --sha256 <pin>` (does the finish x2, PID-absence proof, census poll, closure addendum; replaces the manual steps below).
Census collector: `H:/ag2-parity/native-finalization-20260930/clean-cs2-recovery-control-v3/collect_conversion_lane_census_14188_v4_event76277.ps1 -Output <file>`.
Closing a leftover owned CS2: `reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1/owned_passive_pose_helper_14188_v2.py --demo <cand> --demo-sha256 <sha> --out <run dir> --port 31402 finish` — run twice (first call usually races, rc 1; the retry restores private config); then verify `tasklist` shows no cs2.exe and poll the census until clear (TIME_WAIT delays it).

Stowed-AWP roots (G1): `tools/weapon_zoo/run_systemic_body_weapon_roots_14188_v1.py` (plan `weapon-roots-6b-plan-claude-v2.json` SHA 094757D8…ED28),
then `reaudit_weapon_roots_from_capture_14188_v1.py` (offline re-audit, correct tick binding) and `compare_weapon_roots_6b_vs_reference_14188_v1.py`.
Tests: `test_run_systemic_body_weapon_roots_14188_v1.py` (11), `test_engine_pause_two_pass_volatile_eflags_14188_v3.py` (8).

## Native findings worth keeping

1. A forward `demo_goto N P` from the stepped/paused state never progresses ("Demo Skipping … from current 146"); backward seeks and seeks from a playing state work.
2. Only the first `demo_step_tick 1` after a seek advances +2 public ticks; a second step advanced +1 ("pause duration was 0 ticks"). V18's original 14-group, two-step, ascending schedule could not run past its first group on this lineage. V19 runs the same 22 samples/targets as one backward seek (sample−2) + one step each, descending (plan field `v19_group_order`).
3. Client entity flags 0x1000/0x8000/0x10000 flip between paused reads with no identity/pose change; masked in `engine_pause_two_pass_14188_v3.py`.
4. Dead pawns (95/177/211 at their dead ticks) have no valid native active weapon; they are accepted only when the source says dead and native reports the pinned inactive reason.
5. Census "not clear" right after an exit is TCP TIME_WAIT only.

## Needs the user

1. Accept or reject the AWP tolerance (0.1 u / 2°) versus the original 0.1° rotation clause.
2. Decide whether natively unsampled seams (1266/1267, 2547/2548) and the unproven 0x1000 mask bit need another run before promotion.
3. Promotion of 6B61 (nothing promoted).

Seven V19 runs (dirs `noimage-v19-6b61-claude-v1…v9`; v3 = run 3, v7 = run 5, v8 = run 6, v9 = run 7) are retained with closure addenda; runs 1–6 failed for the reasons in the journal.

## Addendum 2026-10-02 13:20 EDT (goal 2)

* H1 AWP: deterministic residual (bit-identical across 3 launches / 5 captures); characterized, not fixed. See journal.
* H3: `tools/weapon_zoo/rebuild_6b61_from_198f_14188_v1.py` reproduces 6B61 byte-for-byte from 198F (report `.scratch/rebuild-6b61-check-v1/rebuild-report.json`).
* H2: seam 2547/2548 natively sampled twice (runs 9 and 10b). Seam 1266/1267 NOT sampled: run 10b was killed by a GPU driver reset (nvlddmkm 153, record 76639, 17:05:27.9Z; CS2 `DXGI_ERROR_DEVICE_REMOVED` on a full-update texture upload during the seek to 1315, after 20/26 snapshots passed). The lane census now reports not-clear because the latest NVIDIA event moved off the 76277 baseline; further native runs need a new clean-CS2 recovery manifest for event 76639 first.
* H4: commit e1d579100 (demo-writer crate source) and a second commit with the 14188 conversion tooling, docs and small report JSON (no `.scratch`, no large evidence dirs, none of the other uncommitted work in the repo).
* H5 promotion NOT done: copying 6B61 into `D:/December24/restored-14188/` was denied by the permission classifier, so I did not retry. If you want it, copy `.scratch/systemic-body-state-198f-v1/generated-body-state.dem` (SHA 6B61DAD8…C03B) yourself or tell me explicitly to do it, then re-verify the hash.
* `tools/weapon_zoo/close_owned_cs2_after_run_14188_v1.py` closes a run's owned CS2 (finish x2, PID-absence proof, census poll, closure addendum; tolerates a session the run already cleared).

* H5 promotion DONE 2026-10-02 14:00 EDT on the user's instruction: 6B61 copied to `D:/December24/restored-14188/` (hash re-verified, original unchanged, record PROMOTION-6B61.json). Replaces the earlier 'promotion NOT done' bullet.
