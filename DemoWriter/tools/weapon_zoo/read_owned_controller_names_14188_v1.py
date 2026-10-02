"""Exact-owned read-only reciprocal pawn/controller names. No console or native calls."""
import argparse,ctypes as C,hashlib,importlib.util,json,struct,sys,time
from ctypes import wintypes as W
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'tools'))
HERE=ROOT/'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1'
WORLD=HERE/'read_owned_world_14188_v2.py'
WORLD_SHA='6F23C05BF18E1D60CA8453377613AB2B71A2D6216E713373C53AE767F4E41D84'
PROOF=ROOT/'reports/build-transition-14188-20261001/reader-static-anchors-v1.json'
PROOF_SHA='F4F9E65EBDEC45FDF7A0E17F43688A78E6C322E5C71F48FCE96468E6F2729B6C'
ROSTER=[95,143,152,177,211,213,298,302,326,381]

def require(ok,message):
    if not ok:raise ValueError(message)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def load(p,name):
    s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
def verify_schema():
    require(sha(PROOF)==PROOF_SHA,'Current schema anchor changed')
    p=json.loads(PROOF.read_text());require(p['client_sha256']=='9DDF30D68B8EF66607783D418C4F74A6004CF2104572E6C630625E52C1C1202D','Wrong client proof')
    for cls,fields in {'C_BasePlayerPawn':{'m_hController':0x14bc},'CBasePlayerController':{'m_hPawn':0x6bc,'m_iszPlayerName':0x6fc},'CCSPlayerController':{'m_hPlayerPawn':0x92c}}.items():
        actual={f['name']:f['offset'] for f in p['classes'][cls]['fields']}
        require(all(actual.get(n)==v for n,v in fields.items()),'Controller field not current-qualified')
def sample(reader,system,client,size,identity,indices):
    require(type(indices) is list and 1<=len(indices)<=10 and len(set(indices))==len(indices) and all(type(i) is int and 0<i<32768 for i in indices),'Bounded exact pawn indices required')
    def val(a):
        b=reader.read(a,4);require(type(b) is bytes and len(b)==4,'Short handle read');return struct.unpack('<I',b)[0]
    rows=[]
    for index in indices:
        pawn=identity(reader,system,index,client,size);require(pawn.get('valid') is True and pawn['rtti']['name']=='.?AVC_CSPlayerPawn@@','Pawn class/identity differs')
        ph=pawn['handle'];require(type(ph) is int and ph not in (0,0xfffffffe,0xffffffff) and ph&0x7fff==index,'Invalid pawn full handle')
        pe=int(pawn['entity'],0);ch=val(pe+0x14bc);require(ch not in (0,0xfffffffe,0xffffffff),'Pawn controller missing')
        controller=identity(reader,system,ch&0x7fff,client,size);require(controller.get('valid') is True and controller['handle']==ch and controller['rtti']['name']=='.?AVCCSPlayerController@@','Controller serial/type differs')
        ce=int(controller['entity'],0);back={'m_hPawn':val(ce+0x6bc),'m_hPlayerPawn':val(ce+0x92c)}
        require(back['m_hPlayerPawn']==ph and back['m_hPawn']==ph,'Controller reciprocal pawn differs')
        # Bounded observed inline UTF-8 bytes, not a guessed pointer/array ABI.
        raw=bytearray()
        for j in range(128):
            b=reader.read(ce+0x6fc+j,1);require(type(b) is bytes and len(b)==1,'Short name byte')
            if b==b'\0':break
            raw.extend(b)
        else:raise ValueError('Controller name lacks bounded terminator')
        name=bytes(raw).decode('utf-8');require(name and not any(ord(c)<32 or c in '";\\\r\n' for c in name),'Unsafe/empty exact name')
        require(val(pe+0x14bc)==ch and val(ce+0x92c)==ph and val(ce+0x6bc)==ph,'Reciprocal handles changed within row')
        rows.append({'pawn':pawn,'controller':controller,'reciprocal_pawn_handles':back,'name':name,'name_utf8_hex':bytes(raw).hex(),'spec_player_argument':'"'+name+'"','command_dispatched':False})
    require(len({r['name'] for r in rows})==len(rows),'Duplicate exact names prevent unambiguous selection')
    return rows
