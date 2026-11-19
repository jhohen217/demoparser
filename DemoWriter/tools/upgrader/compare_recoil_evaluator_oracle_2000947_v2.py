"""Run every predeclared recoil suffix case through the x64 CPU oracle."""
import argparse
import hashlib
import json
from pathlib import Path

import unicorn

from .current_capture_2000938 import destination_dockcase_v1 as io
from .recoil_evaluator_values_2000947_v1 import evaluate
from .recoil_evaluator_x64_oracle_2000947_v2 import Oracle
from .recoil_cache_values_2000947_v1 import cache_values


def difference(a, b):
    return abs((a-b+180)%360-180)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('policy', 'out'):
        p.add_argument('--'+name, type=Path, required=True)
    args = p.parse_args(argv)
    pr, policy = io.document(args.policy)
    for name in ('client', 'model', 'oracle', 'static_port', 'native_fixtures'):
        io.require(io.pin(policy[name]['path']) == policy[name], 'Declared oracle input changed: '+name)
    io.require(policy['model'] == io.pin(Path(evaluate.__code__.co_filename))
               and policy['oracle'] == io.pin(Path(Oracle.__init__.__code__.co_filename))
               and policy['maximum_wrapped_component_error_degrees'] == .002,
               'Exact model,oracle and original fixed tolerance required')
    _, fixture = io.document(policy['native_fixtures']['path'])
    actual = []
    for row in fixture['rows']:
        samples = [run['value'] for run in row['runs'] for _ in range(run['count'])]
        actual.append((row, samples))
    oracle = Oracle(policy['client']['path'])
    results, maximum, imports = [], 0., {}
    for case in policy['cases']:
        if case['kind'] == 'actual_native_cache':
            state, samples = actual[case['fixture']]
            angle, velocity = state['base_angle'], state['base_velocity']
        else:
            angle, velocity = case['angle'], case['velocity']
            samples = cache_values(angle, velocity, 129)
        native = oracle.evaluate(samples, case['ticks']/64, doubled=case['doubled'])
        whole, fraction = divmod(case['ticks'], 1)
        built = evaluate(angle, velocity, dict(tick=1000, fraction=0.),
            dict(tick=1000+int(whole), fraction=fraction), doubled=case['doubled'])
        errors = [difference(a, b) for a, b in zip(built['angle'], native['angle'], strict=True)]
        maximum = max(maximum, *errors)
        for name, count in native['substituted_math_calls'].items():
            imports[name] = imports.get(name, 0)+count
        results.append(dict(case=case, generated=built, emulated=native,
            wrapped_component_errors_degrees=errors,
            passed=max(errors) <= policy['maximum_wrapped_component_error_degrees']))
    io.require(len(results) == len(policy['cases']), 'Every declared oracle case must be retained')
    package = Path(unicorn.__file__).parent
    libraries = sorted(package.rglob('unicorn.dll'))
    io.require(len(libraries) == 1, 'One actual emulator library required')
    result = dict(schema='recoil-evaluator-x64-oracle-comparison.2000947.v2',producer=io.pin(__file__),
        policy=pr, cases=len(results), passed=sum(row['passed'] for row in results),
        maximum_wrapped_component_error_degrees=maximum, substituted_math_calls=imports,
        emulator=dict(version=unicorn.__version__,python_module=io.pin(unicorn.__file__),library=io.pin(libraries[0])),
        rows=results, numeric_suffix_gate_pass=all(row['passed'] for row in results),
        native_capture=False,native_engine_calls=0,game_dll_loaded=False,
        native_tier0_trig_bit_exactness_qualified=False,source_generation_clock_qualified=False,
        nonzero_velocity_cache_integration_independently_qualified=False,conversion_qualified=False)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase oracle comparison required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    with args.out.open('x',encoding='utf8',newline='') as stream:
        json.dump(result,stream,indent=2,allow_nan=False)
        stream.write('\n')
    print(json.dumps({key:value for key,value in result.items() if key not in ('rows',)}))


if __name__ == '__main__':
    main()
