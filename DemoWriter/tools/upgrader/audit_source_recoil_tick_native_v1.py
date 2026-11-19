"""Audit source tick binding separately from cache math and sample coverage.

Old-to-current recoil semantics, graph generation time and complete conversion
remain unqualified even when every gate in this deliberately narrow test passes.
"""
import argparse
import bisect
import json
from pathlib import Path
import struct

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .audit_native_recoil_cache_2000947_v2 import compare
from .recoil_cache_values_2000947_v1 import cache_values


def paused_binding(samples, expected):
    observed = {}
    for sample in samples:
        label = sample['requested_tick']
        io.require(label not in observed and sample['actual_paused_console_label'] == label
                   and sample['console_label_stable'] and sample['observer_target_bracketed']
                   and not sample['errors'] and len(sample['actors']) == 1,
                   'Unique exact paused observation required')
        raw = bytes.fromhex(sample['actors'][0]['graph_fields']['_observed_recoil_cache']['service_hex'])
        io.require(len(raw) == 0xe8, 'Complete native recoil service required')
        observed[label] = struct.unpack_from('<i', raw, 0x48)[0]
    io.require(set(observed) == set(expected), 'Every declared paused label required')
    return dict(observed=observed, expected=expected, passed=observed == expected)


def bind_owner(annotation, expected_owner):
    raw = bytes.fromhex(annotation['service_hex'])
    io.require(len(raw) == 0xe8 and struct.unpack_from('<Q', raw, 0x38)[0] == expected_owner,
               'Actual service owner differs inside the seek epoch')
    io.require(annotation['two_pass_equal'], 'Paired complete recoil read required')
    for name, offset in (('predictable', 0x68), ('unpredictable', 0xb0)):
        io.require(bytes.fromhex(annotation['caches'][name]['header_hex']) == raw[offset:offset+56],
                   'Cache header differs from the complete service read')
    return struct.unpack_from('<i', raw, 0x48)[0]


def coverage(windows, minimum):
    io.require(type(minimum) is int and minimum >= 16, 'Predeclared minimum may not be relaxed')
    counts = [dict(tick=w['requested_tick'], running_observations=len(w['rows'])) for w in windows]
    return dict(minimum=minimum, windows=counts,
                passed=bool(counts) and all(row['running_observations'] >= minimum for row in counts))


