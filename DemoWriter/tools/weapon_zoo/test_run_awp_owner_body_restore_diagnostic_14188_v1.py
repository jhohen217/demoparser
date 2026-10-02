import copy
import hashlib
import json
import unittest
from pathlib import Path

from tools.weapon_zoo import run_awp_owner_body_restore_diagnostic_14188_v1 as run

SAVED_PRIOR_RESULT = run.ROOT / '.scratch/awp-phase-root-diagnostic-v2-root/result.json'
SAVED_PRIOR_RESULT_SHA = 'F311252C93BEB6C95B7861349C2168731771EB53DF63D257370AD9ECF28E3DCF'


def valid_reader_result(tick=None):
    handle = 0xF1823E
    identity = {
        'valid': True, 'handle': handle, 'entity': '0x100000',
        'identity': '0x100100', 'rtti': {'name': '.?AVC_CSPlayerPawn@@'},
    }
    body_state = {
        'owner_full_handle': handle, 'owner_identity': identity,
        'owner_model': run.SAS_MODEL, 'scene_parent': '0x0',
        'body_component_rtti': {'name': '.?AVCBodyComponentBaseAnimGraph@@'},
        'bone_count': 94,
        'root_bone': {'name': 'root_motion', 'index': 0, 'parent': -1, 'valid': True},
        'evaluated_root_motion_raw_hex': '00' * 32,
        'model_state_root_offsets_raw_hex': '00' * 12,
        'm_angRotation_raw_hex': '00' * 12,
    }
    body = {
        'two_pass_equal': True,
        'native_acceptance': False,
        'world_transform_composition': 'unresolved; no derived transform claimed',
        'before': body_state, 'after': copy.deepcopy(body_state),
    }
    original = {
        'pointer_acquisition': {'stable_two_pass': True},
        'controller_b0_c3_raw_hex': '00' * 20,
        'entity_3b4_3bb_raw_hex': '00' * 8,
    }
    sample = {
        'original_sample_stable': True, 'provider_chain_stable': True,
        'original_v1_before': original, 'original_v1_after': copy.deepcopy(original),
        'root_scene_operands': {
            'root_scene_chain_stable': True, 'render_output_basis_read': False,
            'callback_phase_qualified': False, 'physical_acceptance': False,
            'before': {}, 'after': {}, 'owner_body_operands': body,
        },
    }
    obs = {
        'sampled_state_equal': True, 'observations': [{}, {}, {}],
        'callback_phase_proven': False, 'pose_or_visibility_accepted': False,
        'public_demo_tick': tick, 'before': sample, 'after': copy.deepcopy(sample),
    }
    return {
        'schema': 'owned-awp-phase-root-owner-body-operands.14188.v5',
        'public_tick': None,
        'acceptance': False, 'physical_acceptance': False,
        'native_function_calls': 0, 'process_memory_writes': 0, 'images': 0,
        'observation': obs,
    }


def production_tick_bracket(tick, read_values):
    class FakeNetCon:
        def __init__(self):
            self.values = iter(read_values)

        def stable_tick(self, reads, timeout):
            if reads != 3 or timeout != 8:
                raise AssertionError('Frozen exact_tick call contract changed')
            return next(self.values)

    fake = FakeNetCon()
    return [run.base.exact_tick(None, fake, tick), run.base.exact_tick(None, fake, tick)]


