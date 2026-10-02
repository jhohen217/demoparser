"""Owned, read-only current14188 world/HUD identity census; no calls or images.

The imported historical census functions receive the qualified current Reader
and fresh current schema. Their CLI, old Reader and private binding offsets are
never used. Mutable readiness/render-list observations stay outside admission.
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

SCHEMA=HERE/'current14188-world-schema-v1.json'
SCHEMA_SHA='4BB55EDBADD211C198F00ECBEFA8DF4CD465C73F086C7DC004CE332A49D0052C'
SCHEMA_PROOF=HERE/'world-census-schema-static-v1.json'
SCHEMA_PROOF_SHA='51A4EC671E0221CE2F3357B4945A37CFA78FF58ABF0ACDAA7176CB9EA7A0ED8B'
READINESS=ROOT/'reports/build-transition-14188-20261001/body-readiness-static-v1/readiness_snapshot_14188_v2.py'
HISTORY=owned.HISTORY_HELPER
RENDER_OBJECTS=HERE/'read_body_render_objects_14188_v1.py'
RENDER_OBJECTS_SHA='DCD92EA32DC2540C55801A137EBFCD65B728774F37A36CFA247BFC70A70D278B'

def require(ok,message):
    if not ok:raise ValueError(message)
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()
def load(path,name):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m);return m
def cursor(c):return {k:v for k,v in c.items() if k!='client_frame'}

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

def acquire(reader,client,system,size,schema,target_index,expected_handle=None,observer_control_index=298):
    deadline=time.monotonic()+20
    clocks=[owned.clock(reader,client)]
    first=census.stable_identity_census(reader,system,client,size,schema,client_sha=build.CLIENT_SHA256,include_selected_binding=False)
    clocks.append(owned.clock(reader,client))
    second=census.stable_identity_census(reader,system,client,size,schema,client_sha=build.CLIENT_SHA256,include_selected_binding=False)
    clocks.append(owned.clock(reader,client))
    for snapshot in (first,second):
        for row in snapshot['world_weapons']:
            row['econ_identity']['field_provenance']='Current14188 direct PE schema records: '+SCHEMA_PROOF_SHA
        for row in snapshot['hud_models']:
            if 'owner_econ_identity' in row:row['owner_econ_identity']['field_provenance']='Current14188 direct PE schema records: '+SCHEMA_PROOF_SHA
    require(all(cursor(c)==cursor(clocks[0]) for c in clocks),'Held cursor changed during world census')
    require([c['client_frame'] for c in clocks]==sorted(c['client_frame'] for c in clocks),'Frame regressed')
    comparison=census.compare_stable_identity_snapshots(first,second)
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
    read_observer=lambda:owned.observer.read_state(reader,client,system,
        lambda i:owned.identity(reader,system,i,client,size),controls[0]['handle'],build.CLIENT_SHA256.upper())
    obs_before=read_observer();obs_after=read_observer()
    require(obs_before==obs_after,'Typed local observer changed during two passes')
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
        require(owned.pointer(reader,sc+schema['CGameSceneNode']['fields']['m_pOwner'])==p,'Actor scene owner differs')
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
    clocks.append(owned.clock(reader,client))
    require(all(cursor(c)==cursor(clocks[0]) for c in clocks),'Ancillary observation moved held cursor')
    require(time.monotonic()<deadline,'World census exceeded20seconds')
    return {'before':first,'after':second,'comparison':comparison,'target':summary,'raw_clock_bracket':clocks,
            'observer_camera':obs_after,'observer_API_control_slot':observer_control_index,'observer_target_is_census_target':obs_after['local_current_pawn']['observer'].get('target',{}).get('handle')==ident['handle'],
            'raw_components':raw,'actor_summaries':actor_summaries,'body_observations':body_observations,'render_object_observations':render_observations,
            'ancillary_excluded_from_stable_admission':True,'same_render_frame':all(c==clocks[0] for c in clocks),
            'stable_scope':'demo cursor and two-pass typed identity/presentation; no same-frame claim'}

def capture(args):
    require(type(args.observer_control_index) is int and 0<=args.observer_control_index<32768,'Bad observer control index')
    require(type(args.target_index) is int and 0<=args.target_index<32768,'Bad target index')
    require(sha(SCHEMA)==SCHEMA_SHA and sha(SCHEMA_PROOF)==SCHEMA_PROOF_SHA,'Current schema pin differs')
    schema=json.loads(SCHEMA.read_text())['classes']
    paths=[Path(__file__),Path(build.__file__),Path(owned.__file__),Path(census.__file__),
           Path(sys.modules[census.identity.__module__].__file__),SCHEMA,SCHEMA_PROOF,READINESS,HISTORY,RENDER_OBJECTS]
    pins={str(p):sha(p) for p in paths};pins.update(build.verify_inputs());owned.observer.verify_inputs()
    reader=build.Reader(args.pid)
    try:
        owner=owned.owned_process(reader,args.expected_process_start_utc_ticks,args.owner_token)
        length=W.DWORD(32768);buf=C.create_unicode_buffer(length.value);q=reader.k.QueryFullProcessImageNameW
        q.argtypes=[W.HANDLE,W.DWORD,W.LPWSTR,C.POINTER(W.DWORD)]
        require(q(reader.handle,0,buf,C.byref(length)) and Path(buf.value).resolve()==owned.EXE.resolve() and sha(owned.EXE)==owned.EXE_SHA,'Owned executable differs')
        modules=owned.loaded_modules(reader);client,cp=modules['client.dll'];engine,ep=modules['engine2.dll']
        require(cp.resolve()==(owned.GAME/'csgo/bin/win64/client.dll').resolve() and ep.resolve()==(owned.GAME/'bin/win64/engine2.dll').resolve(),'Loaded image path differs')
        _,system,_,_=reader.verified_engine2_service(engine);c,_,_=reader.verified_client_clock(client)
        join=reader.verified_client_entity_system(client,system);require(c['paused'],'World census requires pause')
        extent=owned.module_size(reader,client)
        if getattr(args,'observer_only',False):
            before=owned.clock(reader,client);desired=owned.identity(reader,system,args.target_index,client,extent)
            control=owned.identity(reader,system,args.observer_control_index,client,extent)
            require(control['rtti']['name']=='.?AVC_CSPlayerPawn@@','Observer control is not an exact pawn')
            get=lambda:owned.observer.read_state(reader,client,system,lambda i:owned.identity(reader,system,i,client,extent),control['handle'],build.CLIENT_SHA256.upper())
            a=get();b=get();after=owned.clock(reader,client)
            require(a==b and cursor(before)==cursor(after),'Observer/cursor changed across bracket')
            require(desired['rtti']['name']=='.?AVC_CSPlayerPawn@@','Desired camera target has wrong type')
            result={'observer_camera':b,'desired_target_identity':desired,'raw_clock_bracket':[before,after],'stable_scope':'cursor and typed observer; render frames may progress'}
        else:result=acquire(reader,client,system,extent,schema,args.target_index,args.expected_handle,args.observer_control_index)
        require(owned.owned_process(reader,args.expected_process_start_utc_ticks,args.owner_token)==owner and owned.loaded_modules(reader)==modules,'Owned process/module changed')
        require(reader.verified_engine2_service(engine)[1]==system and reader.verified_client_entity_system(client,system)==join,'Entity system changed')
        require(reader.module_sha256(client)[1]==build.CLIENT_SHA256 and reader.module_sha256(engine)[1]==build.ENGINE2_SHA256,'Image hash differs')
        require(all(sha(p)==h for p,h in pins.items()),'Reader source changed')
        return {'schema':'owned-world-HUD-census.14188.v3','process':{'pid':args.pid,**owner},'sources':pins,
                'entity_system_join':join,'client_module_base':hex(client),**result,'no_native_calls_or_writes':True,'no_images':True,'acceptance':False,'gpu_visibility':'unproven'}
    finally:reader.close()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--pid',type=int,required=True)
    p.add_argument('--expected-process-start-utc-ticks',type=int,required=True);p.add_argument('--owner-token',required=True)
    p.add_argument('--target-index',type=int,required=True);p.add_argument('--expected-handle',type=lambda v:int(v,0))
    p.add_argument('--observer-control-index',type=int,default=298);p.add_argument('--observer-only',action='store_true')
    p.add_argument('--output',type=Path,required=True);a=p.parse_args();require(not a.output.exists(),'Output already exists')
    result=capture(a)
    with a.output.open('x',encoding='utf-8') as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps({'path':str(a.output),'sha256':sha(a.output),'identity_stable':result.get('comparison',{}).get('verified'),'observer_only':a.observer_only}))
if __name__=='__main__':main()
