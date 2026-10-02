"""CPU-only admission of an actual completed rebuild; never native acceptance.

The supplied audit is an input manifest, not a pass flag. Reopen its real
executor, preservation reports and resident operands and recompute their gates.
No audit/output is synthesized when the donor or rebuild is unavailable.
"""
from pathlib import Path
import hashlib, importlib.util, json, re, sys

ROOT=Path('C:/demoparser/DemoWriter')
HERE=ROOT/'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1'
SOURCE_SHA='94E1E6E920A6658D4CE88009C232E0DB86CDFC8845D40CFDA7958EA0FAB3BBDD'
SEED_SHA='804EC78193D00B60D9DF49AFB769F23C37209DDEF25105C9054443DCA89329C2'
EXECUTOR=ROOT/'tools/ag2_reenact_pilot/final_graft_rebuild_executor_v2.py'
EXECUTOR_SHA='F1DE30554BCC69C35F56E7A224F6ADF79C65B9D9C99CDA02AB2D177CEBA74309'
GATE=ROOT/'tools/ag2_reenact_pilot/full_inventory_weapon_gate_v3.py'
GATE_SHA='68BE100309094850F19BA9AAB59EE1B9FFE01F7BC16BC1AF007DF94E1385F8C2'
BUILDER=ROOT/'tools/ag2_reenact_pilot/build_whole_round_graft_coverage_v3.py'
BUILDER_SHA='260A295227F529514FAF5BA1EE5CBA1C4E40238001B72A5D838851B66B3A974B'
OPENING=ROOT/'tools/ag2_reenact_pilot/audit_carried_inventory_setup_v2.py'
OPENING_SHA='3A003A5448408CC1BEA4DED4D4A8EA8A875B32B499DF33BF9E63F7DFD454AC00'
MODEL=HERE/'attachment-model-orders-14188-awp-defaultct-v1.json'
ORIGINAL_MANIFEST=ROOT/'reports/build-transition-14188-20261001/final-graft-driver-v5/prepared-manifest.json'
ORIGINAL_MANIFEST_SHA='78FF8C874F4002995D5C6879E1FB149278DD595786F6CF859924C571793F33DD'
SAS='agents/models/ctm_sas/ctm_sas.vmdl'
SAS_RESOURCE=16117112829760262417
SOURCE_LEGACY_MODEL_RESOURCE=10254416614829638596

def require(ok,msg):
    if not ok:raise ValueError(msg)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def load(p,name):
    sys.path.insert(0,str(ROOT/'tools/ag2_reenact_pilot'))
    s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def file_pin(row):
    require(type(row) is dict and type(row.get('path')) is str and re.fullmatch(r'[0-9A-Fa-f]{64}',str(row.get('sha256',''))),'Exact artifact path/hash required')
    p=Path(row['path']);require(p.is_file() and sha(p)==row['sha256'].upper(),'Audit artifact changed: '+str(p));return p
def report(row):return read(file_pin(row))

def closed_origin(path):
    origin=read(path);require(sha(BUILDER)==BUILDER_SHA and sha(OPENING)==OPENING_SHA,'Closed-origin validator changed')
    builder=load(BUILDER,'cumulative_original_builder');builder.verify_native_origin_and_pack(origin,Path(path).parent,1550,1702,1549,1701,1)
    cleanup=origin['cleanup'];fence=cleanup['current_host_fence']
    require(cleanup.get('owned_exit_code')==0 and type(cleanup.get('owned_exit_code')) is int and fence['apps']==[] and fence['ports']==[] and fence['latest_all_nvidia_provider_event']['record_id']==76277 and fence['private_lookat_matches'] is True,'New WB origin normal exit/current clear context differs')
    opening=origin['checks']['carried_inventory_opening'];require(opening['pass'] is True,'Actual native opening audit absent')
    raw_opening=read(file_pin({'path':opening['path'],'sha256':opening['sha256']}))
    require(raw_opening['schema']=='carried-inventory-setup-readback-audit.14188.v2' and raw_opening['pass'] is True and raw_opening['pawn']==326 and [x['count'] for x in raw_opening['snapshots']]==[2,5,5],'Closed origin opening audit differs')
    plan=file_pin(raw_opening['plan']);replies=Path(raw_opening['setup_replies']['path']);raw=replies.read_bytes()
    length=raw_opening['setup_replies']['bytes']
    require(type(length) is int and 0<length<=len(raw) and hashlib.sha256(raw[:length]).hexdigest().upper()==raw_opening['setup_replies']['sha256'],'Opening audit-time exact raw prefix changed')
    auditor=load(OPENING,'cumulative_opening_auditor')
    recomputed=auditor.audit_setup_inventory_sequence(raw[:length].decode('utf-8'),read(plan),raw_opening['snapshots'][0]['pawn_handle'])
    require(recomputed=={k:v for k,v in raw_opening.items() if k not in ('plan','setup_replies')},'Closed origin opening raw operands do not reproduce')
    require(auditor.audit_setup_inventory_sequence(raw.decode('utf-8'),read(plan),raw_opening['snapshots'][0]['pawn_handle'])==recomputed,'Final appended setup bytes alter inventory/grant proof')
    return {'result':{'path':str(Path(path).resolve()),'sha256':sha(path)},'opening':{'path':opening['path'],'sha256':opening['sha256']},'opening_plan':raw_opening['plan'],'opening_raw_replies':{'path':str(replies.resolve()),'sha256':sha(replies),'bytes':len(raw)},'audit_time_prefix':{'bytes':length,'sha256':raw_opening['setup_replies']['sha256'],'final_appended_bytes':len(raw)-length,'full_raw_recomputed_unchanged':True},'owned_normal_exit':True,'event_record_id':76277}

