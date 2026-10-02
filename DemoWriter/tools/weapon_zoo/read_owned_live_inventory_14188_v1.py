"""Read-only, exact-owner current 14188 actor/inventory snapshot.

This reader intentionally does not require a paused demo cursor. It makes two
bounded identity/inventory passes, records live clock values as diagnostics,
and rejects any change to the selected actor or owned weapon set.
"""
from __future__ import annotations
import argparse, ctypes as C, hashlib, importlib.util, json, struct, sys, time
from ctypes import wintypes as W
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'tools'))
HERE=ROOT/'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1'
WORLD=HERE/'read_owned_world_14188_v2.py'
WORLD_SHA='6F23C05BF18E1D60CA8453377613AB2B71A2D6216E713373C53AE767F4E41D84'
SCHEMA=HERE/'current14188-world-schema-v1.json'
SCHEMA_SHA='4BB55EDBADD211C198F00ECBEFA8DF4CD465C73F086C7DC004CE332A49D0052C'
PROOF=HERE/'world-census-schema-static-v1.json'
PROOF_SHA='51A4EC671E0221CE2F3357B4945A37CFA78FF58ABF0ACDAA7176CB9EA7A0ED8B'
CONTROLLER_READER=ROOT/'tools/weapon_zoo/read_owned_controller_names_14188_v1.py'
CONTROLLER_SHA='F9B1673983676CD2AF22EF05A592A040526CF2EC339F46F15E39DF6DC4386136'
EXPECTED_CLIENT='9DDF30D68B8EF66607783D418C4F74A6004CF2104572E6C630625E52C1C1202D'
EXPECTED_ENGINE='D51F38D013ADC2E97448116E0FE3BDDB31CF2340A18C353D3CE46AABA520D712'
BAD_HANDLES={0,0xfffffffe,0xffffffff}

def require(ok,msg):
    if not ok: raise ValueError(msg)
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def load(path,name):
    spec=importlib.util.spec_from_file_location(name,path); mod=importlib.util.module_from_spec(spec);sys.modules[name]=mod;spec.loader.exec_module(mod);return mod
def u32(reader,address):
    raw=reader.read(address,4);require(type(raw) is bytes and len(raw)==4,'Short uint32 read');return struct.unpack('<I',raw)[0]
def read_name(reader,address,limit=128):
    raw=bytearray()
    for i in range(limit):
        b=reader.read(address+i,1);require(type(b) is bytes and len(b)==1,'Short controller-name read')
        if b==b'\0': break
        raw.extend(b)
    else: raise ValueError('Controller name lacks bounded terminator')
    name=bytes(raw).decode('utf-8')
    require(name and not any(ord(ch)<32 or ch in '";\\\r\n' for ch in name),'Unsafe/empty controller name')
    return name,bytes(raw).hex()

