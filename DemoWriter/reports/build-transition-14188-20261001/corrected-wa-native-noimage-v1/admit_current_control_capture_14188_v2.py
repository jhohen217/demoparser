"""Admission for existing closed current-build genuine SourceTV recordings.
Recorded handles are evidence only; fresh live typed owner/handles remain required.
"""
import hashlib,json,csv,re
from pathlib import Path
CURRENT={'client':'9DDF30D68B8EF66607783D418C4F74A6004CF2104572E6C630625E52C1C1202D','server':'3541E46A3193FCF1151E97CE19CD4DAF86C5FDB2889033C2BAB1D4CC7F555B9C','engine2':'D51F38D013ADC2E97448116E0FE3BDDB31CF2340A18C353D3CE46AABA520D712'}
def require(ok,msg):
    if not ok:raise ValueError(msg)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def admit(proof,proof_sha,demo,demo_sha):
    require(sha(proof)==proof_sha.upper(),'Control proof pin differs');q=json.loads(Path(proof).read_text())
    if q.get('schema')=='current-closed-sourceTV-control.14188.v1':
        import importlib.util
        old=Path(__file__).with_name('admit_current_control_capture_14188_v1.py');require(sha(old)=='A4C72B6CF41483351602BF8B7E658787E07929D4B9C2ADC62F5043B63BABA75B','Frozen B control source changed')
        spec=importlib.util.spec_from_file_location('frozen_b_control',old);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m.admit(proof,proof_sha,demo,demo_sha)
    require(q.get('schema')=='current-closed-sourceTV-control.14188.v2','Wrong closed control schema')
    for v in q['inputs']:require(sha(v['path'])==v['sha256'],'Control evidence changed: '+v['path'])
    r=json.loads(Path(q['original_result']['path']).read_text());require(sha(q['original_result']['path'])==q['original_result']['sha256'],'Original control result changed')
    require(all(r['pins'].get(k)==v for k,v in CURRENT.items()),'Control was not produced by exact current build')
    c=r['cleanup'];require(c.get('pass') is True and c.get('owned_normal_exit') is True and type(c.get('owned_exit_code')) is int and c['owned_exit_code']==0,'Control native process did not close normally')
    require(c['metamod_restore_exit']==c['probe_restore_exit']==0 and c['gameinfo_original'] is True and c['lookat_restored'] is True and c['staged_demo_removed'] is True and not c['cs2_remaining'] and not c['probe_addons_remaining'],'Control restoration incomplete')
    f=c['current_host_fence'];require(f['clear'] is True and not f['apps'] and not f['ports'] and all(x['matches'] is True for x in f['files']),'Control closure fence incomplete')
    require(c['probe_unload']['passed'] is True,'Control plugin did not unload')
    non_gate=r['checks'].get('replay_arm')
    require(all(x.get('pass') is True for k,x in r['checks'].items() if k!='replay_arm'),'Control replay/gates did not all pass')
    if non_gate is not None:
        require(set(non_gate)=={'raw_reply_path','raw_reply_sha256','command'} and non_gate==q.get('replay_arm'),'Unexpected non-gate arm contract')
        require(sha(non_gate['raw_reply_path'])==non_gate['raw_reply_sha256'],'Raw arm changed')
        first=q['control_window']['first'];require(non_gate['command']=='ag2_probe_multi_arm '+str(first)+' 1','Arm source boundary differs')
        armed=re.findall(r'^\[AG2PROBE\] MULTI_ARMED server_tick=(\d+) first_old_tick=(\d+) action_offset=1 mapped=10\s*$',Path(non_gate['raw_reply_path']).read_text(),re.M)
        require(len(armed)==1 and int(armed[0][1])==first,'Exactly one original ten-actor arm receipt required')
    w=r['checks']['whole_replay'];require(w['finished'] is True and w['unmapped']==[] and len(w['players'])==10 and len({x['old_pawn'] for x in w['players']})==10 and all(x['unmapped_selects']==0 for x in w['players']),'Control replay was incomplete')
    d=w['demo'];require(Path(d['path'])==Path(demo) and d['sha256']==demo_sha.upper()==sha(demo),'Control DEM differs from completed run')
    require(all(x['injected']+x['passthrough']==q['control_window']['rows_per_actor'] for x in w['players']),'Control window counts differ')
    require(q['recorded_actor']['index']>0 and q['recorded_actor']['controller_index']>0 and q['recorded_actor']['native_handle_namespace']=='fresh readback required','Recorded/live handle namespace not explicit')
    require(q['active_control']['public_ticks']==list(range(q['active_control']['public_ticks'][0],q['active_control']['public_ticks'][-1]+1)) and len(q['active_control']['public_ticks'])>=3,'Three contiguous control ticks required')
    with Path(q['pose_csv']['path']).open(newline='') as f:rows=list(csv.DictReader(f))
    ticks=q['active_control']['public_ticks'];selected=[x for x in rows if int(x['tick']) in ticks]
    require([int(x['tick']) for x in selected]==ticks and all(int(x['active_weapon_handle'])==q['active_control']['recorded_active_handle'] for x in selected),'Captured control does not keep one active generation across all ticks')
    require(q['recorded_actor']['name']==r['bot_names'][str(q['recorded_actor']['source_pawn'])],'Native/recorded roster name differs')
    inventory=Path(q['inventory']['path']).read_text();a=q['active_control'];actor=q['recorded_actor']
    line='MULTI_INVENTORY old_pawn='+str(actor['source_pawn'])+' bot='+actor['name']+' entity='+str(a['recorded_weapon_entity'])+' designer='+a['designer']+' full_handle='
    matches=[x for x in inventory.splitlines() if line in x]
    require(len(matches)==1 and 'subclass='+str(a['subclass_id'])+' ' in matches[0] and 'item_def='+str(a['native_inventory_item_definition'])+' ' in matches[0] and 'identity_ok=1' in matches[0],'Native inventory control identity differs')
    require(a['allowed_live_item_definitions']==[a['native_inventory_item_definition']],'Unqualified runtime item alias')
    native=re.search(r'full_handle=(0x[0-9a-fA-F]{8}).*owner_handle=(0x[0-9a-fA-F]{8}).*identity_ok=1(?:\s|$)',matches[0]);require(native is not None,'Malformed native control identity')
    actual_player=[x for x in w['players'] if x['old_pawn']==actor['source_pawn']];require(len(actual_player)==1 and actual_player[0]['bot']==actor['name'] and native[2].lower()==actual_player[0]['live_handle'].lower(),'Native owner/source roster differs')
    require(native[1].lower()==a['native_inventory_full_handle'].lower() and native[2].lower()==actor['native_inventory_owner_handle'].lower(),'Native control handle evidence differs')

    e=q['resident_export'];require(sha(e['receipt']['path'])==e['receipt']['sha256'],'Resident export receipt changed')
    receipt=json.loads(Path(e['receipt']['path']).read_text());require(receipt['returncode']==0 and receipt['demo']==q['demo'] and receipt['producer']==e['producer'] and receipt['query']==e['query'] and receipt['stdout']==e['stdout'],'Resident producer joins differ')
    for k in ['producer','query','stdout']:require(sha(e[k]['path'])==e[k]['sha256'],'Resident '+k+' changed')
    require(e['producer']['sha256']=='ABEE96D30B8B5E4555ACD2F20F5F7E3FCB28E63DB20B66190BBF2B1C0DF300BB','Unqualified resident reader')
    require(receipt['argv']==[e['producer']['path'],str(Path(demo)),e['query']['path']],'Resident invocation differs')
    queries=json.loads(Path(e['query']['path']).read_text())['queries'];expected=[{'tick':t,**z,'field_paths':[]} for t in ticks for z in q['recorded_entities']]
    require(queries==expected,'Resident exact generations/ticks differ')
    require(len(q['recorded_entities'])==3 and {x['entity_id'] for x in q['recorded_entities']}=={actor['index'],actor['controller_index'],a['recorded_weapon_entity']},'Recorded entity roster differs')
    observations=json.loads(Path(e['stdout']['path']).read_text())
    def value(t,index,label):
        z=next(z for z in q['recorded_entities'] if z['entity_id']==index)
        matching=[x for x in observations if x['tick']==t and x['entity_id']==index and x['field_name']==label]
        require(matching and all(x['class_id']==z['class_id'] and x['serial']==z['serial'] for x in matching) and len({(tuple(x['field_path']),x['value']) for x in matching})==1,'Missing/ambiguous exact generation field '+label)
        return matching[0]['value']
    for t in ticks:
        require(value(t,actor['index'],'CCSPlayerPawn.m_hController')=='U32('+str(actor['recorded_controller_handle'])+')','Controller backlink differs')
        require(value(t,actor['controller_index'],'CCSPlayerController.m_hPlayerPawn')=='U32('+str(actor['recorded_pawn_handle'])+')','Pawn backlink differs')
        require(value(t,actor['controller_index'],'CCSPlayerController.m_iszPlayerName')=='String("'+actor['name']+'")','Recorded name differs')
        require(value(t,actor['index'],'CCSPlayerPawn.CBodyComponentBaseAnimGraph.m_hModel')=='U64('+str(actor['model_resource_id'])+')','Recorded body model differs')
        require(value(t,actor['index'],'CCSPlayerPawn.CCSPlayer_WeaponServices.m_hActiveWeapon')=='U32('+str(a['recorded_active_handle'])+')','Recorded active generation differs')
        for field,expected in [('m_hOuter',a['recorded_active_handle']),('m_nSubclassID',a['subclass_id']),('m_hOwnerEntity',actor['recorded_pawn_handle'])]:
            require(value(t,a['recorded_weapon_entity'],'CKnife.'+field)=='U32('+str(expected)+')','Recorded knife identity differs '+field)
        require(value(t,a['recorded_weapon_entity'],'CKnife.CBodyComponentBaseAnimGraph.m_hModel')=='U64('+str(a['model_resource_id'])+')','Recorded knife model differs')
    return q
