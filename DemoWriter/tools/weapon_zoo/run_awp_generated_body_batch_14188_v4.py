"""Two-session scalar batch; use a bounded demo skip-packet cap for exact tick 2548."""
from __future__ import annotations
import argparse
import contextlib
import hashlib
import importlib.util
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
REPORTS = ROOT / 'reports/build-transition-14188-20261001'
V9_PATH = HERE / 'run_awp_owner_body_restore_diagnostic_14188_v3.py'
V9_SHA = '82C41A428058823511854891F7F711A39539F70496C7A6344ACB8E28090F14A5'
BATCH_READER = HERE / 'read_owned_generated_body_state_14188_v1.py'
BATCH_READER_SHA = '2D19A5042A3E4AFA5ACC31979359E54DEFB60B75ACF64A92AC0181B62AC50EA8'
BATCH_CONTRACT = REPORTS / 'systemic-generated-body-mapping-cpu-v1/ten-actor-native-contract-v1.json'
BATCH_CONTRACT_SHA = '178196F253ACBC6171D39ADD437C322C0C15DAC39A2AA31A91BBEA076945F94D'
ZERO_QUALIFIER = HERE / 'qualify_generated_body_zero_restore_14188_v2.py'
ZERO_QUALIFIER_SHA = '9778B6E49CF80CDB31B055B92F7C958BB378AC3956EFDCF8ED92C821E580BF53'
BATCH_PLAN = REPORTS / 'two-tick-geometry-cpu-checkpoint-v1/generated-body-batch-198f-v7-plan.json'
BATCH_OUTPUT = ROOT / '.scratch/awp-generated-body-batch-198f-v7'
V1_RUNNER = HERE / 'run_awp_generated_body_batch_14188_v1.py'
V1_RUNNER_SHA = 'E532742E23B01EDE933E5380428BD2AF41EF3A4D8DDEC89361E98AD47303AD9C'
V1_PLAN = REPORTS / 'two-tick-geometry-cpu-checkpoint-v1/generated-body-batch-198f-v3-plan.json'
V1_PLAN_SHA = '70AD36DA63CDCCBE7B3986259BE174B5261B097E8FEA4F5A1CFA3EA947343F5D'
V1_PARTIAL = ROOT / '.scratch/awp-generated-body-batch-198f-v3/generated-body-198f-t1548/partial-evidence.json'
V1_PARTIAL_SHA = 'CA7AB9484714488800DCDFDDAAD2F7437B0F85C147114DDBA458B09FA4B4A988'
V2_RUNNER = HERE / 'run_awp_generated_body_batch_14188_v2.py'
V2_RUNNER_SHA = '5A160E3383ABF33EB30BB5C8EE56543501032ECCF87FCC69B8854F516565016E'
V2_PLAN = REPORTS / 'two-tick-geometry-cpu-checkpoint-v1/generated-body-batch-198f-v4-plan.json'
V2_PLAN_SHA = '6BC50FBA5F33AC076F7BD14517ACCDECF962E2F5001180C9955B4E2F26534173'
V2_PARTIAL = ROOT / '.scratch/awp-generated-body-batch-198f-v4/generated-body-198f-t2548/partial-evidence.json'
V2_PARTIAL_SHA = '90CF939E5DFB18DB0D078E4E86E6CA10C5F36BEF76387BFDCDA11D44AFB4A030'
V2_GOTO_TRACE = V2_PARTIAL.parent / 'console-command-00033.json'
V2_GOTO_TRACE_SHA = '272276E32BC9498E988CA227C949D8DD13F66FD19F63A629F38745378B038747'
V2_FIRST_MARK_TRACE = V2_PARTIAL.parent / 'console-command-00034.json'
V2_FIRST_MARK_TRACE_SHA = '075EDF7205106F02774551DCFB9677BC224832DAF2EE709510571FCED6C96D41'
V2_LAST_MARK_TRACE = V2_PARTIAL.parent / 'console-command-00062.json'
V2_LAST_MARK_TRACE_SHA = '7603D4854427D372E41EFC909E47322EBB7FB066002C2A400DC23F5F9990B940'
V3_RUNNER = HERE / 'run_awp_generated_body_batch_14188_v3.py'
V3_RUNNER_SHA = '33B83C22DDE99F89238211A120F07A3EB29B5FA82AF06794F8540D9508C32D8E'
V3_TEST = HERE / 'test_awp_generated_body_batch_14188_v3.py'
V3_TEST_SHA = 'FFCC813E02D9FAB8897122752D8C08FA5B5A47C48C01E32E296A8ABAE1BECB8A'
V3_PLAN = REPORTS / 'two-tick-geometry-cpu-checkpoint-v1/generated-body-batch-198f-v6-plan.json'
V3_PLAN_SHA = '9878F33478DA160BEDA238CE61CC949A2B217EA86EB37E33CC40A7790277620D'
V4_TEST = HERE / 'test_awp_generated_body_batch_14188_v4.py'
V4_TEST_SHA = '26D66D7C2DF7558DC35369410D14CDCD21F16005927DE224952DB7968353DBBC'
SKIP_CAP_HELPER = HERE / 'demo_skip_packet_cap_14188_v1.py'
SKIP_CAP_HELPER_SHA = '4EAF02B5CAEC2D00C0FEC3F1AD62BAC639764996B4075B102164826181C775BC'
SKIP_CAP_TEST = HERE / 'test_demo_skip_packet_cap_14188_v1.py'
SKIP_CAP_TEST_SHA = '61FD47084B8B77F9F994FAD4B46A830AD25C3424865E6CB45A40841A8E751BB1'
SKIP_CAP_PROOF = REPORTS / 'systemic-generated-body-mapping-cpu-v1/current-seek-cap-identity-v1.json'
SKIP_CAP_PROOF_SHA = 'A8A6C1EAB0292691E3CE4BC4DBC76747E62694343E9C1E0E686B14099DD8E522'
SKIP_CAP_REGISTRATION_PROOF = Path('H:/ag2-parity/native-finalization-20260930/demo-skip-cap-current-static-v1/report.json')
SKIP_CAP_REGISTRATION_PROOF_SHA = 'D6FD89B54F25518F06427E4693AD1B570174E8C11543AE23AC807794D8D7F901'
SKIP_CAP_NAME = 'demo_max_consecutive_skip_packets'
SKIP_CAP_BASELINE = 2500
SKIP_CAP_BOUNDED = 10000
CANDIDATE = ROOT / '.scratch/final-graft-cumulative-v6-wb326-v10/wF2/old-demo-engine-recipes.dem'
CANDIDATE_SHA = '198F381A900A9A14AFE2822AB746A4F6462434D15960EC080D5406CC78A820B6'
TICKS = (1548, 2548)
ANCHOR = 7750


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    require(spec is not None and spec.loader is not None, 'Cannot load pinned module: ' + str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


v9 = load(V9_PATH, 'awp_restore_v9_batch_parent')
base = v9.base
skip_cap = load(SKIP_CAP_HELPER, 'owned_demo_skip_packet_cap_14188_v1')
ORIGINAL_TICKS = v9.TICKS
ORIGINAL_CASES = v9.cases


def body_cases():
    require(sha(CANDIDATE) == CANDIDATE_SHA, 'Pinned 198F candidate changed')
    return [{
        'label': f'generated-body-198f-t{tick}',
        'candidate': str(CANDIDATE),
        'candidate_sha256': CANDIDATE_SHA,
        'public_tick': tick,
        'backward_anchor_tick': ANCHOR,
        'purpose': 'ten-actor typed body XYZ/angle/root-reset scalar diagnostic; no pose, AWP, or bone buffer',
    } for tick in TICKS]


def body_pins():
    for path, digest in ((V1_RUNNER, V1_RUNNER_SHA), (V1_PLAN, V1_PLAN_SHA),
                         (V1_PARTIAL, V1_PARTIAL_SHA)):
        require(sha(path) == digest, 'Frozen failed V1 batch lineage changed: ' + str(path))
    for path, digest in ((V2_RUNNER, V2_RUNNER_SHA), (V2_PLAN, V2_PLAN_SHA),
                         (V2_PARTIAL, V2_PARTIAL_SHA), (V2_GOTO_TRACE, V2_GOTO_TRACE_SHA),
                         (V2_FIRST_MARK_TRACE, V2_FIRST_MARK_TRACE_SHA),
                         (V2_LAST_MARK_TRACE, V2_LAST_MARK_TRACE_SHA)):
        require(sha(path) == digest, 'Frozen failed V2 batch lineage changed: ' + str(path))
    for path, digest in ((V3_RUNNER, V3_RUNNER_SHA), (V3_TEST, V3_TEST_SHA),
                         (V3_PLAN, V3_PLAN_SHA), (SKIP_CAP_HELPER, SKIP_CAP_HELPER_SHA),
                         (V4_TEST, V4_TEST_SHA), (SKIP_CAP_TEST, SKIP_CAP_TEST_SHA),
                         (SKIP_CAP_PROOF, SKIP_CAP_PROOF_SHA),
                         (SKIP_CAP_REGISTRATION_PROOF, SKIP_CAP_REGISTRATION_PROOF_SHA)):
        require(sha(path) == digest, 'Frozen bounded-step V3 lineage/helper changed: ' + str(path))
    require(sha(SKIP_CAP_HELPER) == SKIP_CAP_HELPER_SHA, 'Skip-cap lease helper changed')
    require(sha(BATCH_READER) == BATCH_READER_SHA, 'Generated-body scalar reader changed')
    require(sha(BATCH_CONTRACT) == BATCH_CONTRACT_SHA, 'Ten-actor contract changed')
    require(sha(ZERO_QUALIFIER) == ZERO_QUALIFIER_SHA, 'Closed result qualifier changed')
    reader = load(BATCH_READER, 'generated_body_reader_pin_check')
    schema, reader_pins = reader.verify()
    require(type(schema) is dict and 'C_CSPlayerPawn' in schema and 'CGameSceneNode' in schema,
            'Pinned scalar reader schema table differs')
    contract = json.loads(BATCH_CONTRACT.read_text(encoding='utf-8'))
    actors = reader.contract_check(contract)
    require(len(actors) == 10 and contract.get('boundary_ticks') == list(TICKS)
            and contract.get('candidate_sha256') == CANDIDATE_SHA,
            'Exact two-boundary ten-actor contract differs')
    pins = dict(reader_pins)
    pins[str(V1_RUNNER.resolve())] = V1_RUNNER_SHA
    pins[str(V1_PLAN.resolve())] = V1_PLAN_SHA
    pins[str(V1_PARTIAL.resolve())] = V1_PARTIAL_SHA
    pins[str(V2_RUNNER.resolve())] = V2_RUNNER_SHA
    pins[str(V2_PLAN.resolve())] = V2_PLAN_SHA
    pins[str(V2_PARTIAL.resolve())] = V2_PARTIAL_SHA
    pins[str(V2_GOTO_TRACE.resolve())] = V2_GOTO_TRACE_SHA
    pins[str(V2_FIRST_MARK_TRACE.resolve())] = V2_FIRST_MARK_TRACE_SHA
    pins[str(V2_LAST_MARK_TRACE.resolve())] = V2_LAST_MARK_TRACE_SHA
    pins[str(V3_RUNNER.resolve())] = V3_RUNNER_SHA
    pins[str(V3_TEST.resolve())] = V3_TEST_SHA
    pins[str(V3_PLAN.resolve())] = V3_PLAN_SHA
    pins[str(V4_TEST.resolve())] = V4_TEST_SHA
    pins[str(SKIP_CAP_HELPER.resolve())] = SKIP_CAP_HELPER_SHA
    pins[str(SKIP_CAP_TEST.resolve())] = SKIP_CAP_TEST_SHA
    pins[str(SKIP_CAP_PROOF.resolve())] = SKIP_CAP_PROOF_SHA
    pins[str(SKIP_CAP_REGISTRATION_PROOF.resolve())] = SKIP_CAP_REGISTRATION_PROOF_SHA
    pins[str(BATCH_CONTRACT.resolve())] = BATCH_CONTRACT_SHA
    pins[str(ZERO_QUALIFIER.resolve())] = ZERO_QUALIFIER_SHA
    for path, digest in contract['pins'].items():
        require(sha(path) == digest.upper(), 'Contract source pin changed: ' + path)
        pins[str(Path(path).resolve())] = digest.upper()
    return pins


def exact_public_tick(helper, nc, tick):
    rows = [base.exact_tick(helper, nc, tick), base.exact_tick(helper, nc, tick)]
    require(all(type(row) is dict and set(row) == {'stable_reads', 'tick'}
                and type(row.get('tick')) is int and row['tick'] == tick
                and type(row.get('stable_reads')) is list and len(row['stable_reads']) == 2
                and all(type(value) is int and value == tick for value in row['stable_reads'])
                for row in rows), 'Exact external NetCon tick bracket differs')
    return rows


def initialize_body_case_cursor(case, candidate, out, nc, helper, sess, pose17, startup):
    """Use the registered bounded skip cap for the exact 2548 seek; never step-recover."""
    pose17.passive_query.record_console_commands(helper, nc, out, sess.assert_owned)
    startup_row = startup.pause_first_load(nc, helper, candidate, sess, out)
    cap_lease = None
    if case['public_tick'] == 2548:
        cap_lease = skip_cap.acquire_skip_packet_cap(
            nc, sess.assert_owned, expected_original=SKIP_CAP_BASELINE,
            temporary=SKIP_CAP_BOUNDED)
    sess.assert_owned()
    timescale_reply = nc.command(['demo_timescale 1'], timeout=8)
    require(type(timescale_reply) is str, 'Timescale command returned non-text')
    sess.assert_owned()
    anchor_seek = helper.seek_paused_tick(nc, case['backward_anchor_tick'])
    anchor_read = exact_public_tick(helper, nc, case['backward_anchor_tick'])
    target_seek = helper.seek_paused_tick(nc, case['public_tick'])
    target_read = exact_public_tick(helper, nc, case['public_tick'])
    return {'startup_pause': startup_row, 'timescale_before_anchor': timescale_reply,
            'skip_packet_cap_lease': cap_lease,
            'backward_anchor_seek': anchor_seek, 'backward_anchor_stable': anchor_read,
            'seek': target_seek, 'target_stable': target_read,
            'bounded_recovery': None}


def validate_body(raw, case, session):
    require(type(case.get('public_tick')) is int and case['public_tick'] in TICKS
            and case.get('candidate_sha256') == CANDIDATE_SHA,
            'Body case is outside the two pinned public boundaries')
    require(type(raw) is dict and raw.get('schema') == 'owned-generated-body-state-batch.14188.v1'
            and raw.get('acceptance') is False and raw.get('physical_acceptance') is False
            and raw.get('native_function_calls') == 0 and raw.get('process_memory_writes') == 0
            and raw.get('images') == 0, 'Generated-body diagnostic schema/scope differs')
    require(type(raw.get('candidate_sha256')) is str and raw['candidate_sha256'].upper() == CANDIDATE_SHA
            and type(raw.get('contract_sha256')) is str and raw['contract_sha256'].upper() == BATCH_CONTRACT_SHA
            and raw.get('public_tick') is None, 'Body scalar reader candidate/clock domain differs')
    process = raw.get('process', {})
    require(type(process.get('pid')) is int and type(process.get('created_utc_ticks')) is int
            and process.get('pid') == session.data['cs2_pid']
            and process.get('created_utc_ticks') == session.data['expected_process_start_utc_ticks']
            and process.get('owner_token') == session.data['owner_token'],
            'Body reader process owner does not match lifecycle session')
    pause = raw.get('engine_pause_two_pass', {})
    require(pause.get('two_pass_equal') is True
            and pause.get('sampled_state_equal') is True
            and pause.get('engine_pause_qualified') is True,
            'Ten-actor two-pass engine/context bracket differs')
    before, after = raw.get('before'), raw.get('after')
    require(type(before) is list and type(after) is list
            and len(before) == len(after) == 10 and before == after,
            'Exact ten-actor scalar rows differ across the two passes')
    contract = json.loads(BATCH_CONTRACT.read_text(encoding='utf-8'))
    expected = {row['entity']: row for row in contract['actors']}
    require([row.get('entity') for row in before] == [row['entity'] for row in contract['actors']],
            'Scalar rows are not in the exact ten-actor contract order')
    for row in before:
        require(type(row) is dict and type(row.get('entity')) is int
                and type(row.get('class_id')) is int and type(row.get('serial')) is int
                and type(row.get('full_handle')) is int
                and type(row.get('manifest_bone_count')) is int,
                'Body row identity/count values must be typed integers')
        actor = expected[row['entity']]
        require(row.get('full_handle') == actor['full_handle']
                and row.get('class_id') == actor['class_id']
                and row.get('serial') == actor['serial']
                and row.get('model') == actor['model']
                and row.get('manifest_bone_count') == actor['manifest_bone_count']
                and row.get('skeleton_buffer_read') is False
                and row.get('scene_owner') == row.get('identity', {}).get('entity')
                and row.get('scene_parent') == '0x0'
                and type(row.get('identity')) is dict and row['identity'].get('valid') is True
                and type(row['identity'].get('handle')) is int
                and row['identity']['handle'] == row['full_handle']
                and row.get('body_component_rtti', {}).get('object_suboffset') == 0
                and row.get('scene_rtti', {}).get('object_suboffset') == 0,
                'Fresh scalar actor identity/model/scene differs')
        require(type(row.get('m_angRotation_raw_hex')) is str
                and type(row.get('model_state_root_offsets_raw_hex')) is str
                and type(row.get('root_offset_reset_serial_raw_hex')) is str
                and len(bytes.fromhex(row['m_angRotation_raw_hex'])) == 12
                and len(bytes.fromhex(row['model_state_root_offsets_raw_hex'])) == 12
                and len(bytes.fromhex(row['root_offset_reset_serial_raw_hex'])) == 4,
                'Typed scalar field width differs')
    return {'schema': raw['schema'], 'candidate_sha256': CANDIDATE_SHA,
            'contract_sha256': BATCH_CONTRACT_SHA, 'actor_count': 10,
            'two_pass_equal': True, 'reader_public_tick': None,
            'scope': 'angles/root-offset XYZ/reset serial only; no pose/bone-buffer/AWP/visibility inference'}


@contextlib.contextmanager
def installed():
    original_context = v9.installed
    old_ticks = v9.TICKS
    old_cases = v9.cases
    v9.TICKS = TICKS
    v9.cases = body_cases
    try:
        with original_context():
            prior = {name: getattr(base, name) for name in
                 ('CASES', 'check_static', 'make_plan', 'run_case', 'write_new', 'initialize_case_cursor')}
            original_check = base.check_static
            original_make = base.make_plan
            original_write = base.write_new

            def check_static():
                pins = dict(original_check())
                pins.update(body_pins())
                pins[str(Path(__file__).resolve())] = sha(__file__)
                return pins

            def make_plan(path, output_root):
                plan = original_make(path, output_root)
                plan['schema'] = 'owned-generated-body-batch-plan.14188.v1'
                plan['cases'] = body_cases()
                pins = body_pins()
                pins[str(Path(__file__).resolve())] = sha(__file__)
                plan['inputs'].update(pins)
                plan['capture_contract'] = {
                    'reader': str(BATCH_READER.resolve()), 'reader_sha256': BATCH_READER_SHA,
                    'reader_contract': str(BATCH_CONTRACT.resolve()), 'reader_contract_sha256': BATCH_CONTRACT_SHA,
                    'closed_result_qualifier': str(ZERO_QUALIFIER.resolve()),
                    'closed_result_qualifier_sha256': ZERO_QUALIFIER_SHA,
                    'boundary_ticks': list(TICKS), 'external_netcon_exact_tick_brackets': True,
                    'reader_native_public_tick': None, 'reader_derives_public_clock': False,
                    'actors': 10, 'sampled_fields': ['m_angRotation', 'm_flRootBoneOffset_xyz', 'm_nRootBoneOffsetResetSerialNumber'],
                    'two_pass_equal': True, 'bone_buffers_read': False, 'AWP_or_weapon_reads': False,
                    'World7_reader_invoked': False, 'names_or_selector_invoked': False,
                    'images': 0, 'native_function_calls': 0, 'process_memory_writes': 0,
                    'physical_acceptance': False, 'acceptance': False,
                }
                plan['source_boundary'] = {
                    'candidate': str(CANDIDATE.resolve()), 'candidate_sha256': CANDIDATE_SHA,
                    'scope': 'exact final 198F candidate; no derivative or native acceptance inferred',
                }
                plan['prior_batch_attempt'] = {
                    'runner': str(V1_RUNNER.resolve()), 'runner_sha256': V1_RUNNER_SHA,
                    'plan': str(V1_PLAN.resolve()), 'plan_sha256': V1_PLAN_SHA,
                    'partial_evidence': str(V1_PARTIAL.resolve()), 'partial_evidence_sha256': V1_PARTIAL_SHA,
                    'outcome': 'first owned session launched and closed normally; startup did not begin because the V1 wrapper looked for POSE17 on the V9 module; no body samples were produced',
                }
                plan['skip_packet_cap_recovery'] = {
                    'schema': 'owned-demo-skip-packet-cap-batch.14188.v1',
                    'helper': str(SKIP_CAP_HELPER.resolve()),
                    'helper_sha256': SKIP_CAP_HELPER_SHA,
                    'helper_test': str(SKIP_CAP_TEST.resolve()),
                    'helper_test_sha256': SKIP_CAP_TEST_SHA,
                    'registration_and_configuration_proof': str(SKIP_CAP_PROOF.resolve()),
                    'registration_and_configuration_proof_sha256': SKIP_CAP_PROOF_SHA,
                    'registration_proof': str(SKIP_CAP_REGISTRATION_PROOF.resolve()),
                    'registration_proof_sha256': SKIP_CAP_REGISTRATION_PROOF_SHA,
                    'cvar': skip_cap.CAP_NAME,
                    'pinned_engine_registration_default': 100,
                    'pinned_installed_gameinfo_default': SKIP_CAP_BASELINE,
                    'runtime_original_value_must_be': SKIP_CAP_BASELINE,
                    'temporary_value': SKIP_CAP_BOUNDED,
                    'temporary_cap_is_bounded': True,
                    'lease_scope': 'only the owned 2548 case; restore original before NetCon close in every exit path',
                    'seek': 'maintained exact seek to 2548 after temporary cap readback; accept only exact target stable cursor, no step fallback/retry',
                    'prior_v2_failed_partial': str(V2_PARTIAL.resolve()),
                    'prior_v2_failed_partial_sha256': V2_PARTIAL_SHA,
                    'prior_v2_seek_trace': {'path': str(V2_GOTO_TRACE.resolve()), 'sha256': V2_GOTO_TRACE_SHA},
                    'prior_v2_first_stalled_mark_trace': {'path': str(V2_FIRST_MARK_TRACE.resolve()), 'sha256': V2_FIRST_MARK_TRACE_SHA},
                    'prior_v2_last_stalled_mark_trace': {'path': str(V2_LAST_MARK_TRACE.resolve()), 'sha256': V2_LAST_MARK_TRACE_SHA},
                    'process_memory_writes': 0, 'native_function_calls': 0,
                    'native_acceptance': False,
                }
                return plan

            def write_new(path, obj):
                if Path(path).name == 'result.json' and obj.get('schema') == 'owned-controller-words-diagnostic-run.14188.v3':
                    converted = dict(obj)
                    converted['batch_reader'] = str(BATCH_READER.resolve())
                    converted['batch_reader_sha256'] = BATCH_READER_SHA
                    converted['batch_contract'] = str(BATCH_CONTRACT.resolve())
                    converted['batch_contract_sha256'] = BATCH_CONTRACT_SHA
                    converted['batch_scope'] = {
                        'schema': 'owned-generated-body-batch-run.14188.v1',
                        'scope': 'typed ten-actor body scalar diagnostic; no pose/AWP/bone-buffer/visibility claim',
                        'reader_public_tick': None,
                    }
                    converted['physical_acceptance'] = False
                    converted['acceptance'] = False
                    return original_write(path, converted)
                return original_write(path, obj)

            def run_case(plan, case, out):
                candidate = Path(case['candidate'])
                digest = case['candidate_sha256']
                require(candidate == CANDIDATE and sha(candidate) == digest == CANDIDATE_SHA,
                        'Exact final candidate changed')
                out.mkdir()
                adapter = [sys.executable, str(base.PASSIVE), '--demo', str(candidate), '--demo-sha256',
                           digest, '--out', str(out), '--port', str(base.PORT)]
                helper = v9.load(base.PASSIVE, 'generated_body_passive_' + case['label']).load_helper(candidate, digest)
                stage = {'case': case, 'owner': None, 'acceptance': False}
                nc = None
                handle = None
                launch_attempted = False
                kernel = None
                try:
                    base.call(adapter + ['preflight'], out / (case['label'] + '-preflight.json'), timeout=60)
                    launch_attempted = True
                    base.call(adapter + ['launch', '--fps-max', '30'], out / (case['label'] + '-launch.json'), timeout=330)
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
                    pose17 = v9.load(base.POSE17, 'generated_body_pose17_' + case['label'])
                    startup = v9.load(v9.STARTUP_PATH, 'generated_body_startup_' + case['label'])
                    cursor = base.initialize_case_cursor(case, candidate, out, nc, helper, sess, pose17, startup)
                    stage['startup_pause'] = cursor['startup_pause']
                    stage['backward_anchor_seek'] = cursor['backward_anchor_seek']
                    stage['backward_anchor_stable'] = cursor['backward_anchor_stable']
                    stage['target_seek'] = cursor['seek']
                    stage['target_stable'] = cursor['target_stable']
                    if cursor.get('timescale_before_anchor') is not None:
                        stage['timescale_before_anchor'] = cursor['timescale_before_anchor']
                    if cursor.get('bounded_recovery') is not None:
                        stage['bounded_cursor_recovery'] = cursor['bounded_recovery']
                    if cursor.get('skip_packet_cap_lease') is not None:
                        stage['skip_packet_cap_lease'] = cursor['skip_packet_cap_lease']
                    stage['public_tick_bracket_before'] = exact_public_tick(helper, nc, case['public_tick'])
                    body_output = out / (case['label'] + '-generated-body.json')
                    argv = [sys.executable, str(BATCH_READER), '--pid', str(sess.data['cs2_pid']),
                            '--expected-process-start-utc-ticks', str(sess.data['expected_process_start_utc_ticks']),
                            '--owner-token', sess.data['owner_token'], '--contract', str(BATCH_CONTRACT),
                            '--contract-sha256', BATCH_CONTRACT_SHA, '--output', str(body_output)]
                    base.call(argv, out / (case['label'] + '-generated-body-invoke.json'), timeout=90)
                    raw = json.loads(body_output.read_text(encoding='utf-8'))
                    stage['generated_body'] = {
                        'path': str(body_output), 'sha256': sha(body_output),
                        'admission': validate_body(raw, case, sess),
                    }
                    bracket_after = exact_public_tick(helper, nc, case['public_tick'])
                    # Preserve the legacy closed-run consumer envelope while
                    # making the raw scalar batch the sole archived payload.
                    stage['words'] = {
                        'path': str(body_output), 'sha256': sha(body_output), 'raw': raw,
                        'public_tick_bracket': [stage['public_tick_bracket_before'][0], bracket_after[0]],
                    }
                    stage['generated_body']['public_tick_bracket_after'] = bracket_after
                    return stage
                finally:
                    original_error = sys.exc_info()[1]
                    if original_error is not None:
                        stage['diagnostic_error'] = {'type': type(original_error).__name__, 'message': str(original_error)}
                    cleanup_errors = []
                    if nc is not None:
                        try:
                            restored_cap = skip_cap.restore_skip_packet_cap(nc, sess.assert_owned if sess is not None else lambda: None)
                            if restored_cap is not None:
                                stage['skip_packet_cap_restore'] = restored_cap
                        except BaseException as ex:
                            cleanup_errors.append({'type': type(ex).__name__, 'message': str(ex),
                                                   'scope': 'skip-packet-cap restore before NetCon close'})
                        try:
                            nc.close()
                        except BaseException as ex:
                            cleanup_errors.append({'type': type(ex).__name__, 'message': str(ex)})
                    sess = helper.Session(out, base.PORT) if (out / 'session.json').is_file() else None
                    if launch_attempted and sess is not None and sess.data.get('cs2_pid'):
                        try:
                            first = base.call(adapter + ['finish'], out / (case['label'] + '-finish.json'), timeout=90, ok=False)
                            stage['finish_first_returncode'] = first.returncode
                            sess = helper.Session(out, base.PORT)
                            if first.returncode != 0:
                                owned_pid = int(stage['owner']['cs2_pid']) if stage.get('owner') and stage['owner'].get('cs2_pid') else None
                                others = [p for p in helper.base.game_processes() if owned_pid is not None and int(p['ProcessId']) == owned_pid]
                                base.require(not others, 'Finish retry forbidden while exact owned process remains live')
                                base.call(adapter + ['finish'], out / (case['label'] + '-finish-retry.json'), timeout=90, ok=True)
                            sess = helper.Session(out, base.PORT)
                            base.require(sess.data.get('cs2_pid') is None and sess.data.get('cs2_exited') is True
                                         and sess.data.get('lookat_restored') is True,
                                         'Owned cleanup/config restoration not proved')
                            if handle:
                                deadline = time.monotonic() + 60
                                code = __import__('ctypes').wintypes.DWORD()
                                while time.monotonic() < deadline:
                                    base.require(kernel.GetExitCodeProcess(handle, __import__('ctypes').byref(code)),
                                                 'Owned process exit read failed')
                                    if code.value != 259:
                                        break
                                    time.sleep(.25)
                                base.require(code.value == 0, 'Owned CS2 did not exit with code 0')
                                stage['owned_exit_code'] = int(code.value)
                            stage['cleanup'] = {'session_path': str(sess.path), 'session_sha256': sha(sess.path),
                                                'owned_pid_released': sess.data.get('pid_released'),
                                                'normal_finish': True, 'config_restored': True}
                        except BaseException as ex:
                            cleanup_errors.append({'type': type(ex).__name__, 'message': str(ex)})
                    elif launch_attempted and sess is not None and sess.data.get('cs2_pid') is None:
                        stage['cleanup'] = {'session_path': str(sess.path), 'session_sha256': sha(sess.path),
                                            'normal_finish': sess.data.get('cs2_exited') is True,
                                            'config_restored': sess.data.get('lookat_restored') is True}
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
                        failure = RuntimeError('Owned cleanup/process-exit proof failed: ' + repr(cleanup_errors))
                        if original_error is not None:
                            raise failure from original_error
                        raise failure

            base.__dict__.update({'check_static': check_static, 'make_plan': make_plan,
                                  'run_case': run_case, 'write_new': write_new, 'CASES': body_cases(),
                                  'initialize_case_cursor': initialize_body_case_cursor})
            try:
                yield
            finally:
                for name, value in prior.items():
                    setattr(base, name, value)
    finally:
        v9.TICKS = old_ticks
        v9.cases = old_cases


def main():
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
            plan = base.make_plan(args.plan, args.output_root)
            base.write_new(args.plan, plan)
            print(json.dumps({'plan': str(args.plan.resolve()), 'sha256': sha(args.plan),
                              'output_root': plan['output_root'], 'execute_required': True,
                              'acceptance': False}))
        else:
            receipt = base.execute(args.plan, args.plan_sha256)
            output_root = Path(json.loads(args.plan.read_text(encoding='utf-8'))['output_root'])
            result_path = output_root / 'result.json'
            print(json.dumps({'result': str(result_path), 'sha256': sha(result_path),
                              'schema': json.loads(result_path.read_text(encoding='utf-8'))['schema'],
                              'acceptance': False}))


if __name__ == '__main__':
    main()
