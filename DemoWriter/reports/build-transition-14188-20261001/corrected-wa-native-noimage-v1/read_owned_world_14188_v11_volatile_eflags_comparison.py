"""Additive bounded-budget World7-compatible current14188 census successor.

This is an exact V7 census copy with a finite 60-second acquisition ceiling and
elapsed/budget telemetry. The bounded work remains two full identity censuses,
one observer census, raw component reads over the second snapshot, and fixed
10-actor readiness/render summaries with per-list cap 8. No retry, native call,
process write, or image capture is added. V7 remains the historical source.
"""
from __future__ import annotations
import argparse, ctypes as C, hashlib, importlib.util, json, struct, sys, time
from ctypes import wintypes as W
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(ROOT/'tools'))
import native_build_14188 as build
import read_owned_body_context_14188_v7 as owned
import probe_native_hud_14186 as census

ENGINE_PAUSE=ROOT/'tools/weapon_zoo/engine_pause_two_pass_14188_v3.py'
ENGINE_PAUSE_SHA='E7EEE88CEAA4F1B070AE788FBEFD52AE6076B6677B9971C86F68B393442A755D'
ENGINE_RAW=ROOT/'tools/weapon_zoo/read_owned_pause_client_clock_14188_v1.py'
ENGINE_RAW_SHA='7301A5E23B897C111A6493E090671013C3A637A2578C968DF8EA1D50E1E5D736'
BASE_V3=HERE/'read_owned_world_14188_v3.py'
BASE_V3_SHA='A436A039805A63E4A4857CF8153E54C5644A0C7D507F19041C04BBC41084DA91'
BASE_V4=HERE/'read_owned_world_14188_v4.py'
BASE_V4_SHA='573572F1E2C83294A97AFAB081F8E18CB45038C2BF47EDA0CC5499EBB56CEE40'
BASE_V5=HERE/'read_owned_world_14188_v5.py'
BASE_V5_SHA='40DD7C1B43F0AD721BDADD7C88295EFF23A79F1F1CB7ADA86ED7B5FE101C01D9'
sys.path.insert(0,str(HERE))
import read_weapon_holster_cache_14188_v3 as cache
import read_observer_camera_state_14188_v2 as observer
ANCESTRY=ROOT/'tools/weapon_zoo/read_legacy_viewmodel_slots_14188_v1.py'
ANCESTRY_SHA='4FB82F4E7B37A8B43026A01F80970597EDCA239411B3AA3C9F9A0DAA9DACE1F5'

SCHEMA=HERE/'current14188-world-schema-v1.json'
SCHEMA_SHA='4BB55EDBADD211C198F00ECBEFA8DF4CD465C73F086C7DC004CE332A49D0052C'
SCHEMA_PROOF=HERE/'world-census-schema-static-v1.json'
SCHEMA_PROOF_SHA='51A4EC671E0221CE2F3357B4945A37CFA78FF58ABF0ACDAA7176CB9EA7A0ED8B'
READINESS=ROOT/'reports/build-transition-14188-20261001/body-readiness-static-v1/readiness_snapshot_14188_v2.py'
HISTORY=owned.HISTORY_HELPER
RENDER_OBJECTS=HERE/'read_body_render_objects_14188_v1.py'
RENDER_OBJECTS_SHA='DCD92EA32DC2540C55801A137EBFCD65B728774F37A36CFA247BFC70A70D278B'
FAILURE_EVIDENCE=HERE/'read_world_failure_evidence_14188_v1.py'
FAILURE_EVIDENCE_SHA='3C602934AF17DF80140506A9E0AEA262D0DB1F08EF5376BE658F1C35C859F4C9'

def require(ok,message):
    if not ok:raise ValueError(message)
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()
def load(path,name):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m);return m
pause_two_pass=load(ENGINE_PAUSE,'owned_engine_pause_identity_diagnostic_v2')
failure_tools=load(FAILURE_EVIDENCE,'world_v6_failure_writer')
def cursor(c):return {k:v for k,v in c.items() if k!='client_frame'}

