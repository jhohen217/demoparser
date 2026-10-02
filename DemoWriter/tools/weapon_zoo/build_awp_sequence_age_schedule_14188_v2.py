"""Build a pinned, read-only donor-age-derived AWP schedule for WB326."""
from __future__ import annotations
import csv, hashlib, json, sys
from pathlib import Path

ROOT = Path(r'C:\demoparser\DemoWriter')
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from derive_awp_sequence_age_schedule_14188_v2 import derive_schedule, read_pack_weaponselects

WORK = ROOT / '.scratch' / 'sequence-clock-derived-v1'
STREAM = ROOT / '.scratch' / 'final-graft-cumulative-v6-wb326-v10' / 'wB' / 'pawn326-slot-stream.json'
GRAFT = STREAM.parent / 'graft-report.json'
DONOR = ROOT / '.scratch' / 'wb326-inventory-v10-run-root' / 'run-0d616164a9' / 'ag2replay_0d616164a9.dem'
RUN = DONOR.parent / 'result.json'
BASE = ROOT / '.scratch' / 'wA-current-slotpool-regraft-20261001' / 'graft' / 'old-demo-engine-recipes.dem'
CANDIDATE = STREAM.parent / 'old-demo-engine-recipes.dem'
PACK = ROOT / 'reports' / 'presentation-debug-20260930' / 'phase-enforcement-ab-20260930' / 'nonwa-lookahead0-candidates-v1' / 'wB-lookahead0-candidate.ag2p'
AUDIT_EXE = ROOT / 'target' / 'release' / 'audit-entity-fields.exe'
WRITER = ROOT / 'target' / 'release' / 'demo-writer.exe'
WORLD_SCHEMA = ROOT / 'reports' / 'build-transition-14188-20261001' / 'corrected-wa-native-noimage-v1' / 'world-census-schema-static-v1.json'
SEQUENCE_SCHEMA = Path(r'H:\ag2-parity\native-finalization-20260930\weapon-sequence-network-schema-static-v1\controller-schema.json')
OUTDIR = ROOT / 'reports' / 'build-transition-14188-20261001' / 'awp-sequence-age-derived-wb326-v2'
PACK_BUILDER = ROOT / 'tools' / 'ag2_reenact_pilot' / 'build_multi_replay_pack.py'
PACK_RUNTIME_SOURCE = ROOT / 'tools' / 'ag2_reenact_pilot' / 'ag2i_v29_phase_witness_14188' / 'probe_project' / 'src' / 'plugin.cpp'

# Exact primary inputs admitted by this CPU derivation.
EXPECTED = {
    'slotstream': 'B7BA1019F493418212425F4E0D6F6036CF7A6371F7E82A02DB6C3C4C1F70984C',
    'donor_demo': 'B3FE51667E28B0747EE302D577C9EF8EC4B2537CFFBE26489F62D654DDAAB5EA',
    'donor_result': '6E284111E89DCD14A3B5890C0A2F5EF34C583A29397001312BB8FF0B34EB0F36',
    'base_demo': '804EC78193D00B60D9DF49AFB769F23C37209DDEF25105C9054443DCA89329C2',
    'candidate_demo': '54549E4B7B6AB84448E22D0FA99F0B00A603E1AED8E27B2563039F598369AA17',
    'pack': 'FFE87EC4C03516C87AFBD164DF2B3E4F6AAC4924CCFE86A1DABC37E1EE7FFA97',
    'pack_builder': 'EDFB7F61B5395914397F09A0FA0C47D851A047D22EA991DD10ABCB7010DD69F4',
    'pack_runtime_source': 'D189574210D68DE78C8BE28C601A70416CAED17002CE6CCFA65E30E25F241294',
}


def pin(path: Path) -> dict:
    path = path.resolve()
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return {'path': str(path), 'sha256': h.hexdigest().upper(), 'bytes': path.stat().st_size}


