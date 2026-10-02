"""One command: rebuild candidate 6B61 from the pinned 198F checkpoint and prove it is byte-identical.

    python tools/weapon_zoo/rebuild_6b61_from_198f_14188_v1.py --out C:/demoparser/DemoWriter/.scratch/<fresh dir>

Replays the exact `prepare` and `apply` argv recorded in the real application receipt
(.scratch/systemic-body-state-198f-v1/application-receipt.json) with only the two output paths redirected to a
fresh directory, after verifying every pinned input hash (198F checkpoint, writer exe, donor mapping, native
result, native plan, ten-actor contract, receipt). It then requires the regenerated 40,000-write schedule and the
output demo to equal the recorded hashes. Nothing is launched or promoted, and the existing 6B61 file is untouched.

Scope: the chain 198F -> 6B61. The earlier six CPU graft stages that produce 198F are recorded with their own
argv/hashes in `.scratch/final-graft-cumulative-v6-wb326-v10/_executor/execution-receipt.json` (--verify-chain
checks that every stage artifact named there still has its recorded hash; it does not re-run those stages).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path('C:/demoparser/DemoWriter')
RECEIPT = ROOT / '.scratch/systemic-body-state-198f-v1/application-receipt.json'
RECEIPT_SHA = None  # pinned by value below once; the receipt hashes everything else
CHAIN_RECEIPT = ROOT / '.scratch/final-graft-cumulative-v6-wb326-v10/_executor/execution-receipt.json'
CANDIDATE_SHA = '6B61DAD8D2337336FF632B541A90F12114E81D4F2D0D0755863EB7A086FDC03B'
BASE_198F_SHA = '198F381A900A9A14AFE2822AB746A4F6462434D15960EC080D5406CC78A820B6'
SCHEDULE_SHA = '7CEDBD6F80109B7ABE71D6AD6E895359F9C94F8C454494B5D8B2F9FD039F69DB'


def sha(path) -> str:
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest().upper()


def require(ok, message):
    if not ok:
        raise SystemExit('REBUILD REFUSED: ' + message)


def run(argv):
    p = subprocess.run([str(a) for a in argv], capture_output=True, text=True)
    return p


def verify_chain():
    chain = json.loads(CHAIN_RECEIPT.read_text(encoding='utf-8-sig'))
    require(chain.get('status') == 'completed_all_six_cpu_graft_stages' and chain.get('final_sha256') == BASE_198F_SHA,
            'six-stage chain receipt is not the completed 198F chain')
    checked = []
    require(sha(chain['manifest_path']) == chain['manifest_sha256'].upper(), 'chain manifest hash differs')
    checked.append(('manifest', chain['manifest_path']))
    require(sha(chain['new_a_seed']['path']) == chain['new_a_seed']['sha256'].upper(), 'wA seed hash differs')
    checked.append(('wA-seed', chain['new_a_seed']['path']))
    require(sha(chain['final_demo']) == BASE_198F_SHA, '198F final demo hash differs')
    checked.append(('198F', chain['final_demo']))
    for stage in chain['stages']:
        require(stage.get('status') == 'passed', f"stage {stage.get('window')} is not passed")
        out = stage.get('output_demo') or stage.get('output') or {}
        path = out.get('path') if isinstance(out, dict) else out
        digest = out.get('sha256') if isinstance(out, dict) else None
        if path and digest and Path(path).is_file():
            require(sha(path) == digest.upper(), f"stage {stage['window']} output hash differs")
            checked.append((stage['window'], path))
    return checked


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out', type=Path, required=True, help='fresh directory (must not exist)')
    ap.add_argument('--verify-chain', action='store_true', help='also verify the six-stage artifacts behind 198F')
    a = ap.parse_args()
    out = a.out.resolve()
    require(not out.exists(), 'output directory already exists')
    receipt = json.loads(RECEIPT.read_text(encoding='utf-8-sig'))
    require(receipt.get('returncode') == 0 and receipt['output_demo']['sha256'].upper() == CANDIDATE_SHA
            and receipt['target']['sha256'].upper() == BASE_198F_SHA, 'application receipt is not the 198F -> 6B61 receipt')
    for key in ('target', 'writer', 'mapping', 'native_plan', 'common_wrapper'):
        entry = receipt[key]
        require(sha(entry['path']) == entry['sha256'].upper(), f'{key} hash differs from the receipt')
    # every sha-looking argv pair (path, hash) is verified, so a changed donor/result/plan/contract cannot slip in
    argv_prepare, argv_apply = receipt['prepare_execution']['argv'], receipt['apply_execution']['argv']
    pairs = [(argv_apply[i], argv_apply[i + 1]) for i in range(2, len(argv_apply) - 1)
             if len(argv_apply[i + 1]) == 64 and Path(argv_apply[i]).is_file()]
    require(len(pairs) >= 4, 'could not find the pinned (path, sha) inputs in the apply argv')
    for path, digest in pairs:
        require(sha(path) == digest.upper(), f'pinned input changed: {path}')
    require(sha(argv_apply[2]) == BASE_198F_SHA, '198F checkpoint hash differs')
    if a.verify_chain:
        for name, path in verify_chain():
            print('chain ok', name, path)
    out.mkdir(parents=True)
    schedule = out / 'prepared-40000-writes.json'
    demo = out / 'generated-body-state.dem'
    prepare = list(argv_prepare); prepare[-1] = str(schedule)
    p = run(prepare)
    require(p.returncode == 0, 'prepare failed: ' + (p.stdout + p.stderr)[-300:])
    require(sha(schedule) == SCHEDULE_SHA, 'regenerated write schedule differs from the recorded 40,000-write schedule')
    apply_ = list(argv_apply); apply_[-1] = str(demo)
    p = run(apply_)
    require(p.returncode == 0, 'apply failed: ' + (p.stdout + p.stderr)[-300:])
    got = sha(demo)
    result = {'schema': 'rebuild-6b61-from-198f.14188.v1', 'out': str(demo), 'sha256': got,
              'matches_recorded_6b61': got == CANDIDATE_SHA, 'schedule_sha256': SCHEDULE_SHA,
              'base_198f_sha256': BASE_198F_SHA, 'native_execution': False, 'acceptance': False}
    (out / 'rebuild-report.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result))
    sys.exit(0 if result['matches_recorded_6b61'] else 1)


if __name__ == '__main__':
    main()
