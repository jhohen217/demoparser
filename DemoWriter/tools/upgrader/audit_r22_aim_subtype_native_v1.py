"""Compare the exact-pause native poses in a subtype-only r22 probe."""
import argparse
import json
import math
from pathlib import Path

from .animtask_context_codec_2000943_v1 import decode
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .numeric_report_io_v1 import document
from .numeric_report_io_v3 import document as native_document
from .readonly_pose_metrics_v1 import angle, relative_records


def observations(native, demo, labels, pawn):
    required = ('owned_process_closed', 'source_unchanged', 'runtime_unchanged', 'adapter_sources_unchanged',
                'fps_limit_controls_restored', 'alias_removed', 'demo_prediction_control_restored')
    io.require(native['demo'] == demo and native['process_exit_code'] == 0 and not native['failures']
               and all(native[k] is True for k in required) and native['demo_prediction_control']['actual'] == 1
               and native['frames_saved'] == 0 and native['process_memory_writes'] == 0
               and not native['dll_injection'], 'Successful restored current-client prediction-1 control required')
    io.require([row['actual_paused_console_label'] for row in native['samples']] == labels,
               'All ordered exact labels required')
    result = {}
    for row in native['samples']:
        actor, = row['actors']
        io.require(not row['errors'] and row['console_label_stable'] and row['raw_tick_candidate_stable']
                   and actor['index'] == pawn['pawn'] and actor['source_wire_handle'] == pawn['pawn_wire']
                   and actor['two_pass_equal'], 'Stable selected source actor required')
        result[row['actual_paused_console_label']] = actor
    return result


def compare_pose(base, probe):
    io.require(base['bone_order_sha256'] == probe['bone_order_sha256']
               and base['names'] == probe['names'] and base['model_name'] == probe['model_name'],
               'Matching model and bone order required')
    deltas = []
    for name, a, b in zip(base['names'], relative_records(base), relative_records(probe), strict=True):
        deltas.append(dict(name=name, relative_distance=math.dist(a[0], b[0]), relative_rotation_degrees=angle(a[1], b[1])))
    return dict(model=base['model_name'], bones=len(deltas),
                world_root_distance=math.dist(base['records'][0][:3], probe['records'][0][:3]),
                world_root_rotation_degrees=angle(base['records'][0][4:8], probe['records'][0][4:8]),
                complete_world_records_identical=base['records'] == probe['records'],
                maximum_relative_distance=max(deltas, key=lambda item: item['relative_distance']),
                maximum_relative_rotation=max(deltas, key=lambda item: item['relative_rotation_degrees']),
                binds=[item for item in deltas if item['name'] in ('wpn', 'hand_L', 'hand_R', 'ag1_hand_r')])


def attachment(actor):
    pawn, weapon = actor['pawn'], actor['weapon']
    anchor = pawn['records'][pawn['names'].index('wpn')]
    root = weapon['records'][0]
    return dict(weapon_root_to_pawn_anchor_distance=math.dist(anchor[:3], root[:3]),
                weapon_root_to_pawn_anchor_rotation=angle(anchor[4:8], root[4:8]),
                weapon_parent_attachment=weapon['parent_attachment'])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('build', 'baseline', 'probe', 'out'):
        parser.add_argument('--'+name, required=True, type=Path)
    args = parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase result required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    build_ref, build = document(args.build)
    base_ref, baseline = native_document(args.baseline)
    probe_ref, probe = native_document(args.probe)
    labels = build['comparison_labels']
    b = observations(baseline, build['source'], labels, build['actor'])
    p = observations(probe, build['candidate'], labels, build['actor'])
    io.require(baseline['runtime'] == probe['runtime'] and baseline['adapter_sources'] == probe['adapter_sources']
               and baseline['selected_pawns'] == probe['selected_pawns'], 'Matched runtime, tool and selection required')
    rows = []
    for label in labels:
        recipe = build['samples'][str(label)]
        witnesses = {}
        for role, actor in [('base', b[label]), ('probe', p[label])]:
            wire = actor['task_wire_state']
            context = actor['task_serialization_context']
            item = actor['native_weapon_identity']
            io.require(wire['two_pass_equal'] and context['two_pass_equal'] and item['two_pass_equal']
                       and wire['version'] == context['recipe_version'] == build['context']['recipe_version']
                       and all(context[key] == build['context'][key] for key in ('resource_index_bits', 'mask_index_bits')),
                       'Exact current wire, context and held-weapon readback required')
            actual_bytes = bytes.fromhex(wire['candidate_dynamic_data_hex'])
            observed = dict(matches_planned_bytes=actual_bytes == bytes.fromhex(recipe[role]),
                            actual_header=int.from_bytes(actual_bytes[:4], 'little'),
                            item_definition=item['values']['m_iItemDefinitionIndex'],
                            subclass=item['values']['m_nSubclassID'],
                            weapon_wire_handle=actor['active_weapon_wire_handle'])
            if observed['matches_planned_bytes']:
                fields = decode(bytes.fromhex(recipe['topology']), actual_bytes, build['context'])['payload']['fields']
                observed['subtype'], = [field['raw'] for field in fields if field['name'].endswith('.aim.member98.raw5')]
            witnesses[role] = observed
        io.require(all(witnesses['base'][key] == witnesses['probe'][key]
                       for key in ('item_definition', 'subclass', 'weapon_wire_handle')),
                   'Held weapon differs between native roles')
        changed = recipe['base'] != recipe['probe']
        if changed:
            io.require(witnesses['base']['item_definition'] == build['weapon']['item_definition']
                       and witnesses['base']['weapon_wire_handle'] == build['weapon']['weapon_handle']
                       and f"U32({witnesses['base']['subclass']})" == build['weapon']['weapon_subclass'],
                       'Native active weapon does not match the typed probe target')
        rows.append(dict(label=label, requested_subtype_changed=changed, observations=witnesses,
                         exact_task_bytes_on_both_roles=all(row['matches_planned_bytes'] for row in witnesses.values()),
                         pawn=compare_pose(b[label]['pawn'], p[label]['pawn']),
                         weapon=compare_pose(b[label]['weapon'], p[label]['weapon']),
                         attachments=dict(base=attachment(b[label]), probe=attachment(p[label]))))
    io.require(all(pin_demo(ref['path']) == ref for ref in (build['candidate'], build['source']))
               and all(io.pin(ref['path']) == ref for ref in (build_ref, base_ref, probe_ref)), 'Evidence changed')
    result = dict(schema='r22-aim-subtype-only-native-audit.v1', producer=io.pin(__file__),
                  build=build_ref, baseline=base_ref, probe=probe_ref, runtime=baseline['runtime'],
                  prediction_mode=1, rows=rows, exact_task_pairs=sum(row['exact_task_bytes_on_both_roles'] for row in rows),
                  different_raw_pawn_records_at_exact_changed_pairs=sum(row['exact_task_bytes_on_both_roles']
                      and row['requested_subtype_changed'] and not row['pawn']['complete_world_records_identical'] for row in rows),
                  frames_saved=0, natural_seams_qualified=False, grip_accuracy_qualified=False,
                  conversion_qualified=False, promoted=False)
    with args.out.open('x', encoding='utf8') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), exact_task_pairs=result['exact_task_pairs'],
                          different_raw_records=result['different_raw_pawn_records_at_exact_changed_pairs'])))


if __name__ == '__main__':
    main()
