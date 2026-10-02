"""Build a create-only CPU schedule bound to final 198F and a 153-row model-ID join."""
from __future__ import annotations
import csv, hashlib, json, sys
from pathlib import Path

ROOT=Path(r'C:\demoparser\DemoWriter')
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from tools.weapon_zoo.audit_awp_model_schedule_14188_v3 import derive_schedule_with_model
from tools.weapon_zoo.derive_awp_sequence_age_schedule_14188_v2 import read_pack_weaponselects

STREAM=ROOT/'.scratch/final-graft-cumulative-v6-wb326-v10/wB/pawn326-slot-stream.json'
GRAFT=STREAM.parent/'graft-report.json'
DONOR=ROOT/'.scratch/wb326-inventory-v10-run-root/run-0d616164a9/ag2replay_0d616164a9.dem'
RUN=DONOR.parent/'result.json'
BASE=ROOT/'.scratch/wA-current-slotpool-regraft-20261001/graft/old-demo-engine-recipes.dem'
FINAL=ROOT/'.scratch/final-graft-cumulative-v6-wb326-v10/wF2/old-demo-engine-recipes.dem'
PACK=ROOT/'reports/presentation-debug-20260930/phase-enforcement-ab-20260930/nonwa-lookahead0-candidates-v1/wB-lookahead0-candidate.ag2p'
WORK=ROOT/'.scratch/awp-sequence-model-v3-query-run'
ASSET=ROOT/'reports/build-transition-14188-20261001/awp-hsequence-asset-semantics-v1.json'
V2=ROOT/'.scratch/sequence-clock-derived-v1'
OUT=ROOT/'reports/build-transition-14188-20261001/awp-sequence-age-derived-wb326-v3b'

EXPECTED={'slotstream':'B7BA1019F493418212425F4E0D6F6036CF7A6371F7E82A02DB6C3C4C1F70984C',
 'donor':'B3FE51667E28B0747EE302D577C9EF8EC4B2537CFFBE26489F62D654DDAAB5EA',
 'run':'6E284111E89DCD14A3B5890C0A2F5EF34C583A29397001312BB8FF0B34EB0F36',
 'base':'804EC78193D00B60D9DF49AFB769F23C37209DDEF25105C9054443DCA89329C2',
 'final':'198F381A900A9A14AFE2822AB746A4F6462434D15960EC080D5406CC78A820B6',
 'pack':'FFE87EC4C03516C87AFBD164DF2B3E4F6AAC4924CCFE86A1DABC37E1EE7FFA97'}

def pin(p):
    p=Path(p).resolve(); h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return {'path':str(p),'sha256':h.hexdigest().upper(),'bytes':p.stat().st_size}
def readj(p): return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def net(p):
    with Path(p).open(newline='',encoding='utf-8-sig') as f:
        return {int(r['demo_tick']):int(r['net_tick']) for r in csv.DictReader(f)}
def require_pin(name,p):
    got=pin(p)
    if got['sha256']!=EXPECTED[name]: raise ValueError(f'{name} SHA changed: {got["sha256"]}')
    return got

