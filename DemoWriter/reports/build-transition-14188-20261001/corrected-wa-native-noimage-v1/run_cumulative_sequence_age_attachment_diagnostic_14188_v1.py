"""Exact two-field experiment over the admitted 198F cumulative rebuild.

Preparation recomputes the real 198F cumulative ancestry first. Only the
candidate/proof schedule and explicit derived-field evidence are specialized.
The maintained manifest V3 execution, capture and finally remain unchanged.
"""
from pathlib import Path
import argparse,hashlib,importlib.util,json,sys
ROOT=Path('C:/demoparser/DemoWriter');HERE=Path(__file__).resolve().parent
CP=ROOT/'reports/build-transition-14188-20261001/two-tick-geometry-cpu-checkpoint-v1'
PARENT=HERE/'run_cumulative_rebuild_attachment_diagnostic_14188_v2.py'
PARENT_SHA='2E81550092B91397F467524042E32C0E66FC55CD54DEC3C51F19B21D3ECC09D2'
BASE=ROOT/'.scratch/final-graft-cumulative-v6-wb326-v10/wF2/old-demo-engine-recipes.dem'
BASE_SHA='198F381A900A9A14AFE2822AB746A4F6462434D15960EC080D5406CC78A820B6'
PARENT_PROOF=CP/'cumulative-new-wb326-attachment-inputs-v2.json'
PARENT_PROOF_SHA='A6B9EB3F75816B2C75319468374D5E192F91E0DE17FDC2F7657B949D3C8A897B'
PARENT_SCHEDULE=CP/'cumulative-new-wb326-attachment-schedule-v2.json'
WORK=ROOT/'.scratch/awp-sequence-age-applied-198f-v1'
DEMO=WORK/'awp-sequence-age-applied.dem'
DEMO_SHA='AC60548A843C222663E123997003F26BAFDC16B5B896841FAD8113E1A08EF3C9'
PROOF=WORK/'application-transcript.json'
PROOF_SHA='6D3E095C760DBFAADD92693C87737A658E141F4C3DE6DD902E837F15BB1E8737'
RAW_PROOF=ROOT/'.scratch/awp-sequence-age-full-preservation-v1/report.json'
RAW_PROOF_SHA='7091476791FC8276A9AB90EAFFF62349C7BA761709CE7319B1F7EDE157BDF889'
PRODUCER=ROOT/'tools/weapon_zoo/audit_cumulative_attachment_preservation_14188_v2.py'
PRODUCER_SHA='1E81C8179C6CC3D489176457559D5FAC10E14620F1F0F1400FF0B64EF9BC41EB'
DERIVATION_SHA='C182858EE5E1FEE76A1A6D912890FFFB244973D90E9E2A56B220AE58C89A6BCB'
SOURCE_KIND='cumulative_sequence_age_diagnostic'

def require(ok,message):
    if not ok:raise ValueError(message)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def load(p,name):
    s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
require(sha(PARENT)==PARENT_SHA,'Frozen cumulative V2 adapter changed')
parent=load(PARENT,'sequence_age_cumulative_parent')

def file_pin(row,pins):
    p=Path(row['path']);require(p.is_file() and sha(p)==row['sha256'].upper(),'Derived operand changed: '+str(p))
    pins[str(p.resolve())]=sha(p);return p

def scheduled_writes():
    rows=[]
    for tick in range(1549,1703):
        for path,typ,value in (([4,9],'u64',1 if tick<=1701 else 5),([4,10],'f32',1783.921875 if tick<=1701 else 1776.09375)):
            rows.append({'tick':tick,'entity_index':574,'class_id':184,'serial':483,'field_path':path,'value':{'type':typ,'value':value}})
    return rows

