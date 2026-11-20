"""Summarize exact paused HUD scene and cache evidence against genuine controls."""

import argparse
import json
from pathlib import Path

from tools.augment_ag2_schema import name_of, sendtable, unpack

from .audit_independent_weapon_pose_2000947_v1 import admitted_samples
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939.readonly_scene_owner_2000947_v1 import CLIENT_SHA
from .current_capture_2000939.validate_recorded_reference_2000947_v1 import genuine
from .demo_file_io_v1 import pin_demo
from .numeric_report_io_v3 import document


def rows(path, *, control):
    ref, run = document(path)
    schema = ('owned-readonly-genuine-control-playback.2000947.v1' if control
              else 'owned-readonly-source-weapon-probes.2000943.v1')
    io.require(run['schema'] == schema
               and run['modules']['client.dll']['sha256'] == CLIENT_SHA
               and run['state'] == 'observations_collected' and not run['failures']
               and all(run[key] for key in ('hud_pose_links', 'exact_seek', 'paired_owner_inventory',
                                            'owned_process_closed', 'alias_removed', 'source_unchanged',
                                            'runtime_unchanged', 'fps_limit_controls_restored',
                                            'demo_prediction_control_restored', 'adapter_sources_unchanged'))
               and run['process_exit_code'] == 0 and not run['dll_injection']
               and run['frames_saved'] == run['process_memory_writes'] == run['engine_function_calls'] == 0,
               'Closed numeric-only exact HUD observation required')
    parent, source = io.document(run['source_roster']['path'])
    io.require(parent == run['source_roster'], 'Observation source changed')
    if control:
        demo, roster = genuine(source)
        io.require(source['schema'] == 'native-weapon-idle-control.2000947.v1'
                   and demo == run['demo'], 'Same-build genuine recording required')
    else:
        admitted_samples(run)
        io.require(source['candidate'] == run['demo'] and run['original_source_unchanged'],
                   'Exact converted source schedule required')
    result = []
    for sample in run['samples']:
        actor, = sample['actors']
        mode = sample['requested_observer_mode']
        label = sample['actual_paused_console_label']
        value = sample['hud_pose_links']
        io.require(label == sample['requested_tick']
                   and sample['console_label_stable'] and sample['observer_target_bracketed']
                   and sample['owner_inventory_two_pass_equal'] and value['two_pass_equal']
                   and not sample['errors'] and not sample['scene_errors']
                   and all(sample[key]['mode'] == mode
                           and sample[key]['target_full_handle'] == actor['pawn_full_handle']
                           for key in ('observer_target', 'observer_target_after')),
                   'Exact paired HUD target required')
        if control:
            io.require(roster == {actor['index']: actor['source_wire_handle']}, 'Genuine pawn generation differs')
        identity = actor['native_weapon_identity']['values']
        scene, = sample['scene_metadata']
        inventory = sample['owned_model_inventory']['rows']
        scene_rows = scene['pawn_children'] + scene['weapon_children'] + inventory
        scene_rows += [child for row in inventory for child in row.get('hud_scene_children', ())]
        io.require(scene['two_pass_equal'] and actor['native_weapon_identity']['two_pass_equal'],
                   'Paired scene and economy witnesses required')
        models = {}
        for role, model in value['models'].items():
            pose = model['pose']
            masks = {row['mesh_group_mask'] for row in scene_rows
                     if row['scene'] == pose['scene'] and 'mesh_group_mask' in row}
            io.require(len(masks) == 1, 'HUD mesh group missing or changed across scene observations')
            models[role] = dict(model_name=pose['model_name'], parent_role=model['parent_role'],
                                dormant=pose['dormant'], render_with_viewmodels=model['render_with_viewmodels'],
                                mesh_group_mask=masks.pop(), parent_attachment=pose['parent_attachment'],
                                bone_count=pose['bone_count'],
                                zero_position_count=sum(row[:3] == [0, 0, 0] for row in pose['records']))
        result.append(dict(tick=label, pawn=actor['index'], mode=mode, links=value['links'], models=models,
                           item=identity['m_iItemDefinitionIndex'], economy=identity,
                           held_model=actor['weapon']['model_name'],
                           cached_anchor_difference=value['hud_weapon_to_arm_wpn']))
    by_key = {(row['tick'], row['pawn'], row['mode']) for row in result}
    io.require(len(by_key) == len(result) > 0
               and by_key == {(tick, pawn, mode) for tick, pawn, _ in by_key for mode in (2, 3)},
               'Both unique camera observations required at every selected label')
    demo = Path(run['demo']['path'])
    flat, _ = sendtable(demo.read_bytes())
    symbols, _, descriptors, _ = unpack(flat)
    names = [name_of(descriptor, symbols) for descriptor in descriptors]
    fields = {name: names.count(name) for name in ('m_hHudModelArms', 'm_hViewmodelAttachment',
                                                   'm_hActiveWeapon', 'm_hOwnerEntity')}
    io.require(io.pin(path) == ref and io.pin(parent['path']) == parent and pin_demo(demo) == run['demo'],
               'Observation, source or demo changed')
    return dict(report=ref, source=parent, demo=run['demo'], runtime=run['runtime'], rows=result,
                sendtable_descriptors=len(names), sendtable_field_counts=fields)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--control', type=Path, nargs='+', required=True)
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    controls = [rows(path, control=True) for path in args.control]
    candidate = rows(args.candidate, control=False)
    io.require(all(control['runtime'] == candidate['runtime'] for control in controls),
               'Exact shared runtime required')
    with args.out.open('x', encoding='utf8', newline='\n') as stream:
        json.dump(dict(schema='numeric-current-hud-links-comparison.2000947.v1', producer=io.pin(__file__),
                       controls=controls, candidate=candidate, frames_saved=0,
                       scope='Exact paused scene links and cached transforms at selected source labels.',
                       coordinate_space_qualified=False, renderer_submission_qualified=False,
                       conversion_qualified=False, promoted=False), stream, indent=2)
        stream.write('\n')
    print(json.dumps(io.pin(args.out)))


if __name__ == '__main__':
    main()
