"""One command for the offline half of the final-demo validation (G3, G4 coverage, G5 identity, structure).

    python tools/weapon_zoo/validate_final_demo_offline_14188_v1.py --demo <final.dem> --sha256 <pin> --out <fresh dir>

Runs, on that exact hash-pinned file, and writes one JSON report plus the child reports:
  structure   demo-writer verify + roundtrip (valid, every packet re-encodes exactly)
  events      audit_restore_events vs the original December24 demo (859 events, 0 changes, 0 action mismatches)
  vectors     audit-ag2-cached-bounds (every packet slot-vector child proven in bounds, 0 issues)
  coverage    engine pose-recipe (AG2 dynamic payload) writes on alive pawn-ticks per segment
  weapons     active weapon (entity, class, subclass) per pawn-tick equals the original demo's
The native half (EOF + five seeks + held snapshots, post-render weapon roots) needs an owned CS2 run; see
run_noimage_validation_systemic_14188_v19.py and run_systemic_body_weapon_roots_14188_v1.py. Nothing here
launches a game, and nothing here claims native or visual acceptance.
"""
from __future__ import annotations

import argparse
import bisect
import collections
import csv
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path('C:/demoparser/DemoWriter')
WRITER_DIR = Path('H:/demo-restore-20260924/cache-demo-writer-target-original/release')
WRITER = WRITER_DIR / 'demo-writer.exe'
EVENTS = WRITER_DIR / 'inspect-entity-events.exe'
BOUNDS = ROOT / 'target/release/audit-ag2-cached-bounds.exe'
SOURCE = Path('D:/December24/1-000c7846-8d63-4884-9805-223186f7018d_r19.dem')
SOURCE_SHA = '94E1E6E920A6658D4CE88009C232E0DB86CDFC8845D40CFDA7958EA0FAB3BBDD'
PAWNS = (95, 143, 152, 177, 211, 213, 298, 302, 326, 381)
SEGMENTS = (('previous_round', 0, 1266), ('freeze', 1267, 2547), ('live', 2548, 7859))
LAST = 7859


def sha(path) -> str:
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest().upper()


def run(argv, **kw):
    return subprocess.run([str(a) for a in argv], capture_output=True, text=True, **kw)


def structure(demo):
    v = run([WRITER, 'verify', demo]); r = run([WRITER, 'roundtrip', demo])
    return {'verify': v.stdout.strip().splitlines()[-1] if v.stdout.strip() else v.stderr.strip(),
            'roundtrip': r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr.strip(),
            'pass': 'structurally valid' in v.stdout and 'round-trips every packet exactly' in r.stdout}


def events(demo, out):
    p = run([sys.executable, '-X', 'utf8', '-B', ROOT / 'tools/audit_restore_events.py', SOURCE, demo,
             '--output-dir', out / 'event-audit', '--writer', WRITER, '--entity-events', EVENTS])
    tail = p.stdout[-400:]
    m = {k: int(v) for k, v in re.findall(r'"(events|event_changes|action_mismatches)":\s*(\d+)', p.stdout)}
    return {**m, 'report': str(out / 'event-audit/report.json'),
            'pass': m.get('events') == 859 and m.get('event_changes') == 0 and m.get('action_mismatches') == 0,
            'stdout_tail': tail if not m else ''}


def vectors(demo, out):
    target = out / 'vector-bounds.json'
    p = run([BOUNDS, demo, target])
    try:
        d = json.loads(p.stdout)
    except json.JSONDecodeError:
        return {'pass': False, 'error': (p.stdout + p.stderr)[-300:]}
    return {'all_packet_children_proven': d['all_packet_children_proven'], 'issues': d['issues'],
            'report': str(target), 'pass': d['all_packet_children_proven'] is True and d['issues'] == 0}