def validate_external_clocks(clocks):
    """Raw sampled client clocks; no phase inference or original-guard success claim."""
    import math
    require(type(clocks) is list and len(clocks)>0,'External clock observations absent')
    for c in clocks:
        require(type(c['pointer']) is int and 0<c['pointer']<=0x7fffffffffff and c['pointer']%8==0,'Invalid client clock pointer')
        require(all(type(c[k]) is int and -2147483648<=c[k]<=2147483647 for k in ('client_tick','client_frame')),'Invalid client clock integer')
        require(type(c['client_time']) is float and math.isfinite(c['client_time']) and struct.unpack('<f',struct.pack('<f',c['client_time']))[0]==c['client_time'],'Invalid finite float32 client time')
        require(struct.pack('<f',c['client_time']).hex()==c['client_time_f32_hex'],'External packed clock bits differ')
    require(all(c['pointer']==clocks[0]['pointer'] for c in clocks),'External client clock pointer changed')
    require([c['client_frame'] for c in clocks]==sorted(c['client_frame'] for c in clocks),'External client frame regressed')
    tick_equal=all(c['client_tick']==clocks[0]['client_tick'] for c in clocks)
    time_equal=all(c['client_time_f32_hex']==clocks[0]['client_time_f32_hex'] for c in clocks)
    return {'raw_samples':clocks,'client_pointer_stable':True,'strict_client_cursor_equal':tick_equal and time_equal,
        'original_client_pointer_tick_guard_would_reject':not tick_equal,
        'original_guard_source':'read_owned_world_14188_v6.py',
        'original_guard_executed':False,'external_clock_phase_qualified':False,'acceptance':False}

def raw_component(reader,item,schema):
    """Nullable per-pass bytes/list; neither a GPU result nor stable admission."""
    errors=[]
    def get(address,fmt,label):
        try:
            data=reader.read(address,struct.calcsize('<'+fmt))
            require(isinstance(data,bytes) and len(data)==struct.calcsize('<'+fmt),'Incomplete raw read')
            return struct.unpack('<'+fmt,data)[0]
        except Exception as ex:errors.append({'field':label,'error':type(ex).__name__});return None
    p=int(item['entity'],0)
    rc=get(p+schema['C_BaseEntity']['fields']['m_pRenderComponent'],'Q','component')
    out={'component':rc,'cap':8,'excluded_from_stable_admission':True,'gpu_visibility':'unproven'}
    if rc is not None and 0x10000<=rc<0x7fffffffffff:
        out.update(owner=get(rc+8,'Q','owner'),plus58=get(rc+0x58,'B','plus58'),plusa8=get(rc+0xa8,'B','plusa8'),
                   object_count=get(rc+0x38,'i','count'),object_list=get(rc+0x40,'Q','list'))
        a,b=out['plus58'],out['plusa8']
        out['combined_nonzero']=None if a is None or b is None else bool(a and b)
        out['owner_matches_entity']=None if out['owner'] is None else out['owner']==p
        n,objects=out['object_count'],out['object_list']
        out['object_pointers']=[]
        if n is not None and 0<=n<=65536 and objects is not None and 0x10000<=objects<0x7fffffffffff:
            out['object_pointers']=[get(objects+8*i,'Q',f'object[{i}]') for i in range(min(n,8))]
        out['list_truncated']=n is not None and n>8
    out['missing']=errors
    return out

