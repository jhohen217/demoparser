"""Apply the continuous ten-pawn body transfer through actual closed scalar proof."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.weapon_zoo.apply_generated_body_state_14188_v1 import invoke, pin, require, write_new

WRITER = ROOT / '.scratch/current-slotpool-target/debug/graft-generated-body-state-v3.exe'
TARGET = ROOT / '.scratch/final-graft-cumulative-v6-wb326-v10/wF2/old-demo-engine-recipes.dem'
TARGET_SHA = '198F381A900A9A14AFE2822AB746A4F6462434D15960EC080D5406CC78A820B6'
MAPPING = ROOT / 'reports/build-transition-14188-20261001/systemic-generated-body-mapping-cpu-v1/six-donor-mapping-v1.json'
MAPPING_SHA = '8FDD099854D65BA83C1D65BC0EB22B2499A7103E8D4FE7A1A7D6E2406D2B876F'
CONTRACT = ROOT / 'reports/build-transition-14188-20261001/systemic-generated-body-mapping-cpu-v1/ten-actor-native-contract-v1.json'
CONTRACT_SHA = '178196F253ACBC6171D39ADD437C322C0C15DAC39A2AA31A91BBEA076945F94D'
COMMON = Path(__file__).with_name('apply_generated_body_state_14188_v1.py')
COMMON_SHA = '144F74FFE2B568D457A7C5DB2514EF5BBBE08EB3C536745842149E1CB220887C'


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--writer-sha256', required=True)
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
    pairs = [('writer', WRITER, a.writer_sha256.upper()), ('target', TARGET, TARGET_SHA),
             ('mapping', MAPPING, MAPPING_SHA), ('contract', CONTRACT, CONTRACT_SHA),
             ('native_result', a.native_result, a.native_result_sha256.upper()),
             ('native_plan', a.native_plan, a.native_plan_sha256.upper()),
             ('common_wrapper', COMMON, COMMON_SHA)]
    roles = {}
    for role, path, expected in pairs:
        roles[role] = pin(path)
        require(roles[role]['sha256'] == expected, 'Pinned input changed: ' + role)
    mapping = json.loads(MAPPING.read_text(encoding='utf-8'))
    donor_groups = []
    for group in mapping['groups']:
        donor = pin(group['donor'])
        require(donor['sha256'] == group['donor_sha256'], 'Donor group changed')
        donor_groups.append({'window': group['window'], **donor})
    require(len(donor_groups) == 6, 'Six real donor groups required')
    out.mkdir()
    preparation = out / 'prepared-40000-writes.json'
    output_demo = out / 'generated-body-state.dem'
    args = [str(TARGET), str(MAPPING), MAPPING_SHA, str(a.native_result.resolve()),
            a.native_result_sha256.upper(), str(a.native_plan.resolve()), a.native_plan_sha256.upper(),
            str(CONTRACT), CONTRACT_SHA]
    prepared = invoke([str(WRITER), 'prepare', *args, str(preparation)], out, 'prepare')
    schedule = json.loads(preparation.read_text(encoding='utf-8'))
    require(schedule['schema'] == 'systemic-generated-body-state-preparation.v3'
            and schedule['target_sha256'] == TARGET_SHA and schedule['mapping_sha256'] == MAPPING_SHA
            and schedule['qualification_replayed_on_invocation'] is True
            and schedule['internal_recipient_resets'] == 0 and schedule['restore_tick'] == 2548
            and len(schedule['borrowed_writes']) == 40000, 'Exact native-qualified 40,000-write preparation differs')
    applied = invoke([str(WRITER), 'apply', *args, str(output_demo)], out, 'apply')
    require(Path(applied['stdout']['path']).read_text().startswith('applied 40000 lifetime/checkpoint scoped body writes;'),
            'Writer did not report the exact 40,000-write application')
    for role, path, expected in pairs:
        require(pin(path)['sha256'] == expected, 'Input changed during application: ' + role)
    for group in donor_groups:
        require(pin(group['path'])['sha256'] == group['sha256'], 'Donor changed during application')
    receipt = {'schema': 'generated-body-state-application.v2', 'returncode': 0,
               'native_execution': False, 'acceptance': False, 'physical_acceptance': False,
               'output_demo': pin(output_demo), 'prepared_schedule': {**pin(preparation), 'scheduled_writes': 40000},
               **roles, 'donor_groups': donor_groups, 'prepare_execution': prepared, 'apply_execution': applied,
               'scope': '198F ten pawns, four generated body fields, 999 donor ticks plus final restore2548, zero internal resets',
               'pins': [*roles.values(), *donor_groups, pin(preparation), pin(output_demo), pin(Path(__file__)),
                        prepared['stdout'], prepared['stderr'], applied['stdout'], applied['stderr']]}
    receipt_path = out / 'application-receipt.json'
    write_new(receipt_path, receipt)
    print(json.dumps({'receipt': pin(receipt_path), 'output_demo': receipt['output_demo'],
                      'scheduled_writes': 40000, 'native_acceptance': False}))


if __name__ == '__main__':
    main()
