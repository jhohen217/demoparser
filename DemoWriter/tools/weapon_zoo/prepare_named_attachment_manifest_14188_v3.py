"""Prepare-only CLI for additive root-only diagnostic plans; never launches CS2."""
from pathlib import Path
import argparse, hashlib, importlib.util, json, sys
ROOT=Path('C:/demoparser/DemoWriter')
ADAPTER=ROOT/'tools/weapon_zoo/run_named_attachment_with_recovery_manifest_14188_v3.py'
def load_adapter():
    spec=importlib.util.spec_from_file_location('attachment_manifest_adapter_prepare_v3_cli',ADAPTER)
    mod=importlib.util.module_from_spec(spec);sys.modules[spec.name]=mod;spec.loader.exec_module(mod);return mod
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()
def main():
    p=argparse.ArgumentParser();p.add_argument('--base-runner',choices=['v19','v20'],required=True)
    p.add_argument('--recovery-manifest',type=Path,required=True);p.add_argument('--recovery-manifest-sha256',required=True)
    p.add_argument('--plan',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--demo',type=Path,required=True);p.add_argument('--demo-sha256',required=True)
    p.add_argument('--schedule',type=Path,required=True);p.add_argument('--kind',choices=['genuine','candidate','diagnostic'],required=True)
    p.add_argument('--source-kind',choices=['standard','genuine_recording_diagnostic'],default='standard')
    p.add_argument('--proof',type=Path,required=True);p.add_argument('--proof-sha256',required=True)
    a=p.parse_args();adapter=load_adapter();v2,startup,metric=adapter.modules();v1,_=v2._modules()
    base,verifier,*_=adapter.load_base(a.base_runner);v1.bind(base,verifier,a.recovery_manifest,a.recovery_manifest_sha256)
    plan=adapter.prepare(base,verifier,a.base_runner,a.recovery_manifest,a.recovery_manifest_sha256,a.out,a.demo,a.demo_sha256,
        a.schedule,a.kind,a.proof,a.proof_sha256,a.source_kind)
    if a.plan.exists():raise FileExistsError('Refusing to overwrite prepared plan')
    a.plan.parent.mkdir(parents=True,exist_ok=True);payload=(json.dumps(plan,indent=2,allow_nan=False)+'\n').encode('utf-8')
    with a.plan.open('xb') as f:f.write(payload)
    print(json.dumps({'schema':'named-weapon-attachment-plan-prepare-receipt.14188.v3','plan':str(a.plan.resolve()),
       'sha256':hashlib.sha256(payload).hexdigest().upper(),'native_execution':False,'acceptance':False}))
if __name__=='__main__':main()
