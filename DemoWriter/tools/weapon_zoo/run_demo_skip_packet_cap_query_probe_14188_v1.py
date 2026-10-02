"""One owned, read-only console probe for the demo skip-packet cap query surface."""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib.util
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
REPORTS = ROOT / 'reports/build-transition-14188-20261001'
PARENT_PATH = HERE / 'run_awp_generated_body_batch_14188_v4.py'
PARENT_SHA = '12EA04EFDB0B3F669EC8151FE6221FA51A2F1EFA8FCEDDC3CDBB026DD9FEF64D'
TEST_PATH = HERE / 'test_demo_skip_packet_cap_query_probe_14188_v1.py'
CAP_HELPER = HERE / 'demo_skip_packet_cap_14188_v1.py'
CAP_HELPER_SHA = '4EAF02B5CAEC2D00C0FEC3F1AD62BAC639764996B4075B102164826181C775BC'
CAP_PROOF = REPORTS / 'systemic-generated-body-mapping-cpu-v1/current-seek-cap-identity-v1.json'
CAP_PROOF_SHA = 'A8A6C1EAB0292691E3CE4BC4DBC76747E62694343E9C1E0E686B14099DD8E522'
CAP_REGISTRATION = Path('H:/ag2-parity/native-finalization-20260930/demo-skip-cap-current-static-v1/report.json')
CAP_REGISTRATION_SHA = 'D6FD89B54F25518F06427E4693AD1B570174E8C11543AE23AC807794D8D7F901'
QUERY_COMMANDS = (
    'find demo_max_consecutive_skip_packets',
    'cvarlist demo_max_consecutive_skip_packets',
    'help demo_max_consecutive_skip_packets',
    'fps_max',
)
TICK = 1548
PLAN_PATH = REPORTS / 'systemic-generated-body-mapping-cpu-v1/demo-skip-packet-cap-query-v1-plan.json'
OUTPUT_ROOT = ROOT / '.scratch/demo-skip-packet-cap-query-v1'


