"""Diagnostic measurement of the exact named weapon root when other weapon bones are invalid.

The original all-bones status/mask is retained. Body anchors remain all-bones
strict. Only a unique, finite, valid `weapon` bone from the exact pinned model
order may be measured; this is not a whole-rig or presentation qualification.
"""
import importlib.util, sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('root_only_weapon_metric_base',HERE/'audit_named_weapon_attachment_14188_v3.py')
metric=importlib.util.module_from_spec(spec);sys.modules[spec.name]=metric;spec.loader.exec_module(metric)
require=metric.require
models=metric.models
BODY_BONES=('root_motion','wpn','jiggle_primary')

def _valid_words(mask,count):
    require(type(mask) is list and len(mask)==(count+31)//32,'Weapon validity mask length differs')
    require(all(type(x) is int and not isinstance(x,bool) and 0<=x<=0xffffffff for x in mask),'Weapon validity mask malformed')
    return mask

def qualify_capture(measured, source_row, manifest):
    require(type(measured) is dict and type(source_row) is dict,'Typed capture/source row required')
    if measured.get('all_bones_valid') is True:
        return {'qualified':False,'all_bones_valid_original':True,'scope':'all bones valid; root-only exception not used'}
    require('pawn' not in source_row,'Root-only mask exception is weapon-capture-only')
    presentation=source_row.get('presentation',{})
    model_name=presentation.get('scene_model_name')
    require(type(model_name) is str and model_name.startswith('weapons/models/'),'Exact weapon model is required')
    rows=[x for x in manifest if x.get('model')==model_name]
    require(len(rows)==1,'Weapon model absent or ambiguous in pinned model-order manifest')
    model=rows[0];pose=measured.get('row')
    require(type(pose) is dict and pose.get('bone_order_sha256')==model.get('bone_order_sha256') and
            pose.get('bone_count')==len(model.get('names',[])),'Capture model bone order/count differs from pinned manifest')
    names=model['names'];require(names.count('weapon')==1,'Named weapon root is absent or ambiguous')
    masks=_valid_words(pose.get('valid_mask'),pose['bone_count']);index=names.index('weapon')
    require(masks[index//32] & (1 << (index%32)),'Required named weapon root is invalid')
    root=metric.named_bone(pose,model_name,'weapon',manifest)
    missing=[i for i in range(pose['bone_count']) if not (masks[i//32]&(1<<(i%32)))]
    measured['root_only_capture_observation']={
        'qualified':True,'all_bones_valid_original':False,'valid_mask_words_u32':list(masks),
        'bone_count':pose['bone_count'],'bone_order_sha256':pose['bone_order_sha256'],
        'required_named_root':'weapon','required_named_root_index':index,
        'invalid_bone_indices':missing,'invalid_bone_names':[names[i] for i in missing],
        'root_world_3x4':root,
        'scope':'Only the named weapon root was qualified; other invalid bones remain invalid and retained.'}
    return measured['root_only_capture_observation']

def audit_group(body_before,body_after,body_model,weapons,active_handle,manifest):
    a,b=body_before['row'],body_after['row']
    for key in ('entity_handle','scene','model','bone_order_sha256','bone_count','server_tick','demo_time_f32_bits'):
        require(a[key]==b[key],'Body named-bone bracket changed '+key)
    require(body_before['all_bones_valid'] is True and body_after['all_bones_valid'] is True,'Body matrices remain all-bones strict')
    require(type(weapons) is list and 1<=len(weapons)<=16,'Weapon matrices bounded1..16')
    handles=[w['pose']['row']['entity_handle'] for w in weapons]
    require(len(set(handles))==len(handles) and handles.count(active_handle)==1,'Missing/duplicate active or owned full handle')
    before={name:metric.named_bone(a,body_model,name,manifest) for name in BODY_BONES}
    after={name:metric.named_bone(b,body_model,name,manifest) for name in BODY_BONES}
    rows=[]
    for weapon in weapons:
        observed=weapon['pose'];pose=observed['row'];identity=weapon['identity']
        require(observed.get('all_bones_valid') is True or observed.get('root_only_capture_observation',{}).get('qualified') is True,
                'Weapon has neither a complete pose nor qualified root-only observation')
        require(pose['entity_handle']==identity['handle'],'Weapon callback and inventory full handle differ')
        require(pose['server_tick']==a['server_tick'] and pose['demo_time_f32_bits']==a['demo_time_f32_bits'],
                'Weapon callback clock differs from body group')
        root=metric.named_bone(pose,weapon['model'],'weapon',manifest)
        order=next(m for m in manifest if m['model']==weapon['model'])
        mask=_valid_words(pose.get('valid_mask'),pose['bone_count'])
        root_index=order['names'].index('weapon')
        require(mask[root_index//32]&(1<<(root_index%32)),'Named weapon root validity bit is clear')
        obs=observed.get('root_only_capture_observation',{})
        rows.append({'full_handle':pose['entity_handle'],'active':pose['entity_handle']==active_handle,
            'identity':identity,'econ_identity':weapon['econ_identity'],'model':weapon['model'],
            'bone_order_sha256':pose['bone_order_sha256'],'named_root':'weapon','root_world_3x4':root,
            'relative_to_named_body_bone_before':{name:metric.relative(anchor,root) for name,anchor in before.items()},
            'relative_to_named_body_bone_after':{name:metric.relative(anchor,root) for name,anchor in after.items()},
            'world_distance_to_named_body_bone':{name:metric.delta(anchor,root) for name,anchor in after.items()},
            'callback_frame':pose['frame_id'],'original_strict_admission':observed.get('original_strict_admission'),
            'all_bones_valid_original':observed.get('all_bones_valid') is True,
            'valid_mask_words_u32':list(mask),'bone_count':pose['bone_count'],
            'invalid_bone_indices':obs.get('invalid_bone_indices',[]),'invalid_bone_names':obs.get('invalid_bone_names',[]),
            'classification':'numeric named weapon-root relation only; incomplete weapon skeleton retained; no hand/holster correctness claim'})
    return {'schema':'named-bone-weapon-root-only-matrices.14188.v1','body_model':body_model,
        'body_bone_order_sha256':a['bone_order_sha256'],'named_body_bones':list(BODY_BONES),
        'named_body_bone_world_before':before,'named_body_bone_world_after':after,
        'body_bracket_deltas':{name:metric.delta(before[name],after[name]) for name in BODY_BONES},
        'weapons':rows,'callback_native_tick':a['server_tick'],'callback_time_f32_bits':a['demo_time_f32_bits'],
        'callback_frames':[a['frame_id'],*[w['pose']['row']['frame_id'] for w in weapons],b['frame_id']],
        'original_strict_admission_per_capture':[body_before.get('original_strict_admission'),
            *[w['pose'].get('original_strict_admission') for w in weapons],body_after.get('original_strict_admission')],
        'whole_weapon_skeleton_qualified':False,'HLAE_API_called':False,'same_callback_frame':False,
        'closest_anchor_classifier':False,'attachment_transform_inferred':False,
        'physical_attachment_acceptance':False,'continuity_acceptance':False,'GPU_visibility':'unproven',
        'scope':'Exact body anchors and finite named weapon-root matrices only; invalid non-root weapon bones remain visible in the result.'}
