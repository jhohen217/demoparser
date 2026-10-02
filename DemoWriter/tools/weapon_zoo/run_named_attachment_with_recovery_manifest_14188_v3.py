"""Additive startup+named-root diagnostic adapter for frozen Attachment19/20.

The pinned runner and original stream flags stay intact. The sole capture
specialization permits a weapon-only named `weapon` root when other weapon
bones remain invalid; body anchors and all original identity/clock checks stay
strict. Every omitted bone remains listed in the receipt.
"""
from pathlib import Path
import argparse, hashlib, json, sys

ROOT=Path('C:/demoparser/DemoWriter')
V2_PATH=ROOT/'tools/weapon_zoo/run_named_attachment_with_recovery_manifest_14188_v2.py'
V2_SHA='F804D53C4A86A64FF4554B09EDE82A40679FE07149AD72ECFD53CBF23901CAD1'
ROOT_METRIC_PATH=ROOT/'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1/audit_named_weapon_root_only_14188_v1.py'
ROOT_METRIC_SHA='4ADD0B96732825ECD5E327204042A4AE3A793499D9CAC40015C28E30D38E0639'

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()
def require(ok,msg):
    if not ok:raise ValueError(msg)

def modules():
    require(sha(V2_PATH)==V2_SHA,'Frozen V2 startup adapter changed')
    v2,startup=v2load()
    require(sha(ROOT_METRIC_PATH)==ROOT_METRIC_SHA,'Named root-only metric helper changed')
    metric=v2.load_file(ROOT_METRIC_PATH,'attachment_root_only_metric_v1')
    return v2,startup,metric

def v2load():
    import importlib.util
    spec=importlib.util.spec_from_file_location('attachment_manifest_adapter_v2_for_v3',V2_PATH)
    mod=importlib.util.module_from_spec(spec);sys.modules[spec.name]=mod;spec.loader.exec_module(mod)
    return mod,mod._modules()[1]

def load_base(version):
    v2,startup,root_metric=modules();v1,verifier=v2._modules()[0],None
    # Reload the verifier under the same pinned path used by V1.
    verifier=v2.load_file(v1.VERIFIER,'manifest_recovery_verifier_v3')
    require(version in v1.BASES,'Only frozen V19/V20 callers are supported')
    path,pinned=v1.BASES[version];source=path.read_text(encoding='utf-8')
    require(sha(path)==pinned,'Frozen base caller hash changed')
    old_event="state['latest_all_nvidia_provider_event']['record_id']==76139"
    new_event="state['latest_all_nvidia_provider_event']['record_id']==plan['recovery_context_admission']['expected_nvidia_event_record_id']"
    require(source.count(old_event)==1,'Expected single legacy event guard not found')
    event_source=source.replace(old_event,new_event)
    old_capture="        require(measured['all_bones_valid'],'Incomplete exact-target pose');return measured"
    new_capture="        if measured.get('all_bones_valid') is not True:\n            root_only_capture.qualify_capture(measured,row,manifest)\n        return measured"
    require(event_source.count(old_capture)==1,'Expected exact capture validity guard not found')
    specialized=event_source.replace(old_capture,new_capture)
    require(specialized.count(new_capture)==1 and old_capture not in specialized,'Capture specialization differs')
    import importlib.util
    spec=importlib.util.spec_from_file_location('root_metric_base_'+version,path)
    base=importlib.util.module_from_spec(spec);sys.modules[spec.name]=base
    exec(compile(specialized,str(path),'exec'),base.__dict__)
    v2._install(base,startup)
    base.root_only_capture=root_metric
    base.bone_metric=root_metric
    base.root_only_runner_specialized_sha256=hashlib.sha256(specialized.encode('utf-8')).hexdigest().upper()
    event_sha=hashlib.sha256(event_source.encode('utf-8')).hexdigest().upper()
    return base,verifier,path,pinned,event_sha

