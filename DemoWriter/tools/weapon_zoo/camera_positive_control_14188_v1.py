"""Bounded HLAE camera positive-control adapter for the strict 1549 body gate.

It runs the maintained camera CLI without --tick after the normal reciprocal
selector has admitted target 326.  The camera acknowledgement is recorded as a
camera callback only; it is not treated as visibility or pose evidence.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GATE_PATH = ROOT / 'tools/weapon_zoo/run_systemic_body_native_gate_14188_v2.py'
GATE_SHA = '2FAEC3168A0C784F71070F2F2F757A2070F0A3B1DF37B033EDCBC690E8065A7D'
CAMERA_CLI = Path('B:/S2DVR_av/scripts/hlae-camera.py')
CAMERA_CLI_SHA = '343AABA366C7C4C0C2FB525E156D1D538CD0A69CFB03F76B3902D0218FB1C799'
CAMERA_JS = Path('B:/S2DVR_av/scripts/hlae/nsg_cam.js')
CAMERA_JS_SHA = '5441B690EA623D55BB24DDDEB154611506AB96408E1719D0BC588B283EEB6B52'
NAMES = ROOT / 'tools/weapon_zoo/read_owned_controller_names_14188_v3.py'
NAMES_SHA = '9A5EF9540ED66E75E7F4DF3CB25018259FBDA6F7F7AF32DEDF06F70E4D58E6B5'
SELECTOR = ROOT / 'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1/select_reciprocal_named_chase_14188_v3.py'
SELECTOR_SHA = '9645E3CFE2C81A55E24F8BADF7D40D8B4B944B3CD24F5CF420550567697CD024'
PORT = 31402
TARGET = 326
TICK = 1549
SCHEMA = 'systemic-body-camera-positive-control.14188.v1'


def sha(path: Path | str) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest().upper()


def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    require(spec is not None and spec.loader is not None, 'Cannot load pinned module: ' + str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def camera_argv(python: str, cli: Path, target: int, stage: Path) -> list[str]:
    require(type(target) is int and target == TARGET, 'Camera control is pinned to pawn 326')
    argv = [python, str(cli), str(target), 'side', '--port', str(PORT),
            '--timeout', '8', '--stage', str(stage)]
    require('--tick' not in argv and '--fixed' not in argv, 'Camera probe must not seek or use a fixed view')
    return argv


def validate_ack(raw: str | dict, *, tick: int = TICK, target: int = TARGET) -> dict:
    state = json.loads(raw) if isinstance(raw, str) else raw
    require(type(state) is dict, 'Camera CLI output must be one JSON object')
    require(type(state.get('tick')) is int and state['tick'] == tick,
            'Rendered camera acknowledgement is at another public tick')
    require(state.get('paused') is True, 'Rendered camera acknowledgement is not paused')
    require(type(state.get('pawn')) is int and state['pawn'] == target,
            'Rendered camera acknowledgement names another pawn')
    require(state.get('mode') == 'look' and state.get('tracking') is True,
            'Rendered camera acknowledgement is not the requested tracked look view')
    view = state.get('view')
    require(type(view) is dict and all(type(view.get(k)) in (int, float) and math.isfinite(view[k])
                                       for k in ('x', 'y', 'z', 'rX', 'rY', 'rZ')),
            'Camera acknowledgement lacks a finite six-component rendered view')
    require(state.get('acknowledgement') == 'ready', 'Camera CLI did not return READY acknowledgement')
    return state


def validate_identity(record: dict, census: dict, expected_process: dict,
                       selector_module, *, target: int = TARGET) -> dict:
    row = selector_module.admit_names(census, target, expected_process)
    require(row['pawn']['handle'] == record['pawn_full_handle']
            and row['controller']['handle'] == record['controller_full_handle']
            and row['name'] == record['name'],
            'Fresh post-camera reciprocal census changed pawn/controller/name identity')
    return row


def _write_new(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(value, stream, indent=2, allow_nan=False)
        stream.write('\n')


def run_after_selector(*, nc, tick: int, target: int, sess, out: Path,
                       record: dict, exact_tick, selector_module,
                       run=subprocess.run) -> dict:
    """Run the camera side preset after the existing selector has succeeded."""
    require(type(tick) is int and tick == TICK and type(target) is int and target == TARGET,
            'Camera positive-control applies only to the admitted 1549/326 sample')
    require(record.get('target_index') == target and type(record.get('pawn_full_handle')) is int
            and type(record.get('controller_full_handle')) is int and type(record.get('name')) is str,
            'Original strict named-selector result lacks exact identities')
    require(sha(CAMERA_CLI) == CAMERA_CLI_SHA and sha(CAMERA_JS) == CAMERA_JS_SHA
            and sha(NAMES) == NAMES_SHA and sha(SELECTOR) == SELECTOR_SHA,
            'Maintained HLAE camera or reciprocal-name source changed')
    probe_dir = out / 'camera-positive-control-1549-326'
    probe_dir.mkdir(parents=False, exist_ok=False)
    stage = probe_dir / 'nsg_cam.js'
    invocation_path = probe_dir / 'camera-invocation.json'
    sess.assert_owned()
    before = exact_tick(nc, tick)
    argv = camera_argv(sys.executable, CAMERA_CLI, target, stage)
    try:
        result = run(argv, capture_output=True, text=True, timeout=15)
    except BaseException as error:
        _write_new(invocation_path, {'argv': argv, 'returncode': None,
                                     'exception': {'type': type(error).__name__, 'message': str(error)},
                                     'camera_cli_sha256': CAMERA_CLI_SHA,
                                     'camera_js_sha256': CAMERA_JS_SHA,
                                     'stage_path': str(stage.resolve()),
                                     'camera_ack_is_visibility_proof': False})
        raise
    invocation = {'argv': argv, 'returncode': result.returncode,
                  'stdout': result.stdout, 'stderr': result.stderr,
                  'camera_cli_sha256': CAMERA_CLI_SHA, 'camera_js_sha256': CAMERA_JS_SHA,
                  'stage_path': str(stage.resolve()),
                  'stage_sha256': sha(stage) if stage.is_file() else None,
                  'camera_ack_is_visibility_proof': False}
    _write_new(invocation_path, invocation)
    require(result.returncode == 0, 'Maintained HLAE camera CLI failed')
    require(stage.is_file() and sha(stage) == CAMERA_JS_SHA,
            'HLAE CLI did not stage the pinned current camera JavaScript')
    state = validate_ack(result.stdout)
    sess.assert_owned()
    after = exact_tick(nc, tick)
    require(before == after, 'Exact paused public tick changed across camera callback')
    census_path = probe_dir / 'post-camera-controller-names.json'
    census_args = [sys.executable, str(NAMES), '--pid', str(sess.data['cs2_pid']),
                   '--expected-process-start-utc-ticks', str(sess.data['expected_process_start_utc_ticks']),
                   '--owner-token', sess.data['owner_token'], '--indices', str(target),
                   '--output', str(census_path)]
    sess.assert_owned()
    census_process = run(census_args, capture_output=True, text=True, timeout=30)
    _write_new(probe_dir / 'post-camera-name-invocation.json', {
        'argv': census_args, 'returncode': census_process.returncode,
        'stdout': census_process.stdout, 'stderr': census_process.stderr,
        'source_sha256': NAMES_SHA})
    require(census_process.returncode == 0 and census_path.is_file(),
            'Fresh post-camera reciprocal-name census failed')
    census = json.loads(census_path.read_text(encoding='utf-8-sig'))
    row = validate_identity(record, census, sess.data, selector_module, target=target)
    sess.assert_owned()
    after_census = exact_tick(nc, tick)
    require(after_census == before, 'Tick or pause changed during fresh name verification')
    receipt = {'schema': SCHEMA, 'target_index': target, 'public_tick': tick,
               'camera_cli': str(CAMERA_CLI.resolve()), 'camera_cli_sha256': CAMERA_CLI_SHA,
               'camera_js': str(CAMERA_JS.resolve()), 'camera_js_sha256': CAMERA_JS_SHA,
               'port': PORT, 'preset': 'side', 'command_semantics': 'nsg_cam 326 head 90 38 3',
               'tick_argument_supplied': False, 'seek_or_step_issued': False,
               'camera_callback_acknowledged': True, 'camera_state': state,
               'HLAE_API_called': True,
               'HLAE_API_call_scope': 'HLAE camera CLI plus the pinned nsg_cam.js camera callback',
               'pawn_full_handle': row['pawn']['handle'],
               'controller_full_handle': row['controller']['handle'], 'name': row['name'],
               'exact_tick_brackets': [before, after, after_census],
               'invocation': str(invocation_path.resolve()),
               'invocation_sha256': sha(invocation_path),
               'post_camera_name_census': str(census_path.resolve()),
               'post_camera_name_census_sha256': sha(census_path),
               'camera_callback_proves_mesh_visibility': False,
               'pose_or_visibility_accepted': False, 'physical_acceptance': False,
               'acceptance': False}
    _write_new(probe_dir / 'receipt.json', receipt)
    record['camera_positive_control'] = receipt
    return record


def propagate_run_api_scope(path: Path | str, value: dict) -> dict:
    """Set whole-run API metadata only on V20's final run receipt."""
    path = Path(path)
    if path.name != 'attachment-validation-receipt.json' or value.get('schema') != 'named-weapon-attachment-run.14188.v20':
        return value
    probe = path.parent / 'camera-positive-control-1549-326'
    invocation = probe / 'camera-invocation.json'
    camera_receipt = probe / 'receipt.json'
    called = invocation.is_file()
    acknowledged = camera_receipt.is_file()
    value['HLAE_API_called'] = called
    value['HLAE_API_call_scope'] = {
        'scope': 'whole native run; HLAE camera CLI/JavaScript positive-control invocation',
        'camera_callback_acknowledged': acknowledged,
        'camera_probe_invocation': str(invocation.resolve()) if called else None,
        'camera_probe_receipt': str(camera_receipt.resolve()) if acknowledged else None,
        'camera_callback_proves_mesh_visibility': False}
    value['metric_HLAE_API_scope'] = {
        'scope': 'isolated named weapon root metric calculation only',
        'metric_HLAE_API_called': False,
        'does_not_describe_whole_run': True}
    return value


