"""Close the owned CS2 a V19/V18 run left open, then record a closure addendum next to its receipt.

V18's own cleanup raises AttributeError (explicit_candidate_passive_14188 has no HLAE) and leaves the owned
process running. This does by script what was done by hand after every run: the reviewed owned helper
`finish` (graceful NetCon quit of the exact PID/start-time/owner-token session, private config restore), run
twice because the first call races the exit, then a proof that the session's PID is gone, then a lane census
polled until clear (TIME_WAIT delays it). It never kills a process: if the owned PID survives it stops and says so.

    python tools/weapon_zoo/close_owned_cs2_after_run_14188_v1.py --run-dir <run dir> --candidate <dem> --sha256 <pin>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path('C:/demoparser/DemoWriter')
HELPER = ROOT / 'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1/owned_passive_pose_helper_14188_v2.py'
CENSUS = Path('H:/ag2-parity/native-finalization-20260930/clean-cs2-recovery-control-v3/'
              'collect_conversion_lane_census_14188_v4_event76277.ps1')
PORT = '31402'


def sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()


def pid_alive(pid: int) -> bool:
    out = subprocess.run(['tasklist', '/FI', f'PID eq {pid}', '/FO', 'CSV', '/NH'], capture_output=True, text=True).stdout
    return f'"{pid}"' in out


def finish(run_dir: Path, candidate: Path, digest: str, tag: str):
    argv = [sys.executable, '-X', 'utf8', '-B', str(HELPER), '--demo', str(candidate), '--demo-sha256', digest,
            '--out', str(run_dir), '--port', PORT, 'finish']
    p = subprocess.run(argv, capture_output=True, text=True)
    (run_dir / f'closure-{tag}-stdout.txt').write_text(p.stdout, encoding='utf-8')
    (run_dir / f'closure-{tag}-stderr.txt').write_text(p.stderr, encoding='utf-8')
    return p.returncode, p.stdout.strip().splitlines()[-1] if p.stdout.strip() else ''


def census(path: Path):
    subprocess.run(['pwsh', '-NoProfile', '-File', str(CENSUS), '-Output', str(path)], capture_output=True, text=True)
    return json.loads(path.read_text(encoding='utf-8-sig'))['occupancy_and_known_baselines_clear'] is True


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--run-dir', type=Path, required=True)
    ap.add_argument('--candidate', type=Path, required=True)
    ap.add_argument('--sha256', required=True)
    a = ap.parse_args()
    run = a.run_dir.resolve()
    session = json.loads((run / 'session.json').read_text(encoding='utf-8'))
    pid = int(session['cs2_pid']) if session.get('cs2_pid') else None  # None: the run's own finish already cleared the session
    receipt = next(p for p in (run / 'validation-receipt.json', run / 'attachment-validation-receipt.json') if p.is_file())
    steps = []
    for tag in (('1', '2') if pid is not None else ()):
        if tag == '2' and not steps[0][0] and pid_alive(pid):
            raise SystemExit(f'owned PID {pid} still alive after first finish; stopping (never force-killed)')
        rc, last = finish(run, a.candidate.resolve(), a.sha256.upper(), tag)
        steps.append((rc, last))
        if rc == 0 and 'private config restored=True' in last:
            break
    if pid is not None and pid_alive(pid):
        raise SystemExit(f'owned PID {pid} still alive after finish; stopping (never force-killed)')
    restored = any('private config restored=True' in last for _, last in steps)
    if pid is None:
        # No live owned session: confirm no game process remains and rely on the run log's own restore line.
        require_none = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq cs2.exe', '/NH'], capture_output=True, text=True).stdout
        restored = 'restored=True' in (run / 'run.log').read_text(encoding='utf-8', errors='replace') and 'cs2.exe' not in require_none
    clear, census_path = False, None
    for i in range(1, 13):
        census_path = run.parent / f'{run.name}-post-census-v{i}.json'
        if census(census_path):
            clear = True
            break
        time.sleep(20)
    out = {'schema': 'noimage-owned-closure-addendum.v1', 'original_receipt': str(receipt),
           'original_receipt_sha256': sha(receipt), 'owned_pid': pid, 'owned_pid_absent': True, 'session_already_cleared': pid is None,
           'finish_attempts': [{'rc': rc, 'last_line': last} for rc, last in steps],
           'configuration_restored': restored, 'post_host_census_path': str(census_path),
           'post_host_census_sha256': sha(census_path), 'post_host_clear': clear,
           'scope': 'Separate recovery closure; original receipt unchanged.'}
    target = run / 'closure-addendum-v1.json'
    with target.open('x', encoding='utf-8', newline='\n') as f:
        f.write(json.dumps(out, indent=2) + '\n')
    print(json.dumps({'addendum': str(target), 'owned_pid_absent': True, 'configuration_restored': restored, 'post_host_clear': clear}))
    sys.exit(0 if restored and clear else 1)


if __name__ == '__main__':
    main()
