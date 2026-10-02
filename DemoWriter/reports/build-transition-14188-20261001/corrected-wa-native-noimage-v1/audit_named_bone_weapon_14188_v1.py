"""Diagnostic named bone/root matrices. No HLAE API or attachment convention."""
import importlib.util,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('bone_only_attachment_metric',HERE/'audit_named_weapon_attachment_14188_v3.py')
metric=importlib.util.module_from_spec(s);sys.modules[s.name]=metric;s.loader.exec_module(metric)
require=metric.require
BODY_BONES=('root_motion','wpn','jiggle_primary')

def audit_group(body_before,body_after,body_model,weapons,active_handle,manifest):
    a,b=body_before['row'],body_after['row']
    for key in ('entity_handle','scene','model','bone_order_sha256','bone_count','server_tick','demo_time_f32_bits'):
        require(a[key]==b[key],'Body named-bone bracket changed '+key)
    require(body_before['all_bones_valid'] and body_after['all_bones_valid'],'Incomplete body matrices')
    require(type(weapons) is list and 1<=len(weapons)<=16,'Weapon matrices bounded1..16')
    handles=[w['pose']['row']['entity_handle'] for w in weapons]
    require(len(set(handles))==len(handles) and handles.count(active_handle)==1,'Missing/duplicate active or owned full handle')
    before={name:metric.named_bone(a,body_model,name,manifest) for name in BODY_BONES}
    after={name:metric.named_bone(b,body_model,name,manifest) for name in BODY_BONES}
    rows=[]
    for weapon in weapons:
        observed=weapon['pose'];pose=observed['row'];identity=weapon['identity']
        require(observed['all_bones_valid'],'Incomplete weapon matrices')
        require(pose['entity_handle']==identity['handle'],'Weapon callback and inventory full handle differ')
        require(pose['server_tick']==a['server_tick'] and pose['demo_time_f32_bits']==a['demo_time_f32_bits'],
            'Weapon callback clock differs from body group')
        root=metric.named_bone(pose,weapon['model'],'weapon',manifest)
        rows.append({'full_handle':pose['entity_handle'],'active':pose['entity_handle']==active_handle,
            'identity':identity,'econ_identity':weapon['econ_identity'],'model':weapon['model'],
            'bone_order_sha256':pose['bone_order_sha256'],'named_root':'weapon','root_world_3x4':root,
            'relative_to_named_body_bone_before':{name:metric.relative(anchor,root) for name,anchor in before.items()},
            'relative_to_named_body_bone_after':{name:metric.relative(anchor,root) for name,anchor in after.items()},
            'world_distance_to_named_body_bone':{name:metric.delta(anchor,root) for name,anchor in after.items()},
            'callback_frame':pose['frame_id'],'original_strict_admission':observed.get('original_strict_admission'),
            'classification':'numeric named-bone relation only; no hand/holster correctness claim'})
    return {'schema':'named-bone-weapon-matrices.14188.v1','body_model':body_model,
        'body_bone_order_sha256':a['bone_order_sha256'],'named_body_bones':list(BODY_BONES),
        'named_body_bone_world_before':before,'named_body_bone_world_after':after,
        'body_bracket_deltas':{name:metric.delta(before[name],after[name]) for name in BODY_BONES},
        'weapons':rows,'callback_native_tick':a['server_tick'],'callback_time_f32_bits':a['demo_time_f32_bits'],
        'callback_frames':[a['frame_id'],*[w['pose']['row']['frame_id'] for w in weapons],b['frame_id']],
        'original_strict_admission_per_capture':[body_before.get('original_strict_admission'),
            *[w['pose'].get('original_strict_admission') for w in weapons],body_after.get('original_strict_admission')],
        'HLAE_API_called':False,'same_callback_frame':False,'closest_anchor_classifier':False,
        'attachment_transform_inferred':False,'physical_attachment_acceptance':False,
        'continuity_acceptance':False,'GPU_visibility':'unproven',
        'scope':'Exact model bone orders and native post-original matrices; no named attachment API or native holster control.'}
