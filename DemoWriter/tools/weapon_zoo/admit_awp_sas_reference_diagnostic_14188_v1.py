"""Admit the closed V4 AWP/SAS SourceTV recording as a diagnostic reference.

This is a new, narrow source-proof path. It does not pass the old candidate
binding gate, equate live handles with demo handles, or accept pose/rendering.
"""
from __future__ import annotations
import csv, hashlib, json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / '.scratch/ag2-viewer-awp-sas-control-v4-root'
AUDIT = ROOT / 'reports/build-transition-14188-20261001/awp-sas-v4-reference-audit/audit.json'
AUDIT_V2 = ROOT / 'reports/build-transition-14188-20261001/awp-sas-v4-reference-audit/audit-v2.json'
RECORDED_MODEL_PROOF = ROOT / 'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1/ursus-current-control-v2/closed-current-control-proof.json'
TIMELINE = ROOT / '.scratch/awp-sas-v4-reference-audit/weapon-timeline.csv'
INVENTORY = RUN / 'pre-record-live-inventory.json'
RESULT = RUN / 'result.json'
COPY_RECEIPT = RUN / 'private-demo-copy-receipt.json'
FINAL_CENSUSES = [RUN / 'root-final-census-v2.json', RUN / 'root-final-census-v3.json']
DEMO = RUN / 'awp-sas-control.dem'
BUILD_MANIFEST = ROOT / 'reports/build-transition-14188-20261001/installed-build-manifest.json'
MODEL_ORDERS = ROOT / 'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1/attachment-model-orders-14188-awp-defaultct-v1.json'

PINS = {
    str(DEMO): '100C1FF95DB3CEEA213B561EBA7AD093D51974709E4008F5E4004C2E5EF506E5',
    str(RESULT): '4B17C39910B7696506708A1059AE82D7895E96ADBE130D2B9BEBCD8A95D3F465',
    str(INVENTORY): '70A1D0D52185ED327C425296BB0F89C2AC536E0A2D649C23F0325D3B2A3CA52E',
    str(COPY_RECEIPT): '8AA25A3DF4B08AC82AE4889AD640AE235246A257B5C84395081412998BDC4C96',
    str(AUDIT): '2B9CF14C2CFF4E5C817D7E86860EB190FC79C592AC99525801B294D4777A761B',
    str(AUDIT_V2): '27A254CC28C92FD0483ECB1615C96865BB53C1EB5E70A99E25BD43CAAF9C5B97',
    str(RECORDED_MODEL_PROOF): '4046C6021685A893E7F8A49688EAE14288C08C9B326CEB4CD0D1A37639490182',
    str(TIMELINE): 'D8513BF7DB83384075C457C0C06D65D372CAA7CCFCA0949081F5135E6D40D772',
    str(FINAL_CENSUSES[0]): '2AA9ECEAD36DD317E137BAF1D7AFD8A6066A69A02B833C26B94CB7E494FBE9BE',
    str(FINAL_CENSUSES[1]): '18E4AB60290693DE5AC2FD853828979D17185DB3146F11115D402EEE260B9222',
    str(BUILD_MANIFEST): '91917793E96FEC8C0B138AF7FE69EB2EEF440E8820E467E80A3430EF6A0F64F6',
    str(MODEL_ORDERS): '310F26CCDEFF97880DC06310F57D58E2ADD58D1497A2C87C41ABA158CA622513',
}
EXPECTED_DEMO_SHA = PINS[str(DEMO)]

def sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()

def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)

