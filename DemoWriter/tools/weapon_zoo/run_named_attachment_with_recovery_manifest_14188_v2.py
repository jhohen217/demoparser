"""V2 additive recovery adapter: V1 manifest binding plus typed startup tick 0/1.

The frozen V19/V20 callers, their measurement code, and all cleanup code remain
unchanged. Only the existing first-load startup callback is rebound to the
source-pinned adapter in attachment_startup_tick01_14188_v1.py.
"""
from pathlib import Path
import argparse, hashlib, importlib.util, json, sys

ROOT = Path('C:/demoparser/DemoWriter')
V1_PATH = ROOT / 'tools/weapon_zoo/run_named_attachment_with_recovery_manifest_14188_v1.py'
V1_SHA = '2951F00DA7C8F0C71A7475E07F7669CDA53E0C1AAF9CBC6213A96A9F29F9E2C9'
STARTUP_PATH = ROOT / 'tools/weapon_zoo/attachment_startup_tick01_14188_v1.py'
STARTUP_SHA = '0DE2508E4F48935E67A1BFC40674A4D64A51FBFE0E55217F816FFC50E27FF069'

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()

def require(ok, message):
    if not ok:
        raise ValueError(message)

def load_file(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module

def _modules():
    require(sha(V1_PATH) == V1_SHA, 'Frozen V1 manifest adapter changed')
    require(sha(STARTUP_PATH) == STARTUP_SHA, 'Tick 0/1 startup adapter changed')
    v1 = load_file(V1_PATH, 'attachment_manifest_adapter_v1_for_v2')
    startup = load_file(STARTUP_PATH, 'attachment_startup_tick01')
    return v1, startup

def _install(base, startup):
    require(hasattr(base, 'parent') and hasattr(base.parent, 'cadence') and
            callable(getattr(base.parent.cadence, 'startup', None)),
            'Frozen caller startup entrypoint is unavailable')
    base.parent.cadence.startup = startup.pause_first_load

def load_base(version):
    v1, startup = _modules()
    base, *rest = v1.load_base(version)
    _install(base, startup)
    return base, *rest

def prepare(base, verifier, version, manifest_path, manifest_sha, out, demo, demo_sha,
            schedule, kind, proof, proof_sha, source_kind='standard'):
    v1, startup = _modules()
    _install(base, startup)
    # Use the frozen V1 contract and its full recovery/input pins unchanged.
    contract = v1.prepare(base, verifier, version, manifest_path, manifest_sha, out,
                          demo, demo_sha, schedule, kind, proof, proof_sha, source_kind)
    contract['startup_adapter_path'] = str(STARTUP_PATH.resolve())
    contract['startup_adapter_sha256'] = STARTUP_SHA
    contract['startup_claimed_tick_contract'] = [0, 1]
    contract['startup_adapter_contract_version'] = 2
    contract['pins'][str(STARTUP_PATH.resolve())] = STARTUP_SHA
    contract['pins'][str(V1_PATH.resolve())] = V1_SHA
    contract['pins'][str(Path(__file__).resolve())] = sha(__file__)
    contract['manifest_adapter_v2_path'] = str(Path(__file__).resolve())
    contract['manifest_adapter_v2_sha256'] = sha(__file__)
    return contract

def execute(plan_path, plan_sha, manifest_path, manifest_sha):
    v1, startup = _modules()
    require(sha(plan_path) == str(plan_sha).upper(), 'Reviewed V2 plan hash mismatch')
    plan = json.loads(Path(plan_path).read_text(encoding='utf-8'))
    require(plan.get('schema') == 'named-weapon-attachment-manifest-bound-plan.14188.v1', 'Wrong frozen base plan schema')
    require(plan.get('startup_adapter_path') == str(STARTUP_PATH.resolve()) and
            plan.get('startup_adapter_sha256') == STARTUP_SHA and plan.get('startup_claimed_tick_contract') == [0, 1],
            'Startup adapter contract differs from reviewed plan')
    require(plan.get('manifest_adapter_v2_path') == str(Path(__file__).resolve()) and
            plan.get('manifest_adapter_v2_sha256') == sha(__file__), 'V2 adapter source changed')
    old_load, old_prepare = v1.load_base, v1.prepare
    def installed_load(version):
        base, *rest = old_load(version)
        _install(base, startup)
        return base, *rest
    def installed_prepare(*args, **kwargs):
        # V1.execute calls this again through the frozen base execute path.
        base = args[0]
        version = args[2]
        manifest_p, manifest_h = args[3], args[4]
        return prepare(base, args[1], version, manifest_p, manifest_h, *args[5:], **kwargs)
    v1.load_base = installed_load
    v1.prepare = installed_prepare
    try:
        return v1.execute(plan_path, plan_sha, manifest_path, manifest_sha)
    finally:
        v1.load_base, v1.prepare = old_load, old_prepare

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--base-runner', choices=['v19', 'v20'], required=True)
    p.add_argument('--recovery-manifest', type=Path, required=True)
    p.add_argument('--recovery-manifest-sha256', required=True)
    p.add_argument('--plan', type=Path, required=True)
    p.add_argument('--plan-sha256')
    p.add_argument('--out', type=Path); p.add_argument('--demo', type=Path); p.add_argument('--demo-sha256')
    p.add_argument('--schedule', type=Path); p.add_argument('--kind', choices=['genuine', 'candidate', 'diagnostic'])
    p.add_argument('--source-kind', choices=['standard', 'genuine_recording_diagnostic'], default='standard')
    p.add_argument('--proof', type=Path); p.add_argument('--proof-sha256'); p.add_argument('--execute', action='store_true')
    a = p.parse_args()
    v1, startup = _modules()
    base, verifier, *_ = load_base(a.base_runner)
    v1.bind(base, verifier, a.recovery_manifest, a.recovery_manifest_sha256)
    if a.execute:
        require(a.plan_sha256, 'Reviewed plan SHA256 required')
        execute(a.plan, a.plan_sha256, a.recovery_manifest, a.recovery_manifest_sha256)
    else:
        require(all([a.out, a.demo, a.demo_sha256, a.schedule, a.kind, a.proof, a.proof_sha256]),
                'All explicit preparation inputs are required')
        result = prepare(base, verifier, a.base_runner, a.recovery_manifest, a.recovery_manifest_sha256,
                         a.out, a.demo, a.demo_sha256, a.schedule, a.kind, a.proof, a.proof_sha256, a.source_kind)
        if a.plan.exists(): raise FileExistsError('Refusing to overwrite prepared plan')
        a.plan.parent.mkdir(parents=True, exist_ok=True)
        a.plan.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n', encoding='utf-8')
        print(json.dumps({'plan': str(a.plan.resolve()), 'sha256': sha(a.plan), 'native_execution': False,
                          'execution_allowed': result['execution_allowed_by_manifest']}))

if __name__ == '__main__':
    main()