def controller_map(reader,system,client,size,census,identity,schema,controller_offsets):
    """Resolve every live pawn through full reciprocal controller handles."""
    rows=[]
    for pawnrow in census['player_pawns']:
        pawn=pawnrow['pawn']; require(pawn.get('valid') is True,'Invalid pawn in census')
        handle=pawn.get('handle'); idx=pawn.get('index')
        require(type(handle) is int and handle not in BAD_HANDLES and handle&0x7fff==idx,'Invalid pawn full handle')
        pa=int(pawn['entity'],0); ch=u32(reader,pa+controller_offsets['m_hController'])
        require(ch not in BAD_HANDLES,'Pawn has no controller handle')
        ctl=identity(reader,system,ch&0x7fff,client,size)
        require(ctl.get('valid') is True and ctl.get('handle')==ch and ctl.get('rtti',{}).get('name')=='.?AVCCSPlayerController@@','Controller handle/type/serial mismatch')
        ca=int(ctl['entity'],0)
        back_pawn=u32(reader,ca+controller_offsets['m_hPawn']); back_player_pawn=u32(reader,ca+controller_offsets['m_hPlayerPawn'])
        require(back_pawn==handle and back_player_pawn==handle,'Controller reciprocity mismatch')
        name,namehex=read_name(reader,ca+controller_offsets['m_iszPlayerName'])
        localraw=reader.read(ca+controller_offsets['m_bIsLocalPlayerController'],1);require(type(localraw) is bytes and len(localraw)==1 and localraw[0] in (0,1),'Invalid local-controller flag')
        require(u32(reader,pa+controller_offsets['m_hController'])==ch and u32(reader,ca+controller_offsets['m_hPawn'])==handle and u32(reader,ca+controller_offsets['m_hPlayerPawn'])==handle,'Reciprocal identity changed during row')
        pres=pawnrow.get('presentation') or {}
        model=pres.get('scene_model_name')
        require(isinstance(model,str) and model,'Pawn model identity unavailable')
        teamoff=schema['C_BaseEntity']['fields'].get('m_iTeamNum')
        require(type(teamoff) is int and teamoff==999,'Current team schema field differs')
        teamaddr=pa+teamoff
        teamraw=reader.read(teamaddr,1);require(type(teamraw) is bytes and len(teamraw)==1,'Short team field read')
        team=teamraw[0]
        require(team in (2,3),'Unexpected player team value')
        active=pawnrow.get('active_weapon') or {}
        require(active.get('valid') is True and type(active.get('handle')) is int and active['handle'] not in BAD_HANDLES,'Invalid active weapon handle')
        weapons=[]
        for w in census['world_weapons']:
            identrow=w['identity']; pr=w.get('presentation') or {}; owner=pr.get('owner') or {}
            if owner.get('valid') is True and owner.get('handle')==handle:
                wh=identrow.get('handle'); econ=w.get('econ_identity') or {}
                require(type(wh) is int and wh not in BAD_HANDLES and wh&0x7fff==identrow.get('index'),'Invalid owned weapon full handle')
                require(owner.get('handle')==handle and pr.get('scene_owner')==identrow.get('entity'),'Weapon owner/scene-owner mismatch')
                require(type(econ.get('item_definition_index')) is int and type(econ.get('subclass_id')) is int,'Weapon econ identity unavailable')
                weapons.append({'full_handle':wh,'rtti':identrow.get('rtti',{}).get('name'),'entity':identrow.get('entity'),
                    'owner_full_handle':owner['handle'],'item_definition_index':econ['item_definition_index'],'subclass_id':econ['subclass_id']})
        require(len({w['full_handle'] for w in weapons})==len(weapons),'Duplicate owned weapon full handle')
        require(sum(w['full_handle']==active['handle'] for w in weapons)==1,'Active weapon is not exactly one owned inventory entity')
        rows.append({'name':name,'name_utf8_hex':namehex,'controller_full_handle':ch,'controller_rtti':ctl['rtti']['name'],
            'pawn_full_handle':handle,'pawn_entity':pawn['entity'],'pawn_index':idx,'pawn_rtti':pawn['rtti']['name'],
            'controller_entity':ctl['entity'],'is_local_controller':bool(localraw[0]),'team':team,'model':model,
            'active_full_handle':active['handle'],'active_rtti':active.get('rtti',{}).get('name'),'weapons':sorted(weapons,key=lambda w:w['full_handle'])})
    names=[r['name'] for r in rows];require(len(names)==len(set(names)),'Ambiguous duplicate live controller names')
    return rows

def selected_projection(rows,actor_name=None,local_controller=False):
    require((actor_name is not None) != local_controller,'Choose exactly one controller name or local-controller selector')
    matches=[r for r in rows if (r['name']==actor_name if actor_name is not None else r['is_local_controller'])]
    require(len(matches)==1,'Requested controller is absent or ambiguous')
    return matches[0]

def compare_actor_inventory(first,second,actor_name=None,local_controller=False):
    a=selected_projection(first,actor_name,local_controller);b=selected_projection(second,actor_name,local_controller)
    require(a==b,'Selected actor identity, model, team, active handle, or inventory changed between samples')
    return a

