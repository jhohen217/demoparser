"""Audit every source-selected native body/world/HUD weapon observation.

Checks resource and item identity, not rendered pixels or exact animation phase.
"""
import argparse
import collections
import json
import math
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document as numeric_document
from .demo_file_io_v1 import pin_demo
from .installed_item_models_v1 import item_models
from .readonly_pose_metrics_v1 import compact_pose
from .current_capture_2000939.weapon_probe_schedule_2000943_v1 import require_probe_actor,source_plan_roster,select_points


def arm_bends(pose):
    result={}
    for side in ('L','R'):
        names=['arm_upper_'+side,'arm_lower_'+side,'hand_'+side]
        if not all(n in pose['names'] for n in names):continue
        a,b,c=[pose['records'][pose['names'].index(n)][:3] for n in names]
        u=[x-y for x,y in zip(a,b)];v=[x-y for x,y in zip(c,b)]
        scale=math.sqrt(sum(x*x for x in u)*sum(x*x for x in v))
        io.require(scale>1,'Nondegenerate native arm chain required')
        result[side]=180-math.degrees(math.acos(max(-1,min(1,sum(x*y for x,y in zip(u,v))/scale))))
    return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('observation',type=Path);p.add_argument('--out',type=Path,required=True)
    args=p.parse_args(argv);io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and
                                    not args.out.exists(),'Fresh Dockcase audit report required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    ref,obs=numeric_document(args.observation)
    io.require(obs['schema']=='owned-readonly-source-weapon-probes.2000943.v1' and
               obs['state']=='observations_collected' and not obs['failures'] and obs['owned_process_closed'] and
               obs['process_exit_code']==0 and obs['source_unchanged'] and obs['runtime_unchanged'] and
               obs['original_source_unchanged'] and obs['source_plan_unchanged'] and obs['alias_removed'],
               'Closed source-pinned native observations required')
    plan_ref,plan=io.document(obs['source_roster']['path']);io.require(plan_ref==obs['source_roster'],'Source probe plan changed')
    roster,last=source_plan_roster(plan);points=select_points(plan,obs['demo'],roster,maximum_tick=last)
    io.require(obs['requested_observer_modes']==[2,3] and obs['paired_owner_inventory'] and obs['hud_pose_links'],
               'Both cameras with paired model/HUD observations required')
    expected={(r['tick'],r['pawn'],mode) for r in points for mode in (2,3)}
    actual={(s['requested_tick'],s['source_weapon_probe']['pawn'],s['requested_observer_mode']) for s in obs['samples']}
    io.require(actual==expected and len(obs['samples'])==len(expected),'Every planned camera/point must be observed exactly once')
    items={s['actors'][0]['native_weapon_identity']['values']['m_iItemDefinitionIndex']
           for s in obs['samples'] if len(s['actors'])==1}
    catalog=item_models(sorted(items));models={r['item_def_index']:r for r in catalog['items']};rows=[]
    for sample in obs['samples']:
        point=sample['source_weapon_probe'];label=sample['requested_tick'];mode=sample['requested_observer_mode']
        io.require(sample['actual_paused_console_label']==label and sample['console_label_stable'] and
                   sample['demo_player_before']['normalized_tick_readonly_candidate']==label==
                   sample['demo_player_after']['normalized_tick_readonly_candidate'], 'Exact stable native source label required')
        io.require(not sample['errors'] and not sample['scene_errors'] and len(sample['actors'])==1 and
                   sample['owner_inventory_two_pass_equal'] and not sample.get('owned_model_inventory_error') and
                   sample['observer_target_bracketed'],'Complete paired native observations required')
        actor=sample['actors'][0];require_probe_actor(point,actor)
        for witness in (sample['observer_target'],sample['observer_target_after']):
            io.require(witness['mode']==mode and witness['target_wire_handle']==point['pawn_wire_handle'] and
                       witness['target_full_handle']==actor['pawn_full_handle'],'Observer target or camera differs')
        hud=sample['hud_pose_links'];io.require(hud['two_pass_equal'],'Stable actual HUD model poses required')
        definition=models[actor['native_weapon_identity']['values']['m_iItemDefinitionIndex']]
        world=actor['weapon'];proxy=hud['poses']['hud_weapon'];arms=hud['poses']['hud_arms']
        io.require(world['model_name']==proxy['model_name']==definition['model'],
                   'World/HUD model does not match the installed item definition')
        io.require(all(x['bone_count']>0 and x['model_object'] for x in (actor['pawn'],world,proxy,arms)),
                   'All native body/weapon/HUD models require real cached skeletons')
        inventory=sample['owned_model_inventory']['rows'];nodes=list(inventory)
        for node in inventory:nodes.extend(node.get('hud_scene_children',[]))
        metadata=[n for n in nodes if n['scene']==proxy['scene']]
        io.require(proxy['model_binding'] and all(n['resource_binding_present'] for n in metadata),
                   'Actual HUD proxy resource binding missing')
        metrics=compact_pose(actor);bends=arm_bends(actor['pawn'])
        rows.append(dict(tick=label,mode=mode,player=point['player'],pawn=point['pawn'],
            pawn_wire_handle=point['pawn_wire_handle'],weapon_wire_handle=point['handle'],
            weapon_class=point['weapon_class'],subclass=point['subclass'],item=definition,
            body_model=actor['pawn']['model_name'],body_bones=actor['pawn']['bone_count'],
            hud_arm_model=arms['model_name'],hud_weapon=proxy['model_name'],
            world_weapon=world['model_name'],elbow_bend_degrees=bends,
            both_elbows_nearly_straight=bool(len(bends)==2 and max(bends.values())<5),
            cached_world_anchor_distance=metrics['weapon_root_to_pawn_wpn_distance'],
            cached_world_anchor_angle_degrees=metrics['weapon_root_to_pawn_wpn_angle_degrees'],
            hud_weapon_parent_role=hud['hud_weapon_parent_role'],hud_model_selection=hud['selection'],
            hud_metadata_in_inventory_projection=bool(metadata),
            hud_metadata=[{k:n.get(k) for k in ('effects','render_with_viewmodels','mesh_group_mask','dormant','parent_attachment')}
                          for n in metadata]))
    io.require(pin_demo(plan['source']['path'])==plan['source'] and pin_demo(plan['candidate']['path'])==plan['candidate'] and
               io.pin(args.observation)==ref,'Native audit input changed')
    report=dict(schema='source-selected-native-item-model-audit.2000943.v1',producer=io.pin(__file__),
        observation=ref,plan=plan_ref,source=plan['source'],candidate=plan['candidate'],installed_items=catalog,
        rows=rows,samples=len(rows),groups=len({(r['weapon_class'],r['subclass']) for r in rows}),
        pawns=sorted({r['pawn'] for r in rows}),body_models=sorted({r['body_model'] for r in rows}),
        both_elbows_nearly_straight=sum(r['both_elbows_nearly_straight'] for r in rows),
        item_subclass_and_model_mismatches=0,frames_saved=0,conversion_qualified=False,promoted=False,
        limits='Cached skeleton/resource/item agreement across selected points and both cameras. Arm bends are descriptive, not an animation-accuracy or renderer test. Does not prove mesh draw submission, HUD icon pixels, skins/material colours, lighting, grip phase or continuous action/seam correctness.')
    args.out.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:report[k] for k in ('samples','groups','pawns','body_models','both_elbows_nearly_straight','item_subclass_and_model_mismatches')}))
    return 0


if __name__=='__main__':raise SystemExit(main())