def _verify_pins() -> dict[str, str]:
    for path, digest in PINS.items():
        p = Path(path)
        require(p.is_file() and sha(p) == digest, f'Pinned reference input changed or missing: {p}')
    audit = json.loads(AUDIT.read_text(encoding='utf-8'))
    evidence = audit.get('evidence')
    require(type(evidence) is list and evidence, 'V4 audit evidence list missing')
    evidence_pins = {}
    for row in evidence:
        path, digest = Path(row['path']), row['sha256'].upper()
        require(path.is_file() and sha(path) == digest, f'V4 parsed source evidence changed: {path}')
        evidence_pins[str(path)] = digest
    audit_v2 = json.loads(AUDIT_V2.read_text(encoding='utf-8'))
    require(audit_v2.get('schema') == 'awp-sas-v4-recorded-control-cpu-audit.v2'
            and audit_v2.get('supersedes', {}).get('sha256') == PINS[str(AUDIT)],
            'V4 resident source re-audit does not supersede the pinned audit')
    for row in audit_v2.get('all_evidence_inputs', []):
        path, digest = Path(row['path']), row['sha256'].upper()
        require(path.is_file() and sha(path) == digest, f'V4 re-audit input changed: {path}')
        evidence_pins[str(path)] = digest
    model_proof = json.loads(RECORDED_MODEL_PROOF.read_text(encoding='utf-8'))
    require(model_proof.get('schema') == 'current-closed-sourceTV-control.14188.v2'
            and model_proof.get('recorded_actor', {}).get('model_resource_id') == 16117112829760262417
            and model_proof.get('recorded_actor', {}).get('model') == 'agents/models/ctm_sas/ctm_sas.vmdl',
            'Independent current-build SAS resource mapping proof changed')
    for row in model_proof.get('inputs', []):
        path, digest = Path(row['path']), row['sha256'].upper()
        require(path.is_file() and sha(path) == digest, f'SAS model mapping proof input changed: {path}')
        evidence_pins[str(path)] = digest
    manifest = json.loads(BUILD_MANIFEST.read_text(encoding='utf-8'))
    require(manifest.get('schema') == 'installed-cs2-build-transition.v1', 'Installed build manifest differs')
    for row in manifest.get('files', []):
        snap = Path(row['snapshot'])
        require(snap.is_file() and sha(snap) == row['sha256'], f'Installed manifest input changed: {snap}')
        evidence_pins[str(snap)] = row['sha256'].upper()
    model_manifest = json.loads(MODEL_ORDERS.read_text(encoding='utf-8'))
    require(model_manifest.get('schema') == 'attachment-model-orders.14188.v1', 'Current attachment model-order schema differs')
    models = {row.get('model') for row in model_manifest.get('models', [])}
    require('agents/models/ctm_sas/ctm_sas.vmdl' in models
            and 'weapons/models/awp/weapon_snip_awp.vmdl' in models
            and 'weapons/models/knife/knife_default_ct/weapon_knife_default_ct.vmdl' in models,
            'Current SAS/AWP/default-CT-knife model-order rows absent')
    default_knife=next(r for r in model_manifest['models'] if r.get('model')=='weapons/models/knife/knife_default_ct/weapon_knife_default_ct.vmdl')
    require(default_knife.get('weapon_metadata',{}).get('current_item')==42
            and default_knife.get('weapon_metadata',{}).get('designer')=='weapon_knife',
            'Default CT knife current-item model qualification differs')
    evidence_pins.update(model_manifest.get('pins', {}))
    return {**PINS, **evidence_pins}

