"""Owned current-build raw controller/entity clock words; no game calls or writes.

The current schema and StageA acquisition qualify addresses, not clip lookup,
animation phase, public ticks, or an interpretation of serialized wire values.
"""
from pathlib import Path
import argparse,ctypes as C,hashlib,importlib.util,json,math,struct,sys,time
from ctypes import wintypes as W
ROOT=Path(__file__).resolve().parents[2]
HERE=ROOT/'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1'
sys.path.insert(0,str(ROOT/'tools'))
import native_build_14188 as build
import read_owned_body_context_14188_v7 as owned
STAGE=Path('H:/ag2-parity/native-finalization-20260930/sequence-table-runtime-reader-stageA-v3-entity-acquisition/entity_pointer_acquisition.py')
STAGE_PROOF=STAGE.with_name('static-pointer-acquisition-proof-v1.json')
CONTRACT=STAGE.parent.parent/'sequence-table-runtime-reader-stageA-v2/reader-contract.json'
SCHEMA=HERE/'current14188-world-schema-v1.json'
PINS={STAGE:'CDE45979E8A489162CC2AE8A00DE8CA19295B6682752FC7C55F05BC63B90E259',STAGE_PROOF:'567AEDEAC2030F7E4CB36778BBDEC1FAA574F22E5CEBB1334FCF23E6FCEF7FB0',CONTRACT:'2EC8AD857715F5ECC2FBFF8176E35254E43BF5C6A2BBBD7E5B7E7CB63ADA71E3',SCHEMA:'4BB55EDBADD211C198F00ECBEFA8DF4CD465C73F086C7DC004CE332A49D0052C',Path(build.__file__):'C8574621B90B25A7FF45554BEB951A589FACE00B1CD1B2A90C4A59FEA4FB96E9',Path(owned.__file__):'DAF0DF742106A3CFD194AC501B9C9D07088EE5ED96E4C6D6EF376643EDBFBE24',ROOT/'tools/weapon_zoo/engine_pause_two_pass_14188_v2.py':'49BD823E51A9E3C93DEC435E51E194F84DC29B3533CB7B29D1F024B40FFD12B9',HERE/'read_world_failure_evidence_14188_v1.py':'3C602934AF17DF80140506A9E0AEA262D0DB1F08EF5376BE658F1C35C859F4C9'}
AWP_MODEL='weapons/models/awp/weapon_snip_awp.vmdl'
def require(ok,msg):
    if not ok:raise ValueError(msg)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def load(p,name):
    spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);sys.modules[name]=m;spec.loader.exec_module(m);return m
def verify():
    require(all(sha(p)==h for p,h in PINS.items()),'Pinned current reader or proof changed')
    schema=json.loads(SCHEMA.read_text())['classes']
    fields=schema['CBaseAnimGraphController']['fields']
    require(all(fields[k]==v for k,v in {'m_hSequence':0xb0,'m_flSeqStartTime':0xb4,'m_flSeqFixedCycle':0xb8,'m_nAnimLoopMode':0xbc,'m_flPlaybackRate':0xc0}.items()),'Controller word schema differs')
    require(schema['CBodyComponentBaseAnimGraph']['fields']['m_animationController']==0x510 and schema['C_BaseEntity']['fields']['m_CBodyComponent']==0x30,'Body schema differs')
    require(schema['C_BaseEntity']['fields']['m_flAnimTime']==0x3b4 and schema['C_BaseEntity']['fields']['m_flSimulationTime']==0x3b8,'Entity clock schema differs')
    return schema,{str(p.resolve()):h for p,h in PINS.items()}|build.verify_inputs()|{str(Path(__file__).resolve()):sha(__file__)}
verify()
stage=load(STAGE,'owned_anim_words_stagea')
pause=load(ROOT/'tools/weapon_zoo/engine_pause_two_pass_14188_v2.py','owned_anim_words_pause')
failure=load(HERE/'read_world_failure_evidence_14188_v1.py','owned_anim_words_output')

