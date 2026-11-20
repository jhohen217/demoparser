"""Compare independent-match held-model probes with the prior client measurements."""

import argparse
from pathlib import Path
import json

from .audit_r22_aim_subtype_native_v1 import compare_pose
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939.weapon_probe_schedule_2000943_v1 import require_probe_actor
from .installed_item_models_v1 import item_models
from .numeric_report_io_v3 import document
from .readonly_pose_metrics_v1 import compact_pose


ARMS = '.?AVC_CS2HudModelArms@@'
HUD_WEAPON = '.?AVC_CS2HudModelWeapon@@'


def sample_key(tick, pawn, mode):
    return tick, pawn, mode


def admitted_samples(run):
    io.require(run['state'] == 'observations_collected' and not run['failures']
               and run['owned_process_closed'] and run['process_exit_code'] == 0
               and run['source_unchanged'] and run['runtime_unchanged'] and run['alias_removed']
               and run['exact_seek'] and run['paired_owner_inventory']
               and run['frames_saved'] == run['process_memory_writes'] == run['engine_function_calls'] == 0
               and not run['dll_injection'], 'Complete numeric-only owned capture required')
    expected = {sample_key(row['tick'], row['pawn'], mode)
                for row in run['scheduled_weapon_probes'] for mode in (2, 3)}
    result = {}
    for sample in run['samples']:
        probe = sample['source_weapon_probe']
        mode = sample['requested_observer_mode']
        key = sample_key(probe['tick'], probe['pawn'], mode)
        io.require(key in expected and key not in result
                   and sample['actual_paused_console_label'] == probe['tick']
                   and sample['console_label_stable'] and sample['owner_inventory_two_pass_equal']
                   and sample['observer_target_bracketed'] and not sample['errors'],
                   'Exact seek, camera and paired inventory required')
        actor, = sample['actors']
        require_probe_actor(probe, actor)
        value = actor['native_weapon_identity']['values']
        io.require(value['item_initialized'] and value['attributes_initialized'],
                   'Native item is not initialized')
        result[key] = (sample, actor)
    io.require(set(result) == expected and expected, 'All scheduled held-model probes required')
    return result


def hud_scene_evidence(sample, actor):
    scene, = sample['scene_metadata']
    io.require(not sample['scene_errors'] and scene['two_pass_equal']
               and scene['active_weapon_full_handle'] == actor['active_weapon_full_handle'],
               'Paired body and held-weapon scene required')
    def kind(row):
        return row.get('owner_identity', {}).get('rtti', {}).get('type_name')

    arms = [row for row in scene['pawn_children'] if kind(row) == ARMS]
    parents = {actor['pawn']['scene']: 'pawn', actor['weapon']['scene']: 'held_weapon'}
    parents.update({row['scene']: 'arms' for row in arms})
    proxies = [row for row in scene['pawn_children'] if kind(row) == HUD_WEAPON
               and row['model_name'] == actor['weapon']['model_name']]
    return dict(arm_scenes=len(arms), arm_models=[row['model_name'] for row in arms],
                matching_proxies=[dict(parent=parents.get(row['parent_scene'], 'other'),
                                       dormant=row.get('dormant'),
                                       render_with_viewmodels=row.get('render_with_viewmodels'))
                                  for row in proxies])


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for option in ('prior', 'current', 'out'):
        parser.add_argument('--'+option, type=Path, required=True)
    args = parser.parse_args()
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    old_ref, old = document(args.prior)
    new_ref, new = document(args.current)
    plan_ref, plan = io.document(new['weapon_probe_plan']['path'])
    prior_plan_ref, prior_plan = io.document(plan['prior_plan']['path'])
    io.require(plan_ref == new['weapon_probe_plan'] and prior_plan_ref == plan['prior_plan']
               and old['weapon_probe_plan'] == prior_plan_ref and prior_plan['candidate'] == old['demo']
               and plan['candidate'] == new['demo'], 'Exact paired source plan lineage required')
    first, second = admitted_samples(old), admitted_samples(new)
    io.require(second.keys() <= first.keys(), 'Current observations lack a matching prior source point')
    definitions = item_models(sorted({actor['native_weapon_identity']['values']['m_iItemDefinitionIndex']
                                      for _, actor in second.values()}))
    models = {row['item_def_index']: row['model'] for row in definitions['items']}
    rows = []
    for (tick, pawn, mode), (sample, current) in sorted(second.items()):
        control_sample, control = first[tick, pawn, mode]
        point = sample['source_weapon_probe']
        io.require(point == control_sample['source_weapon_probe'], 'Recorded probe point differs')
        current_id = current['native_weapon_identity']['values']['m_iItemDefinitionIndex']
        control_id = control['native_weapon_identity']['values']['m_iItemDefinitionIndex']
        io.require(current_id == control_id and current['weapon']['model_name'] == control['weapon']['model_name']
                   == models[current_id], 'Paired installed weapon item and model differ')
        match = all(current['raw_clock'][key] == control['raw_clock'][key]
                    for key in ('tick_candidate', 'time_candidate'))
        a, b = compact_pose(control), compact_pose(current)
        field = 'weapon_root_to_pawn_wpn_distance'
        rows.append(dict(tick=tick,pawn=pawn,mode=mode,weapon_class=point['weapon_class'],
                         item=current_id,weapon_model=models[current_id],
                         matching_runtime_clock=match, old_weapon_anchor_offset=a[field],
                         new_weapon_anchor_offset=b[field],
                         hud_scene_evidence=hud_scene_evidence(sample, current),
                         body_pose=compare_pose(control['pawn'], current['pawn']) if match else None,
                         weapon_pose=compare_pose(control['weapon'], current['weapon']) if match else None))
    io.require(all(io.pin(r['path']) == r for r in (plan_ref, prior_plan_ref, old_ref, new_ref)),
               'Observation or plan changed')
    report = dict(schema='independent-weapon-pose-compare.2000947.v1', producer=io.pin(__file__),
                  prior=old_ref, current=new_ref, plan=plan_ref, installed_items=definitions, rows=rows,
                  matched_item_and_weapon_models=len(rows), matched_clocks=sum(r['matching_runtime_clock'] for r in rows),
                  hud_scene_pairs=sum(r['hud_scene_evidence']['arm_scenes'] == 1 and
                                      len(r['hud_scene_evidence']['matching_proxies']) == 1
                                      for r in rows),
                  fixed_held_pose_samples_only=True, continuous_seams_qualified=False,
                  first_person_rendered_or_lighting_qualified=False, frames_saved=0,
                  conversion_qualified=False, promoted=False)
    with args.out.open('x', encoding='utf8', newline='\n') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), samples=len(rows), matched=report['matched_clocks'])))


if __name__ == '__main__':
    main()
