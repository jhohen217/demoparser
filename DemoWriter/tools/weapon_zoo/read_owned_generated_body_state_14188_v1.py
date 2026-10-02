"""Batch-ten owned pawn body operands; read-only, no public-clock inference.

Two complete pawn passes use the maintained three engine-pause/context brackets.
Only raw angles, model-state root offsets and reset serial are sampled. No bone
buffer, weapon, engine function, console command or process write is required.
"""
import argparse
import hashlib
import json
import struct
import sys
import time
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from tools.weapon_zoo import read_owned_awp_phase_operands_14188_v5 as base
from tools.weapon_zoo import engine_pause_two_pass_14188_v2 as helper

ROOT=Path(__file__).resolve().parents[2]
PAWNS=[95,143,152,177,211,213,298,302,326,381]
BASE_SHA='F06D1976B4A591EC152891031841335C03BBA270BE7B5141FB6868E3BD856273'
HELPER_SHA='49BD823E51A9E3C93DEC435E51E194F84DC29B3533CB7B29D1F024B40FFD12B9'
SCHEMA_NAME='owned-generated-body-state-batch.14188.v1'
owned=helper.raw.world.owned
build=helper.raw.world.build
require=base.require
sha=base.sha

def verify():
    require(sha(base.__file__)==BASE_SHA,'Frozen V5 body operand source changed')
    require(sha(helper.__file__)==HELPER_SHA,'Frozen engine pause helper changed')
    schema,_,pins=base.verify()
    pins.update(helper.verify())
    pins[str(Path(__file__).resolve())]=sha(__file__)
    return schema,pins

def contract_check(contract):
    require(contract.get('schema')=='generated-body-ten-actor-contract.14188.v1'
            and contract.get('candidate_sha256')=='198F381A900A9A14AFE2822AB746A4F6462434D15960EC080D5406CC78A820B6'
            and contract.get('boundary_ticks')==[1548,2548], 'Exact 198F two-boundary contract required')
    actors=contract['actors']
    require(type(actors) is list and [a['entity'] for a in actors]==PAWNS,'Exact ten-actor scope required')
    proposal_ref=contract['mapping_proposal'];model_ref=contract['historical_model_reference']
    require(sha(proposal_ref['path'])==proposal_ref['sha256']
            and sha(model_ref['path'])==model_ref['sha256'],'Actor provenance files changed')
    proposal=json.loads(Path(proposal_ref['path']).read_text())
    reference=json.loads(Path(model_ref['path']).read_text())
    require(proposal['candidate_sha256']==contract['candidate_sha256']
            and proposal['coverage']['pawn_ticks']==9990,'Mapping proposal candidate differs')
    models=json.loads(base.SAS_MANIFEST.read_text())['models']
    for a in actors:
        require(type(a['class_id']) is int and a['class_id']==41 and type(a['serial']) is int
                and 0<=a['serial']<1<<17 and type(a['full_handle']) is int
                and a['full_handle']==(a['serial']<<15)|a['entity'],'Full native generation mapping differs')
        maps=[m for m in proposal['mappings'] if m['target_entity']==a['entity']]
        require(len(maps)==6 and all((m['target_class'],m['target_serial'])==(a['class_id'],a['serial']) for m in maps),
                'Actor class/generation differs from six-window mapping')
        historical=[r for r in reference['after']['player_pawns'] if r['pawn']['index']==a['entity']]
        require(len(historical)==1 and historical[0]['pawn']['handle']==a['full_handle']
                and historical[0]['presentation']['scene_model_name']==a['model'],
                'Actor exact model/generation differs from retained 198F model reference')
        entries=[m for m in models if m['model']==a['model']]
        require(len(entries)==1,'Exact shipped model missing/ambiguous')
        m=entries[0]
        require(type(m['names']) is list and type(m['parents']) is list
                and len(m['names'])==len(m['parents']) and m['names'][0]=='root_motion'
                and m['parents'][0]==-1 and m['names'].count('root_motion')==1,
                'Model root_motion order differs')
        require(a['manifest_bone_count']==len(m['names']),'Actor model count differs from shipped manifest')
    return actors