def prepare(base,verifier,version,manifest_path,manifest_sha,out,demo,demo_sha,schedule,kind,proof,proof_sha,source_kind='standard'):
    require(kind=='diagnostic','Named-root-only capture is diagnostic-only')
    v2,startup,root_metric=modules()
    v1,_=v2._modules()
    contract=v2.prepare(base,verifier,version,manifest_path,manifest_sha,out,demo,demo_sha,schedule,kind,proof,proof_sha,source_kind)
    contract['root_only_metric_path']=str(ROOT_METRIC_PATH.resolve())
    contract['root_only_metric_sha256']=ROOT_METRIC_SHA
    contract['root_only_capture_contract']='weapon-only unique valid finite named weapon bone; original all_bones_valid and all invalid bone indices/names retained'
    contract['root_only_runner_specialized_sha256']=getattr(base,'root_only_runner_specialized_sha256')
    contract['root_only_physical_acceptance']=False
    contract['pins'][str(ROOT_METRIC_PATH.resolve())]=ROOT_METRIC_SHA
    contract['pins'][str(V2_PATH.resolve())]=V2_SHA
    contract['pins'][str(Path(__file__).resolve())]=sha(__file__)
    contract['manifest_adapter_v3_path']=str(Path(__file__).resolve())
    contract['manifest_adapter_v3_sha256']=sha(__file__)
    return contract

def _execute(plan_path,plan_sha,manifest_path,manifest_sha):
    v2,startup,root_metric=modules();v1,_=v2._modules()
    old_load,old_prepare=v1.load_base,v1.prepare
    def installed_load(version):return load_base(version)
    def installed_prepare(*args,**kwargs):
        base,verifier,version,mp,mh,*rest=args
        return prepare(base,verifier,version,mp,mh,*rest,**kwargs)
    v1.load_base=installed_load;v1.prepare=installed_prepare
    try:
        require(sha(plan_path)==str(plan_sha).upper(),'Reviewed plan hash mismatch')
        plan=json.loads(Path(plan_path).read_text(encoding='utf-8'))
        require(plan.get('kind')=='diagnostic','Named-root-only capture is diagnostic-only')
        require(plan.get('root_only_metric_path')==str(ROOT_METRIC_PATH.resolve()) and
                plan.get('root_only_metric_sha256')==ROOT_METRIC_SHA and
                plan.get('root_only_physical_acceptance') is False,'Root-only plan contract differs')
        require(plan.get('manifest_adapter_v3_path')==str(Path(__file__).resolve()) and
                plan.get('manifest_adapter_v3_sha256')==sha(__file__),'V3 adapter source changed')
        require(plan.get('pins') and all(sha(p)==h for p,h in plan['pins'].items()),'A pinned input changed')
        return v1.execute(plan_path,plan_sha,manifest_path,manifest_sha)
    finally:
        v1.load_base,v1.prepare=old_load,old_prepare

def main():
    p=argparse.ArgumentParser();p.add_argument('--base-runner',choices=['v19','v20'],required=True)
    p.add_argument('--recovery-manifest',type=Path,required=True);p.add_argument('--recovery-manifest-sha256',required=True)
    p.add_argument('--plan',type=Path,required=True);p.add_argument('--plan-sha256')
    p.add_argument('--out',type=Path);p.add_argument('--demo',type=Path);p.add_argument('--demo-sha256')
    p.add_argument('--schedule',type=Path);p.add_argument('--kind',choices=['genuine','candidate','diagnostic'])
    p.add_argument('--source-kind',choices=['standard','genuine_recording_diagnostic'],default='standard')
    p.add_argument('--proof',type=Path);p.add_argument('--proof-sha256');p.add_argument('--execute',action='store_true');a=p.parse_args()
    v2,startup,root_metric=modules();v1,_=v2._modules()
    base,verifier,*_=load_base(a.base_runner);v1.bind(base,verifier,a.recovery_manifest,a.recovery_manifest_sha256)
    if a.execute:
        require(a.plan_sha256,'Reviewed plan SHA256 required')
        _execute(a.plan,a.plan_sha256,a.recovery_manifest,a.recovery_manifest_sha256)
    else:
        require(all([a.out,a.demo,a.demo_sha256,a.schedule,a.kind,a.proof,a.proof_sha256]),'Explicit prepare inputs required')
        result=prepare(base,verifier,a.base_runner,a.recovery_manifest,a.recovery_manifest_sha256,a.out,a.demo,a.demo_sha256,
                       a.schedule,a.kind,a.proof,a.proof_sha256,a.source_kind)
        if a.plan.exists():raise FileExistsError('Refusing to overwrite prepared plan')
        a.plan.parent.mkdir(parents=True,exist_ok=True);a.plan.write_text(json.dumps(result,indent=2,allow_nan=False)+'\n',encoding='utf-8')
        print(json.dumps({'plan':str(a.plan.resolve()),'sha256':sha(a.plan),'native_execution':False,'acceptance':False}))
if __name__=='__main__':main()
