"""Pure current-build HUD/model/body prerequisite audit; no native or GPU claim."""
import hashlib,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
ASSETS=HERE/'current14188-presentation-assets-v2.json';ASSETS_SHA='C71C812223C6D666EE50CA2D7990E0545C0DD99EEC0265A37217BB8EA8E500FC'
ROSTER=[95,143,152,177,211,213,298,302,326,381]
def require(ok,msg):
    if not ok:raise ValueError(msg)
def assets():
    require(hashlib.sha256(ASSETS.read_bytes()).hexdigest().upper()==ASSETS_SHA,'Current presentation asset proof changed')
    return json.loads(ASSETS.read_text())
def verify_asset_inputs():
    a=assets();rows=[a[k] for k in ('client','vpk','vrf_cli','items_game','extraction_receipt')]
    rows += [a['previous_catalog'],a['balkan_extraction']]
    extra=json.loads(Path(a['balkan_extraction']['path']).read_text())
    rows += [r[k] for r in extra['commands'] for k in ('stdout','stderr')]
    rows += [x['compiled_DATA'] for x in a['body_models'].values()]
    rows += [x['compiled_DATA'] for x in a['knife_variants'].values()]
    rows += [a['m4s_exact_identity_branch']['compiled_DATA']]
    for row in rows:
        require(hashlib.sha256(Path(row['path']).read_bytes()).hexdigest().upper()==row['sha256'],'Presentation proof input changed: '+row['path'])
    return {row['path']:row['sha256'] for row in rows}
def same_class(active,expected,client_base):
    import re
    hit=re.fullmatch(r'\.\?AVC_(\w+)@@',active.get('rtti',''));actual='C'+hit[1] if hit else None
    source=expected.get('weapon_class');proof=assets()['m4s_exact_identity_branch']
    if actual==source:return {'equal':True,'source_class':source,'runtime_class':actual,'join':'exact class name'}
    rt=active.get('identity',{}).get('rtti',{});econ=active.get('econ_identity',{});presentation=active.get('presentation',{})
    fields={'source_class':source==proof['source_serialized_class'],'source_subclass':str(expected.get('subclass_id'))==str(proof['source_subclass']),'source_item_explicit_or_absent':expected.get('item_def_index') in (None,'',60,'60'),'native_rtti':active.get('rtti')==rt.get('name')==proof['native_rtti'],'primary_offset':rt.get('object_suboffset')==0,'native_subclass':econ.get('subclass_id')==proof['source_subclass'],'native_item':econ.get('item_definition_index')==60,'actual_model':presentation.get('scene_model_name')==proof['model_player']}
    try:fields['native_current_vtable']=int(rt['vtable'],0)==client_base+int(proof['primary_vtable_rva'],0);fields['native_current_COL']=int(rt.get('col',rt.get('locator')),0)==client_base+int(proof['COL_rva'],0)
    except (KeyError,TypeError,ValueError):fields['native_current_vtable']=False;fields['native_current_COL']=False
    return {'equal':all(fields.values()),'source_class':source,'runtime_class':actual,'join':'exact current M4S variant evidence branch only','fields':fields}