def resident326(operands):
    require(sha(GATE)==GATE_SHA,'Count-aware resident gate changed')
    gate=load(GATE,'cumulative_count_gate')
    s=gate.make_snapshot('source',report(operands['source_actor']),report(operands['source_weapons']),report(operands['source_events']),326,1549)
    c=gate.make_snapshot('candidate',report(operands['candidate_actor']),report(operands['candidate_weapons']),report(operands['candidate_events']),326,1549)
    require(s['actor_handle']==c['actor_handle'] and s['ordered_vector_handles']==c['ordered_vector_handles'] and s['weapons']==c['weapons'],'Source326 inventory/generations/order changed')
    require(len(s['weapons'])==5 and s['active_handle']==c['active_handle'],'Complete five-member source326 opening required')
    active=next(w for w in s['weapons'] if w['active'])
    awp=[w for w in s['weapons'] if w['class']=='CWeaponAWP' and w['subclass_id']==2473296462 and w['item_def_index']==9 and not w['active']]
    require(active['class']=='CKnife' and active['subclass_id']==294910436 and active['item_def_index']==42 and len(awp)==1,'Exact CTknife active/inactive AWP required')
    for key,resource in (('source_actor',SOURCE_LEGACY_MODEL_RESOURCE),('candidate_actor',SAS_RESOURCE)):
        rows=report(operands[key]);values={r['value'] for r in rows if r.get('entity_id')==326 and r.get('tick')==1549 and str(r.get('field_name','')).endswith('.m_hModel')}
        require(values=={f'U64({resource})'},'Source326 legacy/current model resource binding differs')
    models=read(MODEL)['models'];body=next(m for m in models if m['model']==SAS)
    require(len(body['names'])==94,'Current SAS94 manifest changed')
    for p,h in read(MODEL)['pins'].items():require(sha(p)==h,'Current body/weapon asset changed')
    return {'source_wire_namespace':'14-bit index + 17-bit serial','pawn_full_handle':s['actor_handle'],'complete_vector':s['ordered_vector_handles'],'active':active,'inactive_awp':awp[0],'source_legacy_model_resource_id':SOURCE_LEGACY_MODEL_RESOURCE,'candidate_current_model_resource_id':SAS_RESOURCE,'body_model':SAS,'body_bones':94,'runtime_full_handles_must_be_resolved_fresh':True}