def two_inventory_samples(sample,clock,actor_name=None,local_controller=False,guard=None):
    """Run exactly two passes; changing live clocks are captured, never gated."""
    clocks=[];contexts=[];passes=[]
    for _ in range(2):
        before=guard() if guard else None
        if guard:contexts.append(before)
        clocks.append(clock());passes.append(sample());clocks.append(clock())
        after=guard() if guard else None
        if guard:
            require(before==after,'Owner/modules/entity-system context changed within inventory sample')
            contexts.append(after)
    first,second=passes
    if guard:require(all(c==contexts[0] for c in contexts),'Owner/modules/entity-system context changed between inventory samples')
    selected=compare_actor_inventory(first,second,actor_name,local_controller)
    return first,second,selected,clocks,contexts

def capture(args):
    require(sha(WORLD)==WORLD_SHA and sha(SCHEMA)==SCHEMA_SHA and sha(PROOF)==PROOF_SHA,'Pinned reader/schema changed')
    world=load(WORLD,'live_inventory_world');build=world.build;owned=world.owned
    require(sha(CONTROLLER_READER)==CONTROLLER_SHA,'Controller reader source pin changed')
    ctrl=load(CONTROLLER_READER,'live_inventory_controller');ctrl.verify_schema()
    proof=json.loads(PROOF.read_text(encoding='utf-8'))
    schema=json.loads(SCHEMA.read_text(encoding='utf-8'))['classes']
    wanted={'m_hController','m_hPawn','m_hPlayerPawn','m_iszPlayerName','m_bIsLocalPlayerController'}
    controller_offsets={field['name']:field['offset'] for cls in ('CBasePlayerController','CCSPlayerController','C_BasePlayerPawn') for field in proof['classes'][cls]['fields'] if field['name'] in wanted}
    require(controller_offsets=={'m_hPawn':1724,'m_iszPlayerName':1788,'m_bIsLocalPlayerController':1936,'m_hPlayerPawn':2348,'m_hController':5308},'Current reciprocal controller schema differs')
    controller_proof=Path(ctrl.PROOF)
    require(sha(controller_proof)==ctrl.PROOF_SHA,'Pinned controller field proof changed')
    paths=[Path(__file__),WORLD,SCHEMA,PROOF,CONTROLLER_READER,controller_proof,Path(build.__file__),Path(owned.__file__),
        Path(owned.observer.__file__),Path(owned.observer.SCHEMA),Path(owned.SCENE_PROOF),Path(world.census.__file__),
        Path(sys.modules[world.census.identity.__module__].__file__)]
    pins={str(p):sha(p) for p in paths};pins.update(build.verify_inputs());owned.observer.verify_inputs()
    reader=build.Reader(args.pid)
    try:
        owner=owned.owned_process(reader,args.expected_process_start_utc_ticks,args.owner_token)
        length=W.DWORD(32768);buf=C.create_unicode_buffer(length.value);q=reader.k.QueryFullProcessImageNameW
        q.argtypes=[W.HANDLE,W.DWORD,W.LPWSTR,C.POINTER(W.DWORD)]
        require(q(reader.handle,0,buf,C.byref(length)) and Path(buf.value).resolve()==owned.EXE.resolve() and sha(owned.EXE)==owned.EXE_SHA,'Owned executable differs')
        modules=owned.loaded_modules(reader);client,cp=modules['client.dll'];engine,ep=modules['engine2.dll']
        require(cp.resolve()==(owned.GAME/'csgo/bin/win64/client.dll').resolve() and ep.resolve()==(owned.GAME/'bin/win64/engine2.dll').resolve(),'Loaded module path differs')
        require(reader.module_sha256(client)[1].upper()==EXPECTED_CLIENT and reader.module_sha256(engine)[1].upper()==EXPECTED_ENGINE,'Current executable module hash differs')
        _,system,_,_=reader.verified_engine2_service(engine);join=reader.verified_client_entity_system(client,system);size=owned.module_size(reader,client)
        initial_context={'owner':owner,'modules':{k:(v[0],str(v[1])) for k,v in modules.items()},'client_sha256':EXPECTED_CLIENT,'engine2_sha256':EXPECTED_ENGINE,'entity_system':join,'engine_service':system}
        def check_context():
            now_owner=owned.owned_process(reader,args.expected_process_start_utc_ticks,args.owner_token)
            now_modules=owned.loaded_modules(reader)
            require(now_modules==modules,'Loaded module set changed during inventory sampling')
            require(reader.module_sha256(client)[1].upper()==EXPECTED_CLIENT and reader.module_sha256(engine)[1].upper()==EXPECTED_ENGINE,'Module hash changed during inventory sampling')
            require(reader.verified_engine2_service(engine)[1]==system,'Engine service changed during inventory sampling')
            now_join=reader.verified_client_entity_system(client,system)
            require(now_join==join,'Client entity system changed during inventory sampling')
            context={'owner':now_owner,'modules':{k:(v[0],str(v[1])) for k,v in now_modules.items()},'client_sha256':EXPECTED_CLIENT,'engine2_sha256':EXPECTED_ENGINE,'entity_system':now_join,'engine_service':system}
            require(context==initial_context,'Owner/modules/entity-system context changed')
            return context
        def take():
            raw=world.census.stable_identity_census(reader,system,client,size,schema,client_sha=build.CLIENT_SHA256,include_selected_binding=False)
            return controller_map(reader,system,client,size,raw,world.census.identity,schema,controller_offsets)
        first,second,selected,clocks,contexts=two_inventory_samples(take,lambda:owned.clock(reader,client),args.actor_name,args.local_controller,check_context)
        # Recheck identity-bearing ownership context after both passes; deliberately
        # do not require the live client clock or tick to stay equal.
        require(owned.owned_process(reader,args.expected_process_start_utc_ticks,args.owner_token)==owner and owned.loaded_modules(reader)==modules,'Process owner or module set changed')
        require(reader.module_sha256(client)[1].upper()==EXPECTED_CLIENT and reader.module_sha256(engine)[1].upper()==EXPECTED_ENGINE,'Loaded module changed')
        require(reader.verified_engine2_service(engine)[1]==system and reader.verified_client_entity_system(client,system)==join,'Entity system changed')
        require(all(sha(p)==h for p,h in pins.items()),'Reader source changed during capture')
        if args.require_sas:
            require(selected['team']==3 and selected['model'].replace('\\','/').lower()=='agents/models/ctm_sas/ctm_sas.vmdl','Selected actor is not a qualified CT/SAS pawn')
        return {'schema':'owned-live-actor-inventory.14188.v1','process':{'pid':args.pid,**owner},'sources':pins,'entity_system_join':join,
            'actor_name':selected['name'],'selector':'local_controller' if args.local_controller else 'exact_controller_name','first':first,'second':second,'selected':selected,'raw_clock_diagnostics':clocks,'stable_context_samples':contexts,
            'clock_policy':'diagnostic_only_live_ticks_may_advance','two_inventory_samples_equal':True,
            'scope':'reciprocal controller/pawn identity, team/model, owned weapon full handles/class/econ/owner, active full handle; no pose/position/frame equality',
            'native_calls_or_writes':False,'acceptance':False}
    finally:reader.close()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--pid',type=int,required=True);p.add_argument('--expected-process-start-utc-ticks',type=int,required=True);p.add_argument('--owner-token',required=True);s=p.add_mutually_exclusive_group(required=True);s.add_argument('--actor-name');s.add_argument('--local-controller',action='store_true');p.add_argument('--require-sas',action='store_true');p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    require(not a.output.exists(),'Create-new output required');result=capture(a)
    with a.output.open('x',encoding='utf-8') as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps({'output':str(a.output),'sha256':sha(a.output),'two_inventory_samples_equal':True,'native_calls_or_writes':False}))
if __name__=='__main__':main()
