"""Matched recorded donor6988 admission; maintained V3 capture/cleanup unchanged.

Only reference preparation literals are specialized. All five fresh native
weapon identities are checked at the existing before/after matrix bracket.
SourceTV wire handles are never used as live handles. Diagnostic only.
"""
from pathlib import Path
import argparse,ast,copy,csv,hashlib,importlib.util,json,sys,types
ROOT=Path('C:/demoparser/DemoWriter');HERE=Path(__file__).resolve().parent
V3=ROOT/'tools/weapon_zoo/run_named_attachment_with_recovery_manifest_14188_v3.py'
V3_SHA='87CC8F31D0498DBBCD3B8B7B3F927E2634D00EC452DC50A87B9D7896449CE477'
EVIDENCE=ROOT/'reports/build-transition-14188-20261001/wb326-opening-inventory-v10/recorded-source-evidence-v2.json'
QUALIFIER=ROOT/'tools/ag2_reenact_pilot/qualify_wb326_recorded_source_evidence_v1.py'
QUALIFIER_SHA='DE4AF0D58C630A5D5C4837273313652B9670D1DDD12E37E04A336D616245DA91'
FRAME=ROOT/'.scratch/final-graft-cumulative-v6-wb326-v10/wB/pawn326-slot-stream.json'
SAS='agents/models/ctm_sas/ctm_sas.vmdl'
def require(ok,msg):
    if not ok:raise ValueError(msg)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def pin(p):return {'path':str(Path(p).resolve()),'sha256':sha(p)}
def load(p,name):
    s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
require(sha(V3)==V3_SHA,'Maintained V3 changed');v3=load(V3,'matched_wb326_v3')
ORIGINAL_LOAD=v3.load_base;ORIGINAL_PREPARE=v3.prepare
initial_v2,_,_=v3.modules();initial_v1,_=initial_v2._modules();ORIGINAL_V1_PREPARE=initial_v1.prepare
IDENTITIES={(42,294910436,'.?AVC_Knife@@'),(61,2343690088,'.?AVC_WeaponHKP2000@@'),(43,1977124450,'.?AVC_Flashbang@@'),(9,2473296462,'.?AVC_WeaponAWP@@'),(45,3901722307,'.?AVC_SmokeGrenade@@')}
def source_proof():
    require(sha(QUALIFIER)==QUALIFIER_SHA,'Recorded evidence qualifier changed')
    saved=json.loads(EVIDENCE.read_text());q=load(QUALIFIER,'matched_recorded_qualifier')
    actual=q.qualify(Path(saved['result']['path']),saved['result']['sha256'],Path(saved['result_run_dir']))
    require(actual==saved,'Actual recorded source proof does not reproduce')
    frame=json.loads(FRAME.read_text())['frames'][0]
    require(frame['target_tick']==1549 and frame['source_tick']==6988 and frame['active_slot']==2,'Matched graft frame origin differs')
    row=saved['ticks']['6988'];require(row['model_resource_id']==16117112829760262417 and len(row['carried_full_handles'])==5 and saved['public_server_tick_mapping']['6988']==24361,'Matched recorded model/inventory/clock differs')
    with (ROOT/'.scratch/wb326-recorded-proof-inspect-v1/net-ticks.csv').open(encoding='utf-8',newline='') as f: public_ticks=[int(r['demo_tick']) for r in csv.DictReader(f)]
    require(public_ticks and min(public_ticks)<=6988<7600<=max(public_ticks),'Matched reference anchor exceeds actual recorded public range')
    proof={'schema':'matched-wb326-recorded-reference.14188.v1','recorded_source_actor':{'entity_index':165,'controller_index':20,'name':'Stone','source_model_path':SAS,'source_full_handle':1425573,'runtime_live_handle_equivalence':False},'native_expectation':{'active_class':'.?AVC_Knife@@','fresh_native_generation_required':True,'all_five_owned_identities_required':True},'public_tick':6988,'graft_target_tick':1549,'source_server_tick':24361,'recorded_public_range':[min(public_ticks),max(public_ticks)],'backward_anchor_tick':7600,'recorded_inventory':row,'evidence':pin(EVIDENCE),'slot_stream':pin(FRAME),'capture':saved['capture'],'origin':saved['result'],'diagnostic_only':True,'acceptance':False}
    pins={str(EVIDENCE.resolve()):sha(EVIDENCE),str(QUALIFIER.resolve()):QUALIFIER_SHA,str(FRAME.resolve()):sha(FRAME)}
    for r in saved['inputs']+[saved['result'],saved['capture'],saved['model']['model_orders'],saved['model']['current_sas_control_proof']]:require(sha(r['path'])==r['sha256'],'Recorded proof artifact changed');pins[str(Path(r['path']).resolve())]=r['sha256']
    return proof,pins
def expected_schedule(proof_path):
    old=json.loads((ROOT/'reports/build-transition-14188-20261001/awp-sas-v4-reference-audit/genuine-recording-diagnostic-v6/awp-sas-recorded-reference-schedule-v6.json').read_text())
    old['observer_control_index']=165;old['backward_anchor_tick']=7600;old['mapping_proof']=pin(proof_path)
    r=old['samples'][0];r.update(label='AwpWb326Ref6988',geometry_key='AwpWb326Ref6988',seek=6988,tick=6988,target_index=165)
    return old