def read_json(path): return json.loads(Path(path).read_text(encoding='utf-8-sig'))

def read_net(path):
    with Path(path).open(newline='', encoding='utf-8-sig') as f:
        rows = list(csv.DictReader(f))
    return {int(r['demo_tick']): int(r['net_tick']) for r in rows}

def field_records(path): return read_json(path)

def check_pin(name, path):
    got = pin(path)
    expected = EXPECTED.get(name)
    if expected and got['sha256'] != expected:
        raise ValueError(f'{name} SHA changed: {got["sha256"]}')
    return got


def main():
    stream = read_json(STREAM); graft = read_json(GRAFT); run = read_json(RUN)
    if (stream.get('schema'), stream.get('target_pawn'), stream.get('target_serial'), stream.get('source_entity')) != ('ag2-slot-stream-v1', 326, 689, 165):
        raise ValueError('slotstream target/source identity differs')
    if Path(stream['source_capture']).resolve() != DONOR.resolve():
        raise ValueError('slotstream capture path differs from pinned donor')
    frames = stream['frames']
    if len(frames) != 153 or frames[0]['target_tick'] != 1549 or frames[-1]['target_tick'] != 1701:
        raise ValueError('slotstream is not the exact target window')
    if frames[0]['source_tick'] != 6988 or frames[-1]['source_tick'] != 7140:
        raise ValueError('actual source_capture frame range differs')

    # The slotstream records its immediate predecessor, not the original seed. The
    # predecessor is the prior pawn's output in the same sequential graft report.
    players = graft['players']; i = next(i for i, row in enumerate(players) if row['old_pawn'] == 326)
    previous = players[i - 1]
    chain_ok = stream['base_demo_sha256'].upper() == previous['output_sha256'].upper()
    if not chain_ok or previous['old_pawn'] != 302:
        raise ValueError('slotstream base hash does not join prior pawn graft output')
    if Path(graft['base_demo']).resolve() != BASE.resolve():
        raise ValueError('graft report base path differs')
    if Path(graft['capture']).resolve() != DONOR.resolve():
        raise ValueError('graft report donor differs')
    if graft['packet_lag'] != 1:
        raise ValueError('graft packet lag differs from pinned vB report')
    native_pack = graft['native_origin_and_pack_verification']
    expected_roster = {'95','143','152','177','211','213','298','302','326','381'}
    if (native_pack.get('native_first_old_tick'), native_pack.get('native_last_old_tick'),
        native_pack.get('coverage_first_old_tick'), native_pack.get('coverage_last_old_tick'),
        native_pack.get('action_offset'), native_pack.get('expected_injected_per_player')) != (1550,1702,1549,1701,1,153):
        raise ValueError('graft report action/coverage contract differs')
    observed = native_pack.get('observed_injected_per_player', {})
    if set(observed) != expected_roster or any(observed[k] != 153 for k in expected_roster):
        raise ValueError('graft report does not prove all ten 153-command rows')
    if (native_pack.get('pack_first_tick'), native_pack.get('pack_ticks'), native_pack.get('pack_last_tick')) != (1549,154,1702):
        raise ValueError('AG2P range differs from the exact frozen pack')
    if native_pack.get('pack_sha256','').upper() != EXPECTED['pack']:
        raise ValueError('graft report does not pin the expected AG2P')
    g_player = next(row for row in players if row['old_pawn'] == 326)
    if g_player['source_entity'] != 165 or g_player['serial'] != 689 or g_player['frames'] != 153:
        raise ValueError('graft report does not bind expected 326/165 identity window')
    if g_player['output_sha256'].upper() != 'C60637E08591C7EA29167A2F8C3A5AFEC491CDD9864B6E817A01AC9D53D7C3BA':
        raise ValueError('pawn326 intermediate graft output changed')

    arm = run['checks']['replay_prime']['arm_verified']
    arm_tick = arm['server_tick']
    p326 = next(p for p in arm['players'] if p['old_pawn'] == '326')
    if p326['weapon_tick'] != str(arm_tick) or p326['service_time'] != '380.625':
        raise ValueError('prime arm service_time/tick no longer verifies the 64Hz clock anchor')

    donor_rows = field_records(WORK / 'donor-audit.json')
    base_rows = field_records(WORK / 'base-audit.json')
    candidate_rows = field_records(WORK / 'candidate-audit.json')
    donor_net = read_net(WORK / 'donor-netticks-6988-7140.csv')
    target_net = read_net(ROOT / '.scratch' / 'sequence-clock-audit-v1' / 'source-window-netticks.csv')
    pack_selects = read_pack_weaponselects(PACK.read_bytes(), pawn=326, first_tick=1549, last_tick=1701)

    derived = derive_schedule(
        frames=frames, donor_records=donor_rows, target_records=candidate_rows,
        base_records=base_rows, donor_net=donor_net, target_net=target_net,
        prime_arm_server_tick=arm_tick, prime_arm_service_time=p326['service_time'],
        donor_awp={'entity':493,'class_id':189,'serial':116,'entity_handle':1901037,
                   'class_name':'CWeaponAWP','owner_entity':165,'owner_class_id':45,
                   'owner_serial':87,'owner_handle':1425573,'item_def':9,'subclass_id':2473296462},
        target_awp={'entity':574,'class_id':184,'serial':483,'entity_handle':7914046,
                    'class_name':'CWeaponAWP','owner_entity':326,'owner_class_id':41,
                    'owner_serial':689,'owner_handle':11288902,'item_def':9,'subclass_id':2473296462},
        pack_weaponselects=pack_selects)

    paths = {
        'runner': Path(__file__), 'helper': HERE/'derive_awp_sequence_age_schedule_14188_v2.py',
        'test': HERE/'test_derive_awp_sequence_age_schedule_14188_v2.py',
        'slotstream': STREAM, 'graft_report': GRAFT, 'donor_demo': DONOR, 'donor_run_result': RUN,
        'base_demo_current': BASE, 'wB_demo': CANDIDATE, 'pack': PACK,
        'audit_exe': AUDIT_EXE, 'demo_writer': WRITER, 'world_schema': WORLD_SCHEMA,
        'sequence_schema': SEQUENCE_SCHEMA,
        'pack_builder': PACK_BUILDER, 'pack_runtime_source': PACK_RUNTIME_SOURCE,
        'donor_queries': WORK/'donor-queries.json', 'base_queries': WORK/'base-queries.json',
        'candidate_queries': WORK/'candidate-queries.json', 'donor_audit': WORK/'donor-audit.json',
        'base_audit': WORK/'base-audit.json', 'candidate_audit': WORK/'candidate-audit.json',
        'donor_net_ticks': WORK/'donor-netticks-6988-7140.csv',
        'target_net_ticks': ROOT/'.scratch'/'sequence-clock-audit-v1'/'source-window-netticks.csv',
        'donor_active_timeline': ROOT/'.scratch'/'sequence-clock-audit-v1'/'donor-timeline.csv',
        'target_active_timeline': ROOT/'.scratch'/'sequence-clock-audit-v1'/'source-timeline.csv',
    }
    pins = {name: check_pin(name, path) for name, path in paths.items()}
    # Confirm timeline handle representation and that current resident active-handle
    # samples never equal the respective AWP handle; no handles are cross-demo joined.
    def awp_handle_from_timeline(path, actor, entity, expected):
        with path.open(newline='', encoding='utf-8-sig') as f: rows=list(csv.DictReader(f))
        matches=[r for r in rows if int(r['pawn_entity'])==actor and int(r['weapon_entity'])==entity and r['weapon_class']=='CWeaponAWP']
        if not matches or any(int(r['handle']) != expected or r['resolution']!='exact_handle' for r in matches):
            raise ValueError('active-weapon timeline does not validate demo-local AWP handle')
        return len(matches)
    donor_timeline_rows=awp_handle_from_timeline(paths['donor_active_timeline'],165,493,1901037)
    target_timeline_rows=awp_handle_from_timeline(paths['target_active_timeline'],326,574,7914046)

    # Ensure the known current-source sampling and resulting Wb DEM are pinned exactly.
    for name in ('slotstream','donor_demo','donor_result','base_demo','candidate_demo','pack'):
        if pins[{'donor_result':'donor_run_result','base_demo':'base_demo_current','candidate_demo':'wB_demo'}.get(name,name)]['sha256'] != EXPECTED[name]:
            raise ValueError(f'primary input pin changed: {name}')

    OUTDIR.mkdir(parents=True, exist_ok=False)
    schedule_path=OUTDIR/'schedule.json'; proof_path=OUTDIR/'proof.json'
    schedule_path.write_text(json.dumps(derived,indent=2)+'\n',encoding='utf-8')
    proof={
        'schema':'awp-sequence-age-derivation-proof.v1',
        'status':'prepared_cpu_schedule_only',
        'no_field_application':True,
        'physical_acceptance':False,
        'clock_anchor':{'prime_arm_server_tick':arm_tick,'prime_arm_service_time_seconds':p326['service_time'],
                        'verified_64hz':True,'donor_capture_first_tick':6988,'donor_capture_first_net_tick':donor_net[6988],
                        'target_first_tick':1549,'target_first_net_tick':target_net[1549]},
        'mapping':{'actual_slotstream_frame_count':len(frames),'target_tick_range':[1549,1701],
                   'donor_capture_tick_range':[6988,7140],'packet_lag':1,
                   'slotstream_base_hash_matches_prior_graft_output':chain_ok,
                   'slotstream_base_hash':stream['base_demo_sha256'],
                   'immediate_prior_pawn':previous['old_pawn'],'immediate_prior_output_sha256':previous['output_sha256']},
        'identity':{'donor':{'demo_local_awp_entity':493,'serial':116,'full_handle':1901037,
                             'class':'CWeaponAWP','owner_pawn':165,'owner_serial':87,
                             'owner_full_handle':1425573,'timeline_identity_rows':donor_timeline_rows},
                    'target':{'demo_local_awp_entity':574,'serial':483,'full_handle':7914046,
                              'class':'CWeaponAWP','owner_pawn':326,'owner_serial':689,
                              'owner_full_handle':11288902,'timeline_identity_rows':target_timeline_rows}},
        'summary':{k:derived[k] for k in ('frame_count','donor_to_target_net_tick_offset','donor_to_target_clock_offset_seconds','derived_sequence_values','derived_start_values')},
        'effective_pack_selection_check':{'checked_target_pawn':326,'target_interval':[1549,1701],
                                          'rows':len(pack_selects),'awp_entity_selected_count':sum(v==574 for v in pack_selects.values()),
                                          'weaponselect_counts':{str(k):v for k,v in __import__('collections').Counter(pack_selects.values()).items()}},
        'inputs':pins,
        'outputs':{'schedule':pin(schedule_path)},
        'limits':['Input pack is pinned but not independently decoded into command records; per-frame resident active-weapon fields show the AWP was not active.',
                  'The target and donor handles are demo-local and intentionally differ.',
                  'm_hSequence raw wire U64 is copied from donor; no semantic sequence/ASEQ interpretation is claimed.',
                  'This is not a physical/presentation or native-consumer acceptance result.']}
    proof_path.write_text(json.dumps(proof,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'schedule':pin(schedule_path),'proof':pin(proof_path),'frames':len(frames),'age_ticks_first_last':[derived['frames'][0]['donor_age_ticks_64hz'],derived['frames'][-1]['donor_age_ticks_64hz']],'mapped_start':derived['derived_start_values']}))

if __name__ == '__main__':
    main()
