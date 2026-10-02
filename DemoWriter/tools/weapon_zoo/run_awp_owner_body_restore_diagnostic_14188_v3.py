"""Additive bounded-world-budget successor for the current-body/AWP diagnostic.

This add-on reuses the existing no-image owned playback lifecycle and the V5
owner/body operand reader. It measures ticks 1548 and 1702 on the exact final
198F candidate in separate owned sessions. It does not apply edits, call native
functions, write process memory, capture images, or claim physical acceptance.
V7 startup failure and V8 World7-budget failure remain pinned history.
"""
from __future__ import annotations

import argparse
import contextlib
import copy
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
REPORTS = ROOT / 'reports/build-transition-14188-20261001'
BASE_PATH = HERE / 'run_controller_words_diagnostic_14188_v3.py'
BASE_SHA = '05DEA70BCB049633E8F0C9273F1532ECB78700DB3078F3E981D833963CEB781F'
READER_PATH = HERE / 'read_owned_awp_phase_operands_14188_v5.py'
READER_SHA = 'F06D1976B4A591EC152891031841335C03BBA270BE7B5141FB6868E3BD856273'
READER_TEST = HERE / 'test_read_owned_awp_phase_operands_14188_v5.py'
READER_TEST_SHA = 'A95F830694B796DFA4E14A54D5A458165BD1522D6F419491A93F48FEDE28682F'
WORLD_PATH = REPORTS / 'corrected-wa-native-noimage-v1/read_owned_world_14188_v8.py'
WORLD_SHA = '0B975F032682FCBBEF03C50E44327703E7C64285B50B1FDC32BB1A61DCCC445F'
WORLD_TEST = HERE / 'test_awp_owner_body_restore_v3_world_budget.py'
WORLD_TEST_SHA = 'FF2B68DDF4A90E3C7DB05EB516613F480894A6B585962D51034D28D84C462864'
WORLD_PARENT = REPORTS / 'corrected-wa-native-noimage-v1/read_owned_world_14188_v7.py'
WORLD_PARENT_SHA = '3EB6BCC78026E4D19C6D6CEC1F095E113B0C3AA7470530E6EE6657F8AB3E213A'
V8_RUNNER = HERE / 'run_awp_owner_body_restore_diagnostic_14188_v2.py'
V8_RUNNER_SHA = 'BA4FCCC34939953E3CF654B46D0B2EA7DA8D82E75A20A9A41D4BA574636C059B'
V8_PLAN = REPORTS / 'two-tick-geometry-cpu-checkpoint-v1/awp-owner-body-restore-v8-plan.json'
V8_PLAN_SHA = 'CB4206111A5A901F4D283073D0939CB0E156E3BE026D2083DD0856A75A85611B'
V8_INVOKE = ROOT / '.scratch/awp-owner-body-restore-v8/candidate-198f-t1548/candidate-198f-t1548-world-binding-invoke.json'
V8_INVOKE_SHA = 'F73DE7FA609DE30D458037F7453C29AC80186C579299F871B4C29B68774AA519'
V8_FAILURE = ROOT / '.scratch/awp-owner-body-restore-v8/candidate-198f-t1548/candidate-198f-t1548-world-binding.json.failure.json'
V8_FAILURE_SHA = '83C757ED25C5C45BC13B83585F98A852440923223CDBFBA74F7EC1A1BAB47A03'
V8_PARTIAL = ROOT / '.scratch/awp-owner-body-restore-v8/candidate-198f-t1548/partial-evidence.json'
V8_PARTIAL_SHA = '891FA5DED2E36E674477193FDB088C1BC3B0B6076789BB2E0E34EDDCEF34A9CD'
V8_TERMINAL_FENCE_PRELIM = ROOT / '.scratch/body-root-native-v8-terminal-census-v1.json'
V8_TERMINAL_FENCE_PRELIM_SHA = 'BB6055F607A74996AA568F17568BFBBE9127F4524E997A36474824418A245A59'
V8_TERMINAL_FENCE = ROOT / '.scratch/body-root-native-v8-terminal-census-v2.json'
V8_TERMINAL_FENCE_SHA = '9DC6269B3EDA67029719DBF7F69BE8565E6CD0F4B8F920AF6C5D82CAF73C1847'