def target_summary(snapshot,target_index,expected_handle=None):
    pawns=[r for r in snapshot['player_pawns'] if r['pawn']['index']==target_index]
    require(len(pawns)==1,'Target pawn missing or duplicated')
    pawn=pawns[0];ident=pawn['pawn'];active=pawn['active_weapon']
    require(type(ident.get('handle')) is int and ident['handle'] not in (0,0xfffffffe,0xffffffff) and ident['handle']&0x7fff==target_index,'Target handle/index namespace differs')
    if expected_handle is not None:require(ident['handle']==expected_handle,'Target full serial differs')
    require(ident['rtti']['name']=='.?AVC_CSPlayerPawn@@' and active.get('valid') is True,'Target or active full identity invalid')
    weapons=[r for r in snapshot['world_weapons'] if r['identity']['handle']==active['handle']]
    require(len(weapons)==1,'Active world weapon missing or duplicated')
    weapon=weapons[0];presentation=weapon['presentation']
    require(presentation['owner'].get('valid') is True and presentation['owner']['handle']==ident['handle'],'Active owner differs from exact pawn')
    require(presentation['scene_owner']==weapon['identity']['entity'],'Active model scene owner differs')
    require(bool(presentation.get('scene_model_name')),'Active child model absent')
    hud=[r for r in snapshot['hud_models'] if 'CS2HudModelWeapon' in r['rtti'] and (r['presentation']['owner'] or {}).get('handle')==active['handle']]
    inactive=[r for r in snapshot['world_weapons'] if r['identity']['handle']!=active['handle'] and (r['presentation']['owner'] or {}).get('handle')==ident['handle']]
    return {'pawn_full_handle':ident['handle'],'active':weapon,'HUD_weapon_proxies_for_exact_active':hud,
            'HUD_match_measured':bool(hud),'inactive_same_owner':inactive,
            'detached_inactive_same_owner':[r for r in inactive if not r['presentation'].get('scene_parent') or r['presentation'].get('scene_parent')=='0x0'],
            'multiple_active_weapons_claim':False,'inactive_visibility':'raw structural state only; holsters may legitimately render'}