def validate_documents(audit: dict, audit_v2: dict, model_proof: dict, result: dict, inventory: dict,
                       copy_receipt: dict, census_rows: list[dict],
                       timeline_rows: list[dict], demo_sha: str) -> dict:
    """Validate a diagnostic reference without assigning actor/model identity.

    Run status remains unqualified because its own final-census classifier saw
    a transient PID-0 TIME_WAIT row. Separate later census snapshots are joined
    explicitly; this function never edits the original result.
    """
    require(audit.get('schema') == 'awp-sas-v4-recorded-control-cpu-audit.v1', 'Unexpected V4 source audit')
    capture = audit['capture']; recorded = audit['recorded_actor']; loadout = audit['recorded_loadout']
    require(capture['sha256'] == EXPECTED_DEMO_SHA == demo_sha, 'Reference DEM hash differs')
    require(result.get('schema') == 'current14188-awp-sas-control.v4'
            and result.get('status') == 'failed_or_unqualified'
            and result.get('exit_code') == 0 and result.get('normal_quit_sent') is True
            and result.get('owned_pid_absent') is True and result.get('port_clear') is True,
            'V4 owned run completion evidence differs')
    require(result.get('failure') == 'Full post-cleanup census did not clear',
            'Do not reinterpret any V4 result failure')
    private = result['private_demo_source']
    require(private.get('final_sha256') == demo_sha and private.get('source_absent_after_cleanup') is True
            and private.get('copied_before_cleanup') is True and private.get('staging_removed_after_verified_copy') is True,
            'Private SourceTV copy/cleanup evidence differs')
    require(copy_receipt.get('source_sha256') == demo_sha and copy_receipt.get('final_sha256') == demo_sha
            and copy_receipt.get('verified_equal') is True,
            'Independent private-demo copy receipt differs')

    require(len(census_rows) == 2, 'Two later closed-host census snapshots required')
    intermediate, final = census_rows
    require(intermediate.get('schema') == final.get('schema') == 'conversion-lane-read-only-census.14188.v2'
            and intermediate.get('apps') == []
            and len(intermediate.get('ports', [])) == 2
            and all(p.get('State') == 11 and p.get('OwningProcess') == 0 and p.get('RemotePort') == 31402
                    for p in intermediate['ports'])
            and intermediate.get('occupancy_and_known_baselines_clear') is False,
            'Intermediate census is not the known ownerless close-drain state')
    require(final.get('occupancy_and_known_baselines_clear') is True
            and final.get('apps') == [] and final.get('ports') == [],
            'Final host-clear census does not qualify')
    for row in census_rows:
        require(all(x.get('matches') is True for x in row.get('baselines', []))
                and len(row.get('baselines', [])) == 3,
                'Known host baseline changed or missing')
    require(all(row.get('build_manifest_sha256') == result['manifest_inputs']['sha256'] for row in census_rows),
            'Final host census belongs to another installed manifest')

    live = inventory['selected']
    require(inventory.get('schema') == 'owned-live-actor-inventory.14188.v1'
            and inventory.get('two_inventory_samples_equal') is True
            and inventory.get('native_calls_or_writes') is False and inventory.get('acceptance') is False,
            'Live pre-record identity sample is not qualified')
    require(live.get('pawn_index') == 421 and live.get('team') == 3
            and live.get('model') == 'agents/models/ctm_sas/ctm_sas.vmdl'
            and live.get('active_rtti') == '.?AVC_Knife@@',
            'Live pre-record SAS/CT inventory differs')
    live_weapons = live.get('weapons', [])
    awps = [w for w in live_weapons if w.get('item_definition_index') == 9]
    knives = [w for w in live_weapons if w.get('item_definition_index') == 42]
    require(len(awps) == len(knives) == 1, 'Live inventory lacks unique AWP9 and CT knife42')
    awp, knife = awps[0], knives[0]
    require(awp.get('rtti') == '.?AVC_WeaponAWP@@' and awp.get('subclass_id') == 2473296462
            and awp.get('owner_full_handle') == live['pawn_full_handle']
            and knife.get('rtti') == '.?AVC_Knife@@' and knife.get('subclass_id') == 294910436
            and knife.get('owner_full_handle') == live['pawn_full_handle']
            and live.get('active_full_handle') == knife.get('full_handle'),
            'Live pre-record ownership/active identity differs')

    require(audit['header'].get('protocol') == audit['header'].get('patch_version') == 14188
            and audit['header'].get('build_num') == 10924 and audit['header'].get('frames') == 2573
            and audit['header'].get('last_public_tick') == 2534,
            'Recorded demo header differs')
    require(recorded.get('demo_entity_index') == 421 and recorded.get('full_handle') is None
            and recorded.get('model', '').startswith('not established:')
            and recorded.get('controller_field_write', '').startswith('tick647')
            and 'not established' in recorded.get('reciprocal_controller_and_name', '')
            and 'not established' in recorded.get('model', ''),
            'Recorded actor identity limits differ')
    a2 = audit_v2['recorded_actor']; pawn2=a2['pawn']; controller2=a2['controller']; body2=a2['body']
    require(pawn2.get('entity_index') == 421 and pawn2.get('full_handle') == 3621285
            and pawn2.get('class') == 'CCSPlayerPawn'
            and ((pawn2.get('serial') << 14) | pawn2.get('entity_index')) == pawn2.get('full_handle')
            and controller2.get('entity_index') == 1 and controller2.get('full_handle') == 3211265
            and ((controller2.get('serial') << 14) | controller2.get('entity_index')) == controller2.get('full_handle')
            and controller2.get('name') == 'JimmyHimself' and controller2.get('team') == 3
            and controller2.get('m_hPlayerPawn') == pawn2['full_handle']
            and controller2.get('pawn_m_hController') == controller2['full_handle']
            and controller2.get('reciprocal') is True
            and body2.get('team') == 3 and body2.get('model_resource_id') == 16117112829760262417
            and body2.get('model_path') == 'agents/models/ctm_sas/ctm_sas.vmdl'
            and body2.get('model_path_mapping_proof', {}).get('sha256') == sha(RECORDED_MODEL_PROOF),
            'Recorded SourceTV pawn/controller/roster/model evidence differs')
    require(model_proof['recorded_actor']['model_resource_id'] == body2['model_resource_id']
            and model_proof['recorded_actor']['model'] == body2['model_path'],
            'Independent SAS model-resource bridge differs')
    resident_rows=audit_v2['resident_export']['selected_baseline_rows']
    def get_value(tick,entity,field):
        rows=[r for r in resident_rows if r['tick']==tick and r['entity_id']==entity and r['field_name']==field]
        require(len(rows)==1, f'Missing/duplicate SourceTV resident value: {tick}/{entity}/{field}')
        return rows[0]
    def get_values(tick,entity,field):
        return [r['value'] for r in resident_rows if r['tick']==tick and r['entity_id']==entity and r['field_name']==field]
    for tick in (1300,1301,1302):
        held = get_values(tick,421,'CCSPlayerPawn.CCSPlayer_WeaponServices.m_hMyWeapons')
        require(get_value(tick,421,'CCSPlayerPawn.m_iTeamNum')['value']=='U32(3)'
                and get_value(tick,421,'CCSPlayerPawn.CBodyComponentBaseAnimGraph.m_hModel')['value']=='U64(16117112829760262417)'
                and get_value(tick,421,'CCSPlayerPawn.m_hController')['value']=='U32(3211265)'
                and get_value(tick,421,'CCSPlayerPawn.CCSPlayer_WeaponServices.m_hActiveWeapon')['value']=='U32(2588961)'
                and get_value(tick,1,'CCSPlayerController.m_hPlayerPawn')['value']=='U32(3621285)'
                and get_value(tick,1,'CCSPlayerController.m_iszPlayerName')['value']=='String("JimmyHimself")'
                and get_value(tick,324,'CWeaponAWP.m_iItemDefinitionIndex')['value']=='U32(9)'
                and get_value(tick,324,'CWeaponAWP.m_nSubclassID')['value']=='U32(2473296462)'
                and get_value(tick,324,'CWeaponAWP.m_hOwnerEntity')['value']=='U32(3621285)'
                and get_value(tick,289,'CKnife.m_nSubclassID')['value']=='U32(294910436)'
                and get_value(tick,289,'CKnife.CBodyComponentBaseAnimGraph.m_hModel')['value']=='U64(10602312940084141493)'
                and get_value(tick,289,'CKnife.m_iItemDefinitionIndex')['value']=='U32(42)'
                and get_value(tick,289,'CKnife.m_hOwnerEntity')['value']=='U32(3621285)'
                and sorted(held)==sorted(['U32(11714884)','U32(2588961)','U32(16335138)']),
                'SourceTV resident identity/inventory rows differ')
    awp_source = loadout['source_awp']; knife_source = loadout['source_knife']
    require(awp_source.get('demo_weapon_entity') == 324 and awp_source.get('recorded_handle') == 11714884
            and awp_source.get('class') == 'CWeaponAWP' and awp_source.get('subclass_id') == 2473296462
            and awp_source.get('native_item_index') == 9
            and awp_source.get('serialized_item_def') == 'not present in exported SourceTV fields'
            and knife_source.get('demo_weapon_entity') == 289 and knife_source.get('recorded_handle') == 2588961
            and knife_source.get('item_def_index') == 42 and knife_source.get('subclass_id') == 294910436,
            'Recorded weapon event identities differ')
    awp_events = [r for r in timeline_rows if r['pawn_entity'] == '421' and r['weapon_class'] == 'CWeaponAWP']
    knife_events = [r for r in timeline_rows if r['pawn_entity'] == '421' and r['weapon_class'] == 'CKnife'
                    and r['item_def_index'] == '42']
    require(len(awp_events) == len(knife_events) == 1 and int(awp_events[0]['tick']) == 1096
            and int(knife_events[0]['tick']) == 1293
            and awp_events[0]['handle'] == '11714884' and knife_events[0]['handle'] == '2588961',
            'SourceTV event rows do not show AWP acquisition followed by active knife')
    return {
        'schema': 'genuine-recording-diagnostic-source-proof.14188.v3',
        'reference_demo_sha256': demo_sha,
        'reference_header': audit['header'],
        'recorded_source_actor': {'entity_index': 421, 'source_full_handle': 3621285,
                                  'source_controller_index': 1, 'source_controller_full_handle': 3211265,
                                  'source_controller_name': 'JimmyHimself', 'reciprocal_source_controller_link': True,
                                  'source_model_path': 'agents/models/ctm_sas/ctm_sas.vmdl',
                                  'source_model_resource_id': 16117112829760262417,
                                  'identity_evidence': 'audit-v2 resident fields plus separately pinned current-build model-resource mapping',
                                  'model_resource_mapping_proof': str(RECORDED_MODEL_PROOF),
                                  'runtime_live_handle_equivalence': False},
        'source_events': {'awp_entity': 324, 'awp_recorded_handle': 11714884,
                          'awp_class': 'CWeaponAWP', 'awp_subclass': 2473296462,
                          'awp_source_item_definition': 9,
                          'awp_item_definition_resident_verified': True,
                          'recorded_weapon_vector_contains_awp_and_knife': True,
                          'knife_entity': 289, 'knife_recorded_handle': 2588961,
                          'knife_item_definition': 42, 'knife_subclass': 294910436,
                          'knife_model_resource_id': 10602312940084141493,
                          'awp_add_tick': 1096, 'knife_add_and_active_tick': 1293,
                          'source_slot_or_generation_bridge': None,
                          'recorded_handle_namespace': 'SourceTV/DEM full-handle domain; not current runtime full handle',
                          'resident_proof_ticks': [1300,1301,1302]},
        'native_expectation': {'observer_control_index': 421, 'team': 3,
                               'model': 'agents/models/ctm_sas/ctm_sas.vmdl',
            'active_class': '.?AVC_Knife@@', 'active_item_definition': 42,
                               'active_subclass': 294910436,
                               'inactive_class': '.?AVC_WeaponAWP@@', 'inactive_item_definition': 9,
                               'inactive_subclass': 2473296462,
                               'must_resolve_fresh_reciprocal_controller_name_and_fullhandles': True,
                               'source_to_native_handle_equality_assumed': False},
        'capture_lifecycle': {'original_result_status': result['status'],
                              'original_result_failure_preserved': result['failure'],
                              'normal_exit_code': result['exit_code'], 'normal_quit_sent': True,
                              'owned_pid_absent': True, 'port_clear': True,
                              'separate_later_clear_censuses': 1,
                              'intermediate_ownerless_time_wait_rows': len(intermediate['ports']),
                              'demo_copy_hash_and_source_cleanup_verified': True},
        'scope': {'diagnostic_only': True, 'public_tick_basis': 'SourceTV public demo tick only; no client/server absolute offset inferred',
                  'pose_or_visibility_accepted': False, 'source_actor_model_proven': True,
                  'controller_name_or_reciprocal_identity_proven': True,
                  'v1_parser_gap_preserved': 'The v1 audit alone lacked these fields; additive v2 resident export supplies them.',
                  'native_function_calls_or_process_writes': False, 'acceptance': False}
    }

