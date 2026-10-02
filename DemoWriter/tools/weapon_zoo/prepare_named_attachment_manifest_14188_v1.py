"""Prepare-only CLI for hash-pinned attachment recovery plans; never launches CS2."""
from pathlib import Path
import argparse, hashlib, importlib.util, json, sys
ROOT=Path('C:/demoparser/DemoWriter')
ADAPTER=ROOT/'tools/weapon_zoo/run_named_attachment_with_recovery_manifest_14188_v1.py'

def load_adapter():
 spec=importlib.util.spec_from_file_location('attachment_manifest_adapter_prepare_cli',ADAPTER)
 module=importlib.util.module_from_spec(spec);sys.modules[spec.name]=module;spec.loader.exec_module(module);return module

def write_plan(path,plan):
 path=Path(path)
 if path.exists():raise FileExistsError('Refusing to overwrite a prepared plan')
 path.parent.mkdir(parents=True,exist_ok=True)
 payload=(json.dumps(plan,indent=2,allow_nan=False)+'\n').encode('utf-8')
 with path.open('xb') as f:f.write(payload)
 return hashlib.sha256(payload).hexdigest().upper()

def prepare(args):
 adapter=load_adapter();base,verifier,*_=adapter.load_base(args.base_runner)
 adapter.bind(base,verifier,args.recovery_manifest,args.recovery_manifest_sha256)
 plan=adapter.prepare(base,verifier,args.base_runner,args.recovery_manifest,args.recovery_manifest_sha256,
  args.out,args.demo,args.demo_sha256,args.schedule,args.kind,args.proof,args.proof_sha256,args.source_kind)
 digest=write_plan(args.plan,plan)
 return {'schema':'named-weapon-attachment-plan-prepare-receipt.14188.v1','plan':str(args.plan.resolve()),
  'sha256':digest,'native_execution':False,'execution_allowed':plan['execution_allowed_by_manifest']}

def main():
 p=argparse.ArgumentParser();p.add_argument('--base-runner',choices=['v19','v20'],required=True)
 p.add_argument('--recovery-manifest',type=Path,required=True);p.add_argument('--recovery-manifest-sha256',required=True)
 p.add_argument('--plan',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
 p.add_argument('--demo',type=Path,required=True);p.add_argument('--demo-sha256',required=True)
 p.add_argument('--schedule',type=Path,required=True);p.add_argument('--kind',choices=['genuine','candidate','diagnostic'],required=True)
 p.add_argument('--source-kind',choices=['standard','genuine_recording_diagnostic'],default='standard')
 p.add_argument('--proof',type=Path,required=True);p.add_argument('--proof-sha256',required=True)
 print(json.dumps(prepare(p.parse_args())))
if __name__=='__main__':main()