def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def sha(path: Path | str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    require(spec is not None and spec.loader is not None, 'Cannot load pinned module: ' + str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


parent = load(PARENT_PATH, 'awp_batch_parent_for_cap_query')
require(sha(PARENT_PATH) == PARENT_SHA, 'Frozen batch lifecycle parent changed')
base = parent.base
BASE_WRITE_NEW = base.write_new


def _query_case() -> dict:
    require(sha(parent.CANDIDATE) == parent.CANDIDATE_SHA, 'Pinned candidate changed')
    return {
        'label': 'skip-cap-query-candidate-198f-t1548',
        'candidate': str(parent.CANDIDATE.resolve()),
        'candidate_sha256': parent.CANDIDATE_SHA,
        'public_tick': TICK,
        'backward_anchor_tick': parent.ANCHOR,
        'purpose': 'single owned read-only console query probe; no cap setter, scalar read, or acceptance claim',
    }


def _pins() -> dict[str, str]:
    require(sha(CAP_HELPER) == CAP_HELPER_SHA, 'Skip-cap helper changed')
    require(sha(CAP_PROOF) == CAP_PROOF_SHA, 'Current cap configuration proof changed')
    require(sha(CAP_REGISTRATION) == CAP_REGISTRATION_SHA, 'Current engine registration proof changed')
    # The V4 body pin function rehashes its closed ancestry and all reader/contract pins.
    pins = parent.body_pins()
    pins[str(PARENT_PATH.resolve())] = PARENT_SHA
    pins[str(CAP_HELPER.resolve())] = CAP_HELPER_SHA
    pins[str(CAP_PROOF.resolve())] = CAP_PROOF_SHA
    pins[str(CAP_REGISTRATION.resolve())] = CAP_REGISTRATION_SHA
    pins[str(TEST_PATH.resolve())] = sha(TEST_PATH)
    pins[str(Path(__file__).resolve())] = sha(__file__)
    return pins


@contextlib.contextmanager
def installed():
    with parent.installed():
        names = ('CASES', 'check_static', 'make_plan', 'run_case', 'write_new', 'initialize_case_cursor')
        old = {name: getattr(base, name) for name in names}
        original_check = base.check_static
        original_make = base.make_plan

        def check_static():
            pins = dict(original_check())
            pins.update(_pins())
            return pins

        def make_plan(path, output_root):
            plan = original_make(path, output_root)
            plan['schema'] = 'owned-demo-skip-packet-cap-query-plan.14188.v1'
            plan['cases'] = [_query_case()]
            plan['inputs'].update(_pins())
            plan['probe_contract'] = {
                'schema': 'demo-skip-packet-cap-query-contract.14188.v1',
                'commands': list(QUERY_COMMANDS),
                'expected_read_only': True,
                'no_setter_or_seek_cap_mutation': True,
                'single_candidate': str(parent.CANDIDATE.resolve()),
                'public_tick': TICK,
                'raw_replies_saved_before_parse': True,
                'positive_control': 'fps_max',
                'acceptance': False,
            }
            plan['capture_contract'] = {
                'scope': 'read-only console query transport; no entity fields or pose/bone reads',
                'console_commands': list(QUERY_COMMANDS),
                'output_raw_reply_per_command': True,
                'images': 0, 'native_function_calls': 0, 'process_memory_writes': 0,
                'acceptance': False,
            }
            return plan

        def write_new(path, obj):
            return BASE_WRITE_NEW(path, obj)

        def run_case(plan, case, out):
            candidate = Path(case['candidate'])
            digest = case['candidate_sha256']
            require(candidate == parent.CANDIDATE and sha(candidate) == digest == parent.CANDIDATE_SHA,
                    'Exact candidate path/hash changed')
            out.mkdir()
            adapter = [sys.executable, str(base.PASSIVE), '--demo', str(candidate), '--demo-sha256',
                       digest, '--out', str(out), '--port', str(base.PORT)]
            helper = parent.v9.load(base.PASSIVE, 'skip_cap_query_passive').load_helper(candidate, digest)
            stage = {'case': case, 'owner': None, 'acceptance': False, 'queries': []}
            nc = None
            handle = None
            launch_attempted = False
            kernel = None
            sess = None
            try:
                base.call(adapter + ['preflight'], out / 'preflight.json', timeout=60)
                launch_attempted = True
                base.call(adapter + ['launch', '--fps-max', '30'], out / 'launch.json', timeout=330)
                sess = base.owner_state(helper, out)
                stage['owner'] = dict(sess.data)
                kernel = __import__('ctypes').WinDLL('kernel32', use_last_error=True)
                from ctypes import wintypes as W
                kernel.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
                kernel.OpenProcess.restype = W.HANDLE
                kernel.GetExitCodeProcess.argtypes = [W.HANDLE, __import__('ctypes').POINTER(W.DWORD)]
                kernel.GetExitCodeProcess.restype = W.BOOL
                kernel.CloseHandle.argtypes = [W.HANDLE]
                handle = kernel.OpenProcess(0x1000 | 0x100000, False, sess.data['cs2_pid'])
                base.require(bool(handle), 'Owned process exit handle unavailable')
                nc = helper.NetCon(sess)
                nc.connect()
                pose17 = parent.v9.load(base.POSE17, 'skip_cap_query_pose17')
                startup = parent.v9.load(parent.v9.STARTUP_PATH, 'skip_cap_query_startup')
                cursor = base.initialize_case_cursor(case, candidate, out, nc, helper, sess,
                                                     pose17, startup)
                stage['startup_pause'] = cursor['startup_pause']
                stage['backward_anchor_seek'] = cursor['backward_anchor_seek']
                stage['backward_anchor_stable'] = cursor['backward_anchor_stable']
                stage['target_seek'] = cursor['seek']
                stage['target_stable'] = cursor['target_stable']
                before = parent.exact_public_tick(helper, nc, TICK)
                stage['public_tick_bracket_before'] = before
                for index, command in enumerate(QUERY_COMMANDS, 1):
                    sess.assert_owned()
                    reply = nc.command([command], timeout=8)
                    sess.assert_owned()
                    require(type(reply) is str, 'Console query returned non-text')
                    row = {'ordinal': index, 'command': command, 'raw_reply': reply,
                           'raw_reply_sha256': hashlib.sha256(reply.encode('utf-8')).hexdigest().upper(),
                           'read_only_command': True}
                    raw_path = out / f'query-{index:02d}.json'
                    base.write_new(raw_path, row)
                    stage['queries'].append({'path': str(raw_path.resolve()), 'sha256': sha(raw_path),
                                             'ordinal': index, 'command': command,
                                             'raw_reply_sha256': row['raw_reply_sha256']})
                after = parent.exact_public_tick(helper, nc, TICK)
                stage['public_tick_bracket_after'] = after
                require(before == after, 'Public demo tick changed during read-only console queries')
                return stage
            finally:
                original_error = sys.exc_info()[1]
                if original_error is not None:
                    stage['diagnostic_error'] = {'type': type(original_error).__name__, 'message': str(original_error)}
                cleanup_errors = []
                if nc is not None:
                    try:
                        nc.close()
                    except BaseException as ex:
                        cleanup_errors.append({'type': type(ex).__name__, 'message': str(ex)})
                sess = helper.Session(out, base.PORT) if (out / 'session.json').is_file() else sess
                if launch_attempted and sess is not None and sess.data.get('cs2_pid'):
                    try:
                        first = base.call(adapter + ['finish'], out / 'finish.json', timeout=90, ok=False)
                        stage['finish_first_returncode'] = first.returncode
                        sess = helper.Session(out, base.PORT)
                        if first.returncode != 0:
                            owned_pid = int(stage['owner']['cs2_pid'])
                            others = [p for p in helper.base.game_processes() if int(p['ProcessId']) == owned_pid]
                            base.require(not others, 'Finish retry forbidden while exact owned process remains live')
                            base.call(adapter + ['finish'], out / 'finish-retry.json', timeout=90, ok=True)
                            sess = helper.Session(out, base.PORT)
                        base.require(sess.data.get('cs2_pid') is None and sess.data.get('cs2_exited') is True
                                     and sess.data.get('lookat_restored') is True,
                                     'Owned finish/config restoration not proved')
                        if handle:
                            deadline = time.monotonic() + 60
                            code = __import__('ctypes').wintypes.DWORD()
                            while time.monotonic() < deadline:
                                base.require(kernel.GetExitCodeProcess(handle, __import__('ctypes').byref(code)),
                                             'Owned process exit read failed')
                                if code.value != 259:
                                    break
                                time.sleep(.25)
                            base.require(code.value == 0, 'Owned process did not exit normally')
                            stage['owned_exit_code'] = int(code.value)
                        stage['cleanup'] = {'session_path': str(sess.path), 'session_sha256': sha(sess.path),
                                            'normal_finish': True, 'config_restored': True,
                                            'owned_pid_released': sess.data.get('pid_released')}
                    except BaseException as ex:
                        cleanup_errors.append({'type': type(ex).__name__, 'message': str(ex)})
                if handle:
                    try:
                        kernel.CloseHandle(handle)
                    except Exception as ex:
                        cleanup_errors.append({'type': type(ex).__name__, 'message': str(ex)})
                stage['cleanup_errors'] = cleanup_errors
                if not (out / 'partial-evidence.json').exists():
                    try:
                        base.write_new(out / 'partial-evidence.json', stage)
                    except Exception:
                        pass
                if cleanup_errors:
                    failure = RuntimeError('Owned query-probe cleanup failed: ' + repr(cleanup_errors))
                    if original_error is not None:
                        raise failure from original_error
                    raise failure

        base.__dict__.update({'check_static': check_static, 'make_plan': make_plan,
                              'run_case': run_case, 'write_new': write_new, 'CASES': [_query_case()]})
        try:
            yield
        finally:
            for name, value in old.items():
                setattr(base, name, value)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    prepare = sub.add_parser('prepare')
    prepare.add_argument('--plan', type=Path, required=True)
    prepare.add_argument('--output-root', required=True)
    execute = sub.add_parser('execute')
    execute.add_argument('--plan', type=Path, required=True)
    execute.add_argument('--plan-sha256', required=True)
    args = parser.parse_args()
    with installed():
        if args.command == 'prepare':
            base.check_static()
            plan = base.make_plan(args.plan, args.output_root)
            base.write_new(args.plan, plan)
            print(json.dumps({'plan': str(args.plan.resolve()), 'sha256': sha(args.plan),
                              'output_root': plan['output_root'], 'execute_required': True,
                              'acceptance': False}))
        else:
            receipt = base.execute(args.plan, args.plan_sha256)
            print(json.dumps({'result': str(Path(json.loads(args.plan.read_text(encoding='utf-8'))['output_root']) / 'result.json'),
                              'sha256': sha(Path(json.loads(args.plan.read_text(encoding='utf-8'))['output_root']) / 'result.json'),
                              'cases': len(receipt['cases']), 'acceptance': False}))


if __name__ == '__main__':
    main()
