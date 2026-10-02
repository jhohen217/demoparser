"""Pure current producer stream joins; task bytes are not graph parameters.

Imports are forwarded parser inputs, not proof of semantic acceptance or GPU
consumption. Exact source CSV matches preserve ambiguity and phase explicitly.
"""
import hashlib,json,struct,sys
from pathlib import Path
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
def load(p,n):
    import importlib.util
    s=importlib.util.spec_from_file_location(n,p);m=importlib.util.module_from_spec(s);sys.modules[n]=m;s.loader.exec_module(m);return m
base=load(HERE/'audit_exact_pose_seam_14188_v1.py','context_pose_base')
matcher=load(HERE.parents[2]/'tools/ag2_reenact_pilot/match_resident_pose_recipes.py','context_recipe_matcher')
require=base.require;ptr=base.ptr
CLIENT='9ddf30d68b8ef66607783d418c4f74a6004cf2104572e6c630625e52c1c1202d'
ABI='f28921e20e5d5abf4fe145709c123251bbeb3d9dee37d5ad8b0f1dd94849937a'
MAX_FILE=16*1024*1024
LOSS=['dropped_samples','queue_contention_drops','queue_full_drops','unresolved_entities','target_unresolved_entities','target_invalid_samples','invalid_samples','write_errors']
def rows(raw):
    require(type(raw) is bytes and len(raw)<=MAX_FILE and raw.endswith(b'\n'),'Missing complete bounded JSONL tail')
    r=[json.loads(line) for line in raw.splitlines()];require(all(type(x) is dict for x in r),'Nonobject stream row');return r
def u32(x):return type(x) is int and 0<=x<=0xffffffff
def clock_key(c):
    require(type(c.get('client_tick')) is int,'Missing native tick')
    return c['client_tick'],f"0x{struct.unpack('<I',struct.pack('<f',c['client_time']))[0]:08x}"
def marker_pair(pose,side,target):
    a,b=rows(pose),rows(side);require(len(a)>=1 and len(b)>=1,'Paired markers absent')
    p,s=a[0],b[0];h=f'0x{target:08x}'
    require(p.get('kind')==s.get('kind')=='capture_start' and type(p.get('capture_id')) is int and p['capture_id']>0 and p['capture_id']==s.get('capture_id'),'Paired marker ID differs')
    require(p.get('schema')=='bonehook.pose.v1' and s.get('schema')=='ag2.recipe_import_observation.v6','Paired marker schema differs')
    require(p.get('target_full_handle')==s.get('target_handle')==h and p.get('target_filter_mode')=='full_handle_exact' and p.get('target_scene_mapped_at_start') is True,'Paired marker target/scene differs')
    require(p.get('record_stride')=='tick' and p.get('bonehook_pose_writer')==p.get('legacy_spin_writer')=='off','Passive tick producer required')
    require(p.get('active_weapon_snapshot') is True and p.get('resident_ag2_requested') is True and p.get('resident_ag2_profile_supported') is True,'Current observer flags not admitted')
    require(s.get('profile_client_sha256')==CLIENT and s.get('abi_receipt_sha256')==ABI and s.get('max_records_per_capture')==64 and s.get('payload_cap_bytes_combined')==4096,'Current import profile/ABI/bound differs')
    return p['capture_id']
def match_bytes(dynamic,topology,slot,index,*,parser=False):
    # Current pinned producer passes resident.dynamic[4..] to parser. Headerless
    # matches deliberately cannot recover the header or prove reset semantics.
    if index is None:
        return {'status':'absent_original_AG2_namespace','candidate_serialized_demo_ticks':[],'header_compared':False,'semantic_acceptance_proven':False,'scope':'Pinned whole-demo original export contains movement rows and no AG2 payload/topology; no donor substitution or original recipe match possible.'}
    ticks=[]
    for (raw,top,s),ts in index.items():
        if (raw[4:] if parser else raw)==dynamic and top==topology and (slot is None or s==slot):ticks.extend(ts)
    ticks=sorted(set(ticks))
    return {'status':'unique' if len(ticks)==1 else 'ambiguous' if ticks else 'unmatched','candidate_serialized_demo_ticks':ticks,'header_compared':not parser,'semantic_acceptance_proven':False}
def target_actor(report,index):
    a=[x for x in report['after']['player_pawns'] if x['pawn']['index']==index];require(len(a)==1,'Target actor duplicated/missing');return a[0]