def rederive(proof,pins):
    require(proof['schema']=='awp-sequence-age-and-model-proof.v3' and proof['candidate_binding']['sha256']==BASE_SHA,'Exact current model/age derivation required')
    inputs=proof['inputs'];paths={k:file_pin(v,pins) for k,v in inputs.items()}
    builder=load(paths['builder'],'sequence_age_actual_builder')
    frames=read(paths['stream'])['frames'];arm=read(paths['donor_run'])['checks']['replay_prime']['arm_verified'];p326=next(x for x in arm['players'] if x['old_pawn']=='326')
    derived=builder.derive_schedule_with_model(frames=frames,donor_records=read(paths['prime_v2_donor_rows']),target_records=read(paths['final_candidate_rows']),base_records=read(paths['prime_v2_base_rows']),
        donor_model_records=read(paths['donor_model_rows']),base_model_records=read(paths['base_model_rows']),target_model_records=read(paths['final_candidate_rows']),
        donor_net=builder.net(paths['donor_net_ticks']),target_net={t:n for t,n in builder.net(paths['final_candidate_net_ticks']).items() if 1549<=t<=1701},
        prime_arm_server_tick=arm['server_tick'],prime_arm_service_time=p326['service_time'],
        donor_awp={'entity':493,'class_id':189,'serial':116,'entity_handle':1901037,'class_name':'CWeaponAWP','owner_entity':165,'owner_class_id':45,'owner_serial':87,'owner_handle':1425573,'item_def':9,'subclass_id':2473296462},
        target_awp={'entity':574,'class_id':184,'serial':483,'entity_handle':7914046,'class_name':'CWeaponAWP','owner_entity':326,'owner_class_id':41,'owner_serial':689,'owner_handle':11288902,'item_def':9,'subclass_id':2473296462},
        pack_weaponselects=builder.read_pack_weaponselects(paths['ag2p_pack'].read_bytes(),pawn=326,first_tick=1549,last_tick=1701),expected_model_resource_id=8629077258365044185,final_candidate_sha256=BASE_SHA)
    require(derived==read(file_pin(proof['outputs']['schedule'],pins)),'Actual donor/target lifetime, clock, model derivation does not reproduce')
    require(len(derived['frames'])==153 and all(x['derived_target_sequence_wire']=='U64(1)' and x['derived_target_sequence_start_seconds']=='1783.921875' for x in derived['frames']),'Exact153 derived values differ')

