"""Owned evaluated primary pose caches, before renderer output correction.

One exact SAS body (all 94 bones valid) and five exact owned weapon named roots.
Only RPM reads; no pose hook, engine calls, public clock inference or acceptance.
Paired comparisons must use this same cache phase on both recordings.
"""
import argparse
import json
import math
import struct
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.weapon_zoo import read_owned_generated_body_state_14188_v1 as scalar
base=scalar.base
helper=scalar.helper
owned=scalar.owned
build=scalar.build
require=scalar.require
sha=scalar.sha
ROOT=scalar.ROOT
HERE=ROOT/'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1'
CP=ROOT/'reports/build-transition-14188-20261001/two-tick-geometry-cpu-checkpoint-v1'
MANIFEST=HERE/'attachment-model-orders-14188-awp-defaultct-v1.json'
SCHEMA_NAME='owned-evaluated-pose-cache.14188.v1'
PHASE='evaluated-cache-pre-render-correction'
RENDER=Path('H:/ag2-parity/native-finalization-20260930/ag2-actual-import-v8-json-serialization-candidate/src/render_pose.rs')
LOOKAT=RENDER.with_name('lookat.rs')
PINS={Path(scalar.__file__):'2D19A5042A3E4AFA5ACC31979359E54DEFB60B75ACF64A92AC0181B62AC50EA8',
 MANIFEST:'310F26CCDEFF97880DC06310F57D58E2ADD58D1497A2C87C41ABA158CA622513',
 CP/'current14188-awp-root-operand-layout-v1.json':'330568390CAF0210A83AE6470C25C6CDE1B83D53EDD64A476203FA9FF8E17C6E',
 CP/'current14188-awp-root-static-trace-v1.json':'91CD56025798E6D095F74DDCE9F07A594C43D230B9D8373443CE1800549059D9',
 RENDER:'9E328D8C0A727327D00F57F2CA328DC3C6AEB47195FC11A6EFB441ECE6444BFB',
 LOOKAT:'736C5B46EDB67D5A21752FB701AD4527B6775A6E16A0406AEFAC7911B2A4FA4E'}
WEAPON_TYPES={9:'.?AVC_WeaponAWP@@',42:'.?AVC_Knife@@',43:'.?AVC_Flashbang@@',
 45:'.?AVC_SmokeGrenade@@',61:'.?AVC_WeaponHKP2000@@'}
WEAPON_MODELS={9:'weapons/models/awp/weapon_snip_awp.vmdl',
42:'weapons/models/knife/knife_default_ct/weapon_knife_default_ct.vmdl',
43:'weapons/models/grenade/flashbang/weapon_flashbang.vmdl',
45:'weapons/models/grenade/smokegrenade/weapon_smokegrenade.vmdl',
61:'weapons/models/usp_silencer/weapon_pist_usp_silencer.vmdl'}

def verify():
    require(all(sha(p)==h for p,h in PINS.items()),'Pinned cache layout/source changed')
    schema,pins=scalar.verify()
    pins.update({str(p.resolve()):h for p,h in PINS.items()})
    pins[str(Path(__file__).resolve())]=sha(__file__)
    models=json.loads(MANIFEST.read_text())['models']
    return schema,models,pins

def integer(value,lo,hi,label):
    require(type(value) is int and lo<=value<=hi,'Invalid typed '+label)
    return value

