"""Compare two closed V4 AWP root/phase diagnostic receipts (read-only)."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXPECTED_PLAN_SCHEMA = 'owned-awp-phase-root-diagnostic-plan.14188.v4'
EXPECTED_RESULT_SCHEMA = 'owned-controller-words-diagnostic-run.14188.v3'
EXPECTED_RAW_SCHEMA = 'owned-awp-phase-root-scene-operands.14188.v3'


def sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def load_closed_result(path: Path, digest: str, label: str) -> dict:
    require(sha(path) == digest.upper(), f'{label}: result hash changed')
    data = json.loads(path.read_text(encoding='utf-8'))
    require(data.get('schema') == EXPECTED_RESULT_SCHEMA,
            f'{label}: unexpected run-result schema')
    require(data.get('acceptance') is False and data.get('images') == 0
            and data.get('native_calls') == 0 and data.get('process_memory_writes') == 0,
            f'{label}: diagnostic-only result contract differs')
    require(data.get('normal_owned_cleanup') is True,
            f'{label}: owned cleanup was not proven')
    host = data.get('host_after', {})
    require(host.get('apps') == [] and host.get('ports') == []
            and host.get('occupancy_and_known_baselines_clear') is True,
            f'{label}: final host fence is not clear')
    cases = data.get('cases')
    require(type(cases) is list and len(cases) == 1,
            f'{label}: expected exactly one case result')
    return data


def number(x, name):
    require(type(x) in (int, float) and math.isfinite(float(x)), f'{name}: not finite numeric data')
    return float(x)


def summarize_side(side: dict) -> dict:
    phase = side['phase_operands']
    original = side['original_v1_before']
    root_scene = side['root_scene_operands']
    require(side.get('original_sample_stable') is True
            and side.get('provider_chain_stable') is True,
            'V3 sample/provider bracket was not stable')
    require(root_scene.get('root_scene_chain_stable') is True
            and root_scene.get('render_output_basis_read') is False
            and root_scene.get('callback_phase_qualified') is False
            and root_scene.get('physical_acceptance') is False
            and root_scene.get('before') == root_scene.get('after'),
            'Root/scene read is unstable or has an out-of-scope claim')
    words = original['float_words']
    ctx = phase['context_240_24f']
    c8 = phase['controller_c8']
    scene = root_scene['before']['scene_transform']
    bone = root_scene['before']['evaluated_root_bone']
    return {
        'weapon': original['weapon'],
        'owner': original['owner'],
        'model': original['model'],
        'sequence_words': {
            'm_hSequence_raw_u32': original['m_hSequence_raw_u32'],
            'm_nAnimLoopMode_raw_u32': original['m_nAnimLoopMode_raw_u32'],
            **{k: number(v, k) for k, v in words.items()},
        },
        'provider': {
            'provider_identity': side['provider_chain_before']['provider_identity'],
            'context_240_raw_hex': ctx['raw_hex'],
            'context_240_f32': number(ctx['float_240'], 'context 240'),
            'context_244_u32': ctx['u32_244'],
            'context_248_f32': number(ctx['float_248'], 'context 248'),
            'context_24c_u32': ctx['u32_24c'],
            'controller_c8_raw_hex': c8['raw_hex'],
            'controller_c8_f32': number(c8['f32'], 'controller C8'),
            'dirty_byte': phase['context_250_dirty_byte']['u8'],
            'client_global_index0': phase['client_global_21bb0a8']['i32'],
        },
        'root_scene': {
            'model': root_scene['before']['model'],
            'bone_names': root_scene['before']['bone_names'],
            'bone_count': root_scene['before']['bone_count'],
            'valid_mask_u32': root_scene['before']['valid_mask_u32'],
            'scene_transform': scene,
            'evaluated_root_bone': bone,
        },
    }


def compare(reference: dict, candidate: dict) -> dict:
    diffs = {}
    a = reference['sequence_words']; b = candidate['sequence_words']
    diffs['sequence_words'] = {k: {'reference': a[k], 'candidate': b[k]}
                               for k in a if a[k] != b[k]}
    ap = reference['provider']; bp = candidate['provider']
    diffs['provider'] = {k: {'reference': ap[k], 'candidate': bp[k]}
                         for k in ap if ap[k] != bp[k]}
    transforms = {}
    for key in ('scene_transform', 'evaluated_root_bone'):
        ra = reference['root_scene'][key]
        ca = candidate['root_scene'][key]
        av = ra['position_f32'] + [ra['scale_f32']] + ra['rotation_f32']
        bv = ca['position_f32'] + [ca['scale_f32']] + ca['rotation_f32']
        require(len(av) == len(bv) == 8, f'{key}: transform layout width differs')
        delta = [number(y, key) - number(x, key) for x, y in zip(av, bv)]
        transforms[key] = {
            'reference_raw_hex': ra['raw_hex'], 'candidate_raw_hex': ca['raw_hex'],
            'reference_lanes_position3_scale_rotation4': av,
            'candidate_lanes_position3_scale_rotation4': bv,
            'candidate_minus_reference_lanes': delta,
            'position_delta_length': math.sqrt(sum(v*v for v in delta[:3])),
            'rotation_lane_dot_abs': abs(sum(x*y for x, y in zip(av[4:], bv[4:]))),
        }
    return {'changed_sequence_words': diffs['sequence_words'],
            'changed_provider_operands': diffs['provider'],
            'raw_transform_comparison': transforms,
            'world_composition_performed': False,
            'world_composition_note': 'Raw V3 scene/root operands are reported separately. No world transform is inferred from unqualified quaternion composition.'}


def build_report(plan_path: Path, plan_sha: str, reference_path: Path,
                 reference_sha: str, candidate_path: Path, candidate_sha: str) -> dict:
    require(sha(plan_path) == plan_sha.upper(), 'Plan hash changed')
    plan = json.loads(plan_path.read_text(encoding='utf-8'))
    require(plan.get('schema') == EXPECTED_PLAN_SCHEMA and plan.get('acceptance') is False,
            'V4 plan/schema/scope differs')
    for path, digest in plan['inputs'].items():
        pp = Path(path)
        require(pp.is_file() and sha(pp) == digest.upper(), f'Plan input changed: {path}')
    cases = {x['label']: x for x in plan['cases']}
    require(set(cases) == {'reference-b3fe', 'candidate-b337'}, 'Unexpected case set')
    ref_result = load_closed_result(reference_path, reference_sha, 'reference')
    cand_result = load_closed_result(candidate_path, candidate_sha, 'candidate')
    def extract(data, case_label):
        row = data['cases'][0]
        require(row['case']['label'] == case_label, f'{case_label}: wrong executed case')
        expected = cases[case_label]
        require(row['case']['candidate_sha256'].upper() == expected['candidate_sha256'].upper(),
                f'{case_label}: candidate DEM differs from plan')
        raw = row['words']['raw']
        require(raw.get('schema') == EXPECTED_RAW_SCHEMA
                and raw.get('acceptance') is False
                and raw.get('physical_acceptance') is False,
                f'{case_label}: raw V3 diagnostic schema/scope differs')
        obs = raw['observation']
        require(obs.get('sampled_state_equal') is True
                and len(obs.get('observations', [])) == 3
                and obs['before'] == obs['after'],
                f'{case_label}: raw two-pass/sample contract differs')
        return summarize_side(obs['before'])
    ref = extract(ref_result, 'reference-b3fe')
    cand = extract(cand_result, 'candidate-b337')
    return {
        'schema': 'awp-phase-root-closed-comparison.14188.v1',
        'acceptance': False,
        'physical_acceptance': False,
        'plan': {'path': str(plan_path.resolve()), 'sha256': plan_sha.upper(),
                 'inputs_rehashed': len(plan['inputs'])},
        'reference': {'path': str(reference_path.resolve()), 'sha256': reference_sha.upper(),
                      'public_tick': cases['reference-b3fe']['public_tick'], 'operands': ref},
        'candidate': {'path': str(candidate_path.resolve()), 'sha256': candidate_sha.upper(),
                      'public_tick': cases['candidate-b337']['public_tick'], 'operands': cand},
        'comparison': compare(ref, cand),
        'limitations': [
            'The captures use different DEMs and public ticks; phase/clock values are compared as observations, not as a matched-time equivalence.',
            'No callback phase or render-output basis was captured.',
            'No image/GPU or physical-placement acceptance is claimed.',
        ],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--plan', type=Path, required=True)
    p.add_argument('--plan-sha256', required=True)
    p.add_argument('--reference-result', type=Path, required=True)
    p.add_argument('--reference-result-sha256', required=True)
    p.add_argument('--candidate-result', type=Path, required=True)
    p.add_argument('--candidate-result-sha256', required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    report = build_report(a.plan, a.plan_sha256, a.reference_result,
                          a.reference_result_sha256, a.candidate_result,
                          a.candidate_result_sha256)
    a.output.parent.mkdir(parents=True, exist_ok=True)
    with a.output.open('x', encoding='utf-8') as f:
        json.dump(report, f, indent=2, allow_nan=False)
        f.write('\n')
    print(json.dumps({'output': str(a.output.resolve()), 'sha256': sha(a.output),
                      'acceptance': False}))


if __name__ == '__main__':
    main()