def verify_derivation():
    pins={str(Path(__file__).resolve()):sha(__file__),str(PARENT):PARENT_SHA}
    require(sha(PROOF)==PROOF_SHA and sha(RAW_PROOF)==RAW_PROOF_SHA and sha(PRODUCER)==PRODUCER_SHA,'Derived audit sources changed')
    tx=read(PROOF);require(tx['schema']=='awp-sequence-age-application-transcript.v1' and type(tx['writer_exit_code']) is int and tx['writer_exit_code']==0 and tx['writer_stdout']=='applied 308 scheduled entity-field writes; 51483915 -> 51486043 bytes','Actual308-write application transcript required')
    for k in ('writer','base','schedule','schedule_derivation','output_demo','offline_audit'):file_pin(tx[k],pins)
    require(Path(tx['base']['path']).resolve()==BASE.resolve() and tx['base']['sha256']==BASE_SHA and Path(tx['output_demo']['path']).resolve()==DEMO.resolve() and tx['output_demo']['sha256']==DEMO_SHA,'Exact198F to AC605 lineage required')
    actual_writes=read(tx['schedule']['path'])
    require(type(actual_writes) is dict and set(actual_writes)=={'writes'} and type(actual_writes['writes']) is list,'Only specified typed write schedule allowed')
    for row in actual_writes['writes']:
        require(all(type(row.get(k)) is int for k in ('tick','entity_index','class_id','serial')) and type(row.get('field_path')) is list and all(type(v) is int for v in row['field_path']) and type(row.get('value')) is dict and type(row['value'].get('value')) is (int if row['value'].get('type')=='u64' else float),'Only specified typed values allowed')
    require(actual_writes=={'writes':scheduled_writes()},'Only specified sequence/start rows and explicit1702 restoration allowed')
    require(tx['schedule_derivation']['sha256']==DERIVATION_SHA,'Reviewed derivation changed');rederive(read(tx['schedule_derivation']['path']),pins)
    audit=read(tx['offline_audit']['path']);require(audit['schema']=='awp-sequence-age-applied-offline-audit.v1' and audit['input_sha256']==BASE_SHA and audit['native_acceptance'] is False,'Resident audit scope differs')
    operands={Path(x['path']).name:file_pin(x,pins) for x in audit['pins']}
    require(read(operands['source-events.json'])==read(operands['output-events.json']),'Full class/serial/create/delete lifetimes changed')
    source=read(operands['source-audit.json']);target=read(operands['audit.json'])
    def index(rows):
        result={}
        for row in rows:
            key=(row['tick'],row['entity_id'],tuple(row['field_path']));require(key not in result,'Duplicate resident operand');result[key]=row
        return result
    a,b=index(source),index(target);require(a.keys()==b.keys(),'Resident field coverage differs')
    changes=0
    for key,left in a.items():
        right=b[key];require({k:v for k,v in left.items() if k!='value'}=={k:v for k,v in right.items() if k!='value'},'Resident serial/class/name/namespace changed')
        tick,entity,path=key
        if entity==574 and 1549<=tick<=1701 and path in ((4,9),(4,10)):
            require(left['serial']==483 and left['class_id']==184,'Actual target lifetime changed')
            expected='U64(1)' if path==(4,9) else 'F32(1783.9219)'
            require(right['value']==expected,'Derived resident value differs');changes+=left['value']!=right['value']
        else:require(left['value']==right['value'],'Untouched resident identity/field changed')
    require(changes==306 and {k[0] for k in a}==set(range(1548,1704)),'Exact156-tick/306-cell/restoration resident coverage required')
    raw=read(RAW_PROOF);require(raw['schema']=='awp-two-field-complete-preservation.14188.v1' and raw['excluded_only']=={'entity':574,'class_id':184,'serial':483,'paths':[[4,9],[4,10]],'ticks':[1549,1702]},'Complete raw exclusion scope differs')
    require(raw['base']['sha256']==BASE_SHA and raw['derived']['sha256']==DEMO_SHA,'Raw preservation DEM binding differs')
    p=load(PRODUCER,'sequence_age_raw_preservation')
    p.allowed_recipe=lambda tick,entity,head,path: entity==574 and 1549<=tick<=1702 and ((path==[4,9] and head.startswith('CWeaponAWP.CBodyComponentBaseAnimGraph.m_hSequence ')) or (path==[4,10] and head.startswith('CWeaponAWP.CBodyComponentBaseAnimGraph.m_flSeqStartTime ')))
    counts={role:p.fields_digest(file_pin(raw['raw_exports'][role],pins)) for role in ('base','derived')}
    require(counts==raw['complete_counts'] and counts['base']['declared_recipe_writes']==0 and counts['derived']['declared_recipe_writes']==308 and (counts['base']['nonrecipe_writes'],counts['base']['nonrecipe_sha256'])==(counts['derived']['nonrecipe_writes'],counts['derived']['nonrecipe_sha256']),'Complete outside-two-field raw operands differ')
    frames=p.raw_messages(BASE,DEMO);require(frames==raw['raw_packets'] and frames['changed_outer_frame_ticks']==list(range(1549,1703)),'Raw frame/envelope/nonentity preservation does not reproduce')
    for path in (PROOF,RAW_PROOF,PRODUCER):pins[str(path.resolve())]=sha(path)
    return {'schema':'cumulative-sequence-age-derived-admission.14188.v1','base_sha256':BASE_SHA,'derived_sha256':DEMO_SHA,'wire_entity':{'index':574,'class_id':184,'serial':483,'full_handle_wire14':7914046},'fields':[[4,9],[4,10]],'target_ticks':[1549,1701],'restore_tick':1702,'applied_write_count':308,'resident_changed_cells':306,'all_other_raw_field_writes_equal':True,'all_nonentity_messages_equal':True,'entity_lifecycles_equal':True,'source_pins':pins,'native_success_inherited':False,'physical_acceptance':False}

