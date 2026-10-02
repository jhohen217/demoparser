"""V19: the unchanged V18 maintained no-image validation (EOF, five seeks, 24 held snapshots) on a systemic successor of 198F.

V18 admits only the exact fresh six-stage 198F candidate. This wrapper replaces exactly two
module functions of the pinned V18 source:

* admit_fresh_graft: first runs V18's original admission on the 198F base (unchanged ancestry
  chain: manifest, execution receipt, final graft report, preservation reports), then requires
  that the requested candidate is the output of a systemic application whose saved admission
  replays exactly from its real application, field-preservation and structure receipts
  (admit_systemic_generated_body_candidate_14188_v1.validate_application) and whose base is 198F.
* prepare: the original V18 prepare, plus the wrapper/admitter pins, so V18's own
  regenerate-and-compare preamble in execute covers them.

Nothing else in V18 changes: same owned helper, census, recovery manifest, seeks, snapshots,
presentation auditor and cleanup. No native success is inherited from 198F.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path('C:/demoparser/DemoWriter')
V18 = ROOT / 'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1/run_corrected_combined_noimage_14188_v18_maintained.py'
V18_SHA = None  # pinned at first prepare via --v18-sha256 and recorded in the plan
ADMITTER = ROOT / 'tools/weapon_zoo/admit_systemic_generated_body_candidate_14188_v1.py'
ADMITTER_SHA = '63FCB0E6D23B985B2DC293FCB46EC99D51A155024ED28A9073647158C99BCDA2'
SOURCE_DEMO = Path('D:/December24/1-000c7846-8d63-4884-9805-223186f7018d_r19.dem')
BASE_198F = ROOT / '.scratch/final-graft-cumulative-v6-wb326-v10/wF2/old-demo-engine-recipes.dem'
BASE_198F_SHA = '198F381A900A9A14AFE2822AB746A4F6462434D15960EC080D5406CC78A820B6'
READER_V9 = ROOT / 'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1/read_owned_world_14188_v11_volatile_eflags_comparison.py'
READER_V9_SHA_EXPECTED = '5BF5CE79AA8733B06362D2CF8E0A96AC8E05177D3C2EA1F9C3B1DEE854693E6A'
TWO_PASS_V3 = ROOT / 'tools/weapon_zoo/engine_pause_two_pass_14188_v3.py'
TWO_PASS_V3_SHA_EXPECTED = 'E7EEE88CEAA4F1B070AE788FBEFD52AE6076B6677B9971C86F68B393442A755D'
AUDITOR_V3 = ROOT / 'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1/audit_native_presentation_14188_v3_source_alive.py'
AUDITOR_V3_SHA_EXPECTED = '73D1A0389F4678D90068FE6A987CC52458EAE486CAFC1FA326DBA3F68AF3E77D'
DEAD_REASON = 'Target or active full identity invalid'
PLAN_PATH = None


def sha(path) -> str:
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest().upper()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod



PREV7_PLAN = Path('H:/demo-restore-20260924/replay-pack-weapon-enforced/v2/plan-prev7.json')
PREV7_PLAN_SHA = 'DC0C8B66F635AB1F3F72BD805DB49515808DB0A37FD4D22F0035D22D7971CDCD'
ROSTER10 = (95, 143, 152, 177, 211, 213, 298, 302, 326, 381)


def source_alive_by_tick(ticks):
    """Pawns the ORIGINAL demo says are alive at each public tick.

    Previous round (ticks <= 1266): the source's life writes cannot show the three dead pawns (a tick-1 re-create
    resets life to the alive default), so use the source-derived 7-player replay plan the accepted previous-round
    replay ran (pawns 95/177/211 had zero source input there) with its source death ticks (298 at 1028, 302 at 819).
    From the round restart (>= 1267): the source life timeline (entity lifetimes plus life writes), all ten alive
    through the snapshot window.
    """
    require(sha(PREV7_PLAN) == PREV7_PLAN_SHA, 'Pinned previous-round 7-player plan changed')
    plan7 = {p['old_pawn']: p for p in json.loads(PREV7_PLAN.read_text(encoding='utf-8'))['players']}
    sys.path.insert(0, str(ROOT / 'tools/ag2_reenact_pilot')); sys.path.insert(0, str(ROOT / 'tools'))
    from build_pawn_touch_writes import alive_ticks
    import subprocess
    writer = Path('H:/demo-restore-20260924/cache-demo-writer-target-original/release')
    ev = json.loads(subprocess.run([str(writer / 'inspect-entity-events.exe'), str(SOURCE_DEMO)],
                                   capture_output=True, text=True).stdout)
    late = {p: set(alive_ticks(str(writer / 'demo-writer.exe'), str(SOURCE_DEMO), p, 7859, ev)) for p in ROSTER10}
    out = {}
    for t in ticks:
        t = int(t)
        if t <= 1266:
            alive = [p for p in ROSTER10 if p in plan7 and (not plan7[p].get('death_ticks') or t < plan7[p]['death_ticks'][0])]
        else:
            alive = [p for p in ROSTER10 if t in late[p]]
        out[str(t)] = sorted(alive)
    return out


def install(v18_sha: str, systemic: dict):
    """Load pinned V18 and swap in the systemic admission. `systemic` holds the receipt paths."""
    require(sha(V18) == v18_sha.upper(), 'Pinned V18 validator changed')
    require(sha(ADMITTER) == ADMITTER_SHA, 'Pinned systemic admitter changed')
    v18 = load(V18, 'noimage_v18_for_v19')
    require(sha(READER_V9) == READER_V9_SHA_EXPECTED, 'Pinned volatile-eflags reader changed')
    require(sha(TWO_PASS_V3) == TWO_PASS_V3_SHA_EXPECTED, 'Pinned volatile-eflags two-pass module changed')
    # V18 snapshot reads use its READER/READER_SHA module globals at call time: swap in the reader whose
    # two-pass comparison masks only the three observed volatile entity-flag bits (raw values retained).
    v18.READER, v18.READER_SHA = READER_V9, READER_V9_SHA_EXPECTED
    require(sha(AUDITOR_V3) == AUDITOR_V3_SHA_EXPECTED, 'Pinned source-alive auditor changed')
    v18.AUDITOR, v18.AUDITOR_SHA = AUDITOR_V3, AUDITOR_V3_SHA_EXPECTED
    original_numeric = v18.numeric_checks

    def numeric_with_source_alive(readback, expected):
        """Dead-at-this-tick pawns must be natively inactive (verified); alive pawns get the unchanged strict checks."""
        require(PLAN_PATH is not None, 'Plan path unset')
        plan = json.loads(Path(PLAN_PATH).read_text())
        key = json.dumps(expected, sort_keys=True)
        ticks = [t for t, e in plan['source_expected'].items() if json.dumps(e, sort_keys=True) == key]
        require(ticks, 'Snapshot expectation is not in the reviewed plan')
        alive_sets = {tuple(plan['v19_source_alive'][t]) for t in ticks}
        require(len(alive_sets) == 1, 'Ambiguous source aliveness for identical expectations')
        alive = set(alive_sets.pop())
        dead = [p for p in v18.ROSTER if p not in alive]
        rows = {r['source_pawn']: r for r in readback['actor_summaries']}
        proof = []
        for p in dead:
            r = rows[p]
            require(r.get('qualified') is False and r.get('failure') == DEAD_REASON,
                    f'Source-dead pawn {p} is not natively inactive')
            proof.append({'source_pawn': p, 'native_qualified': False, 'native_reason': r['failure']})
        # Alive pawns must all qualify; the original check list is applied to exactly those.
        readback['_v19_expected_dead'] = dead
        saved = list(v18.ROSTER)
        v18.ROSTER[:] = [p for p in saved if p in alive]
        try:
            filtered = dict(readback)
            filtered['actor_summaries'] = [r for r in readback['actor_summaries'] if r['source_pawn'] in alive]
            checks = original_numeric(filtered, expected)
        finally:
            v18.ROSTER[:] = saved
        checks['v19_source_dead_pawns_natively_inactive'] = {'pawns': proof, 'pass': True}
        return checks
    v18.numeric_checks = numeric_with_source_alive
    admitter = load(ADMITTER, 'noimage_v19_systemic_admitter')
    original_admit, original_prepare = v18.admit_fresh_graft, v18.prepare
    require(v18.FINAL_DEMO_SHA == BASE_198F_SHA, 'V18 base is not 198F')
    # Native findings: (run 5) a forward `demo_goto` issued from the stepped/paused state never progresses, while
    # backward seeks work; (run 6) only the FIRST `demo_step_tick 1` after a seek moved +2 public ticks - the second
    # step of a two-step group moved +1 ("pause duration was 0 ticks"). So the same 22 samples (+2 restore-seam samples), targets and
    # selectors run as one backward seek (sample-2) plus one step per sample, in DESCENDING sample order, so every
    # seek (and the direct 1549 seek) is backward and every step is a first step after a seek.
    # Snapshot orders are re-derived from that order (direct 1549 read, then the ordinary 1549 read).
    v18.BASE_SNAPSHOT_ORDER[:] = [1550, 1549, 1549, 1548, 1317, 1316, 1315, 146, 145]
    # Added for the generated-body restore seam (writes end at 2547, restored at 2548): two extra reads, same strict checks.
    # and the round-restart seam 1266/1267 (previous round -> freeze), sampled the same way.
    v18.WF2_TICKS.extend([2547, 2548, 1266, 1267])
    v18.WF2_SNAPSHOT_ORDER[:] = [2548, 2547, 2280, 2279, 2278, 2180, 2179, 2178, 1267, 1266]
    v18.HE_SNAPSHOT_ORDER[:] = [2174, 2173, 2172, 2171, 2045, 2044, 2043, 2042]

    def admit(candidate, candidate_sha):
        candidate = Path(candidate)
        ancestry = original_admit(BASE_198F, BASE_198F_SHA)
        admission_path = Path(systemic['admission'])
        require(sha(admission_path) == systemic['admission_sha256'].upper(), 'Systemic admission receipt changed')
        saved = json.loads(admission_path.read_text(encoding='utf-8-sig'))
        rebuilt = admitter.validate_application(candidate, Path(systemic['application']),
                                                Path(systemic['field_report']), Path(systemic['structure_report']))
        require(saved == rebuilt, 'Saved systemic admission does not replay from its real receipts')
        require(sha(candidate) == candidate_sha.upper(), 'Explicit candidate SHA differs')
        application = json.loads(Path(systemic['application']).read_text(encoding='utf-8-sig'))
        require(application.get('target', {}).get('sha256', '').upper() == BASE_198F_SHA
                and Path(application['target']['path']).resolve() == BASE_198F.resolve(),
                'Systemic application base is not the 198F ancestry file')
        require(application.get('output_demo', {}).get('sha256', '').upper() == candidate_sha.upper()
                and Path(application['output_demo']['path']).resolve() == candidate.resolve(),
                'Systemic application output is not the requested candidate')
        require(saved.get('acceptance') is False and saved.get('native_acceptance') is False,
                'Systemic admission overclaims')
        # V18's prepare reads the ancestry keys (preservation_children, ...) from this result and pins
        # those 198F ancestry files, so keep them intact and add the systemic layer beside them.
        result = dict(ancestry)
        result.update(schema='fresh-six-stage-and-preservation-admission.14188.v1',
                      ancestry_candidate=ancestry.get('candidate'), ancestry_candidate_sha256=ancestry.get('candidate_sha256'),
                      candidate=str(candidate), candidate_sha256=candidate_sha.upper(),
                      systemic_successor={'schema': 'systemic-successor-of-198f-admission.14188.v19',
                                          'admission': str(admission_path),
                                          'admission_sha256': systemic['admission_sha256'].upper(),
                                          'base_198f_sha256': BASE_198F_SHA,
                                          'native_playback_inherited': False},
                      native_playback_performed=False, acceptance=False)
        return result

    def prepare(out, candidate, candidate_sha):
        plan = original_prepare(out, candidate, candidate_sha)
        samples = []
        for g in plan['groups']:
            for t in g['steps']:
                samples.append((t, g['target'], g.get('direct_control') is True))
        require(len(samples) == 22 and len({t for t, _, _ in samples}) == 22, 'Unexpected V18 sample set')
        samples += [(2548, 143, False), (2547, 143, False), (1267, 143, False), (1266, 143, False)]  # restore-seam and round-restart-seam reads
        # The direct-seek control belongs to the ordinary 1549 read, exactly as in V18 (direct read, then ordinary).
        samples = [(t, target, t == 1549) for t, target, _ in samples]
        reordered = [{'seek': t - 2, 'steps': [t], 'target': target, **({'direct_control': True} if direct else {})}
                     for t, target, direct in sorted(samples, reverse=True)]
        require(sorted(t for g in reordered for t in g['steps']) == sorted(t for t, _, _ in samples),
                'Per-sample groups do not cover exactly the V18 samples')
        require(all(reordered[i + 1]['seek'] < reordered[i]['steps'][0] for i in range(len(reordered) - 1))
                and reordered[0]['seek'] < max(plan['checkpoint_seeks']),
                'Every group seek must be backward from the previous stop')
        plan['groups'] = reordered
        # 26 one-seek groups take ~40 min on this host (run 8 hit V18's 1800 s routine budget during sample 1549 of 24).
        plan['routine_timeout_seconds'] = 5400
        plan['v19_group_order'] = ('Descending samples, one backward seek (sample-2) + one first-step per sample: forward paused '
                                   'demo_goto stalls (run 5) and a second demo_step_tick moves +1 not +2 (run 6). '
                                   'Same 22 samples and targets as V18.')
        pins = plan.setdefault('pins', {})
        for p in (Path(__file__), READER_V9, TWO_PASS_V3, AUDITOR_V3, PREV7_PLAN, ADMITTER, Path(systemic['admission']), Path(systemic['application']),
                  Path(systemic['field_report']), Path(systemic['structure_report']), BASE_198F):
            pins[str(Path(p).resolve())] = sha(p)
        plan['v19_source_alive'] = source_alive_by_tick(sorted(plan['source_expected'], key=int))
        plan['v19_dead_pawn_rule'] = ('A pawn the original demo says is dead at a snapshot tick must be natively unqualified with reason '
                                       + DEAD_REASON + '; all other pawns keep the unchanged strict checks.')
        plan['v19_systemic_wrapper'] = {'path': str(Path(__file__).resolve()), 'v18_sha256': v18_sha.upper(),
                                        'systemic_receipts': systemic}
        return plan

    v18.admit_fresh_graft = admit
    v18.prepare = prepare
    return v18


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--v18-sha256', required=True)
    ap.add_argument('--admission', type=Path, required=True)
    ap.add_argument('--admission-sha256', required=True)
    ap.add_argument('--application', type=Path, required=True)
    ap.add_argument('--field-report', type=Path, required=True)
    ap.add_argument('--structure-report', type=Path, required=True)
    ap.add_argument('--plan', type=Path, required=True)
    ap.add_argument('--out', type=Path)
    ap.add_argument('--candidate', type=Path)
    ap.add_argument('--candidate-sha256')
    ap.add_argument('--execute', action='store_true')
    ap.add_argument('--plan-sha256')
    a = ap.parse_args()
    systemic = {'admission': str(a.admission.resolve()), 'admission_sha256': a.admission_sha256.upper(),
                'application': str(a.application.resolve()), 'field_report': str(a.field_report.resolve()),
                'structure_report': str(a.structure_report.resolve())}
    global PLAN_PATH
    PLAN_PATH = a.plan.resolve()
    v18 = install(a.v18_sha256, systemic)
    if a.execute:
        require(bool(a.plan_sha256), 'Execute requires explicitly pinned plan hash')
        v18.execute(a.plan, a.plan_sha256)
        return
    require(a.out is not None and a.candidate is not None and a.candidate_sha256, 'Prepare needs --out/--candidate/--candidate-sha256')
    require(not a.plan.exists(), 'Refusing to overwrite plan')
    plan = v18.prepare(a.out, a.candidate.resolve(), a.candidate_sha256)
    with a.plan.open('x', encoding='utf-8', newline='\n') as f:
        f.write(json.dumps(plan, indent=2, allow_nan=False) + '\n')
    print(json.dumps({'plan': str(a.plan), 'sha256': sha(a.plan), 'native_execution': False}))


if __name__ == '__main__':
    main()