def verify_reference(demo,dh,proof,ph,schedule,sh):
    actual,pins=source_proof();require(sha(proof)==ph and json.loads(Path(proof).read_text())==actual,'Matched reference proof differs')
    require(Path(demo).resolve()==Path(actual['capture']['path']).resolve() and dh==actual['capture']['sha256'] and sha(demo)==dh,'Matched reference DEM differs')
    require(sha(schedule)==sh and json.loads(Path(schedule).read_text())==expected_schedule(proof),'Matched reference schedule differs')
    return {'schema':'matched-wb326-reference-admission.14188.v1','source_pins':pins,'recorded_handle_namespace':'SourceTV wire14 only; fresh native generation required','diagnostic_only':True,'acceptance':False}
def inventory_bracket(result):
    t=result['target'];owner=t['pawn_full_handle'];weapons=[t['active'],*t['inactive_same_owner']]
    require(len(weapons)==5,'Matched reference requires all five fresh owned weapons')
    require(len({w['identity']['handle'] for w in weapons})==5,'Duplicate fresh native weapon handle')
    observed={(w['econ_identity']['item_definition_index'],w['econ_identity']['subclass_id'],w['rtti']) for w in weapons}
    require(observed==IDENTITIES,'Matched native five-item identities differ')
    require(all(w['identity']['valid'] is True and w['presentation']['owner_handle']==owner and w['presentation']['scene_parent_handle']==owner for w in weapons),'Matched weapon full-owner/parent identity differs')
def load_base(version):
    require(version=='v19','Matched reference uses frozen V19 only')
    base,*rest=ORIGINAL_LOAD(version);source=Path(rest[1]).read_text();tree=ast.parse(source)
    for name in ('validate_schedule','prepare'):
        node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==name)
        text=ast.get_source_segment(source,node)
        if name=='validate_schedule':
            require(text.count('AwpSasRef1300')==2 and text.count('1300')==3 and text.count('421')==1 and text.count('2200')==1,'Unexpected reference literal shape')
            text=text.replace('AwpSasRef1300','AwpWb326Ref6988').replace('1300','6988').replace('421','165').replace('2200','7600')
        else:
            require(text.count("r['tick']==1300")==1,'Unexpected reference prepare literal');text=text.replace("r['tick']==1300","r['tick']==6988")
        namespace=base.__dict__;exec(compile(text,str(rest[1]),'exec'),namespace)
        if name=='prepare':base._base_prepare_for_recovery=namespace['prepare']
    base.reference_admission=types.SimpleNamespace(verify=verify_reference);base.REFERENCE_ADMISSION=Path(__file__).resolve()
    old_bracket=base.exact_bracket
    def exact_bracket(before,after):
        inventory_bracket(before);inventory_bracket(after);return old_bracket(before,after)
    base.exact_bracket=exact_bracket
    return base,*rest
def prepare(base,verifier,version,mp,mh,out,demo,dh,schedule,kind,proof,ph,source_kind='genuine_recording_diagnostic'):
    require(kind=='diagnostic' and source_kind=='genuine_recording_diagnostic','Matched reference is diagnostic only')
    verify_reference(demo,dh,proof,ph,schedule,sha(schedule))
    v2,_,_=v3.modules();v1,_=v2._modules();old=v1.prepare;v1.prepare=ORIGINAL_V1_PREPARE
    try:p=ORIGINAL_PREPARE(base,verifier,version,mp,mh,out,demo,dh,schedule,kind,proof,ph,source_kind)
    finally:v1.prepare=old
    actual,pins=source_proof();p['pins'].update(pins);p['pins'][str(Path(__file__).resolve())]=sha(__file__)
    p.update(matched_reference_adapter=pin(__file__),matched_reference_public_tick=6988,matched_graft_target_tick=1549,matched_complete_inventory_required=True,acceptance=False)
    return p
def execute(plan,ph,mp,mh):
    require(sha(plan)==ph,'Matched plan changed');saved=json.loads(Path(plan).read_text())
    require(saved.get('matched_reference_adapter')==pin(__file__) and saved.get('matched_reference_public_tick')==6988 and saved.get('acceptance') is False,'Matched plan scope differs')
    a,b=v3.load_base,v3.prepare;v3.load_base=load_base;v3.prepare=prepare
    try:return v3._execute(plan,ph,mp,mh)
    finally:v3.load_base,v3.prepare=a,b
def main():
    p=argparse.ArgumentParser();p.add_argument('--plan',type=Path,required=True);p.add_argument('--plan-sha256');p.add_argument('--out',type=Path);p.add_argument('--proof',type=Path);p.add_argument('--schedule',type=Path);p.add_argument('--recovery-manifest',type=Path,required=True);p.add_argument('--recovery-manifest-sha256',required=True);p.add_argument('--execute',action='store_true');a=p.parse_args()
    if a.execute:return execute(a.plan,a.plan_sha256,a.recovery_manifest,a.recovery_manifest_sha256)
    proof,_=source_proof()
    with a.proof.open('x',encoding='utf-8') as f:json.dump(proof,f,indent=2);f.write('\n')
    with a.schedule.open('x',encoding='utf-8') as f:json.dump(expected_schedule(a.proof),f,indent=2);f.write('\n')
    base,verifier,*_=load_base('v19');demo=Path(proof['capture']['path']);dh=proof['capture']['sha256']
    contract=prepare(base,verifier,'v19',a.recovery_manifest,a.recovery_manifest_sha256,a.out,demo,dh,a.schedule,'diagnostic',a.proof,sha(a.proof))
    with a.plan.open('x',encoding='utf-8') as f:json.dump(contract,f,indent=2,allow_nan=False);f.write('\n')
    print(json.dumps({'plan':str(a.plan),'sha256':sha(a.plan),'native_execution':False,'acceptance':False}))
if __name__=='__main__':main()