def prepare(base,verifier,version,mp,mh,out,demo,demo_sha,schedule,kind,proof,proof_sha,source_kind=SOURCE_KIND):
    require(version=='v20' and kind=='diagnostic' and source_kind==SOURCE_KIND,'Only exact cumulative two-field diagnostic permitted')
    require(Path(demo).resolve()==DEMO.resolve() and str(demo_sha).upper()==DEMO_SHA and Path(proof).resolve()==PROOF.resolve() and str(proof_sha).upper()==PROOF_SHA,'Exact actual derived DEM/transcript required')
    derivation=verify_derivation()
    expected=read(PARENT_SCHEDULE);expected['mapping_proof']={'path':str(PROOF.resolve()),'sha256':PROOF_SHA};require(read(schedule)==expected,'Original direct1549 actor326/two-repeat scope required')
    plan=parent.prepare(base,verifier,version,mp,mh,out,BASE,BASE_SHA,PARENT_SCHEDULE,'diagnostic',PARENT_PROOF,PARENT_PROOF_SHA,parent.SOURCE_KIND)
    require(plan['candidate_sha256']==BASE_SHA and plan['cumulative_rebuild_admission']['candidate_sha256']==BASE_SHA,'Real198F cumulative admission missing')
    plan['parent_cumulative_rebuild_admission']=plan.pop('cumulative_rebuild_admission')
    plan.update(candidate=str(DEMO.resolve()),candidate_sha256=DEMO_SHA,schedule=str(Path(schedule).resolve()),proof=str(PROOF.resolve()),proof_sha256=PROOF_SHA,source_kind=SOURCE_KIND,sequence_age_derivation=derivation,sequence_age_adapter_path=str(Path(__file__).resolve()),sequence_age_adapter_sha256=sha(__file__),native_success_inherited=False,full_noimage_validation_passed=False,acceptance=False)
    plan['pins'].update(derivation['source_pins']);plan['pins'][str(Path(schedule).resolve())]=sha(schedule)
    return plan

def execute(plan_path,plan_sha,mp,mh):
    require(sha(plan_path)==str(plan_sha).upper(),'Reviewed sequence/age plan changed');plan=read(plan_path)
    require(plan.get('kind')=='diagnostic' and plan.get('source_kind')==SOURCE_KIND and plan.get('sequence_age_adapter_sha256')==sha(__file__) and plan.get('native_success_inherited') is False and plan.get('acceptance') is False and plan.get('full_noimage_validation_passed') is False,'Derived plan scope/source overclaim')
    require(plan.get('pins') and all(sha(p)==h for p,h in plan['pins'].items()),'Derived pinned input changed')
    old=parent.v3.prepare;parent.v3.prepare=prepare
    try:return parent.v3._execute(plan_path,plan_sha,mp,mh)
    finally:parent.v3.prepare=old

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--recovery-manifest',type=Path,required=True);ap.add_argument('--recovery-manifest-sha256',required=True);ap.add_argument('--plan',type=Path,required=True);ap.add_argument('--plan-sha256');ap.add_argument('--out',type=Path);ap.add_argument('--schedule',type=Path);ap.add_argument('--execute',action='store_true');a=ap.parse_args()
    if a.execute:require(a.plan_sha256,'Reviewed plan SHA required');execute(a.plan,a.plan_sha256,a.recovery_manifest,a.recovery_manifest_sha256)
    else:
        require(a.out and a.schedule,'Fresh output and exact schedule required');base,verifier,*_=parent.v3.load_base('v20');v2,_,_=parent.v3.modules();v1,_=v2._modules();v1.bind(base,verifier,a.recovery_manifest,a.recovery_manifest_sha256)
        p=prepare(base,verifier,'v20',a.recovery_manifest,a.recovery_manifest_sha256,a.out,DEMO,DEMO_SHA,a.schedule,'diagnostic',PROOF,PROOF_SHA)
        with a.plan.open('x',encoding='utf-8') as f:json.dump(p,f,indent=2,allow_nan=False);f.write('\n')
        print(json.dumps({'plan':str(a.plan),'sha256':sha(a.plan),'native_execution':False,'acceptance':False}))
if __name__=='__main__':main()