def capture(a):
    require(sha(WORLD)==WORLD_SHA,'Frozen world reader changed');verify_schema()
    world=load(WORLD,'controller_current_world');build=world.build;owned=world.owned
    pins={str(p):sha(p) for p in [Path(__file__),WORLD,PROOF,Path(owned.__file__),Path(world.census.__file__),Path(sys.modules[world.census.identity.__module__].__file__)]};pins.update(build.verify_inputs());owned.observer.verify_inputs()
    reader=build.Reader(a.pid)
    try:
        owner=owned.owned_process(reader,a.expected_process_start_utc_ticks,a.owner_token)
        length=W.DWORD(32768);buf=C.create_unicode_buffer(length.value);q=reader.k.QueryFullProcessImageNameW;q.argtypes=[W.HANDLE,W.DWORD,W.LPWSTR,C.POINTER(W.DWORD)]
        require(q(reader.handle,0,buf,C.byref(length)) and Path(buf.value).resolve()==owned.EXE.resolve() and sha(owned.EXE)==owned.EXE_SHA,'Owned executable differs')
        modules=owned.loaded_modules(reader);client,cp=modules['client.dll'];engine,ep=modules['engine2.dll']
        require(cp.resolve()==(owned.GAME/'csgo/bin/win64/client.dll').resolve() and ep.resolve()==(owned.GAME/'bin/win64/engine2.dll').resolve(),'Loaded path differs')
        _,system,_,_=reader.verified_engine2_service(engine);clock,_,_=reader.verified_client_clock(client);require(clock['paused'],'Held cursor required')
        join=reader.verified_client_entity_system(client,system);size=owned.module_size(reader,client);deadline=time.monotonic()+20
        clocks=[owned.clock(reader,client)];before=sample(reader,system,client,size,world.census.identity,a.indices);clocks.append(owned.clock(reader,client));after=sample(reader,system,client,size,world.census.identity,a.indices);clocks.append(owned.clock(reader,client))
        require(before==after and all(world.cursor(c)==world.cursor(clocks[0]) for c in clocks),'Reciprocal names/identities/cursor changed');require(time.monotonic()<deadline,'Controller census deadline')
        require(owned.owned_process(reader,a.expected_process_start_utc_ticks,a.owner_token)==owner and owned.loaded_modules(reader)==modules,'Owner/modules changed')
        require(reader.verified_engine2_service(engine)[1]==system and reader.verified_client_entity_system(client,system)==join,'Entity system changed')
        require(reader.module_sha256(client)[1]==build.CLIENT_SHA256 and reader.module_sha256(engine)[1]==build.ENGINE2_SHA256,'Image hash differs');require(all(sha(p)==h for p,h in pins.items()),'Source changed')
        return {'schema':'owned-reciprocal-controller-name-census.14188.v1','process':{'pid':a.pid,**owner},'sources':pins,'before':before,'after':after,'raw_clock_bracket':clocks,'entity_system_join':join,'two_pass_equal':True,'public_tick_scope':'caller fresh demo_marktick bracket required','native_calls_or_writes':False,'acceptance':False}
    finally:reader.close()
def main():
    p=argparse.ArgumentParser();p.add_argument('--pid',type=int,required=True);p.add_argument('--expected-process-start-utc-ticks',type=int,required=True);p.add_argument('--owner-token',required=True);p.add_argument('--indices',type=lambda s:[int(x) for x in s.split(',')],default=ROSTER);p.add_argument('--output',type=Path,required=True);a=p.parse_args();require(not a.output.exists(),'Create-new output required');r=capture(a)
    with a.output.open('x',encoding='utf-8') as f:json.dump(r,f,indent=2);f.write('\n')
    print(json.dumps({'output':str(a.output),'sha256':sha(a.output),'native_calls_or_writes':False}))
if __name__=='__main__':main()
