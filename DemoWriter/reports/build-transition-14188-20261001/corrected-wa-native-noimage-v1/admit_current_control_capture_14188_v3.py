"""Current closed controls plus explicit one-actor Deagle recording admission.
Pure file reads only; fresh runtime geometry/identity/matrices remain required.
"""
import csv,datetime as dt,hashlib,importlib.util,json,re
from pathlib import Path
HERE=Path(__file__).resolve().parent
MANIFEST=HERE.parents[2]/'reports/build-transition-14188-20261001/installed-build-manifest.json'
MANIFEST_SHA='91917793E96FEC8C0B138AF7FE69EB2EEF440E8820E467E80A3430EF6A0F64F6'
GENERATOR=HERE.parents[2]/'tools/weapon_zoo/current14188_deagle_control.py'
GENERATOR_SHA='CC46B22755692EDE08B0322D6C328BA27C9BA5DB31CB636AEB2A9FACC22C1D60'
ITEM_PROOF=HERE.parents[2]/'.scratch/current14188-deagle-c4-rigs-cpu-v1/proof.json'
ITEM_PROOF_SHA='0FCADBE46BB4767104F5838C8821E07E0AD55A04142DA0508FA8A9DFC7B63743'
QUALIFIER=HERE.parents[2]/'tools/weapon_zoo/qualify_current14188_deagle_control.py'
QUALIFIER_SHA='DDC56097F3FF668116860E6AF9B9F8E096F351EC8E4B96617010FDB06634C38C'
def require(ok,msg):
    if not ok:raise ValueError(msg)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def checked(pin):
    require(type(pin) is dict and set(pin)>={'path','sha256'} and sha(pin['path'])==pin['sha256'],'Control input pin differs')
    if 'bytes' in pin:require(type(pin['bytes']) is int and Path(pin['path']).stat().st_size==pin['bytes'],'Control pinned length differs')
    return Path(pin['path'])
def instant(s):return dt.datetime.fromisoformat(s.replace('Z','+00:00'))
def census(pin):
    q=json.loads(checked(pin).read_text(encoding='utf-8-sig'))
    require(q.get('schema')=='conversion-lane-read-only-census.14188.v2' and q.get('build_manifest_sha256')==MANIFEST_SHA,'Control current census build differs')
    require(q.get('occupancy_and_known_baselines_clear') is True and q.get('apps')==[] and q.get('ports')==[] and all(x['matches'] is True for x in q['baselines']),'Control full host fence is not clear')
    require(q['latest_all_nvidia_provider_event']['id']==153 and q['latest_all_nvidia_provider_event']['record_id']==76139 and q['port_scope']=='Local OR Remote ports 31339/31341/31402, ALL returned TCP states','Control census port/NV scope differs')
    require(q.get('owner_cleanup_proved') is False,'Host-only census cannot claim owned cleanup')
    expected={str(Path('C:/Program Files (x86)/Steam/steamapps/common/Counter-Strike Global Offensive/game/csgo/gameinfo.gi').resolve()):'8835DD99A78AF3064018388E09CEBE384D48B6B1F1C21B848E47C4FAEEADD621',str(Path('C:/temp/ag2-native-finalization-20260930/lookat.txt').resolve()):'8113F3E307FCDF61AD7B7A1E6B6A5C6B6140C60EDBC3332D139BEEDE9A4472F7',str(Path('C:/demoparser/lookat.txt').resolve()):'7A5445AF88B705D585B916A4F8E8C1BE444852588C6890AE8E0AD62835E13CB7'}
    require(len(q['baselines'])==3 and {str(Path(x['path']).resolve()):x['expected_sha256'] for x in q['baselines']}==expected and all(x['expected_sha256']==x['observed_sha256'] for x in q['baselines']),'Host baseline names/hashes differ')
    c=q.get('collector',{});require(Path(c.get('path','')).resolve()==(HERE.parents[2]/'tools/collect_conversion_lane_census_14188_v2.ps1').resolve() and c.get('sha256')=='8B1C731AD0DBA8DD2D4430D9F187FF8EA76E05CF5934A04E9ABA4C40BF7815F7' and c.get('native_control') is False and c.get('gpu_work') is False,'Host collector differs')
    return q

