import copy
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'tools/weapon_zoo/admit_systemic_generated_body_candidate_14188_v1.py'
TEST_PLAN = ROOT / 'reports/build-transition-14188-20261001/two-tick-geometry-cpu-checkpoint-v1/generated-body-batch-198f-v8-plan.json'
spec = importlib.util.spec_from_file_location('systemic_body_admission', SOURCE)
admission = importlib.util.module_from_spec(spec)
spec.loader.exec_module(admission)
mapping = json.loads(admission.MAPPING.read_text(encoding='utf-8'))
generations = admission.mapping_contract(mapping)


def schedule_fixture():
    rows = []
    for tick in range(1549, 2549):
        for entity, serial in admission.SERIALS.items():
            for path in sorted(admission.FIELD_PATHS):
                rows.append({'tick': tick, 'entity': entity, 'class_id': 41, 'serial': serial,
                             'field_path': list(path), 'wire_bits': '0:00000000'})
    groups = [{'window': group['window'], 'donor': group['donor'], 'sha256': group['donor_sha256']}
              for group in mapping['groups']]
    return {'schema': 'systemic-generated-body-state-preparation.v3', 'DEM_written': False,
            'acceptance': False, 'target_sha256': admission.BASE_SHA, 'mapping_sha256': admission.MAPPING_SHA,
            'internal_recipient_resets': 0, 'restore_tick': 2548, 'borrowed_writes': rows,
            'qualification_replayed_on_invocation': True,
            'native_result': {'path': str(admission.ROOT / '.scratch/test-native-result.json'), 'sha256': 'A'*64},
            'native_plan': {'path': str(TEST_PLAN), 'sha256': admission.sha(TEST_PLAN), 'bytes': TEST_PLAN.stat().st_size},
            'contract': {'path': str(admission.CONTRACT), 'sha256': admission.CONTRACT_SHA},
            'donor_groups': groups}


def recovery_fixture(planned):
    tick_row = lambda tick: {'stable_reads': [tick, tick], 'tick': tick}
    prior = planned['prior_v3_overshoot']
    return {
        'schema': 'owned-generated-body-exact-step-recovery.14188.v2',
        'seek_timeout': 'paused seek to demo tick 2548 exceeded 20s during exact target wait',
        'current_cursor_tick': 2502,
        'current_cursor_bracket': [tick_row(2502), tick_row(2502)],
        'step_argument': 45, 'step_command': 'demo_step_tick 45',
        'step_dispatches': 1, 'step_acknowledgement': 'recorded ACK',
        'argument_calibration': {
            'prior_argument': 46, 'prior_observed_public_endpoint': 2549,
            'admitted_start_cursor': 2502, 'candidate_argument': 45,
            'argument_to_tick_advance_assumed': False,
            'prior_partial': prior['partial'], 'prior_partial_sha256': prior['partial_sha256'],
            'prior_overshoot_trace': prior['trace'],
            'prior_overshoot_trace_sha256': prior['trace_sha256'],
        },
        'endpoint_samples': [2547, 2548, 2548, 2548, 2548, 2548],
        'endpoint_target_stable_reads': 5, 'endpoint_exact': True,
        'overshoot_or_retry': False,
        'exact_netcon_endpoint_bracket': [tick_row(2548), tick_row(2548)],
        'public_tick_advance_assumed_from_argument': False,
        'argument_to_tick_advance_assumed': False,
        'native_acceptance': False,
    }


