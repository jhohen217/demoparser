"""Bind source cache-entry and first-read recipes to their native observations."""
import argparse
import json
from pathlib import Path

from .animtask_context_codec_2000943_v1 import decode
from .audit_r22_aim_subtype_native_v1 import observations, compare_pose
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .numeric_report_io_v1 import document
from .numeric_report_io_v3 import document as native_document


def cache_entry(actor, cache_id):
    cache = actor['task_pose_cache']
    io.require(cache['two_pass_equal'] and cache['same_tick_time'], 'Stable task-cache read required')
    groups = [group for group in cache['groups'] if group['cache_id'] == cache_id]
    io.require(len(groups) <= 1, 'Unique task-cache ID required')
    if not groups:
        return dict(present=False, populated=False, non_reference=False)
    group, = groups
    primary = [item for item in group['poses'] if item['primary_skeleton']]
    io.require(len(primary) <= 1, 'Unique primary cached skeleton required')
    result = dict(present=True, populated=False, non_reference=False, status_hex=group['status_hex'],
                  primary_skeleton_present=bool(primary))
    if primary:
        item, = primary
        local = item['local']
        result.update(populated=local['count'] == item['bone_count'],
                      non_reference=item['local_equals_reference'] is False,
                      bone_count=item['bone_count'], pose_state_raw=item['state_raw'],
                      local_sha256=local.get('sha256'), model_sha256=item['model'].get('sha256'),
                      reference_sha256=item['reference']['sha256'],
                      different_reference_bones=item['different_reference_bones'])
    return result


def task_fields(actor, recorded, context):
    wire = actor['task_wire_state']
    actual = actor['task_serialization_context']
    io.require(wire['two_pass_equal'] and actual['two_pass_equal']
               and actual['recipe_version'] == wire['version'] == context['recipe_version']
               and all(actual[key] == context[key] for key in ('resource_index_bits', 'mask_index_bits')),
               'Exact resident version and live task-context widths required')
    payload = bytes.fromhex(wire['candidate_dynamic_data_hex'])
    io.require(payload == bytes.fromhex(recorded), 'Native resident recipe differs from the checked recording')
    return payload


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--plan', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase report required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    plan_ref, plan = document(args.plan)
    probe_ref, probe = document(Path(plan['probe']['path']))
    io.require(plan['schema'] == 'native-continuous-aim-cache-probe-plan.v1' and probe_ref == plan['probe'],
               'Exact declared cache probe required')
    cache_id = probe['cache_id']
    roles = {}
    pose_actors = {}
    for role, selection in plan['roles'].items():
        ref, native = native_document(args.plan.parent/role/'result.json')
        demo = probe['source' if selection['use_baseline'] else 'candidate']
        io.require(pin_demo(demo['path']) == demo and native['observer_preroll_ticks'] == selection['steps'],
                   'Exact playback bytes and history role required')
        actors = observations(native, demo, selection['labels'], probe['actor'])
        rows = {}
        for sample in native['samples']:
            label = sample['actual_paused_console_label']
            expected = probe['witnesses'][str(label)]
            actor = actors[label]
            high = not selection['use_baseline'] and expected['recipe_version'] == 65538
            context = probe['target_context' if high else 'source_context']
            payload = task_fields(actor, expected['baseline' if selection['use_baseline'] else 'output'], context)
            decoded = decode(bytes.fromhex(expected['topology']), payload, context)
            fields = {field['name'].split('.aim.', 1)[1]:field['raw']
                      for field in decoded['payload']['fields'] if '.aim.' in field['name']}
            io.require(decoded['payload']['fields'][0]['raw'] == expected['header']
                       and actor['active_weapon_wire_handle'] == expected['observed_source_handle'],
                       'Source server clock and held-weapon role differ')
            if high:
                io.require(fields['member70.raw6'] == cache_id
                           and all(fields[name] == value for name, value in expected['fields'].items()),
                           'Native extended Aim field or cache ID differs')
            witness = sample.get('observer_preroll_witness')
            if selection['steps']:
                io.require(witness['ending_pause_verified'] and witness['target_label'] == label
                           and witness['step_ticks'] == selection['steps']
                           and witness['start_label'] < probe['first_publication']
                           and witness['paused_start_barrier']['stable'] and not witness['fast_seek_issued'],
                           'Warm arm must cross the first publication via ordinary steps')
            else:
                io.require(witness is None, 'Direct seek role must use the exact seek route')
            graph = actor['animation']['pawn']
            raw = actor['raw_clock']
            rows[label] = dict(high1=high, header=expected['header'], fields=fields,
                               expected_prior_pose_read=high and expected['witnesses_prior_pose_read'],
                               consumer_graph_iteration=graph['m_nServerGraphInstanceIteration'],
                               consumer_context_iteration=graph['m_nServerSerializationContextIteration'],
                               native_global_tick=raw['tick_candidate'], native_global_time=raw['time_candidate'],
                               cache=cache_entry(actor, cache_id), ordinary_step=witness)
        roles[role] = dict(native=ref, runtime=native['runtime'], rows=rows)
        pose_actors[role] = actors
    io.require(len({row['runtime']['sha256'] for row in roles.values()}) == 1,
               'Matched installed runtime required')
    first = probe['first_publication']
    dependent = probe['first_dependent_publication']
    warm = roles['warm']['rows']
    cold = roles['cold-first-read']['rows'][dependent]
    compare = {}
    for label in sorted(set(pose_actors['cold-around']).intersection(pose_actors['warm'])):
        compare[label] = compare_pose(pose_actors['cold-around'][label]['pawn'], pose_actors['warm'][label]['pawn'])
    comparison = compare_pose(pose_actors['cold-first-read'][dependent]['pawn'],
                              pose_actors['warm'][dependent]['pawn'])
    weapon_comparison = compare_pose(pose_actors['cold-first-read'][dependent]['weapon'],
                                     pose_actors['warm'][dependent]['weapon'])
    report = dict(schema='native-continuous-aim-cache-probe-audit.v1', producer=io.pin(__file__), plan=plan_ref,
                  probe=probe_ref, cache_id=cache_id, roles=roles, warm_vs_direct_first_read_pawn=comparison,
                  warm_vs_direct_first_read_weapon=weapon_comparison,
                  warm_vs_other_direct_pawn=compare,
                  same_global_clock_on_first_read=all(warm[dependent][key] == cold[key]
                      for key in ('native_global_tick', 'native_global_time')),
                  animated_cache_at_warm_entry=warm[first]['cache']['non_reference'],
                  animated_cache_before_warm_first_read=warm[dependent-1]['cache']['non_reference'],
                  animated_cache_after_warm_first_read=warm[dependent]['cache']['non_reference'],
                  cold_first_read_cache_animated=cold['cache']['non_reference'],
                  matching_first_read_cache_locals=bool(warm[dependent]['cache'].get('local_sha256'))
                      and warm[dependent]['cache'].get('local_sha256') == cold['cache'].get('local_sha256'),
                  exact_task_wire_reads=sum(len(row['rows']) for row in roles.values()),
                  cache_consumer_timing_within_a_display_frame_qualified=False, conversion_qualified=False)
    with args.out.open('x', encoding='utf8') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), exact_task_reads=report['exact_task_wire_reads'],
                          warm_entry=warm[first]['cache'], warm_before=warm[dependent-1]['cache'],
                          warm_first_read=warm[dependent]['cache'], cold_first_read=cold['cache'],
                          pose_delta=comparison['maximum_relative_distance'])))


if __name__ == '__main__':
    main()