def acquire(reader,client,engine,system,size,schema,target_index,expected_handle=None,observer_control_index=298,
            context_reader=None,expected_context=None,initial_verified_client_clock=None):
    acquire_started=time.monotonic()
    acquire_budget_seconds=60
    deadline=acquire_started+acquire_budget_seconds
    require(context_reader is not None and expected_context is not None,'Fresh owned context required for engine pause brackets')
    collected=pause_two_pass.collect_two_pass(reader,client,engine,
        lambda:census.stable_identity_census(reader,system,client,size,schema,client_sha=build.CLIENT_SHA256,include_selected_binding=False),
        context_reader,expected_context)
    first,second=collected['before'],collected['after']
    require(pause_two_pass.equal_modulo_volatile_eflags(first,second) and collected['two_pass_equal'] is True and collected['sampled_state_equal'] is True,
            'Exact two-pass full world census differs')
    clocks=[c for row in collected['observations'] for c in (row['client_before'],row['client_after'])]
    require(type(initial_verified_client_clock) is dict and type(initial_verified_client_clock.get('paused')) is bool,
            'Initial verified client pause diagnostic absent')
    for snapshot in (first,second):
        for row in snapshot['world_weapons']:
            row['econ_identity']['field_provenance']='Current14188 direct PE schema records: '+SCHEMA_PROOF_SHA
        for row in snapshot['hud_models']:
            if 'owner_econ_identity' in row:row['owner_econ_identity']['field_provenance']='Current14188 direct PE schema records: '+SCHEMA_PROOF_SHA
    require(all(c['pointer']==clocks[0]['pointer'] for c in clocks),
            'Client pointer changed across engine brackets')
    require([c['client_frame'] for c in clocks]==sorted(c['client_frame'] for c in clocks),'Frame regressed')
    # Same volatile-eflags rule as the two-pass equality (engine_pause_two_pass_14188_v3): compare masked copies,
    # keep the raw snapshots untouched, and record every raw difference.
    comparison=census.compare_stable_identity_snapshots(pause_two_pass._eflags_masked(first),pause_two_pass._eflags_masked(second))
    comparison['volatile_eflags_mask']=pause_two_pass.VOLATILE_EFLAGS_MASK
    comparison['volatile_eflags_differences']=pause_two_pass.eflags_differences(first,second)
    summary=target_summary(second,target_index,expected_handle)
    actor_summaries=[]
    for index in (95,143,152,177,211,213,298,302,326,381):
        try:actor_summaries.append({'source_pawn':index,'qualified':True,'summary':target_summary(second,index)})
        except ValueError as ex:actor_summaries.append({'source_pawn':index,'qualified':False,'failure':str(ex)})
    # The frozen observer API admits slot298, but resolves its actual local
    # observer target independently. This is used as a camera observation,
    # never mislabeled as a target-index143 body admission.
    controls=[r['pawn'] for r in second['player_pawns'] if r['pawn']['index']==observer_control_index]
    require(len(controls)==1 and controls[0]['rtti']['name']=='.?AVC_CSPlayerPawn@@','Caller-pinned observer control pawn unavailable')
    observer.verify_inputs()
    read_observer=lambda:observer.read_state(reader,client,system,
        lambda i:owned.identity(reader,system,i,client,size),controls[0]['handle'],build.CLIENT_SHA256.upper())
    observer_collected=pause_two_pass.collect_two_pass(reader,client,engine,read_observer,context_reader,expected_context)
    obs_before,obs_after=observer_collected['before'],observer_collected['after']
    require(obs_before==obs_after and observer_collected['sampled_state_equal'] is True and
            observer_collected['engine_pause_qualified'] is True,
            'Typed local observer differs across exact engine-pause brackets')
    # Preserve failed two-pass reports instead of silently retrying or discarding.
    raw=[]
    for group,key in [('player_pawns','pawn'),('world_weapons','identity'),('hud_models','hud')]:
        for row in second[group]:raw.append({'identity':row[key],'raw':raw_component(reader,row[key],schema)})
    ident=next(r['pawn'] for r in second['player_pawns'] if r['pawn']['index']==target_index)
    pawn=int(ident['entity'],0);scene=owned.pointer(reader,pawn+schema['C_BaseEntity']['fields']['m_pGameSceneNode'])
    require(owned.pointer(reader,scene+schema['CGameSceneNode']['fields']['m_pOwner'])==pawn,'Target scene owner differs')
    diagnostic=load(READINESS,'wa_current_readiness');hist=load(HISTORY,'wa_current_history')
    body_observations=[];render_observations=[]
    require(sha(RENDER_OBJECTS)==RENDER_OBJECTS_SHA,'Supplemental render reader changed')
    render=load(RENDER_OBJECTS,'wa_current_render_objects')
    for row in second['player_pawns']:
        i=row['pawn']
        if i['index'] not in (95,143,152,177,211,213,298,302,326,381):continue
        p=int(i['entity'],0);sc=owned.pointer(reader,p+schema['C_BaseEntity']['fields']['m_pGameSceneNode'])
        scene_owner=owned.pointer(reader,sc+schema['CGameSceneNode']['fields']['m_pOwner'])
        require(scene_owner==p,f'Actor scene owner differs: pawn={p:#x} scene={sc:#x} owner={scene_owner:#x}')
        rd=diagnostic.snapshot(reader,pawn=p,identity=int(i['identity'],0),scene=sc,
            client_base=client,client_size=size,admitted_client_sha256=build.CLIENT_SHA256,expected_handle=i['handle'],entry_cap=8)
        hi={'measured':False,'limit':'Frozen history decoder admits exact control handle31883562 only; readiness remains separately observed.'}
        if i['handle']==31883562:
            hi=hist.snapshot(reader,pawn=p,identity=int(i['identity'],0),client_base=client,client_size=size,
                admitted_client_sha256=build.CLIENT_SHA256,readiness_bank0_variables=rd['interpolation_banks'][0]['variables']['entries'],expected_handle=i['handle'])
        body_observations.append({'source_pawn':i['index'],'full_handle':i['handle'],'readiness':rd,'phase0_history':hi})
        # Ancillary flags are observations, not stable identity/body admission.
        try:
            observation=render.snapshot(reader,i,client,build.CLIENT_SHA256,lambda j:census.identity(reader,system,j,client,size),lambda:owned.clock(reader,client),cap=8)
            render_observations.append({'source_pawn':i['index'],'qualified':True,'observation':observation})
        except Exception as ex:
            render_observations.append({'source_pawn':i['index'],'qualified':False,'identity':i,'error':{'type':type(ex).__name__,'message':str(ex)}})
    clocks.append(pause_two_pass.raw.clock(reader,client))
    external_clock_diagnostic=validate_external_clocks(clocks)
    require(all(c['pointer']==clocks[0]['pointer'] for c in clocks),
            'Ancillary observation moved client pointer')
    acquire_elapsed_seconds=time.monotonic()-acquire_started
    require(acquire_elapsed_seconds<acquire_budget_seconds,'World census exceeded60seconds')
    return {'before':first,'after':second,'comparison':comparison,'target':summary,
            'acquire_elapsed_seconds':acquire_elapsed_seconds,
            'acquire_budget_seconds':acquire_budget_seconds,
            'raw_clock_bracket':clocks,
            'engine_pause_two_pass':collected,'observer_engine_pause_two_pass':observer_collected,
            'external_clock_guard_observation':external_clock_diagnostic,'diagnostic_only':True,'external_clock_phase_qualified':False,
            'initial_verified_client_clock':initial_verified_client_clock,
            'observer_camera':obs_after,'observer_API_control_slot':observer_control_index,'observer_target_is_census_target':obs_after['local_current_pawn']['observer'].get('target',{}).get('handle')==ident['handle'],
            'raw_components':raw,'actor_summaries':actor_summaries,'body_observations':body_observations,'render_object_observations':render_observations,
            'ancillary_excluded_from_stable_admission':True,'same_render_frame':all(c==clocks[0] for c in clocks),
            'stable_scope':'engine pause and two-pass typed identity/presentation; raw external ticks/times are diagnostic; no same-frame claim'}