def main():
    stream=readj(STREAM); frames=stream['frames']; graft=readj(GRAFT)
    if len(frames)!=153 or [frames[0]['target_tick'],frames[-1]['target_tick'],frames[0]['source_tick'],frames[-1]['source_tick']] != [1549,1701,6988,7140]:
        raise ValueError('exact mapped 153-frame slotstream changed')
    if stream.get('target_pawn')!=326 or stream.get('source_entity')!=165 or stream.get('target_serial')!=689:
        raise ValueError('slotstream identity differs')
    players=graft['players']; i=next(i for i,r in enumerate(players) if r['old_pawn']==326)
    prev=players[i-1]
    if prev['old_pawn']!=302 or stream['base_demo_sha256'].upper()!=prev['output_sha256'].upper():
        raise ValueError('slotstream immediate predecessor join differs')
    if graft['packet_lag']!=1: raise ValueError('slotstream packet lag differs')
    # Do not confuse the historical seed with the immediate input to this pawn.
    if Path(graft['base_demo']).resolve()!=BASE.resolve() or Path(graft['capture']).resolve()!=DONOR.resolve():
        raise ValueError('graft report source/base lineage differs')
    if graft['native_origin_and_pack_verification'].get('expected_injected_per_player')!=153:
        raise ValueError('graft report no longer records the 153-frame injection contract')

    asset=readj(ASSET); installed=asset['installed_asset']
    model_id=int(installed['model_resource_id'])
    if (installed.get('model'),installed.get('vpk_sha256')) != ('weapons/models/awp/weapon_snip_awp.vmdl_c','FAC8FF988AB9A20C3175C33FD4C5196DA3798A0DDCEA9FE0A5565AB33CFFB5A9'):
        raise ValueError('pinned current AWP asset proof changed')
    if model_id!=8629077258365044185: raise ValueError('current AWP asset resource id changed')
    qreceipt=readj(WORK/'query-export-receipt.json')
    if qreceipt.get('model_field')!={'name':'CBodyComponentBaseAnimGraph.m_hModel','path':[4,16],'wire_type':'U64'}:
        raise ValueError('query export field contract differs')
    donor_models=readj(WORK/'donor-audit.json'); base_models=readj(WORK/'base-audit.json'); final_records=readj(WORK/'final-audit.json')
    donor_full=readj(V2/'donor-audit.json'); base_full=readj(V2/'base-audit.json')
    run=readj(RUN); arm=run['checks']['replay_prime']['arm_verified']; p326=next(p for p in arm['players'] if p['old_pawn']=='326')
    pack_selects=read_pack_weaponselects(PACK.read_bytes(),pawn=326,first_tick=1549,last_tick=1701)
    finalnet={t:n for t,n in net(WORK/'final-netticks.csv').items() if 1549<=t<=1701}
    schedule=derive_schedule_with_model(frames=frames,donor_records=donor_full,target_records=final_records,
        base_records=base_full,donor_model_records=donor_models,base_model_records=base_models,
        target_model_records=final_records,donor_net=net(V2/'donor-netticks-6988-7140.csv'),target_net=finalnet,
        prime_arm_server_tick=arm['server_tick'],prime_arm_service_time=p326['service_time'],
        donor_awp={'entity':493,'class_id':189,'serial':116,'entity_handle':1901037,'class_name':'CWeaponAWP',
            'owner_entity':165,'owner_class_id':45,'owner_serial':87,'owner_handle':1425573,'item_def':9,'subclass_id':2473296462},
        target_awp={'entity':574,'class_id':184,'serial':483,'entity_handle':7914046,'class_name':'CWeaponAWP',
            'owner_entity':326,'owner_class_id':41,'owner_serial':689,'owner_handle':11288902,'item_def':9,'subclass_id':2473296462},
        pack_weaponselects=pack_selects,expected_model_resource_id=model_id,
        final_candidate_sha256=pin(FINAL)['sha256'])

    if OUT.exists(): raise FileExistsError(f'report output already exists: {OUT}')
    OUT.mkdir(parents=True,exist_ok=False)
    sp=OUT/'schedule.json'; sp.write_text(json.dumps(schedule,indent=2)+'\n',encoding='utf-8')
    inputs={'builder':pin(__file__),'helper':pin(HERE/'audit_awp_model_schedule_14188_v3.py'),
      'v2_derivation_helper':pin(HERE/'derive_awp_sequence_age_schedule_14188_v2.py'),
      'test':pin(HERE/'test_awp_model_schedule_14188_v3.py'),
      'query_export_tool':pin(HERE/'query_awp_m_hmodel_per_frame_14188_v3.py'),
      'stream':pin(STREAM),'graft_report':pin(GRAFT),'donor_demo':require_pin('donor',DONOR),
      'donor_run':require_pin('run',RUN),'base_demo':require_pin('base',BASE),'final_198f_demo':require_pin('final',FINAL),
      'ag2p_pack':require_pin('pack',PACK),'asset_semantics_proof':pin(ASSET),
      'prime_v2_donor_rows':pin(V2/'donor-audit.json'),'prime_v2_base_rows':pin(V2/'base-audit.json'),
      'donor_model_queries':pin(WORK/'donor-queries.json'),'donor_model_rows':pin(WORK/'donor-audit.json'),
      'base_model_queries':pin(WORK/'base-queries.json'),'base_model_rows':pin(WORK/'base-audit.json'),
      'final_candidate_queries':pin(WORK/'final-queries.json'),'final_candidate_rows':pin(WORK/'final-audit.json'),
      'final_candidate_net_ticks':pin(WORK/'final-netticks.csv'),'query_export_receipt':pin(WORK/'query-export-receipt.json'),
      'audit_exe':pin(ROOT/'target/release/audit-entity-fields.exe'),'demo_writer':pin(ROOT/'target/release/demo-writer.exe'),
      'donor_net_ticks':pin(V2/'donor-netticks-6988-7140.csv')}
    proof={'schema':'awp-sequence-age-and-model-proof.v3','status':'prepared_cpu_derived_schedule_only',
      'no_field_application':True,'apply_authorized':False,'native_acceptance':False,
      'candidate_binding':{'path':str(FINAL.resolve()),'sha256':inputs['final_198f_demo']['sha256'],
          'required_rewrite_input_sha256':'198F381A900A9A14AFE2822AB746A4F6462434D15960EC080D5406CC78A820B6'},
      'model_identity':schedule['model_identity'],'model_join_frame_count':153,
      'source_base_candidate_model_resource_id':model_id,'asset_model_path':installed['model'],
      'mapping':{'target_ticks':[1549,1701],'donor_capture_ticks':[6988,7140],'packet_lag':1,
          'actual_slotstream_base_hash_matches_prior_graft_output':True,'immediate_prior_pawn':prev['old_pawn'],
          'immediate_prior_output_sha256':prev['output_sha256']},
      'schedule_summary':{k:schedule[k] for k in ('frame_count','donor_to_target_net_tick_offset','donor_to_target_clock_offset_seconds','derived_sequence_values','derived_start_values')},
      'inputs':inputs,'outputs':{'schedule':pin(sp)},
      'limitations':['m_hModel equality is a serialized resource-ID identity check, not a native model-load or presentation pass.',
        'Raw U64 m_hSequence retains wire-domain form; no ASEQ local-index interpretation is asserted.',
        'No DEM or resident field was modified. The schedule is bound to final 198F only; intermediate W_B hash is not an admitted rewrite input.',
        'This schedule is not approval to apply; root review and later capture comparison remain separate.']}
    pp=OUT/'proof.json'; pp.write_text(json.dumps(proof,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'schedule':pin(sp),'proof':pin(pp),'frames':len(schedule['frames']),'model_id':model_id,'input_sha256':inputs['final_198f_demo']['sha256']}))

if __name__=='__main__': main()
