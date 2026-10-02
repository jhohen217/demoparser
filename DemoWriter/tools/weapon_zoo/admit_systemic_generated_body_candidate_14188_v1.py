"""CPU-only admission of the systemic 40,000-write generated-body candidate."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / '.scratch/final-graft-cumulative-v6-wb326-v10/wF2/old-demo-engine-recipes.dem'
BASE_SHA = '198F381A900A9A14AFE2822AB746A4F6462434D15960EC080D5406CC78A820B6'
MAPPING = ROOT / 'reports/build-transition-14188-20261001/systemic-generated-body-mapping-cpu-v1/six-donor-mapping-v1.json'
MAPPING_SHA = '8FDD099854D65BA83C1D65BC0EB22B2499A7103E8D4FE7A1A7D6E2406D2B876F'
CONTRACT = ROOT / 'reports/build-transition-14188-20261001/systemic-generated-body-mapping-cpu-v1/ten-actor-native-contract-v1.json'
CONTRACT_SHA = '178196F253ACBC6171D39ADD437C322C0C15DAC39A2AA31A91BBEA076945F94D'
NATIVE_PLAN_DIR = ROOT / 'reports/build-transition-14188-20261001/two-tick-geometry-cpu-checkpoint-v1'
ZERO_QUALIFIER = ROOT / 'tools/weapon_zoo/qualify_generated_body_zero_restore_14188_v2.py'
ZERO_QUALIFIER_SHA = '9778B6E49CF80CDB31B055B92F7C958BB378AC3956EFDCF8ED92C821E580BF53'
CANDIDATE = ROOT / '.scratch/systemic-body-state-198f-v1/generated-body-state.dem'
APPLICATION = CANDIDATE.parent / 'application-receipt.json'
FIELD_REPORT = ROOT / '.scratch/systemic-body-preservation-v1/report.json'
STRUCTURE_REPORT = ROOT / '.scratch/systemic-body-structure-v1/report.json'
FIELD_PATHS = {(12, 7), (12, 48), (12, 49), (12, 50)}
WINDOWS = ('wB', 'wC', 'wD', 'wE', 'wF1', 'wF2')
SERIALS = {95: 327, 143: 847, 152: 101, 177: 136, 211: 830,
           213: 914, 298: 973, 302: 21, 326: 689, 381: 579}


def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def sha(path: Path | str) -> str:
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest().upper()


def read(path: Path | str):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def pin_matches(row: dict, path: Path, expected_sha: str | None = None) -> None:
    require(type(row) is dict and type(row.get('path')) is str
            and type(row.get('sha256')) is str and type(row.get('bytes')) is int,
            'Malformed role pin')
    p = Path(row['path']).resolve()
    require(p == path.resolve() and p.is_file(), 'Role path differs or is absent: ' + str(path))
    require(sha(p) == row['sha256'].upper() and p.stat().st_size == row['bytes'],
            'Role digest/size does not rehash: ' + str(p))
    if expected_sha is not None:
        require(row['sha256'].upper() == expected_sha.upper(), 'Frozen role hash differs: ' + str(p))


def mapping_contract(mapping: dict) -> dict[int, int]:
    require(mapping.get('schema') == 'systemic-generated-body-mapping.14188.v1'
            and mapping.get('target_sha256', '').upper() == BASE_SHA
            and mapping.get('first_tick') == 1549 and mapping.get('last_tick') == 2547
            and mapping.get('restore_tick') == 2548 and mapping.get('expected_pawn_ticks') == 9990
            and mapping.get('expected_field_writes') == 40000,
            'Systemic mapping scope differs from exact 1549..2548 contract')
    groups = mapping.get('groups')
    require(type(groups) is list and len(groups) == len(WINDOWS), 'Six donor groups required')
    generations: dict[int, int] = {}
    group_ranges: dict[str, tuple[int, int]] = {}
    for group, window in zip(groups, WINDOWS):
        require(group.get('window') == window and type(group.get('mappings')) is list
                and len(group['mappings']) == 10, 'Donor group/pawn count/order differs')
        first_ticks = group['mappings'][0].get('ticks')
        require(type(first_ticks) is list and first_ticks, 'Donor group interval is empty')
        group_start, group_end = first_ticks[0].get('target_tick'), first_ticks[-1].get('target_tick')
        require(type(group_start) is int and type(group_end) is int and group_end >= group_start,
                'Donor group target interval is malformed')
        group_ranges[window] = (group_start, group_end)
        expected_group_ticks = list(range(group_start, group_end + 1))
        seen: set[int] = set()
        for actor in group['mappings']:
            entity, serial = actor.get('target_entity'), actor.get('target_serial')
            require(type(entity) is int and entity in SERIALS and entity not in seen
                    and type(serial) is int and serial == SERIALS[entity]
                    and actor.get('target_class') == 41
                    and actor.get('target_paths') == [[12, 7], [12, 48], [12, 49], [12, 50]],
                    'Mapped pawn class/generation/field paths differ')
            seen.add(entity)
            old = generations.setdefault(entity, serial)
            require(old == serial, 'Recipient generation changes across donor groups')
            ticks = actor.get('ticks')
            require(type(ticks) is list and [r.get('target_tick') for r in ticks] == expected_group_ticks,
                    'Actor target rows do not match the exact contiguous group interval')
            require(all(type(r.get('target_tick')) is int and type(r.get('donor_tick')) is int
                        for r in ticks), 'Donor tick domain is not integer')
        require(seen == set(SERIALS), 'Donor group actor roster differs')
    require(set(generations) == set(SERIALS), 'Systemic mapping does not cover all ten pawns')
    require([group_ranges[name] for name in WINDOWS] == [
        (1549, 1701), (1702, 1748), (1749, 1927),
        (1928, 1981), (1982, 2177), (2178, 2547)],
        'Exact six donor window boundaries differ')
    for actor in SERIALS:
        intervals = [next(m for m in g['mappings'] if m['target_entity'] == actor)['ticks']
                     for g in groups]
        target_ticks = [row['target_tick'] for interval in intervals for row in interval]
        require(target_ticks == list(range(1549, 2548)),
                'Ten-pawn donor timeline has a gap, overlap, or wrong endpoint')
        require(all(a['donor_tick'] + 1 == b['donor_tick']
                    for interval in intervals for a, b in zip(interval, interval[1:])),
                'Donor timeline is not sequential across window handoffs')
    return generations


def validate_schedule(preparation: dict, generations: dict[int, int]) -> dict:
    require(preparation.get('schema') == 'systemic-generated-body-state-preparation.v3'
            and preparation.get('DEM_written') is False and preparation.get('acceptance') is False
            and preparation.get('target_sha256', '').upper() == BASE_SHA
            and preparation.get('internal_recipient_resets') == 0
            and preparation.get('restore_tick') == 2548,
            'Systemic writer preparation scope differs')
    rows = preparation.get('borrowed_writes')
    require(type(rows) is list and len(rows) == 40000, 'Exactly 40,000 scheduled writes required')
    require(preparation.get('qualification_replayed_on_invocation') is True,
            'Writer did not replay the closed native qualifier during preparation')
    seen: set[tuple[int, int, tuple[int, ...]]] = set()
    for row in rows:
        tick, entity = row.get('tick'), row.get('entity')
        path = tuple(row.get('field_path', []))
        require(type(tick) is int and 1549 <= tick <= 2548 and type(entity) is int
                and entity in generations and row.get('class_id') == 41
                and row.get('serial') == generations[entity] and path in FIELD_PATHS
                and type(row.get('wire_bits')) is str
                and re.fullmatch(r'\d+:[0-9a-f]+', row['wire_bits']) is not None,
                'Scheduled row is outside exact recipient/typed field/tick scope')
        key = (tick, entity, path)
        require(key not in seen, 'Duplicate scheduled recipient field write')
        seen.add(key)
    expected = {(tick, entity, path) for tick in range(1549, 2549)
                for entity in SERIALS for path in FIELD_PATHS}
    require(seen == expected, 'Schedule misses/duplicates a recipient field or exit restore')
    return {'write_count': len(rows), 'internal_ticks': [1549, 2547],
            'restore_tick': 2548, 'pawn_ticks': 9990, 'recipient_count': 10}


def validate_calibrated_v5_recovery_contract(plan: dict, current_runner_version: int) -> None:
    """Admit only the observed V5 calibration, never the failed V3 request or guessed cvar."""
    recovery = plan.get('second_boundary_cursor_recovery')
    prior = recovery.get('prior_v3_overshoot', {}) if type(recovery) is dict else {}
    require(current_runner_version == 5 and type(recovery) is dict
            and recovery.get('schema') == 'owned-generated-body-exact-step-recovery.14188.v2'
            and recovery.get('positioning') == (
                'timescale 1 before anchor; seek 7750; seek 2548; admit only exact stable current public tick 2502; '
                'request one bounded demo_step_tick 45 calibrated from the prior 46->2549 observation; require observed exact 2548 '
                'with five repeated marks and two exact 3-read NetCon brackets before and after scalar capture')
            and prior.get('partial_sha256', '').upper() == 'B0226A832E8016A90FCF3A4F175261730FC51EE8BB1F9D149F6CC14C7C75A937'
            and prior.get('dispatch_trace_sha256', '').upper() == '58AEE62CCCFBFA35A7DCC0C2B97B2574AB7A6C14D9F16C0F0224EEABC58C97D9'
            and prior.get('trace_sha256', '').upper() == '9768E8275E3A29E650792D33FDDC87F902FADCEC2588B6CB3C4FE6B97EA18E35'
            and prior.get('argument') == 46 and prior.get('observed_cursor') == 2549
            and recovery.get('step_argument_is_evidence_calibrated_request_only') is True
            and recovery.get('public_advance_from_argument_assumed') is False
            and recovery.get('step_argument_is_not_accepted_as_observed_advance') is True
            and recovery.get('overshoot_or_nonexact_endpoint') == 'reject without retry or corrective seek'
            and recovery.get('native_acceptance') is False
            and not plan.get('skip_packet_cap_recovery'),
            'Native plan must use calibrated V5 delta-45 recovery after the observed V3 overshoot; guessed cvar/old recovery refused')


def validate_exact_tick_bracket(rows: object, tick: int, label: str) -> None:
    require(type(rows) is list and len(rows) == 2
            and all(type(row) is dict and set(row) == {'stable_reads', 'tick'}
                    and type(row.get('tick')) is int and row['tick'] == tick
                    and type(row.get('stable_reads')) is list
                    and row['stable_reads'] == [tick, tick] for row in rows),
            label + ' is not two exact stable NetCon reads at the required public tick')


def validate_v5_case_recovery(case_result: dict, plan_recovery: dict) -> dict:
    """Recheck the actual 2548 observation receipt, not only its planned recipe."""
    recovery = case_result.get('bounded_cursor_recovery')
    require(type(recovery) is dict
            and recovery.get('schema') == 'owned-generated-body-exact-step-recovery.14188.v2'
            and recovery.get('seek_timeout') == 'paused seek to demo tick 2548 exceeded 20s during exact target wait'
            and recovery.get('current_cursor_tick') == 2502
            and recovery.get('step_argument') == 45
            and recovery.get('step_command') == 'demo_step_tick 45'
            and recovery.get('step_dispatches') == 1
            and recovery.get('argument_calibration', {}).get('argument_to_tick_advance_assumed') is False
            and recovery.get('public_tick_advance_assumed_from_argument') is False
            and recovery.get('endpoint_target_stable_reads') == 5
            and recovery.get('endpoint_exact') is True
            and recovery.get('overshoot_or_retry') is False
            and recovery.get('native_acceptance') is False,
            'Actual 2548 recovery record lacks the exact calibrated one-step result')
    validate_exact_tick_bracket(recovery.get('current_cursor_bracket'), 2502,
                                'Observed pre-step cursor bracket')
    validate_exact_tick_bracket(recovery.get('exact_netcon_endpoint_bracket'), 2548,
                                'Observed post-step exact endpoint bracket')
    samples = recovery.get('endpoint_samples')
    require(type(samples) is list and len(samples) >= 5
            and all(type(tick) is int and 2502 <= tick <= 2548 for tick in samples)
            and all(left <= right for left, right in zip(samples, samples[1:]))
            and samples[-5:] == [2548] * 5,
            'Actual endpoint cursor samples do not show five monotonic exact 2548 observations')
    ack = recovery.get('step_acknowledgement')
    require(type(ack) is str and ack.strip(), 'Bounded step dispatch acknowledgement is absent')
    calibration = recovery.get('argument_calibration')
    planned_calibration = plan_recovery.get('prior_v3_overshoot', {})
    require(type(calibration) is dict
            and calibration.get('prior_argument') == planned_calibration.get('argument') == 46
            and calibration.get('prior_observed_public_endpoint') == planned_calibration.get('observed_cursor') == 2549
            and calibration.get('admitted_start_cursor') == recovery['current_cursor_tick'] == 2502
            and calibration.get('candidate_argument') == recovery['step_argument'] == 45
            and calibration.get('argument_to_tick_advance_assumed') is False
            and Path(calibration.get('prior_partial', '')).resolve() == Path(planned_calibration.get('partial', '')).resolve()
            and calibration.get('prior_partial_sha256', '').upper() == planned_calibration.get('partial_sha256', '').upper()
            and Path(calibration.get('prior_overshoot_trace', '')).resolve() == Path(planned_calibration.get('trace', '')).resolve()
            and calibration.get('prior_overshoot_trace_sha256', '').upper() == planned_calibration.get('trace_sha256', '').upper(),
            'Actual V5 request is not bound to the recorded V3 46-to-2549 calibration')
    require(plan_recovery.get('step_argument_is_evidence_calibrated_request_only') is True
            and plan_recovery.get('public_advance_from_argument_assumed') is False,
            'Plan recovery text does not maintain request-versus-observation distinction')
    validate_exact_tick_bracket(case_result.get('words', {}).get('public_tick_bracket'), 2548,
                                'Scalar reader capture bracket')
    return {'schema': recovery['schema'], 'start_tick': 2502, 'requested_step': 45,
            'actual_endpoint_tick': 2548, 'stable_endpoint_marks': 5,
            'exact_netcon_endpoint_bracket': True, 'retry_or_overshoot': False}


def validate_v5_native_result(result_path: Path, plan_path: Path, plan_sha: str,
                              plan: dict) -> dict:
    result = read(result_path)
    require(result.get('schema') == 'owned-controller-words-diagnostic-run.14188.v3'
            and Path(result.get('plan_path', '')).resolve() == plan_path.resolve()
            and result.get('plan_sha256', '').upper() == plan_sha.upper()
            and result.get('normal_owned_cleanup') is True
            and result.get('acceptance') is False and result.get('images') == 0
            and result.get('native_calls') == 0 and result.get('process_memory_writes') == 0,
            'Actual V5 closed result envelope/plan/diagnostic scope differs')
    cases = result.get('cases')
    require(type(cases) is list and len(cases) == 2
            and [c.get('case', {}).get('public_tick') for c in cases] == [1548, 2548],
            'Actual V5 result does not contain the exact two planned boundary cases')
    for case_result, tick in zip(cases, (1548, 2548)):
        case = case_result['case']
        require(case.get('candidate_sha256', '').upper() == BASE_SHA
                and case.get('public_tick') == tick and case_result.get('diagnostic_error') is None,
                'Actual closed batch case failed or differs from its planned boundary')
        require(type(case_result.get('cleanup')) is dict
                and case_result['cleanup'].get('normal_finish') is True
                and case_result['cleanup'].get('config_restored') is True
                and type(case_result.get('owned_exit_code')) is int
                and case_result['owned_exit_code'] == 0,
                'Actual batch case did not close normally and restore its owned config')
        bracket = case_result.get('words', {}).get('public_tick_bracket')
        validate_exact_tick_bracket(bracket, tick, f'Scalar case {tick} bracket')
    recovery_summary = validate_v5_case_recovery(cases[1], plan['second_boundary_cursor_recovery'])
    require(result.get('host_after', {}).get('occupancy_and_known_baselines_clear') is True
            and result.get('host_after', {}).get('ports') == [],
            'Actual V5 result lacks a clear final host fence')
    return {'path': str(result_path.resolve()), 'sha256': sha(result_path),
            'bytes': result_path.stat().st_size, 'recovery': recovery_summary}


def validate_native_plan(plan_path: Path, plan_pin: dict, native_result_pin: dict) -> dict:
    """Revalidate whichever final batch plan the real application receipt names.

    The plan version is intentionally not fixed: a successor may tighten a
    bounded runtime setting while retaining the same measured contract. Its
    source, capture reader, native-result qualification, full input table and
    exact two boundary cases remain pinned and are rehashed here.
    """
    plan_path = plan_path.resolve()
    require(plan_path.parent == NATIVE_PLAN_DIR.resolve()
            and re.fullmatch(r'generated-body-batch-198f-v[0-9]+-plan\.json', plan_path.name) is not None,
            'Native plan is outside the admitted generated-body batch family')
    pin_matches(plan_pin, plan_path)
    plan = read(plan_path)
    require(plan.get('schema') == 'owned-generated-body-batch-plan.14188.v1'
            and Path(plan.get('plan_path', '')).resolve() == plan_path,
            'Application native plan is not a self-identifying batch plan')
    output_root = Path(plan.get('output_root', '')).resolve()
    require(output_root.parent == (ROOT / '.scratch').resolve()
            and output_root.name.startswith('awp-generated-body-batch-198f-v'),
            'Native batch output root is outside its dedicated C scratch family')
    require(plan.get('source_boundary', {}).get('candidate_sha256', '').upper() == BASE_SHA,
            'Native qualification plan is for a different base candidate')
    capture = plan.get('capture_contract')
    require(type(capture) is dict
            and capture.get('reader') == str((ROOT / 'tools/weapon_zoo/read_owned_generated_body_state_14188_v1.py').resolve())
            and capture.get('reader_sha256', '').upper() == '2D19A5042A3E4AFA5ACC31979359E54DEFB60B75ACF64A92AC0181B62AC50EA8'
            and Path(capture.get('reader_contract', '')).resolve() == CONTRACT.resolve()
            and capture.get('reader_contract_sha256', '').upper() == CONTRACT_SHA
            and Path(capture.get('closed_result_qualifier', '')).resolve() == ZERO_QUALIFIER.resolve()
            and capture.get('closed_result_qualifier_sha256', '').upper() == ZERO_QUALIFIER_SHA
            and capture.get('boundary_ticks') == [1548, 2548]
            and capture.get('external_netcon_exact_tick_brackets') is True
            and capture.get('reader_native_public_tick') is None
            and capture.get('reader_derives_public_clock') is False
            and capture.get('actors') == 10
            and capture.get('two_pass_equal') is True
            and capture.get('bone_buffers_read') is False
            and capture.get('AWP_or_weapon_reads') is False
            and capture.get('images') == 0
            and capture.get('native_function_calls') == 0
            and capture.get('process_memory_writes') == 0
            and capture.get('physical_acceptance') is False
            and capture.get('acceptance') is False,
            'Native plan does not retain the exact twenty-row zero-restore contract')
    cases = plan.get('cases')
    require(type(cases) is list and len(cases) == 2
            and [case.get('public_tick') for case in cases] == [1548, 2548]
            and all(Path(case.get('candidate', '')).resolve() == BASE.resolve()
                    and case.get('candidate_sha256', '').upper() == BASE_SHA
                    and case.get('backward_anchor_tick') == 7750 for case in cases),
            'Native qualification cases differ from the exact base boundary checks')
    require(Path(native_result_pin.get('path', '')).resolve() == output_root / 'result.json'
            and Path(native_result_pin['path']).is_file(),
            'Application native result does not belong to its named plan output root')
    inputs = plan.get('inputs')
    require(type(inputs) is dict and len(inputs) >= 100,
            'Native plan full source/input pin table is absent')
    for raw_path, digest in inputs.items():
        require(type(raw_path) is str and type(digest) is str
                and re.fullmatch(r'[0-9A-Fa-f]{64}', digest) is not None,
                'Malformed native plan input pin')
        path = Path(raw_path)
        require(path.is_file() and sha(path).upper() == digest.upper(),
                'Native plan input pin failed rehash: ' + raw_path)
    def input_digest(path: Path) -> str | None:
        matches = [digest.upper() for raw, digest in inputs.items()
                   if Path(raw).resolve() == path.resolve()]
        return matches[0] if len(matches) == 1 else None

    runner_inputs = [(Path(path).resolve(), digest.upper()) for path, digest in inputs.items()
                     if re.fullmatch(r'run_awp_generated_body_batch_14188_v[0-9]+\.py', Path(path).name)]
    require(input_digest(ZERO_QUALIFIER) == ZERO_QUALIFIER_SHA
            and input_digest(CONTRACT) == CONTRACT_SHA
            and runner_inputs
            and all(path.parent == (ROOT / 'tools/weapon_zoo').resolve() for path, _ in runner_inputs),
            'Native plan omits the exact reader contract/qualifier/current batch runner ancestry')
    runner_versions = [(int(re.search(r'_v([0-9]+)\.py$', path.name).group(1)), path, digest)
                       for path, digest in runner_inputs]
    current_runner = max(runner_versions, key=lambda item: item[0])
    validate_calibrated_v5_recovery_contract(plan, current_runner[0])
    require(type(native_result_pin) is dict
            and Path(native_result_pin.get('path', '')).resolve() == output_root / 'result.json'
            and Path(native_result_pin['path']).is_file()
            and sha(native_result_pin['path']).upper() == native_result_pin.get('sha256', '').upper()
            and Path(native_result_pin['path']).stat().st_size == native_result_pin.get('bytes'),
            'Application native result role failed its plan-bound rehash')
    result_scope = validate_v5_native_result(Path(native_result_pin['path']), plan_path,
                                              plan_pin['sha256'], plan)
    return {'path': str(plan_path), 'sha256': plan_pin['sha256'].upper(),
            'bytes': plan_pin['bytes'], 'output_root': str(output_root),
            'batch_runner': {'path': str(current_runner[1]), 'sha256': current_runner[2]},
            'input_count': len(inputs), 'schema': plan['schema'],
            'actual_result_scope': result_scope}


def validate_application(candidate: Path, app_path: Path, field_path: Path,
                          structure_path: Path) -> dict:
    candidate = candidate.resolve()
    require(candidate == CANDIDATE.resolve() and candidate.is_file(),
            'Only the prepared systemic candidate path is admitted')
    require(sha(BASE) == BASE_SHA and sha(MAPPING) == MAPPING_SHA
            and sha(CONTRACT) == CONTRACT_SHA
            and sha(ZERO_QUALIFIER) == ZERO_QUALIFIER_SHA,
            'Frozen base/mapping/native qualification inputs changed')
    app = read(app_path)
    require(app.get('schema') == 'generated-body-state-application.v2'
            and type(app.get('returncode')) is int and app['returncode'] == 0
            and app.get('native_execution') is False and app.get('acceptance') is False
            and app.get('physical_acceptance') is False,
            'Actual systemic writer application receipt is absent or overclaims')
    output = app.get('output_demo')
    require(type(output) is dict and Path(output.get('path', '')).resolve() == candidate
            and type(output.get('sha256')) is str and output['sha256'].upper() == sha(candidate)
            and type(output.get('bytes')) is int and output['bytes'] == candidate.stat().st_size,
            'Application receipt does not identify exact candidate output bytes')
    for role, known, digest in (('target', BASE, BASE_SHA), ('mapping', MAPPING, MAPPING_SHA),
                                ('contract', CONTRACT, CONTRACT_SHA)):
        pin_matches(app.get(role), known, digest)
    require(type(app.get('native_plan')) is dict, 'Application native_plan role is missing')
    plan_ref = validate_native_plan(Path(app['native_plan']['path']), app['native_plan'], app.get('native_result', {}))
    for role in ('writer', 'native_result'):
        row = app.get(role)
        require(type(row) is dict and Path(row.get('path', '')).is_file()
                and sha(row['path']) == row.get('sha256', '').upper()
                and Path(row['path']).stat().st_size == row.get('bytes'),
                'Application role pin does not rehash: ' + role)
    plan_path = Path(plan_ref['path'])
    plan = read(plan_path)
    native_result_path = Path(app['native_result']['path']).resolve()
    require(native_result_path == Path(plan['output_root']).resolve() / 'result.json',
            'Native result is not the exact batch plan output')
    require(plan.get('source_boundary', {}).get('candidate_sha256') == BASE_SHA
            and plan.get('capture_contract', {}).get('boundary_ticks') == [1548, 2548],
            'Native positive-zero qualification is not the exact base boundary contract')
    import importlib.util
    spec = importlib.util.spec_from_file_location('systemic_body_zero_qualifier', ZERO_QUALIFIER)
    qualifier = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(qualifier)
    zero = qualifier.qualify(native_result_path, app['native_result']['sha256'],
                             plan_path, plan_ref['sha256'], CONTRACT, CONTRACT_SHA)
    require(zero.get('schema') == 'generated-body-native-positive-zero-qualification.14188.v2'
            and zero.get('native_zero_qualified') is True and zero.get('acceptance') is False
            and zero.get('physical_acceptance') is False and zero.get('candidate_sha256', '').upper() == BASE_SHA
            and zero.get('loaded_candidate_and_closed_session_joined') is True
            and len(zero.get('rows', [])) == 20,
            'Replayed native default-state qualification did not pass exact twenty-row contract')
    groups = app.get('donor_groups')
    mapping = read(MAPPING)
    require(type(groups) is list and len(groups) == 6, 'Six application donor pins required')
    for actual, expected in zip(groups, mapping['groups']):
        require(actual.get('window') == expected['window']
                and Path(actual.get('path', '')).resolve() == Path(expected['donor']).resolve()
                and actual.get('sha256', '').upper() == expected['donor_sha256'].upper()
                and sha(actual['path']) == actual['sha256'].upper(),
                'Application donor path/hash differs from the pinned mapping')
    sched = app.get('prepared_schedule')
    require(type(sched) is dict and sched.get('scheduled_writes') == 40000
            and type(sched.get('path')) is str and type(sched.get('sha256')) is str
            and type(sched.get('bytes')) is int and Path(sched['path']).is_file()
            and Path(sched['path']).stat().st_size == sched['bytes']
            and sha(sched['path']) == sched['sha256'].upper(),
            'Prepared 40,000-write schedule pin is missing or changed')
    generations = mapping_contract(mapping)
    schedule = read(sched['path'])
    summary = validate_schedule(schedule, generations)
    require(schedule.get('mapping_sha256', '').upper() == MAPPING_SHA,
            'Prepared schedule is not bound to the exact six-donor mapping')
    for role in ('native_result', 'native_plan', 'contract'):
        row = schedule.get(role)
        require(type(row) is dict and Path(row.get('path', '')).resolve()
                == Path(app[role]['path']).resolve()
                and row.get('sha256', '').upper() == app[role]['sha256'].upper(),
                'Prepared schedule provenance differs from application role: ' + role)
    schedule_groups = schedule.get('donor_groups')
    require(type(schedule_groups) is list and len(schedule_groups) == 6,
            'Prepared schedule donor-group provenance is incomplete')
    for actual, expected in zip(schedule_groups, mapping['groups']):
        require(actual.get('window') == expected['window']
                and Path(actual.get('donor', '')).resolve() == Path(expected['donor']).resolve()
                and actual.get('sha256', '').upper() == expected['donor_sha256'].upper(),
                'Prepared schedule donor group differs from mapping')

    # The redundant ordered receipt-pin table is rehashed as recorded evidence.
    audit_pins = app.get('pins')
    require(type(audit_pins) is list and len(audit_pins) >= 14,
            'Application ordered pin table is incomplete')
    by_path = {}
    for row in audit_pins:
        require(type(row) is dict and type(row.get('path')) is str
                and type(row.get('sha256')) is str and type(row.get('bytes')) is int,
                'Malformed application audit pin')
        p = Path(row['path']).resolve()
        require(p not in by_path and p.is_file() and sha(p) == row['sha256'].upper()
                and p.stat().st_size == row['bytes'], 'Application audit pin failed rehash')
        by_path[p] = row
    for role in ('writer', 'target', 'mapping', 'native_result', 'native_plan', 'contract', 'output_demo', 'prepared_schedule'):
        row = app['output_demo'] if role == 'output_demo' else app['prepared_schedule'] if role == 'prepared_schedule' else app[role]
        saved = by_path.get(Path(row['path']).resolve())
        require(saved is not None and saved['sha256'].upper() == row['sha256'].upper()
                and saved['bytes'] == row['bytes'], 'Top-level application role differs from ordered pins: ' + role)

    field = read(field_path)
    require(field.get('schema') == 'generated-body-full-field-preservation.v2'
            and field.get('pass') is True and field.get('native_acceptance') is False
            and field.get('all_other_field_rows_identical_in_order') is True
            and field.get('scope', {}).get('scheduled_writes') == 40000
            and field.get('scope', {}).get('internal_resets') == 0
            and field.get('scope', {}).get('final_restore_tick') == 2548,
            'Systemic complete field-stream preservation did not pass')
    require(field.get('candidate', {}).get('all_other_field_sha256')
            == field.get('base', {}).get('all_other_field_sha256')
            and any(Path(pin['path']).resolve() == candidate and pin['sha256'].upper() == sha(candidate)
                    for pin in field.get('pins', [])),
            'Field report candidate or outside-field stream differs')
    structure = read(structure_path)
    require(structure.get('schema') == 'generated-body-structure-preservation.v2'
            and structure.get('pass') is True and structure.get('native_acceptance') is False
            and structure.get('entity_lifetimes_equal') is True
            and structure.get('all_other_entity_field_rows_unchanged') is True
            and structure.get('scheduled_body_fields') == 40000
            and structure.get('final_restore_tick') == 2548
            and structure.get('internal_resets') == 0
            and structure.get('candidate_sha256', '').upper() == sha(candidate)
            and structure.get('base_sha256', '').upper() == BASE_SHA
            and structure.get('changed_outer_frame_ticks') == list(range(1549, 2549)),
            'Systemic packet/lifetime structural preservation did not pass')
    field_pin = {'path': str(field_path.resolve()), 'sha256': sha(field_path), 'bytes': field_path.stat().st_size}
    structure_pin = {'path': str(structure_path.resolve()), 'sha256': sha(structure_path), 'bytes': structure_path.stat().st_size}
    require(any(Path(x['path']).resolve() == field_path.resolve()
                and x['sha256'].upper() == field_pin['sha256'] for x in structure.get('pins', [])),
            'Structure report does not bind exact field report')
    require(any(Path(x['path']).resolve() == candidate and x['sha256'].upper() == sha(candidate)
                for x in structure.get('pins', [])), 'Structure report does not bind candidate bytes')
    return {
        'schema': 'systemic-generated-body-candidate-artifacts-admission.v1',
        'candidate': {'path': str(candidate), 'sha256': sha(candidate), 'bytes': candidate.stat().st_size},
        'application_receipt': {'path': str(app_path.resolve()), 'sha256': sha(app_path), 'bytes': app_path.stat().st_size},
        'field_preservation': field_pin, 'structure_preservation': structure_pin,
        'schedule': {'path': sched['path'], 'sha256': sched['sha256'].upper(), 'bytes': sched['bytes'], **summary},
        'source_kind': 'systemic_generated_body_40000_diagnostic',
        'base_default_state_qualification': {
            'path': str(native_result_path), 'sha256': app['native_result']['sha256'].upper(),
            'plan': plan_ref,
            'qualifier': str(ZERO_QUALIFIER.resolve()), 'qualifier_sha256': ZERO_QUALIFIER_SHA,
            'native_zero_qualified': True, 'row_count': 20,
        },
        'native_execution': False, 'native_acceptance': False, 'physical_acceptance': False,
        'acceptance': False,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--candidate', type=Path, default=CANDIDATE)
    ap.add_argument('--application', type=Path, default=APPLICATION)
    ap.add_argument('--field-report', type=Path, default=FIELD_REPORT)
    ap.add_argument('--structure-report', type=Path, default=STRUCTURE_REPORT)
    ap.add_argument('--out', type=Path, required=True)
    args = ap.parse_args()
    require(args.out.resolve().parent == ROOT / '.scratch' and not args.out.exists(),
            'Fresh direct C:.scratch child required for admission receipt')
    admission = validate_application(args.candidate, args.application, args.field_report, args.structure_report)
    args.out.mkdir()
    output = args.out / 'admission.json'
    with output.open('x', encoding='utf-8') as stream:
        json.dump(admission, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(json.dumps({'admission': str(output.resolve()), 'sha256': sha(output),
                      'native_execution': False, 'acceptance': False}))


if __name__ == '__main__':
    main()