V9_PLAN_DEFAULT = REPORTS / 'two-tick-geometry-cpu-checkpoint-v1/awp-owner-body-restore-v9-plan.json'
V9_OUTPUT_DEFAULT = ROOT / '.scratch/awp-owner-body-restore-v9'

CANDIDATE = ROOT / '.scratch/final-graft-cumulative-v6-wb326-v10/wF2/old-demo-engine-recipes.dem'
CANDIDATE_SHA = '198F381A900A9A14AFE2822AB746A4F6462434D15960EC080D5406CC78A820B6'
EXECUTION = ROOT / '.scratch/final-graft-cumulative-v6-wb326-v10/_executor/execution-receipt.json'
EXECUTION_SHA = '7314FCD9BB140FC29329B3333895998E097D9E3101AFF050EC489E8E0450C6AF'
GRAFT_REPORT = ROOT / '.scratch/final-graft-cumulative-v6-wb326-v10/wF2/graft-report.json'
SLOT_STREAM = ROOT / '.scratch/final-graft-cumulative-v6-wb326-v10/wB/pawn326-slot-stream.json'
REFERENCE_AUDIT = REPORTS / 'two-tick-geometry-cpu-checkpoint-v1/matched-wb326-reference-proof-v2.json'
REFERENCE_AUDIT_SHA = '4620608FB4F83F9FE77E764BCE4A2BF1EAE0844E8E8FAB8C64688A034443A6FF'
SAS_MODEL = 'agents/models/ctm_sas/ctm_sas.vmdl'
TARGET_PAWN = 326
TARGET_NAME = 'Srb-011'
TARGET_HANDLE = 22577478
TARGET_CONTROLLER_HANDLE = 11665420
TICKS = (1548, 1702)
V7_PATH = HERE / 'run_awp_owner_body_restore_diagnostic_14188_v1.py'
V7_SHA = 'CA5498FE1E554F6CA82E30B7D99D74F43A5C8D6592115F89451357E2C3882F91'
STARTUP_PATH = HERE / 'awp_owner_body_startup_step_14188_v1.py'
STARTUP_SHA = '10023A2E7972DF49692A7311B0A7CB4DE0FF69473B6AA07A5369AB41E6C950B4'
STARTUP_TEST_PATH = HERE / 'test_awp_owner_body_startup_step_14188_v1.py'
STARTUP_TEST_SHA = '2DEE8A3F22C172D2C102ABB616130EC1651814EFA0C32CE85B5B482670A73B67'
V14_FLOW = REPORTS / 'corrected-wa-native-noimage-v1/run_backward_world_hud_diagnostic_14188_v3.py'
V14_FLOW_SHA = 'EC5D7B28142B382147BFB566C8D745DFEF70B53353905AE9CDBA0CD13C811E20'
V7_PLAN = REPORTS / 'two-tick-geometry-cpu-checkpoint-v1/awp-owner-body-restore-v7-plan.json'
V7_PLAN_SHA = '5F6C2918396D348DBAB04314D07D82C6855569988B5260EA70E76F2F51BE3BE4'
V7_PARTIAL = ROOT / '.scratch/awp-owner-body-restore-v7/candidate-198f-t1548/partial-evidence.json'
V7_PARTIAL_SHA = '4FE125D644D4C40B551EF855C9509D1370FAB28F6208F829BB03BD8604516C94'
V7_COMMAND_1 = ROOT / '.scratch/awp-owner-body-restore-v7/candidate-198f-t1548/console-command-00001.json'
V7_COMMAND_1_SHA = 'B04691ED3867431A2A5F1807915B4D5D3264711DD4B16E4F3F4F805CE52B6404'
V7_COMMAND_2 = ROOT / '.scratch/awp-owner-body-restore-v7/candidate-198f-t1548/console-command-00002.json'
V7_COMMAND_2_SHA = '8375A2E548EB089FE6AA68B22C019028BC844B1123A6BEB574C2B0083E8E00DF'
V7_TERMINAL_FENCE = ROOT / '.scratch/body-root-native-v7-terminal-census-v2.json'
V7_TERMINAL_FENCE_SHA = 'CFB284B5716BEA6E864F36D5D1F830FB41C3CE939C9AD030981A1515883CBBF8'