def install(base, *, subprocess_run=subprocess.run):
    """Wrap the real V20 named selector, preserving its strict body/weapon path."""
    module = base.NAMED_SELECTOR
    require(sha(Path(module.__file__)) == SELECTOR_SHA, 'Runtime selector is not the pinned reciprocal selector')
    original = module.select
    if getattr(original, '_camera_positive_control_v1', False):
        return original

    def selected(nc, tick, target, sess, out, names, observe, exact_tick, write, *, attempt_label=None):
        record = original(nc, tick, target, sess, out, names, observe, exact_tick,
                          write, attempt_label=attempt_label)
        if tick == TICK and target == TARGET:
            return run_after_selector(nc=nc, tick=tick, target=target, sess=sess, out=Path(out),
                                      record=record, exact_tick=exact_tick,
                                      selector_module=module, run=subprocess_run)
        return record
    selected._camera_positive_control_v1 = True
    selected._camera_positive_control_original = original
    module.select = selected
    original_write = base.write
    if not getattr(original_write, '_camera_positive_control_v1', False):
        def write_with_api_scope(path, value):
            propagate_run_api_scope(path, value)
            return original_write(path, value)
        write_with_api_scope._camera_positive_control_v1 = True
        write_with_api_scope._camera_positive_control_original = original_write
        base.write = write_with_api_scope
    return original