def sample_pawn(reader,system,client,extent,schema,expected):
    evidence={'expected':expected}
    try:
        identity=owned.identity(reader,system,expected['entity'],client,extent)
        evidence['identity_before']=identity
        require(identity.get('valid') is True and type(identity.get('handle')) is int
                and identity['handle']==expected['full_handle']
                and identity['rtti']['name']==base.PAWN_RTTI
                and identity['rtti']['object_suboffset']==0,'Fresh pawn generation/RTTI differs')
        entity=int(identity['entity'],0)
        ef=schema['C_BaseEntity']['fields'];sf=schema['CGameSceneNode']['fields']
        mf=schema['CModelState']['fields']
        read=base.v4.v2.read_exact;pointer=base.v4.v2.pointer
        body=pointer(reader,entity+ef['m_CBodyComponent'],'pawn body component')
        brtti=owned.rtti(reader,body,client,extent)
        require(brtti['name']==base.BODY_COMPONENT_RTTI and brtti['object_suboffset']==0,'Pawn body RTTI differs')
        scene=pointer(reader,entity+ef['m_pGameSceneNode'],'pawn scene')
        srtti=owned.rtti(reader,scene,client,extent)
        pair=base.SCENE_TYPES.get(srtti['name'])
        require(pair is not None and srtti['object_suboffset']==0
                and int(srtti['vtable'],0)-client==pair[0]
                and int(srtti['locator'],0)-client==pair[1],'Exact primary pawn skeleton RTTI differs')
        require(pointer(reader,scene+sf['m_pOwner'],'pawn scene backlink')==entity,'Pawn scene backlink differs')
        parent=struct.unpack('<Q',read(reader,scene+sf['m_pParent'],8,'pawn scene parent'))[0]
        require(parent==0,'Pawn body must be unparented')
        state=scene+schema['CSkeletonInstance']['fields']['m_modelState']
        name=owned.pointer(reader,state+mf['m_ModelName'])
        require(0x10000<name<=base.v4.v2.MAX_USER_ADDRESS,'Invalid pawn model name address')
        model=reader.string(name)
        require(model==expected['model'],'Exact actor model differs')
        angle_raw=read(reader,scene+sf['m_angRotation'],12,'pawn body angles')
        offset_raw=read(reader,state+mf['m_flRootBoneOffset_x'],12,'pawn model root offsets')
        reset_raw=read(reader,state+mf['m_nRootBoneOffsetResetSerialNumber'],4,'pawn root reset serial')
        row={'entity':expected['entity'],'class_id':expected['class_id'],'serial':expected['serial'],
             'full_handle':identity['handle'],'identity':identity,'model':model,
             'body_component':hex(body),'body_component_rtti':brtti,'scene':hex(scene),'scene_rtti':srtti,
             'scene_owner':hex(entity),'scene_parent':hex(parent),'model_name_pointer':hex(name),
             'manifest_bone_count':expected['manifest_bone_count'],'skeleton_buffer_read':False,
             'm_angRotation_raw_hex':angle_raw.hex(),'m_angRotation_f32':base._f32_words(angle_raw,3,'pawn angles'),
             'model_state_root_offsets_raw_hex':offset_raw.hex(),
             'model_state_root_offsets_f32':base._f32_words(offset_raw,3,'pawn root offsets'),
             'root_offset_reset_serial_raw_hex':reset_raw.hex(),
             'root_offset_reset_serial_u32':struct.unpack('<I',reset_raw)[0]}
        evidence['row']=row
        fresh=owned.identity(reader,system,expected['entity'],client,extent)
        evidence['identity_after']=fresh
        require(fresh==identity,'Pawn full identity changed inside body read')
        require(pointer(reader,entity+ef['m_CBodyComponent'],'fresh body component')==body
                and pointer(reader,entity+ef['m_pGameSceneNode'],'fresh pawn scene')==scene
                and owned.rtti(reader,body,client,extent)==brtti
                and owned.rtti(reader,scene,client,extent)==srtti
                and pointer(reader,scene+sf['m_pOwner'],'fresh scene backlink')==entity
                and struct.unpack('<Q',read(reader,scene+sf['m_pParent'],8,'fresh scene parent'))[0]==parent
                and owned.pointer(reader,state+mf['m_ModelName'])==name
                and reader.string(name)==model,'Pawn body/scene/model pointer chain changed')
        return row
    except Exception as error:
        error.generated_body_operand_evidence=evidence
        raise