def contract_check(contract,models):
    require(contract.get('schema')=='evaluated-pose-cache-contract.14188.v1'
            and contract.get('phase')==PHASE and contract.get('acceptance') is False,
            'Diagnostic cache contract required')
    require(type(contract.get('pins')) is dict and bool(contract['pins']),'Provenance pins required')
    demo=contract['demo']
    require(sha(demo['path'])==demo['sha256'].upper()
            and contract['pins'].get(demo['path'],'').upper()==demo['sha256'].upper(),
            'Exact demo provenance changed')
    integer(contract['public_tick'],0,1000000,'external requested tick')
    body=contract['body']; weapons=contract['weapons']
    require(type(weapons) is list and len(weapons)==5
            and sorted(w['item_definition_index'] for w in weapons)==[9,42,43,45,61],
            'Exact five-item scope required')
    require(body['model']==base.SAS_MODEL and body['manifest_bone_count']==94,'SAS94 body required')
    require(len({r['full_handle'] for r in [body]+weapons})==6,'Duplicate full identity')
    for r in [body]+weapons:
        integer(r['entity'],1,32767,'entity')
        integer(r['serial'],0,(1<<17)-1,'serial')
        integer(r['full_handle'],1,0xfffffffd,'full handle')
        integer(r['class_id'],0,65535,'class id provenance')
        integer(r['manifest_bone_count'],1,256,'manifest count')
        require(r['full_handle']==(r['serial']<<15)|r['entity'],'Native full generation differs')
        entries=[m for m in models if m['model']==r['model']]
        require(len(entries)==1,'Exact model missing/ambiguous')
        m=entries[0]
        require(r['manifest_bone_count']==len(m['names'])==len(m['parents'])
                and r['bone_order_sha256']==m['bone_order_sha256'],'Model/order/count differs')
        if r is body:
            require(m['names'][0]=='root_motion' and m['parents'][0]==-1,'Body root order differs')
        else:
            item=r['item_definition_index']
            require(r['model']==WEAPON_MODELS[item] and r['rtti']==WEAPON_TYPES[item]
                    and r['owner_full_handle']==body['full_handle'],'Weapon model/type/owner differs')
            integer(r['subclass_id'],0,0xffffffff,'subclass')
            integer(r['required_bone_index'],0,255,'required root index')
            require(r['required_bone_name']=='weapon' and r['required_bone_index']==0
                    and m['names'][0]=='weapon' and m['parents'][0]==-1,'Named weapon root differs')
    require(contract['active_weapon_full_handle']==next(w['full_handle'] for w in weapons
            if w['item_definition_index']==42),'Exact active default knife required')
    return body,weapons

def matrix_from_raw(raw):
    require(type(raw) is bytes and len(raw)==32,'Exact native32B entry required')
    x,y,z,s,qx,qy,qz,qw=struct.unpack('<8f',raw)
    require(all(math.isfinite(v) for v in (x,y,z,s,qx,qy,qz,qw)),'Nonfinite cache entry')
    # Exact q*v*conjugate(q), as pinned lookat.rotate/render_pose.matrix.
    # No normalization or renderer root correction is performed.
    xx,yy,zz,ww=qx*qx,qy*qy,qz*qz,qw*qw
    return [s*(ww+xx-yy-zz),s*2*(qx*qy-qw*qz),s*2*(qx*qz+qw*qy),x,
            s*2*(qx*qy+qw*qz),s*(ww-xx+yy-zz),s*2*(qy*qz-qw*qx),y,
            s*2*(qx*qz-qw*qy),s*2*(qy*qz+qw*qx),s*(ww-xx-yy+zz),z]

