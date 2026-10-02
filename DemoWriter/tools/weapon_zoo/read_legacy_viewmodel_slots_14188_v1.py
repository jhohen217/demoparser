"""Separate exact-owned read-only legacy-slot and current HUD census. No native calls."""
import argparse,ctypes as C,hashlib,importlib.util,json,struct,sys,time
from ctypes import wintypes as W
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];HERE=ROOT/'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1'
WORLD=HERE/'read_owned_world_14188_v2.py';WORLD_SHA='6F23C05BF18E1D60CA8453377613AB2B71A2D6216E713373C53AE767F4E41D84'
EVENTS=ROOT/'.scratch/final-inactive-weapon-fields-14188-cpu-v1/final-events.txt';EVENTS_SHA='49C2675CEF0E38F0B2FADBF4E1BC12872769316DE638DDD41A1C913CA6FA37E9'
EVENT_PROOF=EVENTS.with_name('report.json');EVENT_PROOF_SHA='071293D0FB3FD25869402DFBFD1165B67145BB97BF8794FEBE0F5AF1FC5D8EFC'
DEMO=ROOT/'.scratch/final-graft-cumulative-v5-root/wF2/old-demo-engine-recipes.dem';DEMO_SHA='8D2786715221E29F49DE4C7B2AD668CCA753B57EA7A71B27789CB31DAA490893'
def require(ok,message):
    if not ok:raise ValueError(message)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def load(p,name):
    s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def lifetimes(events,tick):
    selected=[e for e in events if 'ViewModel' in str(e.get('class_name',''))]
    indices=sorted({e['entity'] for e in selected});require(len(indices)<=64,'Source legacy-slot cap exceeded')
    result=[]
    for index in indices:
        history=[e for e in selected if e['entity']==index and e['tick']<=tick]
        alive=None
        for e in history:
            if e['kind']=='create':alive=e
            elif e['kind']=='delete':alive=None
        result.append({'source_index':index,'alive_at_public_tick':alive is not None,'source_generation':alive,'events_through_public_tick':history,'source_handle_namespace':'wire14, distinct from native15'})
    return result
def ancestry(reader,item,base,size):
    rt=item.get('rtti') or {};require(rt.get('object_suboffset')==0 and isinstance(rt.get('name'),str),'Primary typed RTTI required')
    ch=base+int(rt['hierarchy_rva'],0);require(base<=ch<base+size-16,'Hierarchy outside image')
    data=reader.read(ch,16);require(len(data)==16,'Short hierarchy');_,_,n,arr=struct.unpack('<IIII',data)
    require(0<n<=128 and 0<=arr<size-4*n,'Hierarchy cap/bounds')
    entries=reader.read(base+arr,4*n);require(len(entries)==4*n,'Short ancestor array');names=[]
    for desc in struct.unpack('<'+'I'*n,entries):
        require(0<=desc<size-28,'Descriptor outside image');raw=reader.read(base+desc,28);require(len(raw)==28,'Short ancestor descriptor')
        td=struct.unpack_from('<I',raw)[0];require(0<=td<size-16,'Type descriptor outside image')
        name=reader.read(base+td+16,min(256,size-td-16)).split(b'\0',1)[0].decode('ascii');names.append(name)
    require(rt['name'] in names,'Primary name absent from hierarchy');return names
def sample(reader,system,client,size,schema,slots,world,cap=64):
    matches={};identities={}
    for index in world.census.entities(reader,system):
        i=world.census.identity(reader,system,index,client,size)
        if not i.get('valid'):continue
        name=str((i.get('rtti') or {}).get('name',''));designer=str(i.get('class_name',''))
        if 'viewmodel' in (name+' '+designer).lower() or 'CS2HudModel' in name:
            matches[index]=i;require(len(matches)<=cap,'Current view/HUD model cap exceeded')
    for row in slots:identities[row['source_index']]=world.census.identity(reader,system,row['source_index'],client,size)
    selected=dict(matches);selected.update({j:i for j,i in identities.items() if i.get('valid')})
    require(len(selected)<=cap,'Combined legacy/current model cap exceeded')
    rows=[]
    for index,i in sorted(selected.items()):
        names=ancestry(reader,i,client,size)
        valid_base='.?AVC_BaseEntity@@' in names;valid_model='.?AVC_BaseModelEntity@@' in names
        row={'identity':i,'runtime_ancestry':names,'base_model_ancestry_qualified':valid_base and valid_model,'current_class_specific_match':index in matches,'serialized_legacy_slot':index in identities,
            'weapon_handle_field':{'measured':False,'reason':'Current client has no registered legacy ViewModel class or qualified legacy m_hWeapon offset; owner and owner RTTI remain separately resolved'},'bones':{'measured':False,'reason':'No qualified legacy bone-cache layout; current passive producer required'}}
        if valid_base and valid_model:
            row['presentation']=world.census.stable_presentation_audit(reader,i,system,client,size,schema)
            require(row['presentation']['scene_owner']==i['entity'],'Legacy/current proxy scene owner differs')
            row['raw_component']=world.raw_component(reader,i,schema)
        rows.append(row)
    return {'legacy_slots':[dict(r,native_identity=identities[r['source_index']],native_slot_status='empty_or_invalid' if not identities[r['source_index']].get('valid') else 'occupied_actual_RTTI_retained') for r in slots],
        'rows':rows,'current_view_HUD_count':len(matches),'cap':cap}