class OwnerBodyRestoreDiagnostic(unittest.TestCase):
    def test_two_exact_cases_pin_candidate_and_restore_boundaries(self):
        rows = run.cases()
        self.assertEqual([x['public_tick'] for x in rows], [1548, 1702])
        self.assertTrue(all(x['candidate_sha256'] == run.CANDIDATE_SHA for x in rows))
        self.assertTrue(all(x['source_pawn_index'] == 326 and x['recorded_name'] == 'Srb-011' for x in rows))
        self.assertEqual(run.candidate_provenance()['source_boundary']['source_tick'], 6988)

    def test_v5_actual_case_contract_fixture_passes(self):
        previous = run._active_case
        run._active_case = run.cases()[0]
        try:
            obs = run.admit_result(valid_reader_result())
            self.assertIsNone(obs['public_demo_tick'])
            bracket = production_tick_bracket(1548, [1548, 1548, 1548, 1548])
            joined = run.validate_external_tick_join(valid_reader_result(), run.cases()[0], bracket)
            self.assertEqual(joined['case_public_tick'], 1548)
            self.assertFalse(joined['reader_clock_available'])
        finally:
            run._active_case = previous

    def test_saved_production_case_shape_with_only_v5_body_extension(self):
        digest = hashlib.sha256(SAVED_PRIOR_RESULT.read_bytes()).hexdigest().upper()
        self.assertEqual(digest, SAVED_PRIOR_RESULT_SHA)
        result = json.loads(SAVED_PRIOR_RESULT.read_text(encoding='utf-8'))
        case = result['cases'][1]
        raw = copy.deepcopy(case['words']['raw'])
        raw['schema'] = 'owned-awp-phase-root-owner-body-operands.14188.v5'
        row = valid_reader_result()['observation']['before']['root_scene_operands']['owner_body_operands']
        identity = row['before']['owner_identity']
        owner_handle = case['live_actor']['full_handle']
        identity['handle'] = owner_handle
        row['before']['owner_full_handle'] = owner_handle
        row['after']['owner_full_handle'] = owner_handle
        row['after']['owner_identity']['handle'] = owner_handle
        for sample in (raw['observation']['before'], raw['observation']['after']):
            sample['root_scene_operands']['owner_body_operands'] = copy.deepcopy(row)
        raw['observation']['before']['root_scene_operands']['owner_body_operands'] = copy.deepcopy(row)
        raw['observation']['after']['root_scene_operands']['owner_body_operands'] = copy.deepcopy(row)
        prepared_case = dict(run.cases()[0], public_tick=1549)
        previous = run._active_case
        run._active_case = prepared_case
        try:
            run.admit_result(raw)
            joined = run.validate_external_tick_join(raw, prepared_case, case['words']['public_tick_bracket'])
            self.assertEqual(joined['exact_external_netcon_bracket'], case['words']['public_tick_bracket'])
            self.assertFalse(joined['reader_clock_available'])
        finally:
            run._active_case = previous

    def test_wrong_tick_is_rejected(self):
        previous = run._active_case
        run._active_case = run.cases()[0]
        try:
            with self.assertRaisesRegex(ValueError, 'conflicting public tick'):
                run.admit_result(valid_reader_result(1549))
        finally:
            run._active_case = previous

    def test_owner_generation_mismatch_is_rejected(self):
        raw = valid_reader_result()
        body = raw['observation']['before']['root_scene_operands']['owner_body_operands']
        body['before']['owner_full_handle'] += 1
        body['after']['owner_full_handle'] += 1
        previous = run._active_case
        run._active_case = run.cases()[0]
        try:
            with self.assertRaisesRegex(ValueError, 'owner full-generation'):
                run.admit_result(raw)
        finally:
            run._active_case = previous

    def test_unstable_body_pass_is_rejected(self):
        raw = valid_reader_result()
        body = raw['observation']['before']['root_scene_operands']['owner_body_operands']
        body['after']['m_angRotation_raw_hex'] = 'ff' * 12
        previous = run._active_case
        run._active_case = run.cases()[0]
        try:
            with self.assertRaisesRegex(ValueError, 'two-pass raw operand bracket'):
                run.admit_result(raw)
        finally:
            run._active_case = previous

    def test_wrong_scope_is_rejected(self):
        raw = valid_reader_result()
        raw['process_memory_writes'] = 1
        previous = run._active_case
        run._active_case = run.cases()[0]
        try:
            with self.assertRaisesRegex(ValueError, 'diagnostic scope'):
                run.admit_result(raw)
        finally:
            run._active_case = previous

    def test_saved_plan_reprepares_exactly_without_creating_output(self):
        plan_path = run.REPORTS / 'two-tick-geometry-cpu-checkpoint-v1/awp-owner-body-restore-v7-plan.json'
        saved = json.loads(plan_path.read_text(encoding='utf-8'))
        out = Path(saved['output_root'])
        self.assertFalse(out.exists())
        with run.installed():
            reproduced = run.base.make_plan(plan_path, saved['output_root'])
        self.assertEqual(reproduced, saved)
        self.assertFalse(out.exists())

    def test_conflicting_or_noninteger_reader_tick_is_rejected(self):
        previous = run._active_case
        run._active_case = run.cases()[0]
        try:
            with self.assertRaisesRegex(ValueError, 'conflicts with the external'):
                run.validate_external_tick_join(valid_reader_result(1549), run.cases()[0],
                                                production_tick_bracket(1548, [1548, 1548, 1548, 1548]))
            with self.assertRaisesRegex(ValueError, 'External exact-tick read shape/value'):
                run.validate_external_tick_join(valid_reader_result(), run.cases()[0], [{'tick': 1548, 'stable_reads': [1548, True]}, {'tick': 1548, 'stable_reads': [1548, 1548]}])
            with self.assertRaisesRegex(ValueError, 'External exact-tick read shape/value'):
                run.validate_external_tick_join(valid_reader_result(), run.cases()[0], [{'tick': 1547, 'stable_reads': [1548, 1548]}, {'tick': 1548, 'stable_reads': [1548, 1548]}])
        finally:
            run._active_case = previous


if __name__ == '__main__':
    unittest.main()