def verify(path,pin,candidate,candidate_sha):
    require(sha(path)==str(pin).upper(),'Cumulative audit manifest changed');a=read(path)
    require(a.get('schema')=='cumulative-attachment-diagnostic-inputs.14188.v1' and a.get('acceptance') is False and a.get('native_success_inherited') is False,'Wrong cumulative diagnostic scope')
    require(file_pin(a['candidate']).resolve()==Path(candidate).resolve() and sha(candidate)==str(candidate_sha).upper(),'Cumulative candidate differs')
    require(a['source']['sha256']==SOURCE_SHA and a['seed']['sha256']==SEED_SHA,'Source/seed lineage differs');file_pin(a['source']);file_pin(a['seed'])
    for p,h in ((EXECUTOR,EXECUTOR_SHA),(BUILDER,BUILDER_SHA)):require(sha(p)==h,'Original rebuild tool changed')
    executor=load(EXECUTOR,'cumulative_original_executor');manifest=file_pin(a['manifest']);checked=executor.validate_manifest(manifest,a['manifest']['sha256'])
    require(checked['seed']['sha256']==SEED_SHA,'Executor seed differs')
    require(sha(ORIGINAL_MANIFEST)==ORIGINAL_MANIFEST_SHA,'Original cumulative manifest changed')
    original=read(ORIGINAL_MANIFEST);new_manifest=read(manifest)
    require(new_manifest['source']==original['source'] and new_manifest['seed']==original['seed'],'Source/seed manifest lineage differs')
    for w in ('wC','wD','wE','wF1','wF2'):
        require(new_manifest['window_evidence'][w]==original['window_evidence'][w],'Only WB donor replacement is admitted')
    execution=report(a['execution'])
    require(execution.get('schema')=='final-graft-rebuild-execution.v2' and execution.get('status')=='completed_all_six_cpu_graft_stages' and execution.get('native_launch') is False and execution.get('acceptance_passed') is False,'Completed CPU six-stage chain required')
    require(execution['manifest_sha256']==a['manifest']['sha256'] and Path(execution['manifest_path']).resolve()==manifest.resolve(),'Execution manifest differs')
    require(Path(execution['final_demo']).resolve()==Path(candidate).resolve() and execution['final_sha256']==str(candidate_sha).upper(),'Final executor DEM differs')
    stages=execution.get('stages',[]);require([x['window'] for x in stages]==['wB','wC','wD','wE','wF1','wF2'],'All six ordered stages required')
    base=Path(checked['seed']['path']);previous=SEED_SHA
    for stage,completed in zip(checked['stages'],stages):
        require(completed['status']=='passed','A rebuild stage failed')
        outdir=Path(execution['output_root'])/stage['window']
        reproduced=executor._check_stage_output(stage,outdir,base,previous)
        require(reproduced==completed['output'],'Stage output proof is not reproducible')
        base=Path(reproduced['output_demo']);previous=reproduced['output_sha256']
    origin_path=file_pin(a['new_wb_result']);origin=read(origin_path)
    require(origin_path.resolve()==Path(checked['stages'][0]['parent_result']['path']).resolve(),'WB closed origin is not the new chain donor')
    closed_origin_proof=closed_origin(origin_path)
    audits=a['preservation']
    events=report(audits['events']);require(events['inputs'].get(str(Path(candidate)))==str(candidate_sha).upper(),'Event audit candidate differs')
    e=events['game_events'];require([e[k] for k in ('source_count','target_count','exact_tick_payload_matches','missing_or_changed','added_or_changed','same_payload_shifted')]==[859,859,859,0,0,0] and not events['action_state_checks']['mismatches'] and all(not x['different_intervals'] for x in events['held_weapon_timeline'].values()),'Original events/action/active timeline changed')
    for key,schema in (('motion','restore-motion-preservation.v1'),('inventory','inventory-field-stream-preservation.v1')):
        r=report(audits[key]);require(r['schema']==schema and Path(r['candidate']).resolve()==Path(candidate).resolve() and Path(r['reference']).resolve()==Path(a['seed']['path']).resolve() and r['pass'] is True and r['fields'] and all(x['pass'] is True and x['reference']==x['candidate'] for x in r['fields']),'Source motion/inventory/checkpoint preservation differs')
    vectors=report(audits['vectors']);require(vectors['demo_sha256'].upper()==str(candidate_sha).upper() and vectors['pass'] is True and len(vectors['pawns'])==10 and all(not x['violations'] for x in vectors['pawns']),'Vector bounds differ')
    # Independent complete raw-message delta audit, not a handful of resident queries.
    outside=report(audits['outside_recipe_fields'])
    require(outside['schema']=='cumulative-graft-nonrecipe-preservation.v1' and outside['base_sha256']==SEED_SHA and outside['candidate_sha256']==str(candidate_sha).upper() and outside['all_nonrecipe_entity_fields_byte_identical'] is True and outside['all_nonentity_network_messages_byte_identical'] is True and outside['changed_outer_frame_ticks']==list(range(1549,2548)) and outside['only_recipe_fields_changed'] is True,'Full outside-recipe byte audit absent/different')
    actor=resident326(a['resident326'])
    pins={str(Path(path).resolve()):sha(path),str(Path(candidate).resolve()):sha(candidate),str(EXECUTOR):EXECUTOR_SHA,str(BUILDER):BUILDER_SHA,str(GATE):GATE_SHA,str(MODEL):sha(MODEL),str(ORIGINAL_MANIFEST):ORIGINAL_MANIFEST_SHA}
    def collect(value):
        if isinstance(value,dict):
            if 'path' in value and 'sha256' in value:p=file_pin(value);pins[str(p.resolve())]=sha(p)
            for v in value.values():collect(v)
        elif isinstance(value,list):
            for v in value:collect(v)
    collect(a);collect(closed_origin_proof);pins[str(OPENING)]=OPENING_SHA
    return {'schema':'cumulative-attachment-diagnostic-admission.14188.v1','candidate_sha256':str(candidate_sha).upper(),'completed_stages':6,'strict_active_weapon_gates':60,'new_wb_result':a['new_wb_result'],'closed_origin':closed_origin_proof,'resident326':actor,'source_pins':pins,'native_success_inherited':False,'full_noimage_validation_passed':False,'physical_acceptance':False,'acceptance':False}