def build_schedule(proof_path: Path, proof_sha: str) -> dict:
    """One bounded direct sample plus the established beyond-seek anchor."""
    return {
        'schema': 'named-weapon-attachment-schedule.14188.v5',
        'observer_control_index': 421,
        'backward_anchor_tick': 2200,
        'mapping_proof': {'path': str(proof_path.resolve()), 'sha256': proof_sha},
        'samples': [{
            'label': 'awp_sas_ref1300', 'seek': 1300, 'steps': [], 'tick': 1300,
            'target_index': 421,
            'pawn_model': 'agents/models/ctm_sas/ctm_sas.vmdl',
            'active_rtti': '.?AVCKnife@@', 'item_definition_index': 42,
            'subclass_id': 294910436, 'geometry_key': 'awpsasref1300',
            'weapon_model': 'weapons/models/knife/knife_default_ct/weapon_knife_default_ct.vmdl',
            'inactive_weapon': {
                'rtti': '.?AVC_WeaponAWP@@', 'item_definition_index': 9,
                'subclass_id': 2473296462,
                'weapon_model': 'weapons/models/awp/weapon_snip_awp.vmdl',
                'owner_must_match_fresh_pawn_full_handle': True
            }
        }],
            'interpretation': 'Fresh native control identity must be requalified during capture. This schedule does not map live full handles to SourceTV handles or establish pose/render correctness.'
    }