def observe_holster_cache(reader,client,engine,system,extent,schema,result,read_context,expected_context):
    """Run cache-v2 against fresh typed weapon context and shared world brackets."""
    normalized_base_context=pause_two_pass.copy(expected_context)
    world_cursor=result['raw_clock_bracket'][0]
    ancestry=load(ANCESTRY,'owned_world_v6_ancestry')
    weapons=[result['target']['active'],*result['target']['inactive_same_owner']]
    require(1<=len(weapons)<=16,'Owned cache weapon cap')
    identify=lambda i:census.identity(reader,system,i,client,extent)
    cache_rows=[]
    for row in weapons:
        item=row['identity'];names=ancestry.ancestry(reader,item,client,extent)
        def fresh_cache_context():
            details={'world_row':row,'expected_weapon_identity':item}
            try:
                base_context=read_context();details['fresh_base_context']=base_context
                fresh_identity=identify(item['index']);details['fresh_weapon_identity']=fresh_identity
                require(fresh_identity==item,'Fresh holster weapon identity differs from world row')
                fresh_audit=census.stable_world_weapon_audit(reader,fresh_identity,item['rtti']['name'],
                    system,client,extent,schema,client_sha=build.CLIENT_SHA256,include_selected_binding=False)
                details['fresh_weapon_audit']=fresh_audit
                fresh_presentation=fresh_audit['presentation']
                expected_owner=row['presentation'].get('owner') or {}
                require(fresh_presentation.get('owner')==expected_owner,'Fresh holster owner differs from world row')
                require(fresh_presentation.get('scene_owner')==row['presentation'].get('scene_owner'),
                    'Fresh holster scene owner differs from world row')
                require(fresh_presentation.get('scene_parent')==row['presentation'].get('scene_parent'),
                    'Fresh holster scene-parent pointer differs from world row')
                typed_parent={k:fresh_presentation.get(k) for k in ('scene_parent_handle','scene_parent_name_raw_u32',
                    'scene_parent_first_word_legacy_u32','scene_parent_read_contract')}
                require(typed_parent=={k:row['presentation'].get(k) for k in typed_parent},
                    'Fresh typed scene-parent context differs from world row')
                details['fresh_typed_parent_context']=typed_parent
                return {**base_context,'weapon_context':{'identity':fresh_identity,
                    'owner':fresh_presentation.get('owner'),'owner_handle_raw':fresh_presentation.get('owner_handle'),
                    'scene_owner':fresh_presentation.get('scene_owner'),'scene_parent':fresh_presentation.get('scene_parent'),
                    'typed_scene_parent':typed_parent}}
            except Exception as error:
                error.holster_cache_raw_evidence={'fresh_context_failure':details,
                    'enclosing_world_engine_pause_two_pass':result.get('engine_pause_two_pass'),
                    'acceptance':False,'measurement_unadmitted':True}
                raise
        expected_weapon_context=fresh_cache_context()
        cache_observation=cache.snapshot(reader,item,identify,fresh_cache_context,expected_weapon_context,
            client_base=client,engine2_base=engine,admitted_client_sha256=build.CLIENT_SHA256.upper(),
            ancestry_names=names)
        try:
            engine_reference=[x['engine'] for x in result['engine_pause_two_pass']['observations']]
            engine_reference.extend(x['engine'] for x in result['observer_engine_pause_two_pass']['observations'])
            engine_reference.extend(x['engine'] for x in cache_observation['engine_pause_two_pass']['observations'])
            require(all(state==engine_reference[0] for state in engine_reference),
                'World, observer, and holster-cache engine pause brackets differ')
            cache_clocks=[clock for observation in cache_observation['engine_pause_two_pass']['observations']
                for clock in (observation['client_before'],observation['client_after'])]
            require(all(clock['pointer']==world_cursor['pointer']
                        for clock in cache_clocks),'Holster cache pointer differs from enclosing world census')
            for sample in (cache_observation['before'],cache_observation['after']):
                for context in (sample['context_before'],sample['context_after']):
                    base_context={k:v for k,v in context.items() if k!='weapon_context'}
                    require(base_context==normalized_base_context,
                        'Holster cache owner/module/entity-system context differs from enclosing world census')
        except Exception as error:
            error.holster_cache_raw_evidence={'cache_observation':cache_observation,
                'enclosing_world_engine_pause_two_pass':result.get('engine_pause_two_pass'),
                'enclosing_observer_engine_pause_two_pass':result.get('observer_engine_pause_two_pass'),
                'acceptance':False,'measurement_unadmitted':True}
            raise
        cache_rows.append({'handle':item['handle'],'active':item['handle']==result['target']['active']['identity']['handle'],
            'model':row['presentation']['scene_model_name'],'cache_two_pass':cache_observation,
            **cache.compare(cache_observation['before'],cache_observation['after'])})
    return {'holster_cache_observations':cache_rows,
        'holster_cache_scope':'Selected actor owned weapons; mutable cache observations are separately reported and excluded from stable census comparison'}

