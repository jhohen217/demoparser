"""Audit selected current native poses against original actors and wire bytes.

Exact paused readheads are separate from running client/animation clocks.
Finite cached bones and loaded model names do not qualify rendering or grips.
"""
import argparse
import collections
import json
import math
from pathlib import Path
import subprocess

from . import build_full_living_body_aim_pilot_v1 as B
from .numeric_report_io_v1 import document
from .installed_item_models_v1 import item_models
from .timing_signal_deltas_v1 import expand_signals
from .qualify_opening_body_history_v1 import metadata


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('construction','native','signals','out'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--ticks',type=int,nargs='+',required=True)
    p.add_argument('--pawn',type=int,required=True);a=p.parse_args(argv)
    B.io.require(a.out.is_absolute()and a.out.is_relative_to(B.io.SCRATCH)and not a.out.exists(),'Fresh Dockcase audit required')
    br,build=B.io.document(a.construction);nr,native=document(a.native);sr,signals=B.io.document(a.signals)
    B.io.require(build['schema']=='opening-history-body-cohort-result.v1'and native['demo']==build['candidate']
        and B.pin_demo(build['candidate']['path'])==build['candidate'],'Exact constructed native candidate required')
    for key in ('owned_process_closed','source_unchanged','runtime_unchanged','alias_removed','fps_limit_controls_restored','adapter_sources_unchanged'):
        B.io.require(native.get(key)is True,'Native restoration/input check failed: '+key)
    B.io.require(native['state']=='observations_collected'and native['process_exit_code']==0 and not native['failures'],
                 'Successful closed native observation required')
    B.io.require([s['requested_tick']for s in native['samples']]==a.ticks and native['exact_seek']is True,
                 'Complete predeclared native sample schedule required')
    qr,qualification=B.io.document(build['qualification']['path']);B.io.require(qr==build['qualification'],'Qualification changed')
    qpr,qplan=B.io.document(qualification['plan']['path']);B.io.require(qpr==qualification['plan'],'Qualification plan changed')
    base,_,_,_,refs=metadata(qplan);selected={row['actor']['pawn']for row in build['actors']}
    actor_states={};source_refs=[];wanted=set(a.ticks)
    for entry in signals['actors']:
        ref,source=B.io.document(entry['signals']['path']);B.io.require(ref==entry['signals'],'Original actor signals changed')
        B.io.require(source['actor']==entry['actor'],'Original actor generation differs');source_refs.append(ref)
        ticks=sorted(wanted|{row['tick']for row in source['changes']})
        actor_states[entry['actor']['pawn']]={row['tick']:row for row in expand_signals(source['changes'],ticks)if row['tick']in wanted}
    B.io.require(B.pin_demo(signals['source']['path'])==signals['source'],'Original demo changed')
    queries=[];pending=[];items=set();cid=B.class_id(Path(build['candidate']['path']).read_bytes(),'CCSPlayerPawn')
    for sample in native['samples']:
        tick=sample['requested_tick']
        B.io.require(sample['actual_paused_console_label']==tick and sample['console_label_stable']and
            not sample['errors']and not sample['scene_errors'],'Clean exact native paused label required')
        B.io.require(all(sample[key]['normalized_tick_readonly_candidate']==tick for key in ('demo_player_before','demo_player_after')),
                     'Independent paused readhead differs')
        living={a.pawn}if actor_states[a.pawn][tick]['pawn']['m_lifeState']==0 else set()
        B.io.require({actor['index']for actor in sample['actors']}==living,'Complete original living roster required')
        for actor in sample['actors']:
            pawn=actor['index'];source=actor_states[pawn][tick];wire=actor['source_wire_handle']
            expected_actor=next(entry['actor']for entry in signals['actors']if entry['actor']['pawn']==pawn)
            B.io.require(wire==expected_actor['pawn_wire']and actor['health']==source['pawn']['m_iHealth']
                and actor['active_weapon_wire_handle']==source['handle'],'Original health/held-handle/generation differs')
            identity=actor['native_weapon_identity']['values']
            B.io.require(all(identity[k]==source['weapon'][k]for k in ('m_iItemDefinitionIndex','m_nSubclassID')),
                         'Original item/subclass differs')
            body=bytes.fromhex(actor['task_wire_state']['candidate_dynamic_data_hex']);B.io.require(body,'Nonempty native recipe required')
            queries.append(dict(tick=tick,entity_id=pawn,class_id=cid,serial=wire>>14,
                field_paths=[[9,35],[9,34],[9,33]]+[[9,33,i]for i in range(len(body))]))
            pending.append((tick,actor,body));items.add(identity['m_iItemDefinitionIndex'])
    tools=B.Toolset();query=a.out.with_suffix('.temporary-query.json')
    with query.open('x',encoding='utf8',newline='')as f:json.dump(dict(queries=queries),f)
    raw=subprocess.check_output([str(tools.tool('audit-entity-fields')),build['candidate']['path'],str(query)],timeout=120)
    B.io.require(len(raw)<4*1024**2,'Bounded complete native-resident audit required');resident=collections.defaultdict(dict)
    for row in json.loads(raw):resident[row['tick'],row['entity_id']][tuple(row['field_path'])]=row['value']
    catalog=item_models(sorted(items));models={row['item_def_index']:row for row in catalog['items']};checks=[]
    resources=B.ResourceIndexMap.current()
    for tick,actor,body in pending:
        pawn=actor['index'];fields=resident[tick,pawn];wire=actor['task_wire_state'];context=actor['task_serialization_context']
        version=int(fields[9,35][4:-1]);rebuilt=any(pawn==p and first<=tick<=last for p,first,last in build['scopes'])
        B.io.require(not rebuilt or version==base['target_version'],'Rebuilt target version differs')
        B.io.require(wire['two_pass_equal']and wire['version']==context['recipe_version']==version and
            fields[9,34]==f"U32({actor['graph_fields']['m_nSerializePoseRecipeAG2ActiveSlot']})"and
            fields[9,33]==f'U32({len(body)})'and bytes(int(fields[9,33,i][4:-1])for i in range(len(body)))==body,
            'Complete native-resident vector/version/slot differs')
        key=2 if version in (2,65538)else 65539 if version==65539 else None
        B.io.require(key is not None,'Unqualified native recipe version')
        expected=resources.context(key)
        B.io.require(context['two_pass_equal']and context['resource_index_bits']==expected['resource_index_bits']and
            context['resource_vector_candidate']['count']==expected['resource_count']and
            context['mask_index_bits']==expected['mask_index_bits']and context['mask_vector_candidate']['count']==expected['mask_count'],
            'Exact current native resource/mask dimensions differ')
        item=actor['native_weapon_identity']['values']['m_iItemDefinitionIndex']
        B.io.require(actor['weapon']['model_name']==models[item]['model'],'Native weapon model differs from current item data')
        B.io.require(actor['two_pass_equal']and all(pose['bone_count']==len(pose['records'])==len(pose['names'])and
            pose['bone_count']>0 and all(len(row)==8 and all(math.isfinite(v)for v in row)for row in pose['records'])
            for pose in (actor['pawn'],actor['weapon'])),'Complete finite paired physical bone poses required')
        cache=actor['task_pose_cache']
        primary=[pose for group in cache['groups']if group['cache_id']==0 for pose in group['poses']if pose.get('primary_skeleton')]
        B.io.require(cache['two_pass_equal']and cache['cache_zero_present']and len(primary)==1
            and primary[0]['bone_count']==75 and (not rebuilt or primary[0]['local_equals_reference']is False),
            'Rebuilt cache0must contain a paired animated75-bone primary pose')
        checks.append(dict(primary_cache_bones=primary[0]['bone_count'],primary_equals_reference=primary[0]['local_equals_reference'],tick=tick,pawn=pawn,source_health=actor['health'],active_wire=actor['active_weapon_wire_handle'],
            item=item,subclass=actor['native_weapon_identity']['values']['m_nSubclassID'],body_model=actor['pawn']['model_name'],
            body_bones=actor['pawn']['bone_count'],weapon_model=actor['weapon']['model_name'],version=version,
            resident_bytes=len(body),newly_rebuilt=rebuilt,source_and_resident_exact=True,paired_physical_poses=True))
    B.io.require(all(any(row['pawn']==pawn and row['newly_rebuilt']for row in checks)for pawn in selected&{a.pawn}),
                 'Each newly rebuilt pawn must have a native observation')
    tools.check_unchanged();B.io.require(all(B.io.pin(ref['path'])==ref for ref in [br,nr,sr,*refs,*source_refs])and
        B.pin_demo(build['candidate']['path'])==build['candidate'],'Native audit inputs changed')
    result=dict(schema='opening-history-native-source-audit.v2',producer=B.io.pin(__file__),construction=br,native=nr,
        original_signals=sr,candidate=build['candidate'],ticks=a.ticks,checks=checks,observations=len(checks),
        rebuilt_observations=sum(row['newly_rebuilt']for row in checks),item_catalog=catalog,temporary_query=B.io.pin(query),
        passed=True,frames_saved=0,conversion_qualified=False,promoted=False,
        scope='Selected exact paused-label source/health/item/model/resident bytes and finite paired physical poses. No original pose,continuous seam,grip alignment,first-person,Hud,renderer or full-converter qualification.')
    with a.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2);f.write('\n')
    print(B.io.pin(a.out));print('native observations',len(checks),'newly rebuilt',result['rebuilt_observations'])


if __name__=='__main__':main()