def capture(a):
    require(type(a.public_tick) is int and a.public_tick in (145,146,1549,1557),'Explicit diagnostic public label required')
    for p,h in [(WORLD,WORLD_SHA),(EVENTS,EVENTS_SHA),(EVENT_PROOF,EVENT_PROOF_SHA),(DEMO,DEMO_SHA)]:require(sha(p)==h,'Exact source input differs')
    world=load(WORLD,'legacy_current_world');build=world.build;owned=world.owned
    require(sha(world.SCHEMA)==world.SCHEMA_SHA and sha(world.SCHEMA_PROOF)==world.SCHEMA_PROOF_SHA,'Current schema differs')
    schema=json.loads(world.SCHEMA.read_text())['classes'];slots=lifetimes(json.loads(EVENTS.read_text()),a.public_tick)
    pins={str(p):sha(p) for p in [Path(__file__),WORLD,EVENTS,EVENT_PROOF,DEMO,world.SCHEMA,world.SCHEMA_PROOF,Path(owned.__file__),Path(world.census.__file__),Path(sys.modules[world.census.identity.__module__].__file__)]};pins.update(build.verify_inputs());owned.observer.verify_inputs()
    reader=build.Reader(a.pid)
    try:
        owner=owned.owned_process(reader,a.expected_process_start_utc_ticks,a.owner_token)
        length=W.DWORD(32768);buf=C.create_unicode_buffer(length.value);q=reader.k.QueryFullProcessImageNameW;q.argtypes=[W.HANDLE,W.DWORD,W.LPWSTR,C.POINTER(W.DWORD)]
        require(q(reader.handle,0,buf,C.byref(length)) and Path(buf.value).resolve()==owned.EXE.resolve() and sha(owned.EXE)==owned.EXE_SHA,'Owned executable differs')
        modules=owned.loaded_modules(reader);client,cp=modules['client.dll'];engine,ep=modules['engine2.dll']
        require(cp.resolve()==(owned.GAME/'csgo/bin/win64/client.dll').resolve() and ep.resolve()==(owned.GAME/'bin/win64/engine2.dll').resolve(),'Current module path differs')
        _,system,_,_=reader.verified_engine2_service(engine);clock,_,_=reader.verified_client_clock(client);require(clock['paused'],'Paused cursor required')
        join=reader.verified_client_entity_system(client,system);size=owned.module_size(reader,client);deadline=time.monotonic()+20
        clocks=[owned.clock(reader,client)];before=sample(reader,system,client,size,schema,slots,world);clocks.append(owned.clock(reader,client));after=sample(reader,system,client,size,schema,slots,world);clocks.append(owned.clock(reader,client))
        require(all(world.cursor(c)==world.cursor(clocks[0]) for c in clocks),'Native cursor moved');require(time.monotonic()<deadline,'Bounded census deadline exceeded')
        require(owned.owned_process(reader,a.expected_process_start_utc_ticks,a.owner_token)==owner and owned.loaded_modules(reader)==modules,'Owner/module changed')
        require(reader.verified_engine2_service(engine)[1]==system and reader.verified_client_entity_system(client,system)==join,'Entity system changed')
        require(reader.module_sha256(client)[1]==build.CLIENT_SHA256 and reader.module_sha256(engine)[1]==build.ENGINE2_SHA256,'Image SHA differs')
        require(all(sha(Path(p))==h for p,h in pins.items()),'Sampler source changed')
        return {'schema':'owned-legacy-viewmodel-slot-census.14188.v1','process':{'pid':a.pid,**owner},'public_tick_label':a.public_tick,'public_tick_label_scope':'Caller exact native demo_marktick bracket required; native global server clock is preserved separately','sources':pins,'before':before,'after':after,'raw_clock_bracket':clocks,'two_pass_raw_equal':before==after,'entity_system_join':join,'no_native_calls_or_writes':True,'no_images':True,'acceptance':False,'GPU_visibility':'unproven'}
    finally:reader.close()
def main():
    p=argparse.ArgumentParser();p.add_argument('--pid',type=int,required=True);p.add_argument('--expected-process-start-utc-ticks',type=int,required=True);p.add_argument('--owner-token',required=True);p.add_argument('--public-tick',type=int,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();require(not a.output.exists(),'Create-new output required');result=capture(a)
    with a.output.open('x',encoding='utf-8') as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps({'output':str(a.output),'sha256':sha(a.output),'native_call':False,'two_pass_raw_equal':result['two_pass_raw_equal']}))
if __name__=='__main__':main()
