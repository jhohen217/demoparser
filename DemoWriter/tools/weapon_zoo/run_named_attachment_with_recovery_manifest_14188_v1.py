"""Manifest-bound adapter for the frozen Attachment19/20 diagnostic callers.

This loads, does not edit, a pinned V19/V20 source module. A single exact
post-census event-id literal is specialized in memory; all other runner code,
including capture and cleanup, remains byte-identical to the pinned source.
"""
from pathlib import Path
import argparse, hashlib, importlib.util, json, sys

ROOT=Path('C:/demoparser/DemoWriter')
HERE=ROOT/'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1'
BASES={
 'v19':(HERE/'run_named_weapon_attachment_14188_v19.py','A34D35A47969EAC4E25C15D2456E485E041B87CD08A9BB5847802CEF4FEFEBF8'),
 'v20':(HERE/'run_named_weapon_attachment_14188_v20.py','9F8649B6643B38548122064CA928F960C17C4C94A54C91F6302FA5887273A503'),
}
VERIFIER=ROOT/'tools/weapon_zoo/verify_clean_recovery_manifest_14188_v1.py'
VERIFIER_SHA='45D9D0AE7839C25E7B2D37D2A3A0784F085AEEDB9B7FEF7E5014FFED4E90F303'

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()
def require(ok,msg):
 if not ok:raise ValueError(msg)
def load_file(path,name):
 spec=importlib.util.spec_from_file_location(name,path);mod=importlib.util.module_from_spec(spec);sys.modules[name]=mod;spec.loader.exec_module(mod);return mod

def load_base(version):
 require(version in BASES,'Only frozen V19/V20 callers are supported')
 path,pinned=BASES[version];source=path.read_text(encoding='utf-8')
 require(sha(path)==pinned,'Frozen base caller hash changed')
 old="state['latest_all_nvidia_provider_event']['record_id']==76139"
 new="state['latest_all_nvidia_provider_event']['record_id']==plan['recovery_context_admission']['expected_nvidia_event_record_id']"
 require(source.count(old)==1,'Expected single legacy post-census event guard not found')
 specialized=source.replace(old,new)
 require(specialized.count(new)==1 and old not in specialized,'Unexpected event-guard specialization')
 verifier=load_file(VERIFIER,'manifest_recovery_verifier')
 require(sha(VERIFIER)==VERIFIER_SHA,'Manifest verifier source changed')
 # The loaded implementation binds to its original pathname, preserving every
 # existing relative source/dependency lookup used by its code.
 spec=importlib.util.spec_from_file_location('manifest_base_'+version,path)
 base=importlib.util.module_from_spec(spec);sys.modules[spec.name]=base
 exec(compile(specialized,str(path),'exec'),base.__dict__)
 return base,verifier,path,pinned,hashlib.sha256(specialized.encode('utf-8')).hexdigest().upper()

def bind(base,verifier,manifest_path,manifest_sha):
 admitted=verifier.verify_manifest(manifest_path,manifest_sha)
 base.simple.CENSUS=Path(admitted['artifacts']['census_collector']['path'])
 return admitted

def prepare(base,verifier,version,manifest_path,manifest_sha,out,demo,demo_sha,schedule,kind,proof,proof_sha,source_kind='standard'):
 admitted=bind(base,verifier,manifest_path,manifest_sha)
 # Bypass exactly the V19/V20 wrapper which binds fixed 76274 evidence. The
 # underlying prepare and all its input/static/identity guards remain intact.
 contract=base._base_prepare_for_recovery(out,demo,demo_sha,schedule,kind,proof,proof_sha,source_kind)
 base_path,base_sha=BASES[version]
 specialized=base_path.read_text(encoding='utf-8').replace(
  "state['latest_all_nvidia_provider_event']['record_id']==76139",
  "state['latest_all_nvidia_provider_event']['record_id']==plan['recovery_context_admission']['expected_nvidia_event_record_id']")
 contract['schema']='named-weapon-attachment-manifest-bound-plan.14188.v1'
 contract['base_runner_version']=version
 contract['base_runner_path']=str(base_path.resolve())
 contract['base_runner_sha256']=base_sha
 contract['specialized_event_guard_sha256']=hashlib.sha256(specialized.encode('utf-8')).hexdigest().upper()
 contract['manifest_adapter_path']=str(Path(__file__).resolve())
 contract['manifest_adapter_sha256']=sha(__file__)
 contract['manifest_verifier_path']=str(VERIFIER.resolve())
 contract['manifest_verifier_sha256']=VERIFIER_SHA
 contract['recovery_manifest_path']=str(Path(manifest_path).resolve())
 contract['recovery_manifest_sha256']=str(manifest_sha).upper()
 contract['recovery_context_admission']=admitted
 contract['effective_census_path']=str(base.simple.CENSUS.resolve())
 contract['effective_census_sha256']=sha(base.simple.CENSUS)
 contract['pins'][str(base_path.resolve())]=base_sha
 contract['pins'][str(Path(__file__).resolve())]=sha(__file__)
 contract['pins'][str(VERIFIER.resolve())]=VERIFIER_SHA
 contract['pins'][str(Path(manifest_path).resolve())]=str(manifest_sha).upper()
 contract['pins'][str(base.simple.CENSUS.resolve())]=sha(base.simple.CENSUS)
 for item in admitted['artifacts'].values():contract['pins'][item['path']]=item['sha256']
 contract['requested_launch_contract']={'fps_max':30,'windowed':True,'width':1280,'height':720,
  'source':'hash-pinned recovery manifest plus owned-helper launch/readback'}
 contract['execution_allowed_by_manifest']=admitted['execution_allowed'] is True
 contract['acceptance']=False
 return contract