def audit_entry(policy, entry, expected):
    attempt_ref, attempt = io.document(entry['output']+'.capture-attempt.json')
    native_ref, native = document(Path(entry['output'])/'result.json')
    io.require(attempt['state'] == 'capture_returned_metadata_checked'
               and attempt['capture_python_exit_code'] == 0 and attempt['command'] == entry['command']
               and attempt['observation'] == native_ref, 'Actual successful child receipt required')
    io.require(native['state'] == 'observations_collected' and native['owned_process_closed']
               and native['process_exit_code'] == 0 and not native['failures']
               and native['source_unchanged'] and native['runtime_unchanged']
               and native['adapter_sources_unchanged'] and native['alias_removed']
               and native['demo_prediction_control_restored']
               and native['demo'] == entry['demo'] and native['reader'] == policy['reader']
               and native['frames_saved'] == native['process_memory_writes'] == native['engine_function_calls'] == 0
               and not native['dll_injection'], 'Closed restored numeric-only owned capture required')
    io.require(native['fps_limit'] == 120 and native['requested_observer_modes'] == [2]
               and native['demo_prediction_control']['actual'] == 0
               and native['demo_prediction_control']['restored']
               and all(x['restored'] for x in native['owned_fps_limit_controls']),
               'Exact in-eye FPS/prediction controls and restoration required')
    for ref in [entry['demo'], native['producer'], *native['adapter_sources']]:
        io.require(io.pin(ref['path']) == ref, 'Capture dependency changed: '+ref['path'])
    io.require(policy['wrapper'] in native['adapter_sources'], 'Sealed capture wrapper required')
    for module in native['modules'].values():
        io.require(io.pin(module['path']) == {k:module[k] for k in ('path','bytes','sha256')},
                   'Actual loaded runtime changed')
    binding = paused_binding(native['samples'], expected)
    io.require(len(native['samples']) == len(native['running_windows']), 'One running epoch per paused start required')
    rows, velocity_states, clocks = [], set(), []
    for epoch, (sample, window) in enumerate(zip(native['samples'], native['running_windows'], strict=True)):
        io.require(sample['requested_tick'] == window['requested_tick'] == window['paused_start_label']
                   and window['paused_end_clock_matches_console'], 'Exact running seek epoch required')
        actor = sample['actors'][0]
        io.require(actor['index'] == policy['pawn'] and actor['source_wire_handle'] == policy['wire_handle']
                   and actor['two_pass_equal'], 'Exact paused pawn generation required')
        annotation = actor['graph_fields']['_observed_recoil_cache']
        owner_by_service = {annotation['service']:actor['pawn_entity']}
        records = [(dict(kind='paused', epoch=epoch, label=sample['requested_tick']), annotation)]
        for index, row in enumerate(window['rows']):
            io.require(row['pawn'] == policy['pawn'] and row['pawn_wire_handle'] == policy['wire_handle']
                       and row['observer_target_bracketed'], 'Exact running pawn generation required')
            records.append((dict(kind='running', epoch=epoch, index=index, label=row['demo_label']),
                            row['graph_fields']['_observed_recoil_cache']))
        for witness, current in records:
            io.require(current['service'] in owner_by_service, 'Unbound service within seek epoch')
            tick = bind_owner(current, owner_by_service[current['service']])
            for key in ('evaluator_profile', 'clock_profile'):
                io.require(current[key] == annotation[key] and io.pin(current[key]['path']) == current[key],
                           'Static recoil profile changed')
            checks = {name:compare(cache, 2e-6) for name,cache in current['caches'].items()}
            for cache in current['caches'].values():
                if cache['count'] and any(cache['base_velocity']):
                    velocity_states.add(json.dumps([cache['base_angle'],cache['base_velocity']], separators=(',',':')))
            clocks.append(current['selected_recoil_time_branch_qualified'])
            rows.append(dict(witness=witness, service_base_tick=tick, caches=checks))
    checks = [c for row in rows for c in row['caches'].values() if c['compared']]
    enough = coverage(native['running_windows'], policy['criteria']['minimum_running_observations_per_window'])
    math_pass = bool(checks) and all(c['passed'] for c in checks)
    velocity_pass = len(velocity_states) >= policy['criteria']['minimum_distinct_nonzero_velocity_states']
    return dict(role=entry['role'], attempt=attempt_ref, native=native_ref, paused_binding=binding,
                running_coverage=enough, observations=len(rows), distinct_nonzero_velocity_states=len(velocity_states),
                velocity_coverage_pass=velocity_pass, cache_components_pass=math_pass,
                component_comparisons=sum(c['component_comparisons'] for c in checks),
                bit_exact_components=sum(c['bit_exact_components'] for c in checks),
                maximum_absolute_error=max((c['maximum_absolute_error'] for c in checks),default=None),
                selected_clock_branch_pass=bool(clocks) and all(clocks), rows=rows,
                entry_gate_pass=math_pass and enough['passed'] and velocity_pass and all(clocks)
                    and (entry['role'] != 'repaired' or binding['passed']))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('policy', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args(argv)
    policy_ref, policy = io.document(args.policy)
    for name in ('repair','reader','wrapper','cache_model'):
        io.require(io.pin(policy[name]['path']) == policy[name], 'Sealed input changed: '+name)
    io.require(policy['cache_model'] == io.pin(Path(cache_values.__code__.co_filename))
               and policy['criteria']['cache_component_absolute_plus_relative_tolerance'] == 2e-6
               and policy['criteria']['minimum_distinct_nonzero_velocity_states'] >= 2,
               'Original declared model and thresholds required')
    _, repair = io.document(policy['repair']['path'])
    io.require(io.pin(repair['schedule']['path']) == repair['schedule'], 'Repair schedule changed')
    _, schedule = io.document(repair['schedule']['path'])
    actual = sorted((row['tick'],row['value']['value']) for row in schedule['writes']
                    if row['entity_index'] == policy['pawn'] and row['value']['type'] == 'i32'
                    and row['serial'] << 14 | row['entity_index'] == policy['wire_handle'])
    expected = {int(label):value for label,value in policy['expected_paused_base_ticks'].items()}
    for label,value in expected.items():
        index = bisect.bisect_right([x[0] for x in actual], label)-1
        io.require(index >= 0 and actual[index][1] == value, 'Native expectation must derive from original typed schedule')
    entries = policy['entries']
    io.require([e['role'] for e in entries] == ['parent','repaired']
               and entries[0]['demo'] == repair['parent'] and entries[1]['demo'] == repair['candidate'],
               'Exact CPU repair parent and successor required')
    results = [audit_entry(policy, entry, expected) for entry in entries]
    result = dict(schema='source-recoil-tick-native-binding-audit.v1', producer=io.pin(__file__),
                  policy=policy_ref, entries=results,
                  repaired_source_tick_binding_pass=results[1]['paused_binding']['passed'],
                  diagnostic_gate_pass=all(x['entry_gate_pass'] for x in results),
                  source_generation_clock_qualified=False, old_new_recoil_math_equivalence_qualified=False,
                  native_camera_punch_qualified=False, conversion_qualified=False, promoted=False)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase audit destination required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(json.dumps({k:v for k,v in result.items() if k != 'entries'}))
    print(json.dumps([{k:v for k,v in e.items() if k != 'rows'} for e in results]))


if __name__ == '__main__':
    main()
