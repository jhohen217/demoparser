"""Cumulative CPU-rebuild admission composed with the maintained V3 backend.

FC0E is recomputed only for its original 8D278 demo. A new demo is admitted
by its actual cumulative audit, never by transplanting the old native receipt.
No runtime, capture, clock, owner, cleanup or physical acceptance gate changes.
"""
from pathlib import Path
import argparse, hashlib, importlib.util, json, sys
ROOT=Path('C:/demoparser/DemoWriter');HERE=Path(__file__).resolve().parent
V3=ROOT/'tools/weapon_zoo/run_named_attachment_with_recovery_manifest_14188_v3.py'
V3_SHA='87CC8F31D0498DBBCD3B8B7B3F927E2634D00EC452DC50A87B9D7896449CE477'
ADMISSION=ROOT/'tools/weapon_zoo/admit_cumulative_attachment_diagnostic_14188_v1.py'
ADMISSION_SHA='3380BDE8726AC059D0E2E2C4EAEC9CDD07E259CAD16E78843A69765F01AC9107'
BASE=ROOT/'.scratch/final-graft-cumulative-v5-root/wF2/old-demo-engine-recipes.dem'
BASE_SHA='8D2786715221E29F49DE4C7B2AD668CCA753B57EA7A71B27789CB31DAA490893'
BASE_PROOF=ROOT/'.scratch/final-14188-backward-hud-world-v4-root/validation-receipt.json'
BASE_PROOF_SHA='FC0E4497622DED46EE90D84F0E4C8567FFF30EE4C3C75AC0E7D016C752DCD511'
BASE_SCHEDULE=ROOT/'reports/build-transition-14188-20261001/two-tick-geometry-cpu-checkpoint-v1/attachment15-awp-root-schedule.json'
BASE_SCHEDULE_SHA='6FB761C1AB55F877439AD9C0798B0ADBEF1CD7FB74D2ABCE155B0D5585B5226A'
SOURCE_KIND='cumulative_rebuild_diagnostic'

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def require(ok,msg):
    if not ok:raise ValueError(msg)
def load(p,name):
    s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
require(sha(V3)==V3_SHA,'Maintained V3 backend changed')
require(sha(ADMISSION)==ADMISSION_SHA,'Cumulative admission source changed')
v3=load(V3,'cumulative_maintained_v3');admission=load(ADMISSION,'cumulative_rebuild_admission')
ORIGINAL_V3_PREPARE=v3.prepare
initial_v2,_,_=v3.modules();initial_v1,_=initial_v2._modules();ORIGINAL_V1_PREPARE=initial_v1.prepare