def modules(reader):
    enum=reader.psapi.EnumProcessModulesEx;enum.argtypes=[W.HANDLE,C.POINTER(W.HMODULE),W.DWORD,C.POINTER(W.DWORD),W.DWORD];enum.restype=W.BOOL
    count=256
    while True:
        bases=(W.HMODULE*count)();needed=W.DWORD();require(enum(reader.handle,bases,C.sizeof(bases),C.byref(needed),3),'Module enumeration failed')
        if needed.value<=C.sizeof(bases):break
        count=(needed.value+C.sizeof(W.HMODULE)-1)//C.sizeof(W.HMODULE);require(count<=4096,'Module enumeration bound')
    out={}
    for base in bases[:needed.value//C.sizeof(W.HMODULE)]:
        p=reader.module_path(int(base));n=p.name.lower()
        if n in ('client.dll','engine2.dll','animationsystem.dll'):
            require(n not in out,'Duplicate loaded module');out[n]=(int(base),p)
    require(set(out)=={'client.dll','engine2.dll','animationsystem.dll'},'Required module absent')
    return out

def float_word(raw):
    f=struct.unpack('<f',raw)[0]
    return {'raw_hex':raw.hex(),'u32':struct.unpack('<I',raw)[0],'f32':f if math.isfinite(f) else None,'finite':math.isfinite(f)}

def sample(reader,system,client,extent,animation_base,animation_size,record,pid,owner,receipt_sha,schema):
    ident=record['identity'];pr=record['presentation'];e=int(ident['entity'],0);h=ident['handle'];oh=pr['owner_handle']
    def fresh():
        i=owned.identity(reader,system,h&0x7fff,client,extent);o=owned.identity(reader,system,oh&0x7fff,client,extent)
        require(i['handle']==h and i['entity']==ident['entity'] and i['identity']==ident['identity'] and i['rtti']['name']=='.?AVC_WeaponAWP@@' and i['rtti']['vtable']==ident['rtti']['vtable'],'Fresh AWP full generation differs')
        require(o['handle']==oh and o['rtti']['name']=='.?AVC_CSPlayerPawn@@' and o['entity']==pr['owner']['entity'],'Fresh pawn full generation differs')
        require(owned.value(reader,e+schema['C_BaseEntity']['fields']['m_hOwnerEntity'],'I')==oh,'Fresh weapon owner differs')
        require(owned.value(reader,e+schema['C_BaseEntity']['fields']['m_nSubclassID'],'I')==2473296462,'Fresh AWP subclass differs')
        item=e+schema['C_EconEntity']['fields']['m_AttributeManager']+schema['C_AttributeContainer']['fields']['m_Item']+schema['C_EconItemView']['fields']['m_iItemDefinitionIndex']
        require(owned.value(reader,item,'H')==9,'Fresh AWP item differs')
        return i,o
    first,first_owner=fresh();body=owned.pointer(reader,e+0x30);scene=owned.pointer(reader,e+0x330)
    br=owned.rtti(reader,body,client,extent);sr=owned.rtti(reader,scene,client,extent)
    require(br['name']=='.?AVCBodyComponentBaseAnimGraph@@','Unqualified body RTTI')
    pair=owned.SCENE_TYPES.get(sr['name']);require(pair is not None and (int(sr['vtable'],0)-client,int(sr['locator'],0)-client)==pair,'Unqualified scene RTTI')
    require(scene==int(pr['scene'],0) and owned.pointer(reader,scene+schema['CGameSceneNode']['fields']['m_pOwner'])==e,'Scene owner or pointer differs')
    model=reader.string(owned.pointer(reader,scene+schema['CSkeletonInstance']['fields']['m_modelState']+schema['CModelState']['fields']['m_ModelName']))
    require(model==pr['scene_model_name']==AWP_MODEL,'Exact AWP model differs')
    binding={'capture_id':pid,'target_full_handle':hex(h),'process_id':pid,'process_creation_time':str(owner['created_utc_ticks']),'client_sha256':build.CLIENT_SHA256,'animationsystem_sha256':stage.ANIM_SHA256,'entity_ptr':e,'binding_receipt_sha256':receipt_sha,'process_birth_verified':True,'module_identity_verified':True,'body_component_kind':'CBodyComponentBaseAnimGraph','body_component_type_verified':True,'scene_node_kind':'CSkeletonInstance','scene_node_type_verified':True,'module_ranges':{'client':[client,extent],'animationsystem':[animation_base,animation_size]}}
    chain=stage.acquire(reader,binding);require(chain['stable_two_pass'] is True,'Pointer chain moved')
    controller=int(chain['before']['animation_controller_ptr'],0);raw=owned.read(reader,controller+0xb0,20);times=owned.read(reader,e+0x3b4,8)
    second,second_owner=fresh();require(first==second and first_owner==second_owner,'Identity moved across raw words')
    require(owned.pointer(reader,e+0x30)==body and owned.pointer(reader,e+0x330)==scene and owned.rtti(reader,body,client,extent)==br and owned.rtti(reader,scene,client,extent)==sr,'Typed body/scene moved')
    require(stage.acquire(reader,binding)==chain,'Model-cell chain moved around words')
    floats={'m_flSeqStartTime':float_word(raw[4:8]),'m_flSeqFixedCycle':float_word(raw[8:12]),'m_flPlaybackRate':float_word(raw[16:20]),'m_flAnimTime':float_word(times[:4]),'m_flSimulationTime':float_word(times[4:])}
    require(all(v['finite'] for v in floats.values()),'Nonfinite qualified native float')
    return {'weapon':first,'owner':first_owner,'body_rtti':br,'scene_rtti':sr,'model':model,'pointer_acquisition':chain,'controller_b0_c3_raw_hex':raw.hex(),'entity_3b4_3bb_raw_hex':times.hex(),'m_hSequence_raw_u32':struct.unpack_from('<I',raw)[0],'m_nAnimLoopMode_raw_u32':struct.unpack_from('<I',raw,12)[0],'float_words':floats}

def capture(a):
    schema,pins=verify();require(sha(a.binding_receipt)==a.binding_receipt_sha256.upper(),'World binding changed')
    receipt=json.loads(a.binding_receipt.read_text());expected=receipt['process'];require(expected['pid']==a.pid and expected['created_utc_ticks']==a.expected_process_start_utc_ticks and expected['owner_token']==a.owner_token,'World binding owner differs')
    require(receipt['schema']=='owned-world-HUD-engine-pause-census.14188.v7' and receipt['diagnostic_only'] is True and receipt['no_native_calls_or_writes'] is True and receipt['acceptance'] is False,'Current diagnostic binding required')
    records=[r for r in receipt['after']['world_weapons'] if r['identity']['index']==a.target_index];require(len(records)==1,'Exact bound weapon missing');record=records[0]
    require(record['identity']['valid'] is True and record['presentation']['owner']['valid'] is True and record['econ_identity']['item_definition_index']==9 and record['econ_identity']['subclass_id']==2473296462,'Exact AWP/econ/full-owner binding required')
    pins[str(a.binding_receipt.resolve())]=sha(a.binding_receipt);reader=build.Reader(a.pid)
    try:
        owner=owned.owned_process(reader,a.expected_process_start_utc_ticks,a.owner_token);loaded=modules(reader)
        require(owner=={k:v for k,v in expected.items() if k!='pid'},'Fresh owner command/birth differs from binding')
        length=W.DWORD(32768);buf=C.create_unicode_buffer(length.value);q=reader.k.QueryFullProcessImageNameW;q.argtypes=[W.HANDLE,W.DWORD,W.LPWSTR,C.POINTER(W.DWORD)]
        require(q(reader.handle,0,buf,C.byref(length)) and Path(buf.value).resolve()==owned.EXE.resolve() and sha(owned.EXE)==owned.EXE_SHA,'Owned executable differs')
        for n,p,h in [('client.dll',owned.GAME/'csgo/bin/win64/client.dll',build.CLIENT_SHA256),('engine2.dll',owned.GAME/'bin/win64/engine2.dll',build.ENGINE2_SHA256),('animationsystem.dll',owned.GAME/'bin/win64/animationsystem.dll',stage.ANIM_SHA256)]:
            require(loaded[n][1].resolve()==p.resolve() and reader.module_sha256(loaded[n][0])[1].lower()==h,'Loaded module path/hash differs');pins[str(p.resolve())]=h.upper()
        pins[str(owned.EXE.resolve())]=owned.EXE_SHA
        client=loaded['client.dll'][0];engine=loaded['engine2.dll'][0];anim=loaded['animationsystem.dll'][0];extent=owned.module_size(reader,client);animsize=owned.module_size(reader,anim)
        system=reader.verified_engine2_service(engine)[1];join=reader.verified_client_entity_system(client,system)
        def context():
            live_modules=modules(reader)
            now={'owner':owned.owned_process(reader,a.expected_process_start_utc_ticks,a.owner_token),'modules':{k:live_modules[k] for k in ('client.dll','engine2.dll')},'animation_module':live_modules['animationsystem.dll'],'entity_system_join':reader.verified_client_entity_system(client,reader.verified_engine2_service(engine)[1])}
            return now
        baseline={'owner':owner,'modules':{k:loaded[k] for k in ('client.dll','engine2.dll')},'animation_module':loaded['animationsystem.dll'],'entity_system_join':join}
        require(context()==baseline,'Initial fresh module/owner context differs')
        observation=pause.collect_two_pass(reader,client,engine,lambda:sample(reader,system,client,extent,anim,animsize,record,a.pid,owner,a.binding_receipt_sha256,schema),context,baseline)
        require(context()==baseline and observation['sampled_state_equal'] is True,'Owned sampled state moved')
        for n,h in [('client.dll',build.CLIENT_SHA256),('engine2.dll',build.ENGINE2_SHA256),('animationsystem.dll',stage.ANIM_SHA256)]:require(reader.module_sha256(loaded[n][0])[1].lower()==h,'Final loaded module hash differs')
        require(sha(owned.EXE)==owned.EXE_SHA and all(sha(p)==h for p,h in pins.items()),'Final source/executable hash differs')
        return {'schema':'owned-native-animation-controller-raw-words.14188.v1','source_pins':pins,'binding_receipt':{'path':str(a.binding_receipt.resolve()),'sha256':a.binding_receipt_sha256.upper()},'owner':owner,'modules':{n:{'base':hex(v[0]),'path':str(v[1])} for n,v in loaded.items()},'observation':observation,'public_tick':None,'serialized_wire_to_native_mapping':'unproven','descriptor_enumeration':None,'native_function_calls':0,'process_memory_writes':0,'images':0,'acceptance':False,'physical_acceptance':False}
    finally:reader.close()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--pid',type=int,required=True);p.add_argument('--expected-process-start-utc-ticks',type=int,required=True);p.add_argument('--owner-token',required=True);p.add_argument('--target-index',type=int,required=True);p.add_argument('--binding-receipt',type=Path,required=True);p.add_argument('--binding-receipt-sha256',required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();failure.safe_output(a.output)
    try:result=capture(a)
    except Exception as error:
        evidence={'schema':'owned-native-controller-word-failure.14188.v1','error':{'type':type(error).__name__,'message':str(error)},'acceptance':False,'measurement_unadmitted':True}
        if hasattr(error,'engine_pause_two_pass_evidence'):evidence['engine_pause_two_pass']=error.engine_pause_two_pass_evidence
        try:failure.save_failure(a.output.with_name(a.output.stem+'-failure.json'),failure.json_copy(evidence,[0]))
        except Exception as persist:print('Diagnostic retention failed: '+str(persist),file=sys.stderr)
        raise
    with a.output.open('x',encoding='utf-8') as f:json.dump(result,f,indent=2,allow_nan=False);f.write('\n')
    print(json.dumps({'output':str(a.output),'sha256':sha(a.output),'acceptance':False}))
if __name__=='__main__':main()
