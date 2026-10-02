"""Compare two closed V5/V4 AWP phase/root cases from one run receipt."""
import argparse
import importlib.util
import json
import copy
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
CORE = Path(__file__).with_name('compare_awp_phase_root_operands_14188_v1.py')
CORE_SHA256 = 'A721125032FF79A75DA7B4BE35B15F8D28477D2D7C24E5239C105A46B7713A61'
import hashlib
if hashlib.sha256(CORE.read_bytes()).hexdigest().upper() != CORE_SHA256:
    raise ValueError('Frozen comparison core changed')
spec = importlib.util.spec_from_file_location('awp_phase_root_compare_core_v1', CORE)
core = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = core
spec.loader.exec_module(core)


def build_report(plan_path: Path, plan_sha: str, result_path: Path,
                 result_sha: str) -> dict:
    core.require(core.sha(plan_path) == plan_sha.upper(), 'Plan hash changed')
    plan = json.loads(plan_path.read_text(encoding='utf-8'))
    core.require(plan.get('schema') == 'owned-awp-phase-root-diagnostic-plan.14188.v5'
                 and plan.get('acceptance') is False, 'V5 plan/scope differs')
    for path, digest in plan['inputs'].items():
        p = Path(path)
        core.require(p.is_file() and core.sha(p) == digest.upper(), f'Plan input changed: {path}')
    core.require(core.sha(result_path) == result_sha.upper(), 'Combined result hash changed')
    data = json.loads(result_path.read_text(encoding='utf-8'))
    core.require(data.get('schema') == 'owned-controller-words-diagnostic-run.14188.v3'
                 and data.get('acceptance') is False and data.get('native_calls') == 0
                 and data.get('process_memory_writes') == 0 and data.get('images') == 0
                 and data.get('normal_owned_cleanup') is True,
                 'Combined receipt schema/scope/cleanup differs')
    host = data.get('host_after', {})
    core.require(host.get('apps') == [] and host.get('ports') == []
                 and host.get('occupancy_and_known_baselines_clear') is True,
                 'Final host fence is not clear')
    plan_cases = {x['label']: x for x in plan['cases']}
    rows = data.get('cases')
    core.require(type(rows) is list and len(rows) == 2, 'Expected exactly two closed case rows')
    by_label = {row.get('case', {}).get('label'): row for row in rows}
    core.require(set(by_label) == {'reference-b3fe', 'candidate-b337'}, 'Unexpected result case labels')
    operands = {}
    for label, row in by_label.items():
        expected = plan_cases[label]
        case = row['case']
        core.require(case['candidate_sha256'].upper() == expected['candidate_sha256'].upper(),
                     f'{label}: candidate hash differs from plan')
        core.require(row.get('cleanup_errors') == [] and row.get('owned_exit_code') == 0
                     and row.get('cleanup', {}).get('normal_finish') is True
                     and row.get('cleanup', {}).get('config_restored') is True,
                     f'{label}: cleanup/exit qualification differs')
        raw = row['words']['raw']
        core.require(raw.get('schema') == 'owned-awp-phase-root-scene-operands.14188.v4'
                     and raw.get('acceptance') is False
                     and raw.get('physical_acceptance') is False,
                     f'{label}: reader schema/scope differs')
        obs = raw['observation']
        core.require(obs.get('sampled_state_equal') is True
                     and len(obs.get('observations', [])) == 3
                     and obs['before'] == obs['after'],
                     f'{label}: two-pass sample contract differs')
        side = copy.deepcopy(obs['before'])
        # V1 retains typed float records; the generic comparator uses numeric
        # lanes, so project only each already-validated finite f32 value.
        fw = side['original_v1_before']['float_words']
        core.require(all(type(v) is dict and v.get('finite') is True for v in fw.values()),
                     f'{label}: typed native float-word records differ')
        side['original_v1_before']['float_words'] = {k: v['f32'] for k, v in fw.items()}
        operands[label] = core.summarize_side(side)
    reference = operands['reference-b3fe']
    candidate = operands['candidate-b337']
    result = core.compare(reference, candidate)
    result.update({
        'schema': 'awp-phase-root-closed-comparison.14188.v2',
        'acceptance': False,
        'physical_acceptance': False,
        'plan': {'path': str(plan_path.resolve()), 'sha256': plan_sha.upper(),
                 'inputs_rehashed': len(plan['inputs'])},
        'run_result': {'path': str(result_path.resolve()), 'sha256': result_sha.upper()},
        'reference': {'case': 'reference-b3fe', 'candidate_sha256': plan_cases['reference-b3fe']['candidate_sha256'],
                      'public_tick': plan_cases['reference-b3fe']['public_tick'], 'operands': reference},
        'candidate': {'case': 'candidate-b337', 'candidate_sha256': plan_cases['candidate-b337']['candidate_sha256'],
                      'public_tick': plan_cases['candidate-b337']['public_tick'], 'operands': candidate},
        'limitations': ['The captures use different DEMs and public ticks; phase/clock values are observations, not matched-time equivalence.',
                        'No callback phase or render-output basis was captured.',
                        'No image/GPU or physical-placement acceptance is claimed.'],
    })
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--plan', type=Path, required=True)
    p.add_argument('--plan-sha256', required=True)
    p.add_argument('--result', type=Path, required=True)
    p.add_argument('--result-sha256', required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    report = build_report(a.plan, a.plan_sha256, a.result, a.result_sha256)
    with a.output.open('x', encoding='utf-8') as f:
        json.dump(report, f, indent=2, allow_nan=False)
        f.write('\n')
    print(json.dumps({'output': str(a.output.resolve()),
                      'sha256': core.sha(a.output), 'acceptance': False}))


if __name__ == '__main__':
    main()