def cache_pass(reader,scene,count,indices):
    read=base.v4.v2.read_exact; ptr=base.v4.v2.pointer
    actual=struct.unpack('<H',read(reader,scene+0x1d4,2,'cache count'))[0]
    require(actual==count,'Exact cache count differs from shipped order')
    buffer=ptr(reader,scene+0x1c0,'evaluated bone buffer')
    mask=ptr(reader,scene+0x1c8,'evaluated valid mask')
    size=((count+31)//32)*4
    bits=read(reader,mask,size,'evaluated valid mask')
    valid=int.from_bytes(bits,'little')
    raw={str(i):read(reader,buffer+32*i,32,'evaluated bone '+str(i)).hex() for i in indices}
    evidence={'scene':hex(scene),'count':actual,'buffer':hex(buffer),'valid_mask_pointer':hex(mask),
              'valid_mask_raw_hex':bits.hex(),'raw_entries':raw,'required_indices':indices,
              'all_bones_valid':all((valid>>i)&1 for i in range(count)),
              'unused_invalid_indices':[i for i in range(count) if i not in indices and not (valid>>i)&1]}
    try:
        require(all((valid>>i)&1 for i in indices),'Required evaluated bone validity bit absent')
        evidence['transforms']={i:matrix_from_raw(bytes.fromhex(h)) for i,h in raw.items()}
        require(ptr(reader,scene+0x1c0,'fresh cache buffer')==buffer
                and ptr(reader,scene+0x1c8,'fresh valid mask')==mask
                and read(reader,scene+0x1d4,2,'fresh count')==struct.pack('<H',count)
                and read(reader,mask,size,'fresh valid bits')==bits,'Cache pointer/count/mask changed')
        return evidence
    except Exception as e:
        e.evaluated_cache_evidence=evidence
        raise

def weapon_chain(reader,system,client,extent,schema,w,body):
    identity=owned.identity(reader,system,w['entity'],client,extent)
    require(identity.get('valid') is True and type(identity.get('handle')) is int
            and identity['handle']==w['full_handle'] and identity['rtti']['name']==w['rtti']
            and identity['rtti']['object_suboffset']==0,'Fresh weapon generation/type differs')
    ef=schema['C_BaseEntity']['fields'];sf=schema['CGameSceneNode']['fields'];mf=schema['CModelState']['fields']
    e=int(identity['entity'],0);ptr=base.v4.v2.pointer;read=base.v4.v2.read_exact
    require(owned.value(reader,e+ef['m_hOwnerEntity'],'I')==body['full_handle']
            and owned.value(reader,e+ef['m_nSubclassID'],'I')==w['subclass_id'],'Weapon owner/subclass differs')
    item=e+schema['C_EconEntity']['fields']['m_AttributeManager']+schema['C_AttributeContainer']['fields']['m_Item']+schema['C_EconItemView']['fields']['m_iItemDefinitionIndex']
    require(owned.value(reader,item,'H')==w['item_definition_index'],'Weapon item differs')
    component=ptr(reader,e+ef['m_CBodyComponent'],'weapon body');br=owned.rtti(reader,component,client,extent)
    require(br['name']==base.BODY_COMPONENT_RTTI and br['object_suboffset']==0,'Weapon body type differs')
    scene=ptr(reader,e+ef['m_pGameSceneNode'],'weapon scene');sr=owned.rtti(reader,scene,client,extent)
    pair=base.SCENE_TYPES.get(sr['name'])
    require(pair is not None and sr['object_suboffset']==0 and int(sr['vtable'],0)-client==pair[0]
            and int(sr['locator'],0)-client==pair[1],'Weapon primary scene type differs')
    require(ptr(reader,scene+sf['m_pOwner'],'weapon scene owner')==e,'Weapon scene backlink differs')
    parent=struct.unpack('<Q',read(reader,scene+sf['m_pParent'],8,'weapon parent'))[0]
    require(parent==int(body['scene'],0),'Weapon parent is not exact pawn primary scene')
    name=owned.pointer(reader,scene+schema['CSkeletonInstance']['fields']['m_modelState']+mf['m_ModelName'])
    require(0x10000<name<=base.v4.v2.MAX_USER_ADDRESS and reader.string(name)==w['model'],'Weapon model differs')
    return {'identity':identity,'owner_full_handle':body['full_handle'],'body':hex(component),
            'body_rtti':br,'scene':hex(scene),'scene_rtti':sr,'parent':hex(parent),
            'model':w['model'],'model_name_pointer':hex(name),'item_definition_index':w['item_definition_index'],
            'subclass_id':w['subclass_id']}

def sample(reader,system,client,extent,schema,body,weapons):
    evidence={}
    try:
        first=scalar.sample_pawn(reader,system,client,extent,schema,body)
        evidence['body_identity_before']=first
        body_cache=cache_pass(reader,int(first['scene'],0),94,list(range(94)))
        evidence['body_cache']=body_cache
        rows=[];evidence['weapons']=rows
        for w in weapons:
            before=weapon_chain(reader,system,client,extent,schema,w,first)
            row={'expected':w,'before':before};rows.append(row)
            row['cache']=cache_pass(reader,int(before['scene'],0),w['manifest_bone_count'],[w['required_bone_index']])
            row['after']=weapon_chain(reader,system,client,extent,schema,w,first)
            require(row['before']==row['after'],'Weapon typed chain changed around cache')
        second=scalar.sample_pawn(reader,system,client,extent,schema,body)
        evidence['body_identity_after']=second
        require(first==second,'Body chain/scalars changed around caches')
        ef=schema['C_BasePlayerPawn']['fields'];wf=schema['CPlayer_WeaponServices']['fields']
        e=int(first['identity']['entity'],0);services=base.v4.v2.pointer(reader,e+ef['m_pWeaponServices'],'weapon services')
        active=owned.value(reader,services+wf['m_hActiveWeapon'],'I')
        require(active==next(w['full_handle'] for w in weapons if w['item_definition_index']==42),'Active weapon differs')
        require(base.v4.v2.pointer(reader,e+ef['m_pWeaponServices'],'fresh weapon services')==services
                and owned.value(reader,services+wf['m_hActiveWeapon'],'I')==active,'Active services changed')
        return {'body':first,'body_cache':body_cache,'weapons':rows,'active_weapon_full_handle':active,
                'phase':PHASE,'renderer_output_correction_applied':False}
    except Exception as e:
        e.evaluated_pose_cache_evidence=evidence
        raise

def acquire(reader,system,client,engine,extent,schema,body,weapons,context_reader,context):
    started=time.monotonic()
    result=helper.collect_two_pass(reader,client,engine,
        lambda:sample(reader,system,client,extent,schema,body,weapons),context_reader,context)
    require(time.monotonic()-started<20,'Evaluated cache read exceeded20seconds')
    return result

def capture(a):
    schema,models,pins=verify()
    require(sha(a.contract)==a.contract_sha256.upper(),'Cache contract changed')
    contract=json.loads(a.contract.read_text());body,weapons=contract_check(contract,models)
    require(all(sha(p)==h.upper() for p,h in contract['pins'].items()),'Cache contract provenance changed')
    pins.update(contract['pins']);pins[str(a.contract.resolve())]=a.contract_sha256.upper()
    pins.update(build.verify_inputs());helper.raw.safe.safe_output(a.output)
    reader=build.Reader(a.pid)
    try:
        owner=owned.owned_process(reader,a.expected_process_start_utc_ticks,a.owner_token)
        exe=helper.raw.exact_executable(reader)
        modules=base.v4.v2.v1.modules(reader)
        admission=base.v4.v2.qualify_loaded_modules(reader,modules)
        client,engine=modules['client.dll'][0],modules['engine2.dll'][0]
        system=reader.verified_engine2_service(engine)[1]
        join=reader.verified_client_entity_system(client,system)
        extent=owned.module_size(reader,client)
        context={'owner':owner,'modules':{k:modules[k] for k in ('client.dll','engine2.dll')},
                 'animation_module':modules['animationsystem.dll'],'executable':exe,'entity_system_join':join}
        def fresh():
            now=base.v4.v2.v1.modules(reader)
            return {'owner':owned.owned_process(reader,a.expected_process_start_utc_ticks,a.owner_token),
                    'modules':{k:now[k] for k in ('client.dll','engine2.dll')},
                    'animation_module':now['animationsystem.dll'],'executable':exe,
                    'entity_system_join':reader.verified_client_entity_system(client,reader.verified_engine2_service(engine)[1])}
        result=acquire(reader,system,client,engine,extent,schema,body,weapons,fresh,context)
        require(fresh()==context and helper.raw.exact_executable(reader)==exe
                and base.v4.v2.qualify_loaded_modules(reader,modules)==admission,'Final owned modules/executable differ')
        require(all(sha(p)==h.upper() for p,h in pins.items()),'Cache source/proof changed')
        return {'schema':SCHEMA_NAME,'phase':PHASE,'process':{'pid':a.pid,**owner},'sources':pins,
                'contract_sha256':a.contract_sha256.upper(),'candidate_sha256':contract['demo']['sha256'].upper(),
                'requested_external_public_tick':contract['public_tick'],'public_tick':None,
                'modules':admission,'entity_system_join':join,'engine_pause_two_pass':result,
                'before':result['before'],'after':result['after'],'two_pass_equal':True,
                'native_function_calls':0,'process_memory_writes':0,'images':0,
                'acceptance':False,'physical_acceptance':False,'callback_phase_qualified':False,
                'matrix_conversion':'Pinned quaternion-vector conjugate formula, float64 arithmetic from raw float32 operands; no normalization or output correction'}
    finally:reader.close()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--pid',type=int,required=True);p.add_argument('--expected-process-start-utc-ticks',type=int,required=True)
    p.add_argument('--owner-token',required=True);p.add_argument('--contract',type=Path,required=True)
    p.add_argument('--contract-sha256',required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    helper.raw.safe.safe_output(a.output)
    try:r=capture(a)
    except Exception as e:
        d={'schema':'owned-evaluated-pose-cache-failure.14188.v1','measurement_unadmitted':True,
           'acceptance':False,'error':{'type':type(e).__name__,'message':str(e)}}
        for k in ('engine_pause_two_pass_evidence','evaluated_pose_cache_evidence','evaluated_cache_evidence'):
            if hasattr(e,k):d[k]=getattr(e,k)
        try:helper.raw.safe.save_failure(helper.raw.safe.safe_output(a.output),helper.copy(d))
        except Exception as failure:print('Cache failure retention failed: '+str(failure),file=sys.stderr)
        raise
    with a.output.open('x',encoding='utf-8') as f:json.dump(r,f,indent=2,allow_nan=False)
    print(json.dumps({'output':str(a.output),'sha256':sha(a.output),'acceptance':False,'images':0}))
if __name__=='__main__':main()