def prepare(base,verifier,version,mp,mh,out,demo,demo_sha,schedule,kind,proof,proof_sha,source_kind=SOURCE_KIND):
    require(sha(ADMISSION)==ADMISSION_SHA,'Cumulative admission source changed')
    require(version=='v20' and kind=='diagnostic' and source_kind==SOURCE_KIND,'Only cumulative diagnostic V20 geometry is admitted')
    require(Path(demo).resolve()!=BASE.resolve(),'Original demo is not a new cumulative rebuild')
    admitted=admission.verify(proof,proof_sha,demo,demo_sha)
    require(sha(BASE_SCHEDULE)==BASE_SCHEDULE_SHA,'Original single-sample geometry schedule changed')
    actual=json.loads(Path(schedule).read_text());expected=json.loads(BASE_SCHEDULE.read_text())
    expected['mapping_proof']={'path':str(Path(proof).resolve()),'sha256':str(proof_sha).upper()}
    require(actual==expected,'Only original direct1549 source326/two-repeat scope with new cumulative mapping proof is admitted')
    # Re-enter the real maintained preparation chain against the original demo
    # and original native proof. Those artifacts remain ancestry only.
    v2,_,_=v3.modules();v1,_=v2._modules();old=v1.prepare;v1.prepare=ORIGINAL_V1_PREPARE
    try:
        plan=ORIGINAL_V3_PREPARE(base,verifier,version,mp,mh,out,BASE,BASE_SHA,BASE_SCHEDULE,'diagnostic',BASE_PROOF,BASE_PROOF_SHA,'standard')
    finally:v1.prepare=old
    require(plan['candidate']==str(BASE.resolve()) and plan['candidate_sha256']==BASE_SHA,'Original native proof was not confined to original demo')
    require(plan['startup_claimed_tick_contract']==[0,1] and plan['root_only_physical_acceptance'] is False and plan['requested_launch_contract']=={'fps_max':30,'windowed':True,'width':1280,'height':720,'source':'hash-pinned recovery manifest plus owned-helper launch/readback'},'Maintained startup/runtime/root-only contract differs')
    require(plan['recovery_context_admission']['expected_nvidia_event_record_id']==76277,'Current recovery event differs')
    plan.update(candidate=str(Path(demo).resolve()),candidate_sha256=str(demo_sha).upper(),schedule=str(Path(schedule).resolve()),proof=str(Path(proof).resolve()),proof_sha256=str(proof_sha).upper(),source_kind=SOURCE_KIND,
        cumulative_rebuild_admission=admitted,original_only_ancestry={'candidate':str(BASE.resolve()),'candidate_sha256':BASE_SHA,'proof':str(BASE_PROOF.resolve()),'proof_sha256':BASE_PROOF_SHA,'scope':'Original 8D278 only; not a native validation of the rebuilt demo'},native_success_inherited=False,full_noimage_validation_passed=False,acceptance=False,
        cumulative_adapter_path=str(Path(__file__).resolve()),cumulative_adapter_sha256=sha(__file__),cumulative_admission_path=str(ADMISSION.resolve()),cumulative_admission_sha256=sha(ADMISSION))
    plan['pins'].update(admitted['source_pins'])
    for p in (ADMISSION,Path(__file__),Path(schedule),Path(proof),Path(demo)):plan['pins'][str(p.resolve())]=sha(p)
    return plan

def execute(plan_path,plan_sha,mp,mh):
    require(sha(plan_path)==str(plan_sha).upper(),'Reviewed cumulative plan changed')
    p=json.loads(Path(plan_path).read_text())
    require(p.get('source_kind')==SOURCE_KIND and p.get('kind')=='diagnostic' and p.get('native_success_inherited') is False and p.get('full_noimage_validation_passed') is False and p.get('acceptance') is False,'Cumulative plan scope overclaims')
    require(p.get('cumulative_adapter_sha256')==sha(__file__) and p.get('cumulative_admission_sha256')==sha(ADMISSION),'Cumulative sources changed')
    require(p.get('pins') and all(sha(path)==h for path,h in p['pins'].items()),'Cumulative pinned input changed')
    old=v3.prepare;v3.prepare=prepare
    try:return v3._execute(plan_path,plan_sha,mp,mh)
    finally:v3.prepare=old

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--recovery-manifest',type=Path,required=True);ap.add_argument('--recovery-manifest-sha256',required=True)
    ap.add_argument('--plan',type=Path,required=True);ap.add_argument('--plan-sha256');ap.add_argument('--out',type=Path);ap.add_argument('--demo',type=Path);ap.add_argument('--demo-sha256')
    ap.add_argument('--schedule',type=Path);ap.add_argument('--proof',type=Path);ap.add_argument('--proof-sha256');ap.add_argument('--execute',action='store_true');a=ap.parse_args()
    if a.execute:
        require(a.plan_sha256,'Reviewed plan hash required');execute(a.plan,a.plan_sha256,a.recovery_manifest,a.recovery_manifest_sha256)
    else:
        require(all([a.out,a.demo,a.demo_sha256,a.schedule,a.proof,a.proof_sha256]),'Explicit cumulative inputs required')
        base,verifier,*_=v3.load_base('v20');v2,_,_=v3.modules();v1,_=v2._modules();v1.bind(base,verifier,a.recovery_manifest,a.recovery_manifest_sha256)
        p=prepare(base,verifier,'v20',a.recovery_manifest,a.recovery_manifest_sha256,a.out,a.demo,a.demo_sha256,a.schedule,'diagnostic',a.proof,a.proof_sha256)
        with a.plan.open('x',encoding='utf-8') as f:json.dump(p,f,indent=2,allow_nan=False);f.write('\n')
        print(json.dumps({'plan':str(a.plan),'sha256':sha(a.plan),'native_execution':False,'acceptance':False}))
if __name__=='__main__':main()