def successful_result_fixture(plan_path, plan, result_path):
    cases = []
    for tick in (1548, 2548):
        cases.append({
            'case': {'public_tick': tick, 'candidate_sha256': admission.BASE_SHA},
            'diagnostic_error': None, 'owned_exit_code': 0,
            'cleanup': {'normal_finish': True, 'config_restored': True},
            'words': {'public_tick_bracket': [
                {'stable_reads': [tick, tick], 'tick': tick},
                {'stable_reads': [tick, tick], 'tick': tick}]},
        })
    cases[1]['bounded_cursor_recovery'] = recovery_fixture(plan['second_boundary_cursor_recovery'])
    result = {'schema': 'owned-controller-words-diagnostic-run.14188.v3',
              'plan_path': str(plan_path.resolve()), 'plan_sha256': admission.sha(plan_path),
              'cases': cases, 'normal_owned_cleanup': True, 'images': 0,
              'native_calls': 0, 'process_memory_writes': 0, 'acceptance': False,
              'host_after': {'occupancy_and_known_baselines_clear': True, 'ports': []}}
    result_path.write_text(json.dumps(result), encoding='utf-8')


class SystemicBodyAdmissionTests(unittest.TestCase):
    def test_actual_mapping_is_exact_six_window_ten_actor_lineage(self):
        self.assertEqual(len(generations), 10)
        self.assertEqual(admission.mapping_contract(copy.deepcopy(mapping)), generations)

    def test_full_exact_schedule_scope_is_accepted_as_cpu_fixture(self):
        result = admission.validate_schedule(schedule_fixture(), generations)
        self.assertEqual(result['write_count'], 40000)
        self.assertEqual(result['pawn_ticks'], 9990)
        self.assertEqual(result['restore_tick'], 2548)

    def test_missing_final_restore_is_rejected(self):
        value = schedule_fixture()
        value['borrowed_writes'] = [row for row in value['borrowed_writes'] if row['tick'] != 2548]
        with self.assertRaises(ValueError):
            admission.validate_schedule(value, generations)

    def test_duplicate_and_wrong_generation_rows_are_rejected(self):
        value = schedule_fixture()
        value['borrowed_writes'][-1] = copy.deepcopy(value['borrowed_writes'][0])
        with self.assertRaises(ValueError):
            admission.validate_schedule(value, generations)
        value = schedule_fixture()
        value['borrowed_writes'][0]['serial'] += 1
        with self.assertRaises(ValueError):
            admission.validate_schedule(value, generations)

    def test_wrong_field_or_tick_outside_contract_is_rejected(self):
        value = schedule_fixture()
        value['borrowed_writes'][0]['field_path'] = [12, 51]
        with self.assertRaises(ValueError):
            admission.validate_schedule(value, generations)
        value = schedule_fixture()
        value['borrowed_writes'][0]['tick'] = 1548
        with self.assertRaises(ValueError):
            admission.validate_schedule(value, generations)

    def test_gap_in_donor_handoff_is_rejected(self):
        value = copy.deepcopy(mapping)
        value['groups'][1]['mappings'][0]['ticks'][0]['donor_tick'] += 1
        with self.assertRaises(ValueError):
            admission.mapping_contract(value)

    def test_application_named_plan_is_rehashed_and_full_contract_checked(self):
        plan = json.loads(TEST_PLAN.read_text(encoding='utf-8'))
        successor_path = TEST_PLAN.parent / 'generated-body-batch-198f-v997-plan.json'
        successor_root = admission.ROOT / '.scratch/awp-generated-body-batch-198f-v997-test'
        self.assertFalse(successor_path.exists())
        self.assertFalse(successor_root.exists())
        plan['plan_path'] = str(successor_path)
        plan['output_root'] = str(successor_root)
        successor_path.write_text(json.dumps(plan), encoding='utf-8')
        successor_root.mkdir()
        result_path = successor_root / 'result.json'
        try:
            successful_result_fixture(successor_path, plan, result_path)
            result = {'path': str(result_path), 'sha256': admission.sha(result_path), 'bytes': result_path.stat().st_size}
            ref = admission.validate_native_plan(successor_path,
                    {'path': str(successor_path), 'sha256': admission.sha(successor_path), 'bytes': successor_path.stat().st_size},
                    result)
            self.assertEqual(ref['path'], str(successor_path.resolve()))
            self.assertEqual(ref['input_count'], len(plan['inputs']))
            self.assertEqual(ref['batch_runner']['path'].split('\\')[-1], 'run_awp_generated_body_batch_14188_v5.py')

            changed = copy.deepcopy(plan)
            changed['cases'][1]['public_tick'] = 2547
            changed_path = TEST_PLAN.parent / 'generated-body-batch-198f-v998-plan.json'
            changed['plan_path'] = str(changed_path)
            changed_path.write_text(json.dumps(changed), encoding='utf-8')
            try:
                with self.assertRaises(ValueError):
                    admission.validate_native_plan(changed_path,
                        {'path': str(changed_path), 'sha256': admission.sha(changed_path), 'bytes': changed_path.stat().st_size},
                        result)
            finally:
                changed_path.unlink()
        finally:
            result_path.unlink(missing_ok=True)
            successor_root.rmdir()
            successor_path.unlink()

    def test_plan_input_rehash_failure_is_rejected(self):
        plan = json.loads(TEST_PLAN.read_text(encoding='utf-8'))
        plan['inputs'] = dict(plan['inputs'])
        first = next(iter(plan['inputs']))
        plan['inputs'][first] = '0' * 64
        temp_plan = TEST_PLAN.parent / 'generated-body-batch-198f-v998-plan.json'
        plan['plan_path'] = str(temp_plan)
        temp_plan.write_text(json.dumps(plan), encoding='utf-8')
        try:
            with self.assertRaises(ValueError):
                admission.validate_native_plan(temp_plan,
                    {'path': str(temp_plan), 'sha256': admission.sha(temp_plan), 'bytes': temp_plan.stat().st_size},
                    {'path': str(Path(plan['output_root']) / 'result.json'), 'sha256': 'A' * 64, 'bytes': 1})
        finally:
            temp_plan.unlink()

    def test_failed_v3_and_unexposed_skip_cap_plan_are_rejected(self):
        old = json.loads((TEST_PLAN.parent / 'generated-body-batch-198f-v6-plan.json').read_text(encoding='utf-8'))
        with self.assertRaisesRegex(ValueError, 'calibrated V5 delta-45'):
            admission.validate_calibrated_v5_recovery_contract(old, 3)
        plan = json.loads((TEST_PLAN.parent / 'generated-body-batch-198f-v7-plan.json').read_text(encoding='utf-8'))
        with self.assertRaisesRegex(ValueError, 'calibrated V5 delta-45'):
            admission.validate_calibrated_v5_recovery_contract(plan, 4)

    def test_actual_v5_recovery_requires_all_observed_endpoint_hardchecks(self):
        plan = json.loads(TEST_PLAN.read_text(encoding='utf-8'))
        planned = plan['second_boundary_cursor_recovery']
        tick_row = lambda tick: {'stable_reads': [tick, tick], 'tick': tick}
        recovery = recovery_fixture(planned)
        case = {'bounded_cursor_recovery': recovery,
                'words': {'public_tick_bracket': [tick_row(2548), tick_row(2548)]}}
        self.assertEqual(admission.validate_v5_case_recovery(case, planned)['actual_endpoint_tick'], 2548)

        for mutate in (
            lambda x: x['endpoint_samples'].__setitem__(-1, 2549),
            lambda x: x.__setitem__('endpoint_target_stable_reads', 4),
            lambda x: x.__setitem__('step_dispatches', 2),
            lambda x: x['argument_calibration'].__setitem__('argument_to_tick_advance_assumed', True),
            lambda x: x.__setitem__('public_tick_advance_assumed_from_argument', True),
        ):
            bad = copy.deepcopy(case)
            mutate(bad['bounded_cursor_recovery'])
            with self.assertRaises(ValueError):
                admission.validate_v5_case_recovery(bad, planned)


if __name__ == '__main__':
    unittest.main()