def audit(pose_raw,side_raw,start_pose,start_side,before,after,index,recipe_indexes):
    p,s=rows(pose_raw),rows(side_raw);actor=target_actor(before,index);end_actor=target_actor(after,index);h=actor['pawn']['handle'];cid=marker_pair(start_pose,start_side,h)
    require(end_actor['pawn']==actor['pawn'] and end_actor['presentation']['scene']==actor['presentation']['scene'],'Typed target identity/scene changed through step')
    require(all(x.get('capture_id')==cid for x in p+s),'Mixed stream capture IDs')
    require(pose_raw.startswith(start_pose) and side_raw.startswith(start_side),'Pre-step marker bytes changed')
    for r in (p,s):require(len([x for x in r if x.get('kind')=='capture_start'])==len([x for x in r if x.get('kind')=='capture_end'])==1 and r[-1].get('kind')=='capture_end','Missing/multiple/out-of-order footer')
    poses=p[1:-1];events=s[1:-1];a,b=p[0],p[-1];e=s[-1]
    require(1<=len(poses)<=2 and all(x.get('kind')=='pose' for x in poses),'One-step tick stream must have one or two poses')
    require(b.get('complete') is True and all(type(b.get(k)) is int and b[k]==len(poses) for k in ('queued_samples','written_samples','target_samples_queued')),'Pose footer incomplete/counts differ')
    require(b.get('target_full_handle')==f'0x{h:08x}' and b.get('target_scene_mapped_at_end') is True and b.get('resident_ag2_requested') is True,'Pose target/footer observer differs')
    require(all(type(b.get(k)) is int and b[k]==0 for k in LOSS),'Pose loss/invalid counter')
    require(e.get('observer_stream_sealed') is True and e.get('observer_complete') is True and e.get('pose_capture_complete') is True and type(e.get('dropped_events')) is int and e['dropped_events']==0 and type(e.get('budget_skipped_exact_target')) is int and e['budget_skipped_exact_target']==0,'Import footer incomplete/loss')
    require(type(e.get('budget_records')) is int and e['budget_records']==len(events)<=64,'Import record count differs')
    keys={clock_key(c) for c in before['raw_clock_bracket']+after['raw_clock_bracket']};require(len(keys)==2,'One ordinary step must expose two distinct native cursors')
    active={clock_key(before['raw_clock_bracket'][0]):actor['active_weapon']['handle'],clock_key(after['raw_clock_bracket'][0]):end_actor['active_weapon']['handle']}
    typed_active={clock_key(before['raw_clock_bracket'][0]):actor['active_weapon'],clock_key(after['raw_clock_bracket'][0]):end_actor['active_weapon']}
    observations=[];stable=0
    for r in poses:
        require(not matcher.pose_errors(r,h),'Invalid exact-target finite pose')
        require(r.get('stage')==base.STAGE and r.get('identity_metadata_status')=='stable_before_after' and ptr(r.get('entity_ptr'))==ptr(actor['pawn']['entity']) and ptr(r.get('scene'))==ptr(actor['presentation']['scene']),'Callback target/scene/stage differs')
        key=(r['server_tick'],r.get('demo_time_f32_bits'));require(key in keys,'Pose clock outside exact step bracket')
        w=r.get('active_weapon',{});require(w.get('status')=='resolved' and type(w.get('handle')) is int and w['handle']==active[key] and w.get('handle_hex')==f"0x{w['handle']:08x}" and type(w.get('class_name')) is str and bool(w['class_name']),'Same-callback active weapon differs from typed owner/weapon phase')
        designer=typed_active[key].get('class_name')
        if designer is not None:require(type(designer) is str and designer==w['class_name'],'Callback designer class differs from typed identity')
        resident=r.get('resident_ag2',{});entry={'native_tick':r['server_tick'],'frame':r['frame_id'],'active_weapon':w,'designer_class_join_measured':designer is not None,'resident_status':resident.get('status'),'matches':{}}
        if resident.get('status')=='stable_resident_bracket':
            raw,top,slot=matcher.recipe_key(resident);require(ptr(resident['pawn'])==ptr(actor['pawn']['entity']),'Resident pawn differs');stable+=1
            for label,ix in recipe_indexes.items():entry['matches'][label]=match_bytes(raw,top,slot,ix)
        else:require(resident.get('status')=='unknown' and resident.get('evaluated_recipe_proven') is False,'Malformed resident unknown');entry['unknown']=resident
        observations.append(entry)
    require(b.get('resident_ag2_stable_samples')==stable and b.get('resident_ag2_unknown_samples')==len(poses)-stable and b.get('resident_ag2_complete') is (stable==len(poses)),'Resident footer counts differ')
    forwarded=[];consumers=[]
    for ordinal,r in enumerate(events):
        require(r.get('schema')=='ag2.recipe_import_observation.v6' and r.get('target_handle')==f'0x{h:08x}' and ptr(r.get('pawn'))==ptr(actor['pawn']['entity']) and ptr(r.get('scene'))==ptr(actor['presentation']['scene']),'Import target identity differs')
        require(r.get('consumer_return_observed') is True and type(r.get('consumer_return_al')) is int and 0<=r['consumer_return_al']<=255,'Original consumer return missing')
        for c in (r.get('clock_before'),r.get('clock_after')):require(type(c) is dict and (c.get('server_tick'),c.get('time_bits')) in keys and type(c.get('frame')) is int,'Import clock outside exact step bracket')
        require(r['clock_before']==r['clock_after'],'Consumer call crossed native frame/cursor')
        require(any(ptr(r.get('model'))==ptr(x.get('model')) and r.get('bone_count')==x.get('bone_count') for x in poses),'Consumer model/bone rig differs from pose callbacks')
        for resident in (x.get('resident_ag2',{}) for x in poses):
            if resident.get('status')=='stable_resident_bracket':require(ptr(r.get('body'))==ptr(resident['body']) and ptr(r.get('controller'))==ptr(resident['controller']),'Consumer body/controller differs from bracketed pose resident')
        consumers.append({'ordinal':ordinal,'scope_id':r.get('scope_id'),'evaluation_scope_id':r.get('evaluation_scope_id'),'evaluation_scope_relation':r.get('evaluation_scope_relation'),'clock_before':r['clock_before'],'clock_after':r['clock_after'],'consumer_return_al':r['consumer_return_al'],'status':r.get('status'),'wrapper_calls':len(r['wrapper_calls']),'parser_calls':len(r['parser_calls']),'resident_matches_parser_input_before':r.get('resident_matches_parser_input_before'),'resident_matches_parser_input_after':r.get('resident_matches_parser_input_after'),'same_callback_active_weapon_join':False})
        require(type(r.get('wrapper_calls')) is list and type(r.get('parser_calls')) is list and len(r['wrapper_calls'])<=4 and len(r['parser_calls'])<=4,'Import nested arrays outside bound')
        for j,call in enumerate(r['parser_calls']):
            payload=call.get('payload');entry={'event':ordinal,'parser':j,'status':r.get('status'),'completion_return_observed':call.get('completion_return_observed'),'matches_resident_active_input':call.get('matches_resident_active_input'),'matches':{}}
            if payload is not None:
                dyn=matcher.hex_bytes(payload.get('dynamic_before_hex'),1,4096,'parser dynamic');top=matcher.hex_bytes(payload.get('topology_before_hex'),1,4096,'parser topology')
                require(len(dyn)==call.get('dynamic_len_i32') and len(top)==call.get('topology_len_i32') and len(dyn)+len(top)<=4096,'Parser payload lengths differ')
                require(call.get('matches_resident_active_input') is True and call.get('completion_return_observed') is True and call.get('semantic_acceptance')=='unknown_after_parser_return','Forwarded payload scope differs')
                for label,ix in recipe_indexes.items():entry['matches'][label]=match_bytes(dyn,top,r.get('resident_active_slot_before'),ix,parser=True)
            forwarded.append(entry)
    return {'capture_id':cid,'target_full_handle':h,'pose_samples':len(poses),'import_events':len(events),'consumer_observations':consumers,'forwarded_payloads':forwarded,'resident_observations':observations,'samecallback_active_fullhandle_verified':True,'original_return_observed':bool(events),'parser_forwarding_measured':any(x['matches'] for x in forwarded),'semantic_acceptance':'unknown','semantic_acceptance_proven':False,'GPU_visibility':'unproven','limits':['No current SnapWeapon task serializer semantics; exact task-byte matching only.','Resident and parser observations have distinct callbacks; no invented clock shift.','Import events lack active-weapon fields, and pose rows lack evaluation scope IDs; no same-call active/import association.','No scene attachment/hand-versus-holster or body object classification from these streams.']}