def verify_reference() -> tuple[dict, dict, dict[str, str]]:
    pins = _verify_pins()
    audit = json.loads(AUDIT.read_text(encoding='utf-8'))
    audit_v2 = json.loads(AUDIT_V2.read_text(encoding='utf-8'))
    model_proof = json.loads(RECORDED_MODEL_PROOF.read_text(encoding='utf-8'))
    result = json.loads(RESULT.read_text(encoding='utf-8'))
    inventory = json.loads(INVENTORY.read_text(encoding='utf-8'))
    copy_receipt = json.loads(COPY_RECEIPT.read_text(encoding='utf-8'))
    census_rows = [json.loads(p.read_text(encoding='utf-8')) for p in FINAL_CENSUSES]
    timeline_rows = list(csv.DictReader(TIMELINE.open(encoding='utf-8', newline='')))
    require(result.get('manifest_inputs', {}).get('path') == str(BUILD_MANIFEST)
            and result['manifest_inputs'].get('sha256') == sha(BUILD_MANIFEST),
            'Owned V4 run did not pin the installed build manifest')
    require(not Path(result['private_demo_source']['path']).exists()
            and not Path(result['private_demo_source']['staging_path']).exists(),
            'Token-owned game/staging demo source was not removed after verified copy')
    proof = validate_documents(audit,audit_v2,model_proof,result,inventory,copy_receipt,census_rows,timeline_rows,sha(DEMO))
    proof['source_pins'] = pins
    schedule = build_schedule(Path('genuine-recording-diagnostic-source-proof.json'), 'PENDING_CREATE_NEW')
    return proof, schedule, pins

if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    require(not args.out.exists() and args.out.is_dir() is False, 'Create-new output path required')
    args.out.mkdir(parents=True)
    proof, schedule, pins = verify_reference()
    proof_path = args.out / 'genuine-recording-diagnostic-source-proof.json'
    with proof_path.open('x',encoding='utf-8') as f: json.dump(proof,f,indent=2,allow_nan=False); f.write('\n')
    schedule = build_schedule(proof_path, sha(proof_path))
    with (args.out/'awp-sas-recorded-reference-schedule.json').open('x',encoding='utf-8') as f: json.dump(schedule,f,indent=2,allow_nan=False); f.write('\n')
    print(json.dumps({'source_proof':str(proof_path),'source_proof_sha256':sha(proof_path),
                      'schedule':str(args.out/'awp-sas-recorded-reference-schedule.json'),
                      'schedule_sha256':sha(args.out/'awp-sas-recorded-reference-schedule.json'),
                      'pin_count':len(pins),'acceptance':False}))