def admit(proof,proof_sha,demo,demo_sha):
    require(sha(proof)==proof_sha.upper(),'Control proof differs');q=json.loads(Path(proof).read_text())
    if q.get('schema') in ['current-closed-sourceTV-control.14188.v1','current-closed-sourceTV-control.14188.v2']:
        old=HERE/'admit_current_control_capture_14188_v2.py';require(sha(old)=='5DFB1C86491FE1771C0DFA1FFFC1DEE9E75F807C93A432E0775B2ED233BC1477','Frozen multi-actor control changed')
        spec=importlib.util.spec_from_file_location('frozen_closed_controls_v2',old);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m.admit(proof,proof_sha,demo,demo_sha)
    require(q.get('schema')=='current-one-actor-sourceTV-control.14188.v1','Wrong explicit one-actor control schema')
    require(q.get('pass') is True and q.get('status')=='recorded_control_qualified_pending_live_playback','One-actor offline qualification incomplete')
    require(sha(QUALIFIER)==QUALIFIER_SHA,'Reviewed one-actor qualifier source changed')
    spec=importlib.util.spec_from_file_location('reviewed_deagle_qualifier',QUALIFIER);qual=importlib.util.module_from_spec(spec);spec.loader.exec_module(qual)
    require(Path(q['qualifier']['path']).resolve()==QUALIFIER.resolve() and q['qualifier']['sha256']==QUALIFIER_SHA,'Different one-actor qualifier')
    for x in q['inputs']:checked(x)
    require(Path(q['current_build_manifest']['path']).resolve()==MANIFEST.resolve() and q['current_build_manifest']['sha256']==MANIFEST_SHA,'Caller cannot substitute arbitrary seven images')
    manifest=json.loads(checked(q['current_build_manifest']).read_text());require(manifest['current_build']=='1.41.8.8/2000922/rev11064488' and len(manifest['files'])==7,'Current build manifest scope differs')
    for x in manifest['files']:require(sha(x['source'])==sha(x['snapshot'])==x['sha256'],'Current installed/snapshot bytes differ')
    before=census(q['host_fences']['preflight']);after=census(q['host_fences']['closed_postrun'])
    require(Path(q['generator']['path']).resolve()==GENERATOR.resolve() and q['generator']['sha256']==GENERATOR_SHA and q['generator']['schema']=='current14188-deagle-control.v1','One-actor generator source differs');checked(q['generator'])
    r=json.loads(checked(q['original_result']).read_text())
    qual.validate_capture_result(r,Path(demo),demo_sha.upper())
    require(r.get('schema')=='current14188-deagle-control.v1' and r.get('status')=='captured_pending_sourcetv_qualification' and not any(k in r for k in ['failure','cleanup_error','post_census_error']),'Original generator failed/unqualified')
    require(all(r.get(k) is True for k in ['ownership_ready','normal_quit_sent','owned_pid_absent','all_cs2_absent','port_clear']) and type(r.get('exit_code')) is int and r['exit_code']==0,'One-actor process did not close normally')
    require(type(r.get('owned_pid')) is int and r['owned_pid']>0 and type(r.get('port')) is int and r['port'] in (31339,31341,31402),'Generator owner/covered allstate port differs')
    require(Path(r['exe']).resolve()==Path('C:/Program Files (x86)/Steam/steamapps/common/Counter-Strike Global Offensive/game/bin/win64/cs2.exe').resolve() and r['exe_sha256']=='BB25389A10B381B0B50C984087F34E6B30F2919108751A0FDD97CF0DFC142C7B' and sha(r['exe'])==r['exe_sha256'],'Generator current executable differs')
    require(instant(before['observed_utc'])<=instant(r['started_utc'])<=instant(r['creation_utc'])<=instant(r['finished_utc'])<=instant(after['observed_utc']),'Before/generator/after time ordering differs')
    require(not any(str(x.get('name','')).lower() in ['cs2.exe','hlae.exe'] for x in r['host_after']['processes']) and not any(x.get('port')==r['port'] for x in r['host_after']['listeners']),'Generator post census contradicts absence')
    actions=r['commands'];require(len({x['name'] for x in actions})==len(actions),'Duplicate generator action')
    for x in actions:require(sha(x['raw'])==x['raw_sha256'],'Generator raw command reply differs')
    for name,command in [('ready','echo AG2DEAGLE_TOKEN_'+r['launch_token']),('join-team','jointeam 2 1'),('give-deagle','give weapon_deagle'),('select-pistol','slot2'),('record-stop','tv_stoprecord'),('normal-quit','quit')]:
        z=[x for x in actions if x['name']==name];require(len(z)==1 and z[0]['command']==command,'Generator once-only command differs '+name)
    require(sum(x['command']=='give weapon_deagle' for x in actions)==1,'Generator give repeated')
    require(Path(r['demo']['path'])==Path(demo) and r['demo']['sha256']==demo_sha.upper()==sha(demo) and Path(q['demo']['path'])==Path(demo) and q['demo']['sha256']==demo_sha.upper(),'One-actor recorded DEM differs')
    a=q['active_control'];actor=q['recorded_actor'];ticks=a['public_ticks']
    require(type(ticks) is list and len(ticks)==3 and all(type(t) is int for t in ticks) and ticks==list(range(ticks[0],ticks[0]+3)),'Three ordinary control ticks required')
    require(actor['native_handle_namespace']=='fresh typed runtime readback required' and actor['model']=='agents/models/tm_phoenix/tm_phoenix.vmdl' and actor['model_resource_id']==14379379687539722497,'Exact expected Phoenix body required')
    require(a['designer']=='weapon_deagle' and a['subclass_id']==628863847 and a['expected_live_item_definition']==1 and a['allowed_live_item_definitions']==[1] and a['weapon_model']=='weapons/models/deagle/weapon_pist_deagle.vmdl','Exact expected current Deagle geometry required')
    require(any(Path(x['path']).resolve()==ITEM_PROOF.resolve() and x['sha256']==ITEM_PROOF_SHA for x in q['inputs']),'Current item/model proof differs');ip=json.loads(checked({'path':str(ITEM_PROOF),'sha256':ITEM_PROOF_SHA}).read_text())
    for x in ip['inputs']:checked(x)
    model=[x for x in ip['models'] if x['model']==a['weapon_model']];require(len(model)==1 and model[0]['weapon_metadata']['current_item']==1,'Current item1/model source missing')
    with checked(q['pose_csv']).open(newline='') as f:rows=[x for x in csv.DictReader(f) if int(x['tick']) in ticks]
    require([int(x['tick']) for x in rows]==ticks and all(int(x['active_weapon_handle'])==a['recorded_active_handle'] for x in rows),'Recorded Deagle active generation not continuous')
    e=q['resident_export'];receipt=json.loads(checked(e['invocation_receipt']).read_text())
    require(type(receipt['return_code']) is int and receipt['return_code']==0 and receipt['executable']==e['producer']['path'] and receipt['argv_tail']==[str(Path(demo)),e['query']['path']] and receipt['stdout_bytes']==Path(e['stdout']['path']).stat().st_size,'Resident export join differs')
    for k in ['producer','query','stdout']:checked(e[k])
    require(e['producer']['sha256']=='ABEE96D30B8B5E4555ACD2F20F5F7E3FCB28E63DB20B66190BBF2B1C0DF300BB','Unqualified exact-generation resident reader')
    entities=q['recorded_entities'];require(len(entities)==3 and {x['entity_id'] for x in entities}=={actor['index'],actor['controller_index'],a['recorded_weapon_entity']},'One-actor entity roster differs')
    handles={actor['index']:actor['recorded_pawn_handle'],actor['controller_index']:actor['recorded_controller_handle'],a['recorded_weapon_entity']:a['recorded_active_handle']}
    require(all(type(z['entity_id']) is int and 0<z['entity_id']<16384 and type(z['serial']) is int and z['serial']>=0 and (z['serial']<<14|z['entity_id'])==handles[z['entity_id']] for z in entities),'Recorded source-wire14 full generation differs')
    queries=json.loads(Path(e['query']['path']).read_text())['queries'];require(queries==[{'tick':t,**z,'field_paths':[]} for t in ticks for z in entities],'Exact generation query scope differs')
    observations=json.loads(Path(e['stdout']['path']).read_text())
    def value(t,index,label):
        z=next(x for x in entities if x['entity_id']==index);rows=[x for x in observations if x['tick']==t and x['entity_id']==index and x['field_name']==label]
        require(rows and all(x['class_id']==z['class_id'] and x['serial']==z['serial'] for x in rows) and len({(tuple(x['field_path']),x['value']) for x in rows})==1,'Recorded exact field ambiguous '+label);return rows[0]['value']
    for t in ticks:
        for index,label,expected in [(actor['index'],'CCSPlayerPawn.m_hController',actor['recorded_controller_handle']),(actor['controller_index'],'CCSPlayerController.m_hPlayerPawn',actor['recorded_pawn_handle']),(actor['index'],'CCSPlayerPawn.CCSPlayer_WeaponServices.m_hActiveWeapon',a['recorded_active_handle']),(a['recorded_weapon_entity'],'CDEagle.m_hOuter',a['recorded_active_handle']),(a['recorded_weapon_entity'],'CDEagle.m_hOwnerEntity',actor['recorded_pawn_handle']),(a['recorded_weapon_entity'],'CDEagle.m_nSubclassID',a['subclass_id'])]:require(value(t,index,label)=='U32('+str(expected)+')','One-actor field identity differs '+label)
        require(value(t,actor['controller_index'],'CCSPlayerController.m_iszPlayerName')=='String("'+actor['name']+'")','One-actor recorded name differs')
        require(value(t,actor['index'],'CCSPlayerPawn.CBodyComponentBaseAnimGraph.m_hModel')=='U64('+str(actor['model_resource_id'])+')','One-actor body model differs')
        require(value(t,a['recorded_weapon_entity'],'CDEagle.CBodyComponentBaseAnimGraph.m_hModel')=='U64('+str(a['recorded_model_resource_id'])+')','One-actor Deagle model resource differs')
    return q