def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def sha(path: Path | str) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest().upper()


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    require(spec is not None and spec.loader is not None, 'Cannot load pinned module: ' + str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


require(sha(BASE_PATH) == BASE_SHA, 'Frozen owned lifecycle changed')
base = load(BASE_PATH, 'awp_owner_body_restore_lifecycle_v3')
reader = load(READER_PATH, 'awp_owner_body_restore_reader_v5')
ORIGINAL_BASE = {
    name: getattr(base, name)
    for name in ('WORDS', 'PINS', 'WORLD', 'CASES', 'check_static', 'make_plan',
                 'admit_word_result', 'run_case', 'STARTUP')
}


def candidate_provenance() -> dict:
    require(sha(CANDIDATE) == CANDIDATE_SHA, 'Final 198F candidate changed')
    require(sha(EXECUTION) == EXECUTION_SHA, 'Cumulative execution receipt changed')
    execution = json.loads(EXECUTION.read_text(encoding='utf-8'))
    require(execution.get('schema') == 'final-graft-rebuild-execution.v2'
            and execution.get('native_launch') is False
            and execution.get('acceptance_passed') is False
            and execution.get('status') == 'completed_all_six_cpu_graft_stages',
            'Cumulative execution scope differs')
    require(execution.get('final_sha256', '').upper() == CANDIDATE_SHA,
            'Cumulative execution receipt does not identify 198F')
    graft = json.loads(GRAFT_REPORT.read_text(encoding='utf-8'))
    slots = json.loads(SLOT_STREAM.read_text(encoding='utf-8'))
    require(graft.get('final_sha256', '').upper() == CANDIDATE_SHA,
            'Final W_F2 graft report does not identify 198F')
    frames = slots.get('frames')
    require(slots.get('schema') == 'ag2-slot-stream-v1'
            and slots.get('target_pawn') == TARGET_PAWN
            and type(frames) is list and frames
            and frames[0].get('target_tick') == 1549
            and frames[-1].get('target_tick') == 1701
            and frames[0].get('source_tick') == 6988
            and frames[-1].get('source_tick') == 7140,
            'W_B pawn 326 slot stream differs')
    matched = json.loads(REFERENCE_AUDIT.read_text(encoding='utf-8'))
    require(sha(REFERENCE_AUDIT) == REFERENCE_AUDIT_SHA
            and matched.get('capture', {}).get('sha256') is not None,
            'Matched pawn 326 source audit changed')
    return {
        'schema': 'awp-owner-body-candidate-provenance.14188.v1',
        'candidate': str(CANDIDATE.resolve()), 'candidate_sha256': CANDIDATE_SHA,
        'execution_receipt': str(EXECUTION.resolve()), 'execution_receipt_sha256': EXECUTION_SHA,
        'wF2_graft_report': str(GRAFT_REPORT.resolve()), 'wF2_graft_report_sha256': sha(GRAFT_REPORT),
        'pawn326_slot_stream': str(SLOT_STREAM.resolve()), 'pawn326_slot_stream_sha256': sha(SLOT_STREAM),
        'matched_source_audit': str(REFERENCE_AUDIT.resolve()),
        'matched_source_audit_sha256': REFERENCE_AUDIT_SHA,
        'source_boundary': {'target_tick': 1549, 'source_tick': 6988,
                            'scope': 'W_B graft provenance only; no source/native handle equality asserted'},
        'native_acceptance': False,
    }


def input_pins() -> dict[str, str]:
    require(sha(READER_PATH) == READER_SHA and sha(READER_TEST) == READER_TEST_SHA,
            'V5 reader or focused tests changed')
    _, _, reader_pins = reader.verify()
    reader_pins[str(READER_PATH.resolve())] = READER_SHA
    reader_pins[str(READER_TEST.resolve())] = READER_TEST_SHA
    require(sha(WORLD_PATH) == WORLD_SHA and sha(WORLD_PARENT) == WORLD_PARENT_SHA,
            'Bounded World7-compatible reader or its V7 parent changed')
    reader_pins[str(WORLD_PATH.resolve())] = WORLD_SHA
    require(sha(WORLD_TEST) == WORLD_TEST_SHA, 'World8 focused tests changed')
    reader_pins[str(WORLD_TEST.resolve())] = WORLD_TEST_SHA
    reader_pins[str(WORLD_PARENT.resolve())] = WORLD_PARENT_SHA
    for path, expected in ((V8_RUNNER, V8_RUNNER_SHA), (V8_PLAN, V8_PLAN_SHA),
                           (V8_INVOKE, V8_INVOKE_SHA), (V8_FAILURE, V8_FAILURE_SHA),
                           (V8_PARTIAL, V8_PARTIAL_SHA),
                           (V8_TERMINAL_FENCE_PRELIM, V8_TERMINAL_FENCE_PRELIM_SHA),
                           (V8_TERMINAL_FENCE, V8_TERMINAL_FENCE_SHA)):
        require(sha(path) == expected, 'Frozen V8 startup/world-budget failure lineage changed: ' + str(path))
        reader_pins[str(path.resolve())] = expected
    provenance = candidate_provenance()
    for key in ('candidate', 'execution_receipt', 'wF2_graft_report', 'pawn326_slot_stream', 'matched_source_audit'):
        path_key = key + ('_sha256' if key != 'candidate' else '_sha256')
        reader_pins[provenance[key]] = provenance[path_key]
    for path, expected in (
        (V7_PATH, V7_SHA), (V7_PLAN, V7_PLAN_SHA),
        (V7_PARTIAL, V7_PARTIAL_SHA), (V7_COMMAND_1, V7_COMMAND_1_SHA),
        (V7_COMMAND_2, V7_COMMAND_2_SHA), (V7_TERMINAL_FENCE, V7_TERMINAL_FENCE_SHA),
        (STARTUP_PATH, STARTUP_SHA), (STARTUP_TEST_PATH, STARTUP_TEST_SHA),
        (V14_FLOW, V14_FLOW_SHA),
    ):
        actual = sha(path)
        require(actual == expected,
                'Frozen V7/startup lineage input changed: ' + str(path))
        reader_pins[str(path.resolve())] = actual
    return reader_pins


def check_static():
    pins = dict(ORIGINAL_BASE['check_static']())
    extra = input_pins()
    for path, expected in extra.items():
        require(sha(path) == expected, 'Pinned owner/body diagnostic input changed: ' + path)
    require(sha(STARTUP_PATH) == STARTUP_SHA, 'Bounded startup-step adapter changed')
    require(sha(WORLD_PATH) == WORLD_SHA, 'Bounded World7-compatible reader changed')
    return pins | extra | {str(Path(__file__).resolve()): sha(__file__)}


def cases() -> list[dict]:
    return [
        {
            'label': f'candidate-198f-t{tick}', 'candidate': str(CANDIDATE),
            'candidate_sha256': CANDIDATE_SHA, 'source_pawn_index': TARGET_PAWN,
            'public_tick': tick, 'backward_anchor_tick': 7750,
            'source_actor': 'Stone', 'recorded_name': TARGET_NAME,
            'expected_model': SAS_MODEL,
            'purpose': 'fresh current owner/body/AWP diagnostic at preserved source boundary',
        }
        for tick in TICKS
    ]


def _valid_v5_observation(raw: dict) -> dict:
    require(type(raw) is dict
            and raw.get('schema') == 'owned-awp-phase-root-owner-body-operands.14188.v5'
            and raw.get('acceptance') is False and raw.get('physical_acceptance') is False
            and raw.get('native_function_calls') == 0
            and raw.get('process_memory_writes') == 0 and raw.get('images') == 0,
            'V5 owner/body reader schema or diagnostic scope differs')
    obs = raw.get('observation')
    require(type(obs) is dict and obs.get('sampled_state_equal') is True
            and type(obs.get('observations')) is list and len(obs['observations']) == 3,
            'Engine-pause three-sample state proof differs')
    require(obs.get('callback_phase_proven') is False
            and obs.get('pose_or_visibility_accepted') is False,
            'Diagnostic reader claims an unqualified phase or pose')
    expected_tick = _active_case.get('public_tick') if _active_case else None
    reader_tick = obs.get('public_demo_tick')
    raw_tick = raw.get('public_tick')
    require('public_demo_tick' in obs and 'public_tick' in raw
            and type(expected_tick) is int
            and (reader_tick is None or (type(reader_tick) is int and reader_tick == expected_tick))
            and (raw_tick is None or (type(raw_tick) is int and raw_tick == expected_tick)),
            'V5 reader exposed a conflicting public tick; absent reader clock is retained as unavailable')
    for side_name in ('before', 'after'):
        side = obs.get(side_name)
        require(type(side) is dict and side.get('original_sample_stable') is True
                and side.get('provider_chain_stable') is True
                and side.get('original_v1_before') == side.get('original_v1_after'),
                'Original V1/provider sample is not stable')
        original = side['original_v1_before']
        require(original.get('pointer_acquisition', {}).get('stable_two_pass') is True
                and len(bytes.fromhex(original['controller_b0_c3_raw_hex'])) == 20
                and len(bytes.fromhex(original['entity_3b4_3bb_raw_hex'])) == 8,
                'Original qualified controller/model words differ')
        root = side.get('root_scene_operands')
        require(type(root) is dict and root.get('root_scene_chain_stable') is True
                and root.get('render_output_basis_read') is False
                and root.get('callback_phase_qualified') is False
                and root.get('physical_acceptance') is False
                and root.get('before') == root.get('after'),
                'Current AWP root/scene operand bracket differs')
        body = root.get('owner_body_operands')
        require(type(body) is dict and body.get('two_pass_equal') is True
                and body.get('before') == body.get('after')
                and body.get('native_acceptance') is False
                and body.get('world_transform_composition') == 'unresolved; no derived transform claimed',
                'Owner-body two-pass raw operand bracket differs')
        state = body['before']
        identity = state.get('owner_identity')
        require(type(identity) is dict and identity.get('valid') is True
                and identity.get('handle') == state.get('owner_full_handle')
                and type(identity.get('handle')) is int
                and identity.get('rtti', {}).get('name') == '.?AVC_CSPlayerPawn@@'
                and state.get('owner_model') == SAS_MODEL
                and state.get('scene_parent') == '0x0'
                and state.get('body_component_rtti', {}).get('name') == '.?AVCBodyComponentBaseAnimGraph@@',
                'Fresh owner full-generation/SAS/body identity differs')
        require(state.get('bone_count') == 94
                and state.get('root_bone') == {'name': 'root_motion', 'index': 0, 'parent': -1, 'valid': True}
                and len(bytes.fromhex(state['evaluated_root_motion_raw_hex'])) == 32
                and len(bytes.fromhex(state['model_state_root_offsets_raw_hex'])) == 12
                and len(bytes.fromhex(state['m_angRotation_raw_hex'])) == 12,
                'SAS body operand widths/root qualification differ')
    require(obs.get('before') == obs.get('after'),
            'Top-level current sample changed across the two passes')
    return obs


def admit_result(raw):
    return _valid_v5_observation(raw)


def validate_external_tick_join(raw: dict, case: dict, bracket) -> dict:
    tick = case.get('public_tick')
    require(type(tick) is int and type(bracket) is list and len(bracket) == 2,
            'Exact external NetCon public-tick bracket differs from case')
    for row in bracket:
        require(type(row) is dict and set(row) == {'stable_reads', 'tick'}
                and type(row.get('tick')) is int and row['tick'] == tick
                and type(row.get('stable_reads')) is list and len(row['stable_reads']) == 2
                and all(type(value) is int and value == tick for value in row['stable_reads']),
                'External exact-tick read shape/value differs')
    obs = raw.get('observation', {})
    reader_ticks = {'top_level_public_tick': raw.get('public_tick'),
                    'reader_public_demo_tick': obs.get('public_demo_tick')}
    for label, value in reader_ticks.items():
        require(value is None or (type(value) is int and value == tick),
                'V5 ' + label + ' conflicts with the external exact tick bracket')
    return {
        'case_public_tick': tick,
        'exact_external_netcon_bracket': [dict(row) for row in bracket],
        'reader_public_tick_fields': reader_ticks,
        'reader_clock_available': any(value is not None for value in reader_ticks.values()),
        'scope': 'the inherited paused NetCon bracket supplies the case tick; the V5 reader does not derive public demo time',
    }


_active_case = None


def admit_any_result(raw):
    # The frozen lifecycle's closed historical B3FE receipt is still validated
    # by its original V1 admission; only fresh case output uses this V5 gate.
    if raw.get('schema') == 'owned-native-animation-controller-raw-words.14188.v1':
        return ORIGINAL_BASE['admit_word_result'](raw)
    return admit_result(raw)


@contextlib.contextmanager
def installed():
    patch = {
        'WORDS': READER_PATH,
        'WORLD': WORLD_PATH,
        'PINS': dict(ORIGINAL_BASE['PINS']) | input_pins() | {str(WORLD_PATH): WORLD_SHA},
        'CASES': cases(),
        'check_static': check_static,
        'admit_word_result': admit_any_result,
        'STARTUP': STARTUP_PATH,
    }
    previous = {name: getattr(base, name) for name in patch}
    original_make_plan = base.make_plan

    def make_plan(plan_path, output_root):
        plan = original_make_plan(plan_path, output_root)
        require(plan.get('schema') == 'owned-controller-words-diagnostic-plan.14188.v3',
                'Frozen lifecycle plan schema changed')
        plan['schema'] = 'owned-awp-owner-body-restore-diagnostic-plan.14188.v1'
        plan['cases'] = cases()
        pins = input_pins()
        plan['inputs'].update(pins)
        plan['inputs'][str(Path(__file__).resolve())] = sha(__file__)
        plan['historical_lifecycle_evidence'] = plan.pop('reused_v2_evidence')
        plan['historical_lifecycle_evidence']['scope'] = (
            'Only retained source/lifecycle ancestry. Neither prior reference nor failed-candidate '
            'measurements are reused as current owner/body samples.'
        )
        plan['capture_contract'].update({
            'reader': str(READER_PATH.resolve()), 'reader_sha256': READER_SHA,
            'candidate_provenance': 'final six-stage CPU graft output 198F; no native acceptance',
            'target_ticks': list(TICKS), 'fresh_owned_session_per_tick': True,
            'fresh_current_owner_sas_body_operands': True,
            'owner_body_two_pass': True, 'root_scene_world_composition': 'unresolved',
            'callback_phase_qualified': False, 'physical_acceptance': False,
            'startup_adapter': str(STARTUP_PATH.resolve()),
            'startup_adapter_sha256': STARTUP_SHA,
            'startup_protocol': 'one bounded demo_step_tick 1 plus unique echo; exact actual cursor/path acknowledged; no pause toggle, resume, or reload',
            'startup_cursor_range': [0, 600],
            'world_reader': str(WORLD_PATH.resolve()),
            'world_reader_sha256': WORLD_SHA,
            'world_reader_schema': 'owned-world-HUD-engine-pause-census.14188.v7',
            'world_reader_budget_profile': 'fixed V7 census with bounded 60-second acquisition ceiling and telemetry',
            'world_acquisition_budget_seconds': 60,
            'world_budget_reason': 'fixed bounded V7 census pipeline exceeded20 seconds: two full identity passes, observer two-pass census, second-pass raw components, and fixed ten actor readiness/render summaries capped at eight entries each',
            'startup_public_tick_delta_assumed': False,
        })
        plan['v7_startup_failure_ancestry'] = {
            'runner': str(V7_PATH.resolve()), 'runner_sha256': V7_SHA,
            'plan': str(V7_PLAN.resolve()), 'plan_sha256': V7_PLAN_SHA,
            'partial_evidence': str(V7_PARTIAL.resolve()),
            'partial_evidence_sha256': sha(V7_PARTIAL),
            'command_00001': str(V7_COMMAND_1.resolve()),
            'command_00001_sha256': sha(V7_COMMAND_1),
            'command_00002': str(V7_COMMAND_2.resolve()),
            'command_00002_sha256': sha(V7_COMMAND_2),
            'terminal_fence': str(V7_TERMINAL_FENCE.resolve()),
            'terminal_fence_sha256': V7_TERMINAL_FENCE_SHA,
            'failure_scope': 'V7 failed in its startup pause sequence before measurement; this remains historical startup ancestry only.'
        }
        plan['v8_world_timeout_ancestry'] = {
            'runner': str(V8_RUNNER.resolve()), 'runner_sha256': V8_RUNNER_SHA,
            'plan': str(V8_PLAN.resolve()), 'plan_sha256': V8_PLAN_SHA,
            'failure': str(V8_FAILURE.resolve()), 'failure_sha256': V8_FAILURE_SHA,
            'partial_evidence': str(V8_PARTIAL.resolve()), 'partial_evidence_sha256': V8_PARTIAL_SHA,
            'terminal_fence': str(V8_TERMINAL_FENCE.resolve()),
            'terminal_fence_sha256': V8_TERMINAL_FENCE_SHA,
            'earlier_terminal_fence': str(V8_TERMINAL_FENCE_PRELIM.resolve()),
            'earlier_terminal_fence_sha256': V8_TERMINAL_FENCE_PRELIM_SHA,
            'failure_scope': 'V8 startup and seek succeeded; the unchanged World7 acquisition failed at its 20-second ceiling before measurement. V9 raises only that finite acquisition budget to 60 seconds.'
        }
        plan['candidate_provenance'] = candidate_provenance()
        return plan

    original_run_case = base.run_case

    def run_case(plan, case, out):
        global _active_case
        require(case in cases(), 'Unexpected case outside the two pinned restore boundaries')
        require(type(case.get('public_tick')) is int and case['public_tick'] in TICKS,
                'Unexpected owner/body sample tick')
        _active_case = case
        try:
            stage = original_run_case(plan, case, out)
            bracket = stage.get('words', {}).get('public_tick_bracket')
            raw = stage['words']['raw']
            stage['words']['case_tick_join'] = validate_external_tick_join(raw, case, bracket)
            owner = stage['live_actor']['full_handle']
            body = raw['observation']['before']['root_scene_operands']['owner_body_operands']['before']
            require(body['owner_identity']['handle'] == owner
                    and stage['live_awp_identity']['owner_full_handle'] == owner,
                    'Fresh V5 body and World7 AWP do not share the live pawn generation')
            return stage
        finally:
            _active_case = None

    base.__dict__.update(patch)
    base.make_plan = make_plan
    base.run_case = run_case
    try:
        yield
    finally:
        for name, value in previous.items():
            setattr(base, name, value)
        base.make_plan = original_make_plan
        base.run_case = original_run_case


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
            print(json.dumps({'cases': len(receipt['cases']),
                              'result': str(Path(json.loads(args.plan.read_text(encoding='utf-8'))['output_root']) / 'result.json'),
                              'acceptance': False}))


if __name__ == '__main__':
    main()