def execute(plan_path,plan_sha,manifest_path,manifest_sha):
 require(sha(plan_path)==str(plan_sha).upper(),'Reviewed plan hash mismatch')
 plan=json.loads(Path(plan_path).read_text(encoding='utf-8'))
 require(plan.get('schema')=='named-weapon-attachment-manifest-bound-plan.14188.v1','Wrong manifest-bound plan schema')
 require(Path(plan.get('recovery_manifest_path','')).resolve()==Path(manifest_path).resolve()
  and plan.get('recovery_manifest_sha256')==str(manifest_sha).upper(),
  'Execution manifest differs from reviewed plan')
 base,verifier,base_path,base_sha,specialized_sha=load_base(plan['base_runner_version'])
 admitted=bind(base,verifier,manifest_path,manifest_sha)
 require(admitted.get('execution_allowed') is True,'Recovery manifest is historical or execution-disabled')
 require(plan.get('base_runner_path')==str(base_path.resolve()) and plan.get('base_runner_sha256')==base_sha
  and plan.get('specialized_event_guard_sha256')==specialized_sha,
  'Loaded frozen caller/specialized event guard differs from plan')
 require(plan.get('effective_census_path')==str(base.simple.CENSUS.resolve())
  and plan.get('effective_census_sha256')==sha(base.simple.CENSUS),
  'Effective census collector differs from reviewed plan')
 require(plan.get('manifest_adapter_path')==str(Path(__file__).resolve())
  and plan.get('manifest_verifier_path')==str(VERIFIER.resolve())
  and plan.get('manifest_adapter_sha256')==sha(__file__)
  and plan.get('manifest_verifier_sha256')==sha(VERIFIER),
  'Manifest adapter/verifier changed')
 require(plan.get('pins') is not None and all(sha(p)==h for p,h in plan['pins'].items()),
  'One or more reviewed execution pins changed')
 # Base execute recomputes prepare(...) == plan before its first external action.
 # Install that one manifest-aware prepare adapter for the duration of the call.
 old_prepare=base.prepare
 def admitted_prepare(*args,**kwargs):
  regenerated=prepare(base,verifier,plan['base_runner_version'],manifest_path,manifest_sha,*args,**kwargs)
  return regenerated
 base.prepare=admitted_prepare
 try:
  return base.execute(Path(plan_path),str(plan_sha).upper())
 finally:
  base.prepare=old_prepare

def main():
 p=argparse.ArgumentParser();p.add_argument('--base-runner',choices=['v19','v20'],required=True)
 p.add_argument('--recovery-manifest',type=Path,required=True);p.add_argument('--recovery-manifest-sha256',required=True)
 p.add_argument('--plan',type=Path,required=True);p.add_argument('--plan-sha256')
 p.add_argument('--out',type=Path);p.add_argument('--demo',type=Path);p.add_argument('--demo-sha256')
 p.add_argument('--schedule',type=Path);p.add_argument('--kind',choices=['genuine','candidate','diagnostic'])
 p.add_argument('--source-kind',choices=['standard','genuine_recording_diagnostic'],default='standard')
 p.add_argument('--proof',type=Path);p.add_argument('--proof-sha256');p.add_argument('--execute',action='store_true');a=p.parse_args()
 base,verifier,_,_,_=load_base(a.base_runner);bind(base,verifier,a.recovery_manifest,a.recovery_manifest_sha256)
 if a.execute:
  require(a.plan_sha256,'Reviewed plan SHA256 required');execute(a.plan,a.plan_sha256,a.recovery_manifest,a.recovery_manifest_sha256)
 else:
  require(all([a.out,a.demo,a.demo_sha256,a.schedule,a.kind,a.proof,a.proof_sha256]),'All explicit preparation inputs are required')
  result=prepare(base,verifier,a.base_runner,a.recovery_manifest,a.recovery_manifest_sha256,a.out,a.demo,a.demo_sha256,a.schedule,a.kind,a.proof,a.proof_sha256,a.source_kind)
  a.plan.write_text(json.dumps(result,indent=2)+'\\n',encoding='utf-8')
  print(json.dumps({'plan':str(a.plan),'sha256':sha(a.plan),'native_execution':False,
   'execution_allowed':result['execution_allowed_by_manifest']}))
if __name__=='__main__':main()
