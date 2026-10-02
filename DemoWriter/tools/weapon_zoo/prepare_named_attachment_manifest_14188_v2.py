"""Prepare-only CLI for additive tick-0/1 startup plans; never launches CS2."""
from pathlib import Path
import argparse, hashlib, importlib.util, json, sys

ROOT = Path('C:/demoparser/DemoWriter')
ADAPTER = ROOT / 'tools/weapon_zoo/run_named_attachment_with_recovery_manifest_14188_v2.py'

def load_adapter():
    spec = importlib.util.spec_from_file_location('attachment_manifest_adapter_prepare_v2_cli', ADAPTER)
    module = importlib.util.module_from_spec(spec); sys.modules[spec.name] = module; spec.loader.exec_module(module)
    return module

def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()

def prepare(args):
    adapter = load_adapter(); v1, startup = adapter._modules()
    base, verifier, *_ = adapter.load_base(args.base_runner)
    v1.bind(base, verifier, args.recovery_manifest, args.recovery_manifest_sha256)
    plan = adapter.prepare(base, verifier, args.base_runner, args.recovery_manifest,
        args.recovery_manifest_sha256, args.out, args.demo, args.demo_sha256,
        args.schedule, args.kind, args.proof, args.proof_sha256, args.source_kind)
    payload = (json.dumps(plan, indent=2, allow_nan=False) + '\n').encode('utf-8')
    args.plan.parent.mkdir(parents=True, exist_ok=True)
    with args.plan.open('xb') as f: f.write(payload)
    return {'schema':'named-weapon-attachment-plan-prepare-receipt.14188.v2',
        'plan':str(args.plan.resolve()),'sha256':hashlib.sha256(payload).hexdigest().upper(),
        'native_execution':False,'execution_allowed':plan['execution_allowed_by_manifest']}

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--base-runner',choices=['v19','v20'],required=True)
    p.add_argument('--recovery-manifest',type=Path,required=True);p.add_argument('--recovery-manifest-sha256',required=True)
    p.add_argument('--plan',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--demo',type=Path,required=True);p.add_argument('--demo-sha256',required=True)
    p.add_argument('--schedule',type=Path,required=True);p.add_argument('--kind',choices=['genuine','candidate','diagnostic'],required=True)
    p.add_argument('--source-kind',choices=['standard','genuine_recording_diagnostic'],default='standard')
    p.add_argument('--proof',type=Path,required=True);p.add_argument('--proof-sha256',required=True)
    print(json.dumps(prepare(p.parse_args())))
if __name__=='__main__': main()