def enrich_plan(plan: dict) -> dict:
    result = json.loads(json.dumps(plan))
    pins = result.setdefault('pins', {})
    for path, expected in ((Path(__file__), sha(__file__)), (CAMERA_CLI, CAMERA_CLI_SHA),
                           (CAMERA_JS, CAMERA_JS_SHA), (NAMES, NAMES_SHA),
                           (SELECTOR, SELECTOR_SHA), (Path(sys.executable), sha(sys.executable))):
        require(path.is_file() and sha(path) == expected, 'Camera adapter input pin mismatch: ' + str(path))
        pins[str(path.resolve())] = expected
    result['camera_positive_control'] = {
        'schema': SCHEMA, 'target_index': TARGET, 'public_tick': TICK,
        'port': PORT, 'preset': 'side', 'tick_argument_supplied': False,
        'must_follow_original_reciprocal_selector': True,
        'requires_fresh_post_camera_full_handle_name_census': True,
        'camera_callback_proves_mesh_visibility': False,
        'pose_or_visibility_accepted': False, 'physical_acceptance': False,
        'acceptance': False}
    result['HLAE_API_called'] = True
    result['HLAE_API_call_scope'] = 'planned run-level camera-positive-control invocation via pinned HLAE CLI/JavaScript'
    result['metric_HLAE_API_scope'] = {
        'scope': 'isolated named weapon root metric calculation only',
        'metric_HLAE_API_called': False,
        'does_not_describe_whole_run': True}
    return result


def install_gate(gate):
    """Install additive plan pins and runtime selector wrapper around frozen V2."""
    original_prepare = gate.prepare
    original_install = gate.install_runtime

    def prepare(*args, **kwargs):
        return enrich_plan(original_prepare(*args, **kwargs))

    def install_runtime(v1, v2, startup, manifest_v3):
        old_load, old_prepare = original_install(v1, v2, startup, manifest_v3)
        runtime_load = v1.load_base
        def camera_load(version):
            result = runtime_load(version)
            install(result[0])
            return result
        v1.load_base = camera_load
        return old_load, old_prepare

    gate.prepare = prepare
    gate.install_runtime = install_runtime


def main() -> None:
    sys.path.insert(0, str(ROOT))
    from tools.weapon_zoo import run_systemic_body_native_gate_14188_v2 as gate
    install_gate(gate)
    gate.main()


if __name__ == '__main__':
    main()
