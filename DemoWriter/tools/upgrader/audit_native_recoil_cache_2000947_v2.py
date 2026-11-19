"""Compare every recoil sample, binding native addresses within each seek epoch."""
import argparse
import json
import struct
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .recoil_cache_values_2000947_v1 import cache_values


def compare(cache, tolerance):
    count = cache['count']
    if count == 0:
        return dict(count=0, compared=False, reason='uninitialized_cache_is_not_zero', passed=False)
    expected = cache_values(cache['base_angle'], cache['base_velocity'], count)
    native = cache['samples']
    io.require(len(native) == count and bytes.fromhex(cache['samples_hex']) ==
               b''.join(struct.pack('<3f', *row) for row in native), 'Exact complete native cache bytes required')
    maximum = (0., 0, 0)
    failed, exact = [], 0
    for index, (built, observed) in enumerate(zip(expected, native, strict=True)):
        for axis, (a, b) in enumerate(zip(built, observed, strict=True)):
            error = abs(a-b)
            if error > maximum[0]:
                maximum = (error, index, axis)
            exact += struct.pack('<f', a) == struct.pack('<f', b)
            if error > tolerance*max(1., abs(b)):
                failed.append(dict(index=index, axis=axis, built=a, native=b, error=error))
    error, index, axis = maximum
    return dict(count=count, compared=True, passed=not failed,
        component_comparisons=3*count, bit_exact_components=exact,
        maximum_absolute_error=error, maximum_error_index=index, maximum_error_axis=axis,
        maximum_error_built=expected[index][axis], maximum_error_native=native[index][axis],
        failed_components=failed, generated_before_native_component_comparison=True)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('policy', 'native', 'out'):
        p.add_argument('--'+name, type=Path, required=True)
    args = p.parse_args(argv)
    pr, policy = io.document(args.policy)
    nr, native = document(args.native)
    for name in ('control', 'source', 'evaluator', 'clock', 'reader', 'wrapper', 'cache_builder'):
        io.require(io.pin(policy[name]['path']) == policy[name], 'Sealed diagnostic input changed: '+name)
    io.require(policy['cache_builder'] == io.pin(Path(cache_values.__code__.co_filename)),
               'Compare using the model declared before native observations')
    io.require(native['state'] == 'observations_collected' and native['owned_process_closed']
               and native['process_exit_code'] == 0 and native['source_unchanged']
               and native['runtime_unchanged'] and native['adapter_sources_unchanged']
               and native['alias_removed'] and native['demo_prediction_control_restored']
               and native['demo'] == policy['source'] and native['reader'] == policy['reader']
               and native['frames_saved'] == native['process_memory_writes'] == native['engine_function_calls'] == 0
               and not native['dll_injection'], 'Complete closed numeric-only owned capture required')
    tolerance = policy['criteria']['component_absolute_plus_relative_tolerance']
    io.require(tolerance == 2e-6, 'Original predeclared numeric tolerance required')
    _, control = io.document(policy['control']['path'])
    local = control['local_player']
    expected_pawn, expected_wire = local['pawn_index'], local['pawn_wire_handle']
    owners, records = {}, []
    for i, sample in enumerate(native['samples']):
        for actor in sample['actors']:
            io.require(actor['index'] == expected_pawn and actor['source_wire_handle'] == expected_wire,
                       'Exact recorded pawn generation required')
            annotation = actor['graph_fields']['_observed_recoil_cache']
            owner = struct.unpack_from('<Q', bytes.fromhex(annotation['service_hex']), 0x38)[0]
            io.require(owner == actor['pawn_entity'], 'Actual recoil service owner must be the observed pawn')
            service = annotation['service']
            identity = (i, service)
            io.require(identity not in owners or owners[identity] == owner, 'Reused recoil service within one seek refused')
            owners[identity] = owner
            records.append((dict(kind='paused', sample=i), actor['graph_fields']))
    io.require(len(native['running_windows']) == len(native['samples']), 'One paused start per running seek epoch required')
    for i, window in enumerate(native['running_windows']):
        io.require(window['requested_tick'] == native['samples'][i]['requested_tick'], 'Running seek epoch must match its paused parent')
        for j, row in enumerate(window['rows']):
            io.require(row['pawn'] == expected_pawn and row['pawn_wire_handle'] == expected_wire,
                       'Running recoil source generation differs')
            records.append((dict(kind='running', window=i, sample=j), row['graph_fields']))
    io.require(records, 'Actual accepted native observations required')
    results, nonzero_states, velocity_states, branches = [], set(), set(), {}
    for witness, graph in records:
        annotation = graph['_observed_recoil_cache']
        owner = struct.unpack_from('<Q', bytes.fromhex(annotation['service_hex']), 0x38)[0]
        epoch = witness['sample'] if witness['kind'] == 'paused' else witness['window']
        io.require(owners.get((epoch, annotation['service'])) == owner, 'Actual recoil owner must stay bound within the seek epoch')
        io.require(annotation['two_pass_equal'] and annotation['evaluator_profile'] == policy['evaluator']
                   and annotation['clock_profile'] == policy['clock'], 'Paired exact-profile recoil cache required')
        key = (annotation['pawn_predictable'], annotation['owner_world_group_id'])
        branches[key] = branches.get(key, 0)+1
        checks = {}
        for name, cache in annotation['caches'].items():
            checks[name] = compare(cache, tolerance)
            if cache['count']:
                state = json.dumps([cache['base_angle'], cache['base_velocity']], separators=(',', ':'))
                if any(v != 0 for v in cache['base_angle']+cache['base_velocity']):
                    nonzero_states.add(state)
                if any(v != 0 for v in cache['base_velocity']):
                    velocity_states.add(state)
        results.append(dict(witness=witness, caches=checks,
            selected_recoil_time_branch_qualified=annotation['selected_recoil_time_branch_qualified']))
    compared = [check for row in results for check in row['caches'].values() if check['compared']]
    all_components_pass = bool(compared) and all(check['passed'] for check in compared)
    coverage_pass = len(nonzero_states) >= policy['criteria']['minimum_distinct_nonzero_base_states']
    clock_pass = all(row['selected_recoil_time_branch_qualified'] for row in results)
    result = dict(schema='native-recoil-cache-model-comparison.2000947.v2', producer=io.pin(__file__),
        policy=pr, native=nr, model=policy['cache_builder'], observations=len(records),
        nonempty_cache_observations=len(compared), uninitialized_cache_observations=len(results)*2-len(compared),
        distinct_nonzero_base_states=len(nonzero_states), distinct_nonzero_velocity_states=len(velocity_states),
        component_comparisons=sum(check['component_comparisons'] for check in compared),
        bit_exact_components=sum(check['bit_exact_components'] for check in compared),
        maximum_absolute_error=max((check['maximum_absolute_error'] for check in compared), default=None),
        all_compared_components_pass=all_components_pass, nonzero_state_coverage_pass=coverage_pass,
        selected_clock_branch_pass=clock_pass,
        branches=[dict(pawn_predictable=predictable, world_group_id=world, observations=count)
                  for (predictable, world), count in sorted(branches.items())], rows=results,
        diagnostic_gate_pass=all_components_pass and coverage_pass and clock_pass,
        unobserved_velocity_domains_qualified=False, final_quaternion_interpolation_qualified=False,
        graph_evaluation_timestamp_qualified=False, source_recoil_transfer_qualified=False,
        seam_limits_changed=False, conversion_qualified=False)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase comparison required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(json.dumps({key: value for key, value in result.items() if key not in ('rows', 'branches')}))


if __name__ == '__main__':
    main()