def write_failure_sidecar(output,error):
    failure_path=failure_tools.safe_output(Path(output))
    evidence={'schema':'owned-world-HUD-engine-pause-census.14188.v7.failure',
        'original_output':str(output),'error':{'type':type(error).__name__,'message':str(error)},
        'acceptance':False,'measurement_unadmitted':True}
    for key in ('holster_cache_raw_evidence','engine_pause_two_pass_evidence'):
        if hasattr(error,key):evidence[key]=getattr(error,key)
    try:
        copied=failure_tools.json_copy(evidence,[0])
        failure_tools.save_failure(failure_path,copied)
    except Exception as persist_error:
        try:error.failure_evidence_persist_error={'type':type(persist_error).__name__,'message':str(persist_error)}
        except Exception:pass
        print('Failure-evidence retention error: '+type(persist_error).__name__+': '+str(persist_error),file=sys.stderr)
    return failure_path

def capture(args):
    require(type(args.observer_control_index) is int and 0<=args.observer_control_index<32768,'Bad observer control index')
    require(type(args.target_index) is int and 0<=args.target_index<32768,'Bad target index')
    require(sha(SCHEMA)==SCHEMA_SHA and sha(SCHEMA_PROOF)==SCHEMA_PROOF_SHA,'Current schema pin differs')
    schema=json.loads(SCHEMA.read_text())['classes']
    require(sha(BASE_V3)==BASE_V3_SHA and sha(BASE_V4)==BASE_V4_SHA and sha(BASE_V5)==BASE_V5_SHA,'Frozen V3/V4/V5 reader ancestry changed')
    require(sha(ENGINE_PAUSE)==ENGINE_PAUSE_SHA and sha(ENGINE_RAW)==ENGINE_RAW_SHA,'Qualified engine pause reader changed')
    cache.verify();observer.verify_inputs()
    require(sha(ANCESTRY)==ANCESTRY_SHA,'Qualified ancestry reader changed')
    paths=[Path(__file__),Path(build.__file__),Path(owned.__file__),Path(census.__file__),
           Path(sys.modules[census.identity.__module__].__file__),SCHEMA,SCHEMA_PROOF,READINESS,HISTORY,RENDER_OBJECTS,
           ENGINE_PAUSE,ENGINE_RAW,Path(pause_two_pass.raw.__file__),Path(observer.__file__),Path(observer.old.__file__),
           Path(cache.__file__),ANCESTRY,BASE_V3,BASE_V4,BASE_V5,FAILURE_EVIDENCE,owned.EXE]
    pins={str(p):sha(p) for p in paths}
    require(pins[str(owned.EXE)]==owned.EXE_SHA,'Installed executable hash differs')
    require(sha(FAILURE_EVIDENCE)==FAILURE_EVIDENCE_SHA,'Failure evidence writer changed')
    pins.update(build.verify_inputs());pins.update(pause_two_pass.verify());pins.update(cache.verify())
    reader=build.Reader(args.pid)
    try:
        owner=owned.owned_process(reader,args.expected_process_start_utc_ticks,args.owner_token)
        length=W.DWORD(32768);buf=C.create_unicode_buffer(length.value);q=reader.k.QueryFullProcessImageNameW
        q.argtypes=[W.HANDLE,W.DWORD,W.LPWSTR,C.POINTER(W.DWORD)]
        require(q(reader.handle,0,buf,C.byref(length)) and Path(buf.value).resolve()==owned.EXE.resolve() and sha(owned.EXE)==owned.EXE_SHA,'Owned executable differs')
        modules=owned.loaded_modules(reader);client,cp=modules['client.dll'];engine,ep=modules['engine2.dll']
        require(cp.resolve()==(owned.GAME/'csgo/bin/win64/client.dll').resolve() and ep.resolve()==(owned.GAME/'bin/win64/engine2.dll').resolve(),'Loaded image path differs')
        _,system,_,_=reader.verified_engine2_service(engine);c,_,_=reader.verified_client_clock(client)
        require(type(c.get('paused')) is bool,'Initial verified client pause diagnostic missing')
        join=reader.verified_client_entity_system(client,system)
        extent=owned.module_size(reader,client)
        expected_context={'owner':owner,'modules':modules,
            'executable':{'path':str(owned.EXE.resolve()),'sha256':owned.EXE_SHA},'entity_system_join':join}
        def read_context():
            now_owner=owned.owned_process(reader,args.expected_process_start_utc_ticks,args.owner_token)
            now_modules=owned.loaded_modules(reader)
            now_engine=reader.verified_engine2_service(now_modules['engine2.dll'][0])[1]
            now_join=reader.verified_client_entity_system(now_modules['client.dll'][0],now_engine)
            require(now_engine==system and now_join==join,'Current entity-system context changed')
            return {'owner':now_owner,'modules':now_modules,
                'executable':{'path':str(owned.EXE.resolve()),'sha256':owned.EXE_SHA},'entity_system_join':now_join}
        if getattr(args,'observer_only',False):
            desired=owned.identity(reader,system,args.target_index,client,extent)
            control=owned.identity(reader,system,args.observer_control_index,client,extent)
            require(control['rtti']['name']=='.?AVC_CSPlayerPawn@@','Observer control is not an exact pawn')
            get=lambda:observer.read_state(reader,client,system,lambda i:owned.identity(reader,system,i,client,extent),control['handle'],build.CLIENT_SHA256.upper())
            observer_pass=pause_two_pass.collect_two_pass(reader,client,engine,get,read_context,expected_context)
            a,b=observer_pass['before'],observer_pass['after']
            require(a==b and observer_pass['engine_pause_qualified'] is True and observer_pass['sampled_state_equal'] is True,
                    'Observer differs across exact engine-pause brackets')
            require(desired['rtti']['name']=='.?AVC_CSPlayerPawn@@','Desired camera target has wrong type')
            result={'observer_camera':b,'desired_target_identity':desired,'observer_engine_pause_two_pass':observer_pass,
                'initial_verified_client_clock':c,
                'raw_clock_bracket':[c for row in observer_pass['observations'] for c in (row['client_before'],row['client_after'])],
                'stable_scope':'qualified engine pause, exact typed observer two-pass equality, pointer stable; raw external tick/time/frame retained'}
        else:
            result=acquire(reader,client,engine,system,extent,schema,args.target_index,args.expected_handle,
                           args.observer_control_index,read_context,expected_context,c)
            result.update(observe_holster_cache(reader,client,engine,system,extent,schema,result,read_context,expected_context))
        require(owned.owned_process(reader,args.expected_process_start_utc_ticks,args.owner_token)==owner and owned.loaded_modules(reader)==modules,'Owned process/module changed')
        require(reader.verified_engine2_service(engine)[1]==system and reader.verified_client_entity_system(client,system)==join,'Entity system changed')
        require(reader.module_sha256(client)[1]==build.CLIENT_SHA256 and reader.module_sha256(engine)[1]==build.ENGINE2_SHA256,'Image hash differs')
        require(all(sha(p)==h for p,h in pins.items()),'Reader source changed')
        return {'schema':'owned-world-HUD-engine-pause-census.14188.v7','process':{'pid':args.pid,**owner},'sources':pins,
                'entity_system_join':join,'client_module_base':hex(client),**result,'no_native_calls_or_writes':True,'no_images':True,'diagnostic_only':True,'external_clock_phase_qualified':False,'acceptance':False,'gpu_visibility':'unproven'}
    finally:reader.close()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--pid',type=int,required=True)
    p.add_argument('--expected-process-start-utc-ticks',type=int,required=True);p.add_argument('--owner-token',required=True)
    p.add_argument('--target-index',type=int,required=True);p.add_argument('--expected-handle',type=lambda v:int(v,0))
    p.add_argument('--observer-control-index',type=int,default=298);p.add_argument('--observer-only',action='store_true')
    p.add_argument('--output',type=Path,required=True);a=p.parse_args();failure_tools.safe_output(a.output)
    try:
        result=capture(a)
    except Exception as error:
        try:write_failure_sidecar(a.output,error)
        except Exception as persist_error:
            print('Failure-evidence retention error: '+type(persist_error).__name__+': '+str(persist_error),file=sys.stderr)
        raise
    with a.output.open('x',encoding='utf-8') as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps({'path':str(a.output),'sha256':sha(a.output),'identity_stable':result.get('comparison',{}).get('verified'),'observer_only':a.observer_only}))
if __name__=='__main__':main()
