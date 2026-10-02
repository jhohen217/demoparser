"""Current named-rig measurements and observed local binding reference.

No world-axis envelope, nearest anchor, hidden-object or GPU predicate. The
reference covers only the actually measured geometry/subclass and active state.
"""
import importlib.util,sys,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('attachment_metric_frozen_v2',HERE/'audit_named_weapon_attachment_14188_v2.py');old=importlib.util.module_from_spec(s);sys.modules[s.name]=old;s.loader.exec_module(old)
require=old.require;sha=old.sha;matrix=old.matrix;delta=old.delta;relative=old.relative
script=old.script;parse_named_reply=old.parse_named_reply;named_bone=old.named_bone;NAMES=old.NAMES
def models(path=HERE/'attachment-model-orders-14188-v4.json'):
    require(sha(old.__file__)=='D344B71E7249FCE7D7B9B4A5B83E82C508D4112FCFD22DCF8BF193F2702E9225','Frozen metric V2 changed')
    return old.models(path)
def audit_group(body_before,body_after,body_model,weapons,named_before,named_after,manifest):
    r=old.audit_group(body_before,body_after,body_model,weapons,named_before,named_after,manifest)
    r['body_model']=body_model
    body=next(m for m in manifest if m['model']==body_model);r['body_bone_order_sha256']=body['bone_order_sha256']
    wpn=old.named_bone(body_after['row'],body_model,'wpn',manifest)
    api=old.attachment_matrix(named_after['attachments']['weapon'])
    for row in r['weapons']:
        if 'root_world_3x4' not in row:continue
        model=next(m for m in manifest if m['model']==row['model'])
        row['weapon_bone_order_sha256']=model['bone_order_sha256']
        row['relative_to_recorded_body_wpn_after']=relative(wpn,row['root_world_3x4'])
        row['relative_to_named_weapon_API_after']=relative(api,row['root_world_3x4'])
        row['local_anchor_bracket_delta']=delta(row['relative_to_recorded_body_wpn'],row['relative_to_recorded_body_wpn_after'])
    return r
def geometry(group,row):
    require('relative_to_recorded_body_wpn_after' in row,'Exact named-root bracket not measured')
    return {'body_model':group['body_model'],'body_bone_order_sha256':group['body_bone_order_sha256'],
            'weapon_model':row['model'],'weapon_bone_order_sha256':row['weapon_bone_order_sha256'],
            'native_rtti':row['identity']['rtti']['name'],'subclass_id':row['econ_identity']['subclass_id']}
def calibrate(groups):
    """Three ordinary ticks, two held brackets each; no user supplied tolerance."""
    require(type(groups) is list and len(groups)>=6,'At least three ticks/two held repeats required')
    buckets={}
    for group in groups:
        require(type(group['public_tick']) is int and type(group['repeat']) is int and group['repeat'] in (0,1),'Bad control cursor/repeat')
        active=[w for w in group['weapons'] if w['active']];require(len(active)==1,'Control active root missing/duplicated')
        row=active[0];key=json.dumps(geometry(group,row),sort_keys=True);buckets.setdefault(key,[]).append((group,row))
    out=[]
    for key,rows in buckets.items():
        pairs=[(g['public_tick'],g['repeat']) for g,w in rows];ticks=sorted(set(t for t,r in pairs))
        require(len(pairs)==len(set(pairs)) and len(ticks)>=3 and ticks==list(range(ticks[0],ticks[-1]+1)) and all((t,r) in pairs for t in ticks for r in (0,1)),'Control must contain unique two-repeat contiguous ticks')
        values=[matrix(w[k]) for g,w in rows for k in ('relative_to_recorded_body_wpn','relative_to_recorded_body_wpn_after')];center=values[0]
        scatter=[delta(center,m) for m in values];brackets=[delta(w['relative_to_recorded_body_wpn'],w['relative_to_recorded_body_wpn_after']) for g,w in rows]
        observed={k:max(x[k] for x in scatter) for k in scatter[0]};noise={k:max(x[k] for x in brackets) for k in brackets[0]}
        out.append({'geometry':json.loads(key),'reference_local_root_3x4':center,'observed_scatter':observed,'observed_held_anchor_bracket':noise,
                    'limits':{k:observed[k]+noise[k] for k in observed},'public_ticks':ticks,'pairs':pairs,
                    'observed_native_item_definition_indices':sorted(set(w['econ_identity']['item_definition_index'] for g,w in rows)),
                    'criterion':'Measured local root dispersion plus measured held anchor bracket, with no historical or user epsilon.',
                    'scope':'Conditional current same model/rig/subclass; no universal animation, hidden mesh or GPU conclusion.'})
    return {'schema':'named-root-local-calibration.14188.v1','references':out,'GPU_visibility':'unproven'}
def assess(calibration,group):
    require(calibration.get('schema')=='named-root-local-calibration.14188.v1','Wrong calibration')
    require(len({x['full_handle'] for x in group['weapons']})==len(group['weapons']),'Duplicate owned root handle')
    result=[]
    for row in group['weapons']:
        entry={'full_handle':row['full_handle'],'active':row['active'],'native_item_definition_index':row['econ_identity']['item_definition_index']}
        if 'relative_to_recorded_body_wpn_after' not in row:
            entry.update(measured=False,reason='No exact named rig/root callback');result.append(entry);continue
        refs=[x for x in calibration['references'] if x['geometry']==geometry(group,row)]
        require(len(refs)<=1,'Ambiguous geometry reference')
        if not refs:entry.update(measured=False,reason='No current active control for this exact geometry/subclass');result.append(entry);continue
        ref=refs[0];distances=[delta(ref['reference_local_root_3x4'],row[k]) for k in ('relative_to_recorded_body_wpn','relative_to_recorded_body_wpn_after')]
        inside=all(d[k]<=ref['limits'][k] for d in distances for k in ref['limits'])
        entry.update(measured=True,inside_observed_active_binding=inside,local_residuals=distances,limits=ref['limits'],
                     relation='Active root within observed reference' if row['active'] and inside else 'Active root outside observed reference' if row['active'] else 'Inactive root also occupies observed active reference' if inside else 'Inactive root outside observed active reference; specific holster unclassified')
        result.append(entry)
    active=[x for x in result if x['active']];require(len(active)==1,'Missing/duplicate selected active')
    return {'schema':'named-root-local-comparison.14188.v1','weapons':result,'all_owned_roots_have_current_control':all(x['measured'] for x in result),
            'active_within_observed_reference':active[0].get('inside_observed_active_binding') if active[0]['measured'] else None,
            'inactive_also_in_observed_active_reference':[x['full_handle'] for x in result if not x['active'] and x.get('inside_observed_active_binding') is True],
            'physical_draw_acceptance':False,'GPU_visibility':'unproven','scope':'Local physical pose comparison; mesh existence/visibility and animation-context correctness are separate.'}