def acquire(reader,system,client,engine,extent,schema,actors,context_reader,expected_context):
    deadline=time.monotonic()+20
    result=helper.collect_two_pass(reader,client,engine,
        lambda:[sample_pawn(reader,system,client,extent,schema,a) for a in actors],context_reader,expected_context)
    require(time.monotonic()<deadline,'Batch generated body read exceeded20seconds')
    require(result['before']==result['after'] and len(result['before'])==10,'Exact two-pass ten-pawn body state differs')
    return result

def capture(args):
    schema,pins=verify()
    require(sha(args.contract)==args.contract_sha256.upper(),'Ten-actor contract changed')
    contract=json.loads(args.contract.read_text());actors=contract_check(contract)
    require(all(sha(p)==h.upper() for p,h in contract['pins'].items()),'Contract provenance changed')
    pins.update(contract['pins']);pins[str(args.contract.resolve())]=args.contract_sha256.upper()
    pins.update(build.verify_inputs())
    helper.raw.safe.safe_output(args.output)
    reader=build.Reader(args.pid)
    try:
        owner=owned.owned_process(reader,args.expected_process_start_utc_ticks,args.owner_token)
        exe=helper.raw.exact_executable(reader);modules=helper.raw.modules(reader)
        client,engine=modules['client.dll'][0],modules['engine2.dll'][0]
        _,system,_,_=reader.verified_engine2_service(engine)
        join=reader.verified_client_entity_system(client,system)
        extent=owned.module_size(reader,client)
        context0={'owner':owner,'modules':modules,'executable':exe}
        def context():
            return {'owner':owned.owned_process(reader,args.expected_process_start_utc_ticks,args.owner_token),
                    'modules':owned.loaded_modules(reader),'executable':exe}
        result=acquire(reader,system,client,engine,extent,schema,actors,context,context0)
        require(context()==context0 and helper.raw.exact_executable(reader)==exe
                and helper.raw.modules(reader)==modules,'Final owned executable/modules differ')
        require(reader.verified_engine2_service(engine)[1]==system
                and reader.verified_client_entity_system(client,system)==join,'Entity system changed')
        require(all(sha(p)==h.upper() for p,h in pins.items()),'Body reader source/proof changed')
        return {'schema':SCHEMA_NAME,'process':{'pid':args.pid,**owner},'sources':pins,
                'contract_sha256':args.contract_sha256.upper(),'candidate_sha256':contract['candidate_sha256'],
                'entity_system_join':join,'engine_pause_two_pass':result,'before':result['before'],'after':result['after'],
                'two_pass_equal':True,'public_tick':None,'native_function_calls':0,'process_memory_writes':0,
                'images':0,'acceptance':False,'physical_acceptance':False}
    finally:reader.close()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--pid',type=int,required=True);p.add_argument('--expected-process-start-utc-ticks',type=int,required=True)
    p.add_argument('--owner-token',required=True);p.add_argument('--contract',type=Path,required=True)
    p.add_argument('--contract-sha256',required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    helper.raw.safe.safe_output(a.output)
    try:result=capture(a)
    except Exception as error:
        evidence={'schema':'generated-body-batch-failure.14188.v1','measurement_unadmitted':True,'acceptance':False,
                  'error':{'type':type(error).__name__,'message':str(error)}}
        for key in ('engine_pause_two_pass_evidence','generated_body_operand_evidence'):
            if hasattr(error,key):evidence[key]=getattr(error,key)
        try:helper.raw.safe.save_failure(helper.raw.safe.safe_output(a.output),helper.copy(evidence))
        except Exception as persist:print('Body diagnostic retention failed: '+str(persist),file=sys.stderr)
        raise
    with a.output.open('x',encoding='utf-8') as f:json.dump(result,f,indent=2,allow_nan=False)
    print(json.dumps({'output':str(a.output),'sha256':sha(a.output),'acceptance':False,'images':0}))

if __name__=='__main__':main()
