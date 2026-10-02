"""Read-only, fail-closed summary for the owned AWP owner/body diagnostic."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import struct
from pathlib import Path


def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def sha(path: Path | str) -> str:
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest().upper()


def _load(path: Path) -> dict:
    value = json.loads(path.read_text(encoding='utf-8'))
    require(type(value) is dict, 'Expected a JSON object: ' + str(path))
    return value


def _raw_vec3(raw_hex: str, label: str) -> tuple[list[float], bool]:
    raw = bytes.fromhex(raw_hex)
    require(len(raw) == 12, label + ' must be exactly three raw F32 words')
    values = list(struct.unpack('<3f', raw))
    require(all(math.isfinite(x) for x in values), label + ' has nonfinite F32 lanes')
    return values, raw == b'\x00' * 12


def audit(plan_path: Path, plan_sha256: str, result_path: Path) -> dict:
    require(sha(plan_path) == plan_sha256.upper(), 'Prepared plan SHA differs')
    plan = _load(plan_path)
    require(plan.get('schema') == 'owned-awp-owner-body-restore-diagnostic-plan.14188.v1'
            and plan.get('acceptance') is False,
            'Prepared plan schema or scope differs')
    for path, digest in plan.get('inputs', {}).items():
        require(Path(path).is_file() and sha(path) == digest.upper(), 'Pinned input changed: ' + path)
    candidate = plan['candidate_provenance']['candidate']
    candidate_sha = plan['candidate_provenance']['candidate_sha256'].upper()
    require(sha(candidate) == candidate_sha, '198F candidate changed')
    out = Path(plan['output_root']).resolve()
    require(result_path.resolve() == out / 'result.json', 'Result is outside the pinned output root')
    result = _load(result_path)
    require(result.get('plan_path') == str(plan_path.resolve())
            and result.get('plan_sha256', '').upper() == plan_sha256.upper()
            and result.get('acceptance') is False and result.get('images') == 0
            and result.get('native_calls') == 0 and result.get('process_memory_writes') == 0,
            'Result plan binding or diagnostic-only scope differs')
    require(result.get('normal_owned_cleanup') is True,
            'Run did not prove normal owned cleanup')
    host = result.get('host_after', {})
    require(host.get('apps') == [] and host.get('ports') == []
            and host.get('occupancy_and_known_baselines_clear') is True
            and all(row.get('matches') is True for row in host.get('baselines', [])),
            'Final full-host clear fence failed')
    expected_cases = {c['label']: c for c in plan['cases']}
    actual_cases = result.get('cases')
    require(type(actual_cases) is list and len(actual_cases) == 2,
            'Exactly two planned case results are required')
    seen: set[str] = set()
    summaries = []
    for row in actual_cases:
        case = row.get('case', {})
        label = case.get('label')
        require(label in expected_cases and label not in seen and case == expected_cases[label],
                'Case identity differs from the exact prepared plan')
        seen.add(label)
        tick = case['public_tick']
        require(type(tick) is int and type(row.get('owned_exit_code')) is int
                and row['owned_exit_code'] == 0 and row.get('cleanup_errors') == [],
                'Case process exit/cleanup is not normal')
        cleanup = row.get('cleanup', {})
        require(cleanup.get('normal_finish') is True and cleanup.get('config_restored') is True
                and cleanup.get('owned_pid_released') is not None,
                'Case session/config cleanup is incomplete')
        stage = row.get('words', {})
        raw = stage.get('raw', {})
        require(raw.get('schema') == 'owned-awp-phase-root-owner-body-operands.14188.v5'
                and raw.get('acceptance') is False and raw.get('physical_acceptance') is False
                and raw.get('images') == 0 and raw.get('native_function_calls') == 0
                and raw.get('process_memory_writes') == 0,
                'V5 raw reader output scope differs')
        bracket = stage.get('public_tick_bracket')
        require(type(bracket) is list and len(bracket) == 2,
                'External exact_tick bracket missing')
        for exact in bracket:
            require(type(exact) is dict and set(exact) == {'stable_reads', 'tick'}
                    and type(exact.get('tick')) is int and exact['tick'] == tick
                    and type(exact.get('stable_reads')) is list
                    and len(exact['stable_reads']) == 2
                    and all(type(v) is int and v == tick for v in exact['stable_reads']),
                    'External NetCon exact_tick row differs')
        join = stage.get('case_tick_join', {})
        require(join.get('case_public_tick') == tick
                and join.get('exact_external_netcon_bracket') == bracket
                and join.get('reader_clock_available') is False
                and join.get('scope', '').startswith('the inherited paused NetCon bracket'),
                'Case tick join claims a reader clock or differs')
        obs = raw.get('observation', {})
        require(obs.get('sampled_state_equal') is True
                and obs.get('callback_phase_proven') is False
                and obs.get('pose_or_visibility_accepted') is False
                and obs.get('public_demo_tick') is None and raw.get('public_tick') is None,
                'Reader clock/sample scope differs')
        owner = row.get('live_actor', {})
        awp = row.get('live_awp_identity', {})
        require(owner.get('pawn_index') == 326 and owner.get('name') == 'Srb-011'
                and owner.get('model') == 'agents/models/ctm_sas/ctm_sas.vmdl'
                and type(owner.get('full_handle')) is int
                and awp.get('owner_full_handle') == owner.get('full_handle')
                and awp.get('item_definition_index') == 9 and awp.get('subclass_id') == 2473296462,
                'Fresh World7 actor/AWP full-owner binding differs')
        sample = obs['before']
        root_scene = sample['root_scene_operands']
        require(root_scene.get('before') == root_scene.get('after')
                and root_scene.get('root_scene_chain_stable') is True,
                'Current root-scene two-pass sample differs')
        body = root_scene.get('owner_body_operands', {})
        require(body.get('two_pass_equal') is True
                and body.get('before') == body.get('after')
                and body.get('native_acceptance') is False,
                'Current owner-body two-pass sample differs')
        body_sample = body['before']
        require(body_sample.get('owner_full_handle') == owner.get('full_handle')
                and body_sample.get('owner_identity', {}).get('handle') == owner.get('full_handle')
                and body_sample.get('owner_model') == owner.get('model')
                and body_sample.get('bone_count') == 94
                and body_sample.get('root_bone') == {'name': 'root_motion', 'index': 0, 'parent': -1, 'valid': True},
                'V5 owner generation/model/root identity differs')
        offsets, zeros = _raw_vec3(body_sample['model_state_root_offsets_raw_hex'], 'Root offsets')
        angles, _ = _raw_vec3(body_sample['m_angRotation_raw_hex'], 'Body angles')
        require(len(bytes.fromhex(body_sample['evaluated_root_motion_raw_hex'])) == 32,
                'Evaluated root-motion raw width differs')
        summaries.append({
            'case_label': label, 'public_tick': tick,
            'pawn_full_handle': owner['full_handle'], 'awp_full_handle': awp['full_handle'],
            'model': body_sample['owner_model'], 'body_angles_raw_hex': body_sample['m_angRotation_raw_hex'],
            'body_angles_f32': angles, 'root_offsets_raw_hex': body_sample['model_state_root_offsets_raw_hex'],
            'root_offsets_f32': offsets, 'root_offsets_all_zero_bits': zeros,
            'root_offset_reset_serial_u32': body_sample['root_offset_reset_serial_u32'],
            'evaluated_root_motion_raw_hex': body_sample['evaluated_root_motion_raw_hex'],
            'two_pass_equal': True,
        })
    require(seen == set(expected_cases), 'A planned case result is missing')
    zero_reset = all(s['root_offsets_all_zero_bits'] for s in summaries)
    return {
        'schema': 'awp-owner-body-restore-result-audit.14188.v1',
        'plan_path': str(plan_path.resolve()), 'plan_sha256': plan_sha256.upper(),
        'result_path': str(result_path.resolve()), 'result_sha256': sha(result_path),
        'candidate_path': str(Path(candidate).resolve()), 'candidate_sha256': candidate_sha,
        'host_after_clear': True, 'normal_owned_cleanup': True,
        'cases': summaries,
        'recipient_root_offsets_all_zero': zero_reset,
        'world_transform_composition': 'unresolved; no derived transform claimed',
        'physical_acceptance': False, 'native_acceptance': False,
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--plan', type=Path, required=True)
    p.add_argument('--plan-sha256', required=True)
    p.add_argument('--result', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    report = audit(a.plan, a.plan_sha256, a.result)
    with a.output.open('x', encoding='utf-8') as f:
        json.dump(report, f, indent=2, allow_nan=False)
        f.write('\n')
    print(json.dumps({'output': str(a.output.resolve()), 'sha256': sha(a.output),
                      'recipient_root_offsets_all_zero': report['recipient_root_offsets_all_zero'],
                      'acceptance': False}))


if __name__ == '__main__':
    main()
