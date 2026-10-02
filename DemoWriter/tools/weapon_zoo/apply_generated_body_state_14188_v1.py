"""Apply the frozen narrow body writer only through its actual closed native qualification."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WRITER = ROOT / '.scratch/current-slotpool-target/debug/graft-generated-body-state-v2.exe'
WRITER_SHA = 'B7E17C5E7470A7AE99AB92E77B72B263B536EDBEDD4AB7300E07EFA682008DCD'
TARGET = ROOT / '.scratch/final-graft-cumulative-v6-wb326-v10/wF2/old-demo-engine-recipes.dem'
TARGET_SHA = '198F381A900A9A14AFE2822AB746A4F6462434D15960EC080D5406CC78A820B6'
DONOR = ROOT / '.scratch/wb326-inventory-v10-run-root/run-0d616164a9/ag2replay_0d616164a9.dem'
DONOR_SHA = 'B3FE51667E28B0747EE302D577C9EF8EC4B2537CFFBE26489F62D654DDAAB5EA'
MAPPING = ROOT / '.scratch/pawn326-body-state-transfer-cpu-v1/mapping.json'
MAPPING_SHA = 'C22986A4573C3150EC5C632F2BEE2A0795FE598BE2A1BAD7C697DAF9CB6C13B5'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def pin(path):
    path = Path(path).resolve()
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return {'path': str(path), 'sha256': h.hexdigest().upper(), 'bytes': path.stat().st_size}


def write_new(path, obj):
    with Path(path).open('x', encoding='utf-8') as stream:
        json.dump(obj, stream, indent=2, allow_nan=False)


def invoke(argv, out, label):
    stdout = out / (label + '.stdout.raw')
    stderr = out / (label + '.stderr.raw')
    with stdout.open('xb') as output, stderr.open('xb') as errors:
        done = subprocess.run(argv, cwd=ROOT, stdout=output, stderr=errors, timeout=240)
    row = {'argv': argv, 'returncode': done.returncode, 'stdout': pin(stdout), 'stderr': pin(stderr)}
    write_new(out / (label + '-invocation.json'), row)
    require(done.returncode == 0, label + ' failed; original stderr/invocation retained')
    return row


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--native-result', type=Path, required=True)
    ap.add_argument('--native-result-sha256', required=True)
    ap.add_argument('--native-plan', type=Path, required=True)
    ap.add_argument('--native-plan-sha256', required=True)
    ap.add_argument('--out', type=Path, required=True)
    a = ap.parse_args()
    out = a.out.resolve()
    require(out.parent == ROOT / '.scratch' and not out.exists(), 'Fresh direct-child C scratch required')
    require(not any(p.exists() and p.stat().st_file_attributes & 0x400 for p in (out.parent, *out.parent.parents)),
            'Scratch reparse ancestry refused')
    pairs = [('writer', WRITER, WRITER_SHA), ('target', TARGET, TARGET_SHA),
             ('donor', DONOR, DONOR_SHA), ('mapping', MAPPING, MAPPING_SHA),
             ('native_result', a.native_result, a.native_result_sha256.upper()),
             ('native_plan', a.native_plan, a.native_plan_sha256.upper())]
    roles = {}
    for role, path, expected in pairs:
        roles[role] = pin(path)
        require(roles[role]['sha256'] == expected, 'Pinned input changed: ' + role)
    out.mkdir()
    preparation = out / 'prepared-616-writes.json'
    output_demo = out / 'generated-body-state.dem'
    args = [str(TARGET), str(DONOR), str(MAPPING), str(a.native_result.resolve()),
            a.native_result_sha256.upper(), str(a.native_plan.resolve()), a.native_plan_sha256.upper()]
    prepared = invoke([str(WRITER), 'prepare', *args, str(preparation)], out, 'prepare')
    schedule = json.loads(preparation.read_text(encoding='utf-8'))
    require(schedule['schema'] == 'generated-body-state-preparation.v2'
            and schedule['target_sha256'] == TARGET_SHA and schedule['donor_sha256'] == DONOR_SHA
            and schedule['recipient_restore_available'] is True
            and schedule['restore_tick'] == 1702 and len(schedule['borrowed_writes']) == 616,
            'Native-qualified exact 616-write preparation differs')
    applied = invoke([str(WRITER), 'apply', *args, str(output_demo)], out, 'apply')
    require(Path(applied['stdout']['path']).read_text().startswith('applied 616 exact generated body writes;'),
            'Writer did not report the exact 616-write application')
    for role, path, expected in pairs:
        require(pin(path)['sha256'] == expected, 'Input changed during application: ' + role)
    receipt = {'schema': 'generated-body-state-application.v1', 'returncode': 0,
               'native_execution': False, 'acceptance': False, 'physical_acceptance': False,
               'output_demo': pin(output_demo), 'prepared_schedule': {**pin(preparation), 'scheduled_writes': 616},
               **roles, 'prepare_execution': prepared, 'apply_execution': applied,
               'scope': '198F pawn326 body rotation and XYZ only,153 donor ticks plus original-value exit at1702',
               'pins': [*roles.values(), pin(preparation), pin(output_demo), pin(Path(__file__)),
                        prepared['stdout'], prepared['stderr'], applied['stdout'], applied['stderr']]}
    receipt_path = out / 'application-receipt.json'
    write_new(receipt_path, receipt)
    print(json.dumps({'receipt': pin(receipt_path), 'output_demo': receipt['output_demo'],
                      'scheduled_writes': 616, 'native_acceptance': False}))


if __name__ == '__main__':
    main()