def audit(readback):
    require(readback.get('comparison',{}).get('verified') is True,'Stable typed census required')
    # V19: pawns the SOURCE says are dead at this tick are verified separately (native inactive) by the caller, which
    # records them in _v19_expected_dead; every other pawn is audited exactly as before.
    roster=[i for i in ROSTER if i not in set(readback.get('_v19_expected_dead',[]))]
    require(len(roster)>=1,'No alive actor left to audit')
    a=assets();pawns={r['pawn']['index']:r for r in readback['after']['player_pawns'] if r['pawn']['index'] in roster}
    require(set(pawns)==set(roster),'All10 body rows required')
    summaries={r['source_pawn']:r for r in readback['actor_summaries'] if r['source_pawn'] in roster};require(set(summaries)==set(roster),'All10 active summaries required')
    selected=readback.get('target',{}).get('pawn_full_handle')
    selected_indices=[i for i in roster if pawns[i]['pawn']['handle']==selected]
    require(type(selected) is int and len(selected_indices)==1,'Exact selected target identity required for HUD scope')
    selected_index=selected_indices[0]
    observed={r['source_pawn']:r for r in readback.get('render_object_observations',[])}
    hud_rows=[];body_rows=[];inactive=[]
    for i in roster:
        s=summaries[i];require(s.get('qualified') is True,'Unqualified active actor: '+str(i));s=s['summary'];w=s['active'];ident=w['identity'];econ=w['econ_identity'];wp=w['presentation'];proxies=s.get('HUD_weapon_proxies_for_exact_active',[])
        checks={'active_scene_owner':wp.get('scene_owner')==ident['entity'],'active_econ_typed':type(econ.get('subclass_id')) is int and type(econ.get('item_definition_index')) is int}
        if i==selected_index:checks['selected_one_exact_active_HUD_proxy']=len(proxies)==1
        if econ.get('item_definition_index') in (516,519):checks['active_knife_shipped_model']=wp.get('scene_model_name')==a['knife_variants'][str(econ['item_definition_index'])]['model_player']
        for j,h in enumerate(proxies):
            hp=h.get('presentation') or {};hi=h.get('hud') or {};he=h.get('owner_econ_identity') or {};owner=hp.get('owner') or {}
            fields={'exact_active_owner_handle':owner.get('handle')==ident['handle'],'exact_active_owner_entity':owner.get('entity')==ident['entity'],'owner_valid':owner.get('valid') is True,'proxy_identity_valid':hi.get('valid') is True and type(hi.get('handle')) is int and hi.get('entity')!=ident['entity'],'proxy_scene_owner':bool(hi.get('entity')) and hp.get('scene_owner')==hi.get('entity'),'model_nonempty':bool(hp.get('scene_model_name')),'model_equals_active':hp.get('scene_model_name')==wp.get('scene_model_name'),'owner_subclass_equals_active':he.get('subclass_id')==econ.get('subclass_id'),'owner_item_equals_active':he.get('item_definition_index')==econ.get('item_definition_index')}
            if econ.get('item_definition_index') in (516,519):fields['knife_shipped_model']=hp.get('scene_model_name')==wp.get('scene_model_name')==a['knife_variants'][str(econ['item_definition_index'])]['model_player']
            checks.update({str(j)+':'+k:v for k,v in fields.items()})
        hud_rows.append({'source_pawn':i,'active_full_handle':ident['handle'],'selected_target':i==selected_index,'proxy_count':len(proxies),'HUD_observed':bool(proxies),'missing_nonselected_proxy_is_failure':False,'checks':checks,'pass':all(checks.values())})
        bp=pawns[i]['presentation'];model=bp.get('scene_model_name');mask=bp.get('mesh_group_mask');entry=a['body_models'].get(model)
        mesh={'qualified_model':entry is not None,'thirdperson_group_selected':entry is not None and type(mask) is int and bool(mask&entry['thirdperson_group_bits'])}
        raw=observed.get(i);flags=[]
        if raw and raw.get('qualified') is True:
            r=raw['observation'];identity_exact=r.get('identity',{}).get('handle')==pawns[i]['pawn']['handle'] and r.get('identity',{}).get('entity')==pawns[i]['pawn']['entity'];structure=r.get('structure_equal') is True and identity_exact
            for name in ['before','after']:
                sample=r[name];objects=sample.get('objects',[])
                flags.append({'pass':sample.get('owner')==int(pawns[i]['pawn']['entity'],0) and sample.get('scene')==int(bp['scene'],0) and sample.get('mesh_group_mask')==mask and sample.get('combined_nonzero') is True and sample.get('scene_dormant_u8')==0 and sample.get('object_count',0)>0 and sample.get('list_truncated') is False and len(objects)==sample['object_count'] and any(o.get('combined_visibility_bit1') is True for o in objects),'sample':name,'plus58':sample.get('plus58_u8'),'plusa8':sample.get('plusa8_u8'),'count':sample.get('object_count'),'object_bit1':[o.get('combined_visibility_bit1') for o in objects],'body_object_identified':False,'all_subobjects_visible_required':False})
            cpu=structure and all(x['pass'] for x in flags)
        else:structure=None;cpu=False
        body_rows.append({'source_pawn':i,'model':model,'mesh_mask':mask,'mesh':mesh,'object_structure_equal':structure,'object_flags':flags,'CPU_body_prerequisites_pass':all(mesh.values()) and cpu,'render_observation_missing_or_failed':not raw or raw.get('qualified') is not True})
        for n in s['inactive_same_owner']:
            np=n['presentation'];inactive.append({'source_pawn':i,'weapon_full_handle':n['identity']['handle'],'model':np.get('scene_model_name'),'scene_parent':np.get('scene_parent'),'parent_handle':np.get('scene_parent_handle'),'hierarchy_token':np.get('m_hierarchyAttachName'),'attachment_or_bone_raw':np.get('m_nParentAttachmentOrBone'),'same_parent_and_token_as_active':bool(np.get('scene_parent') and np.get('scene_parent')==wp.get('scene_parent') and np.get('m_hierarchyAttachName') not in (None,0) and np.get('m_hierarchyAttachName')==wp.get('m_hierarchyAttachName')),'classification':'Structural observation only; owned holsters are legitimate. Attachment index encoding and actual hand pose are not established here.'})
    return {'schema':'native-presentation-prerequisites.14188.v2','selected_source_pawn':selected_index,'HUD_model_and_owner_consistency_pass':all(r['pass'] for r in hud_rows),'all10_CPU_body_prerequisites_pass':all(r['CPU_body_prerequisites_pass'] for r in body_rows),'HUD':hud_rows,'bodies':body_rows,'inactive_attachments':inactive,'multiple_physical_held_weapons_measured':False,'actual_body_sceneobject_identified':False,'GPU_visibility':'unproven','acceptance':False,'limits':['HUD singleton is required only for the exact selected actor; missing nonselected proxies remain unmeasured. Available proxies receive exact identity/model/econ checks.','Named thirdperson group, component conjunction and at least one listed objectbit1 are necessary candidate-list prerequisites, not sufficient proof of an identified body object or draw submission. Hidden subobjects are allowed.','Missing optional object observations fail prerequisite qualification without inventing a render result.','Nonactive parent links do not distinguish hand and holster; no closest-point correctness or arbitrary attachment index mapping.']}
