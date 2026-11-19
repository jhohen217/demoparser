"""Cold-check the complete declared two-source cache/clock diagnostic."""
import argparse
import json
import struct
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .recoil_clock_values_2000947_v1 import nonpredictable_time


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('policy', 'out'):
        p.add_argument('--'+name, type=Path, required=True)
    args = p.parse_args(argv)
    pr, policy = io.document(args.policy)
    io.require(len(policy['entries']) == 2 and {entry['role'] for entry in policy['entries']} == {'pitch', 'yaw'}
               and policy['minimum_distinct_nonzero_states'] == 2 and policy['numeric_tolerance'] == 2e-6,
               'Original declared two-source scope and criteria required')
    states, velocities, rows, observations, components, exact = set(), set(), [], 0, 0, 0
    all_cache, all_clock = True, True
    for entry in policy['entries']:
        sr, selection = io.document(entry['policy']['path'])
        io.require(sr == entry['policy'] and selection['cache_builder'] == policy['model'],
                   'Exact source policy and unchanged cache model required')
        root = Path(entry['output'])
        nr, native = document(root/'result.json')
        cr, comparison = io.document(root.with_suffix('.comparison.json'))
        io.require(comparison['native'] == nr and comparison['policy'] == sr
                   and io.pin(comparison['producer']['path']) == comparison['producer'],
                   'Complete exact single-source comparison required')
        io.require(io.pin(selection['game_rules_clock']['path']) == selection['game_rules_clock']
                   and io.pin(selection['clock_model']['path']) == selection['clock_model']
                   == io.pin(Path(nonpredictable_time.__code__.co_filename)),
                   'Exact pause-clock implementation and static proof required')
        points = [actor['graph_fields'] for sample in native['samples'] for actor in sample['actors']]
        points.extend(row['graph_fields'] for window in native['running_windows'] for row in window['rows'])
        clock_count = 0
        client_base = native['modules']['client.dll']['base']
        for graph in points:
            observed = graph['_observed_recoil_cache']
            rules = observed['game_rules_clock']
            io.require(rules['profile'] == selection['game_rules_clock']
                       and rules['vtable'] == client_base+0x1bae608 and rules['target'] == client_base+0xb9d830,
                       'Actual RTTI-bound rules method required')
            total, start, paused = struct.unpack_from('<iiB', bytes.fromhex(rules['raw12_hex']))
            io.require((total, start, bool(paused)) == (rules['total_paused_ticks'], rules['pause_start_tick'], rules['game_paused'])
                       and paused in (0, 1), 'Exact named pause fields required')
            io.require(not observed['pawn_predictable'], 'Unqualified predictable recoil clock refused')
            value = nonpredictable_time(observed['global_clock']['tick'], observed['global_clock']['fraction'],
                world_group=observed['owner_world_group_id'], total_paused_ticks=total,
                pause_start_tick=start, game_paused=bool(paused), rules_present=True)
            io.require(value == observed['selected_recoil_time'] and observed['selected_recoil_time_branch_qualified'],
                       'Every selected conditional timestamp must cold-recompute')
            clock_count += 1
            for cache in observed['caches'].values():
                if not cache['count']:
                    continue
                state = json.dumps([cache['base_angle'], cache['base_velocity']], separators=(',', ':'))
                if any(v != 0 for v in cache['base_angle']+cache['base_velocity']):
                    states.add(state)
                if any(v != 0 for v in cache['base_velocity']):
                    velocities.add(state)
        io.require(clock_count == len(points) == comparison['observations'], 'All accepted observations required')
        observations += len(points)
        components += comparison['component_comparisons']
        exact += comparison['bit_exact_components']
        all_cache &= comparison['all_compared_components_pass']
        all_clock &= comparison['selected_clock_branch_pass']
        rows.append(dict(role=entry['role'], policy=sr, native=nr, comparison=cr,
                         observed_timestamps_cold_recomputed=clock_count,
                         single_source_gate_pass=comparison['diagnostic_gate_pass']))
    result = dict(schema='two-source-recoil-cache-clock-comparison.2000947.v1', producer=io.pin(__file__),
        policy=pr, entries=rows, observations=observations, component_comparisons=components,
        bit_exact_components=exact, distinct_nonzero_base_states=len(states),
        distinct_nonzero_velocity_states=len(velocities), all_observed_clock_inputs_replayed=all_clock,
        all_sources_cache_components_pass=all_cache,
        diagnostic_gate_pass=all_cache and all_clock and len(states) >= 2,
        previous_single_source_failure_replaced=False, graph_evaluation_time_qualified=False,
        final_quaternion_interpolation_qualified=False, source_recoil_transfer_qualified=False,
        new_pose_or_recipe_bytes_emitted=False, conversion_qualified=False)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase cohort comparison required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