def coverage(demo, ev):
    sys.path.insert(0, str(ROOT / 'tools/ag2_reenact_pilot')); sys.path.insert(0, str(ROOT / 'tools'))
    from build_pawn_touch_writes import alive_ticks
    totals = collections.defaultdict(lambda: [0, 0]); per = {}
    for pawn in PAWNS:
        alive = set(alive_ticks(str(WRITER), str(demo), pawn, LAST, ev))
        out = run([WRITER, 'fields', demo, '--entity', pawn, '--from', 0, '--to', LAST,
                   '--only', 'm_SerializePoseRecipeAG2Dynamic']).stdout
        tick, dyn = None, set()
        for line in out.splitlines():
            m = re.match(r'\s+tick\s+(-?\d+)', line)
            if m:
                tick = int(m.group(1)); continue
            if 'AG2Dynamic' in line and tick is not None:
                dyn.add(tick)
        per[pawn] = {}
        for name, a, b in SEGMENTS:
            ticks = {t for t in alive if a <= t <= b}
            per[pawn][name] = [len(ticks & dyn), len(ticks)]
            totals[name][0] += len(ticks & dyn); totals[name][1] += len(ticks)
    missing = sorted({t for t in range(1267, 1271)})
    return {'per_pawn': per, 'totals': {k: {'covered': c, 'alive': a, 'percent': round(100 * c / a, 3) if a else None}
                                        for k, (c, a) in totals.items()},
            'note': 'ticks 1267-1270 cannot carry recipe writes: the demo has no packets for 1268-1270',
            'round_restart_ticks': missing,
            'pass': all(c >= a - 4 * len(PAWNS) * (1 if n == 'freeze' else 0) for n, (c, a) in totals.items())}


def timeline(demo, path):
    run([WRITER, 'weapon-timeline', demo, '--output', path])
    per = collections.defaultdict(list)
    for r in csv.DictReader(open(path, encoding='utf-8-sig')):
        if r['resolution'] == 'exact_handle':
            per[int(r['pawn_entity'])].append((int(r['tick']), int(r['weapon_entity']), r['weapon_class'], r['subclass_id']))
    for v in per.values():
        v.sort()
    return per


def weapons(demo, out):
    src, cand = timeline(SOURCE, out / 'source-weapon-timeline.csv'), timeline(demo, out / 'candidate-weapon-timeline.csv')

    def at(rows, t):
        i = bisect.bisect_right(rows, (t, 10 ** 9, '~', '~')) - 1
        return rows[i][1:] if i >= 0 else None
    diff = collections.Counter(); total = 0
    for pawn in sorted(src):
        for t in range(LAST + 1):
            total += 1
            if at(src[pawn], t) != at(cand.get(pawn, []), t):
                diff[pawn] += 1
    return {'pawn_ticks_compared': total, 'pawn_ticks_differing': dict(diff), 'pass': not diff}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--demo', type=Path, required=True)
    ap.add_argument('--sha256', required=True)
    ap.add_argument('--out', type=Path, required=True)
    a = ap.parse_args()
    demo = a.demo.resolve()
    if sha(demo) != a.sha256.upper():
        raise SystemExit('candidate hash differs from the pin')
    if sha(SOURCE) != SOURCE_SHA:
        raise SystemExit('original December24 demo hash changed')
    a.out.mkdir(parents=True, exist_ok=False)
    ev = json.loads(run([EVENTS, demo]).stdout)
    report = {'schema': 'final-demo-offline-validation.14188.v1', 'demo': str(demo), 'sha256': a.sha256.upper(),
              'source': str(SOURCE), 'source_sha256': SOURCE_SHA, 'native_execution': False, 'acceptance': False}
    for name, fn in (('structure', lambda: structure(demo)), ('events', lambda: events(demo, a.out)),
                     ('vectors', lambda: vectors(demo, a.out)), ('coverage', lambda: coverage(demo, ev)),
                     ('weapons', lambda: weapons(demo, a.out))):
        report[name] = fn()
        print(name, 'PASS' if report[name]['pass'] else 'FAIL', flush=True)
    report['all_pass'] = all(report[k]['pass'] for k in ('structure', 'events', 'vectors', 'coverage', 'weapons'))
    (a.out / 'report.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'all_pass': report['all_pass'], 'report': str(a.out / 'report.json')}))
    sys.exit(0 if report['all_pass'] else 1)


if __name__ == '__main__':
    main()
