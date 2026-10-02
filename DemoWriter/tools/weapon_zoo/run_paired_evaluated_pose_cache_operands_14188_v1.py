"""Prepare/execute paired no-image evaluated-cache operand diagnostics.

The runner reuses the maintained owned passive CS2 lifecycle and fresh World8
bindings. Each case gets its own helper/session and exact paused public-tick
bracket. The frozen five-weapon cache reader is attempted first; if any weapon
root is unavailable, a separate strict two-pass 94-bone body-only read is
retained, clearly unqualified for weapons. Neither result is acceptance.
"""
from __future__ import annotations
import argparse, hashlib, importlib.util, json, os, subprocess, sys, time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
HERE=Path(__file__).resolve().parent
SCRATCH=ROOT/'.scratch'
REPORTS=ROOT/'reports/build-transition-14188-20261001'
LIFECYCLE=HERE/'run_controller_words_diagnostic_14188_v3.py'
FULL_READER=HERE/'read_owned_evaluated_pose_cache_14188_v1.py'
BODY_READER=HERE/'read_owned_evaluated_body_cache_14188_v1.py'
CACHE_CLI=HERE/'read_owned_evaluated_cache_cli_14188_v1.py'
OPERAND_READER=HERE/'read_owned_evaluated_pose_cache_operands_14188_v1.py'
WORLD8=REPORTS/'corrected-wa-native-noimage-v1/read_owned_world_14188_v8.py'
STARTUP8=HERE/'awp_owner_body_startup_step_14188_v1.py'
SOURCE_SEEK=Path('H:/ag2-parity/native-finalization-20260930/phase-table-capture-plan-v7-resource-state-pointer/prepare_and_execute.py')
SOURCE_SEEK_SHA='C39578624CA53E0D216F46298098A5D19D61E5CD9D1346ADBB1BE8D24ED65AC9'
REFERENCE_ANCHOR_RECEIPT=SCRATCH/'awp-sequence-table-capture-candidate-v7-resource-state-pointer/donor-b3fe-6988-a/bounded-seek-anchor-7600.json'
REFERENCE_ANCHOR_RECEIPT_SHA='63E7419586DF08D427E11F2C861000262E61C9BF390984B9ADAC831B2B1C41C7'
REFERENCE_TARGET_RECEIPT=SCRATCH/'awp-sequence-table-capture-candidate-v7-resource-state-pointer/donor-b3fe-6988-a/bounded-seek-target-6988.json'
REFERENCE_TARGET_RECEIPT_SHA='E96B783F30C979FDBD2C24965B9920F4103990478FE5E433284A38F59CD70B30'
CLASS_PROOF=SCRATCH/'cache-classids-6b61-offline-v1/class-id-provenance.json'
CLASS_PROOF_SHA='F7A35FD0CBD1D2C4009F37A78621C1B0C212BE866B030D5B7E613C670D7F5CEC'
REFERENCE=SCRATCH/'wb326-inventory-v10-run-root/run-0d616164a9/ag2replay_0d616164a9.dem'
REFERENCE_SHA='B3FE51667E28B0747EE302D577C9EF8EC4B2537CFFBE26489F62D654DDAAB5EA'
CANDIDATE=SCRATCH/'systemic-body-state-198f-v1/generated-body-state.dem'
CANDIDATE_SHA='6B61DAD8D2337336FF632B541A90F12114E81D4F2D0D0755863EB7A086FDC03B'
REFERENCE_BINDING=SCRATCH/'controller-words-diagnostic-v2-root/reference-b3fe/reference-b3fe-world-binding.json'
REFERENCE_BINDING_SHA='6C1A0878E9B113C8EC554EE1C69C19943281A2D5EF11A22B77187F22FA764637'
CANDIDATE_BINDING=SCRATCH/'systemic-body-native-gate-v1/Awp326Direct1549-r0-before.json'
CANDIDATE_BINDING_SHA='A28EBD89188837AAB6E0CCB701AD4CE2712B158B5EAA1CEE215FE80E371C1427'
PROOF_RECOVERY=REPORTS/'clean-recovery-diagnostic-manifest-v1/manifest-event76277-current.json'
PROOF_RECOVERY_SHA='1B5B2967B3BBA2293E5E86690ADEF05681400206432EC7754238CEB87578218B'
PORT=31402
ITEMS=(9,42,43,45,61)
RTTI={9:'.?AVC_WeaponAWP@@',42:'.?AVC_Knife@@',43:'.?AVC_Flashbang@@',45:'.?AVC_SmokeGrenade@@',61:'.?AVC_WeaponHKP2000@@'}
NETWORK_NAMES={9:'CWeaponAWP',42:'CKnife',43:'CFlashbang',45:'CSmokeGrenade',61:'CWeaponHKP2000'}

CASES=[
 {'label':'reference-b3fe','demo':str(REFERENCE),'demo_sha256':REFERENCE_SHA,'network_side':'source',
  'world_binding':str(REFERENCE_BINDING),'world_binding_sha256':REFERENCE_BINDING_SHA,
  'source_pawn_index':165,'recorded_name':'Stone','donor_role':'source pawn326 mapped to witness Stone',
  'public_tick':6988,'backward_anchor_tick':7600,'expected_model':'agents/models/ctm_sas/ctm_sas.vmdl',
  'cursor_recipe':'V7 exact-timeout bounded seek; target is rechecked at 6988'},
 {'label':'candidate-6b61','demo':str(CANDIDATE),'demo_sha256':CANDIDATE_SHA,'network_side':'target',
  'world_binding':str(CANDIDATE_BINDING),'world_binding_sha256':CANDIDATE_BINDING_SHA,
  'source_pawn_index':326,'recorded_name':'Srb-011','donor_role':'target source pawn326',
  'public_tick':1549,'backward_anchor_tick':7750,'expected_model':'agents/models/ctm_sas/ctm_sas.vmdl',
  'cursor_recipe':'V7 bounded exact seek; candidate 7750 anchor'},
]

def require(ok,msg):
    if not ok: raise ValueError(msg)
def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''): h.update(block)
    return h.hexdigest().upper()
def load(path,name):
    spec=importlib.util.spec_from_file_location(name,path)
    mod=importlib.util.module_from_spec(spec);sys.modules[name]=mod;spec.loader.exec_module(mod);return mod
def load_lifecycle():
    require(sha(LIFECYCLE)=='05DEA70BCB049633E8F0C9273F1532ECB78700DB3078F3E981D833963CEB781F',
            'Frozen owned lifecycle template changed')
    life=load(LIFECYCLE,'paired_cache_owned_lifecycle')
    require(sha(FULL_READER)=='D0D615B05576F1BCEAF9D94AFDBBE1C0DD2E19CBCF1974C157253B86A724B73A',
            'Frozen full evaluated-cache reader changed')
    require(sha(WORLD8)=='0B975F032682FCBBEF03C50E44327703E7C64285B50B1FDC32BB1A61DCCC445F'
            and sha(STARTUP8)=='10023A2E7972DF49692A7311B0A7CB4DE0FF69473B6AA07A5369AB41E6C950B4',
            'Frozen World8/startup inputs changed')
    require(sha(SOURCE_SEEK)==SOURCE_SEEK_SHA,'Qualified exact-target seek recovery changed')
    life.WORLD=WORLD8
    life.STARTUP=STARTUP8
    return life
def current_pins():
    life=load_lifecycle()
    full=load(FULL_READER,'paired_cache_full_reader_static')
    body=load(BODY_READER,'paired_cache_body_reader_static')
    _,_,full_reader_pins=full.verify(); _,_,body_reader_pins=body.verify()
    pins={}
    for path in (Path(__file__),LIFECYCLE,FULL_READER,BODY_READER,CACHE_CLI,OPERAND_READER,WORLD8,STARTUP8,
                 CLASS_PROOF,REFERENCE, CANDIDATE,REFERENCE_BINDING,CANDIDATE_BINDING,PROOF_RECOVERY,
                 REFERENCE_ANCHOR_RECEIPT,REFERENCE_TARGET_RECEIPT,
                 life.PASSIVE,life.SELECTOR,life.NAMES,life.POSE17,life.PASSIVE_QUERY,life.CENSUS,SOURCE_SEEK):
        require(Path(path).is_file(),'Required paired-cache input absent: '+str(path))
        pins[str(Path(path).resolve())]=sha(path)
    for source_pins in (full_reader_pins,body_reader_pins):
        for path,digest in source_pins.items():
            require(Path(path).is_file() and sha(path)==digest.upper(),'Evaluated-cache reader dependency changed: '+str(path))
            pins[str(Path(path).resolve())]=digest.upper()
    require(pins[str(CLASS_PROOF.resolve())]==CLASS_PROOF_SHA,'Class/lifetime provenance changed')
    require(pins[str(REFERENCE.resolve())]==REFERENCE_SHA and pins[str(CANDIDATE.resolve())]==CANDIDATE_SHA,
            'One of the paired demos changed')
    require(pins[str(REFERENCE_BINDING.resolve())]==REFERENCE_BINDING_SHA
            and pins[str(CANDIDATE_BINDING.resolve())]==CANDIDATE_BINDING_SHA,
            'One of the static World8 actor anchors changed')
    require(pins[str(PROOF_RECOVERY.resolve())]==PROOF_RECOVERY_SHA,'Current recovery manifest changed')
    require(pins[str(REFERENCE_ANCHOR_RECEIPT.resolve())]==REFERENCE_ANCHOR_RECEIPT_SHA
            and pins[str(REFERENCE_TARGET_RECEIPT.resolve())]==REFERENCE_TARGET_RECEIPT_SHA,
            'Previously qualified donor seek receipts changed')
    anchor=json.loads(REFERENCE_ANCHOR_RECEIPT.read_text(encoding='utf-8'))
    target=json.loads(REFERENCE_TARGET_RECEIPT.read_text(encoding='utf-8'))
    require(anchor.get('schema')=='owned-awp-bounded-forward-seek.14188.v1'
            and anchor.get('status')=='recovered_exact_target' and anchor.get('target')==7600
            and anchor.get('recovery',{}).get('starting_tick')==6340
            and anchor.get('recovery',{}).get('step_argument')==1259
            and anchor.get('recovery',{}).get('recovery_outcome')=='exact_target_bracketed'
            and anchor.get('recovery',{}).get('corrective_or_retry_seeks')==0,
            'Donor 7600 anchor recovery is not the pinned one-step exact endpoint')
    require(target.get('schema')=='owned-awp-bounded-forward-seek.14188.v1'
            and target.get('status')=='helper_exact_target' and target.get('target')==6988
            and target.get('helper_seek_receipt',{}).get('demo_tick')==6988
            and target.get('helper_seek_receipt',{}).get('readbacks')==[6988,6988]
            and target.get('helper_seek_receipt',{}).get('paused_tick_stable') is True,
            'Donor 6988 exact-target seek receipt differs')
    recovery=json.loads(PROOF_RECOVERY.read_text(encoding='utf-8'))
    settings=recovery.get('required_runtime_settings',{})
    require(recovery.get('execution_allowed') is True and recovery.get('native_acceptance') is False
            and settings=={'fps_max':30,'windowed':True,'width':1280,'height':720},
            'Current diagnostic recovery contract differs')
    provenance=json.loads(CLASS_PROOF.read_text(encoding='utf-8'))
    require(provenance.get('schema')=='matched-wb326-target-198f-class-id-provenance.v1',
            'Class/lifetime provenance schema differs')
    for side in ('source','target'):
        proof_side=provenance[side]
        for path_key,hash_key in (('proof_path','proof_sha256'),('events_path','events_sha256'),
                                  ('lifetime_events_path','lifetime_events_sha256'),
                                  ('owner_query_path','owner_query_sha256'),
                                  ('owner_field_output_path','owner_field_output_sha256')):
            if path_key not in proof_side: continue
            path=Path(proof_side[path_key]);digest=proof_side[hash_key].upper()
            require(path.is_file() and sha(path)==digest,'DEM class/lifetime proof input changed: '+str(path))
            pins[str(path.resolve())]=digest
    for tool in provenance.get('tools',[]):
        path=Path(tool['path']);digest=tool['sha256'].upper()
        require(path.is_file() and sha(path)==digest,'DEM proof exporter changed: '+str(path))
        pins[str(path.resolve())]=digest
    return life,full,body,pins,provenance

def proof_rows(provenance,case):
    side=provenance[case['network_side']]
    require(Path(side['demo_path']).resolve()==Path(case['demo']).resolve()
            and side['demo_sha256'].upper()==case['demo_sha256'].upper()
            and side['public_tick']==case['public_tick'],'Class proof is for another demo/tick')
    rows=side['entities']; require(type(rows) is list and len(rows)==6,'Exactly pawn plus five class/lifetime rows required')
    by_entity={}
    for row in rows:
        ent=row['entity_index']; require(type(ent) is int and ent not in by_entity,'Duplicate/noninteger DEM entity row')
        serial=row['serial']; cls=row['class_id']
        require(type(serial) is int and type(cls) is int,'DEM class/serial provenance must be exact integers')
        require(0<=serial<1<<17 and 0<=cls<=65535,'DEM class/serial outside supported bounds')
        require(row.get('class_name') in ('CCSPlayerPawn',*NETWORK_NAMES.values()),'Unexpected DEM network class name')
        if case['network_side']=='source':
            require(row['source_full_handle']==(serial<<14)|ent,'Source 14-bit handle formula differs')
            require(row.get('delete_rows')==[] and row['create_tick']<=case['public_tick'],'Source network lifetime does not span sample')
        else:
            require(row['target_full_handle']==(serial<<14)|ent,'Target 14-bit handle formula differs')
            require(row.get('observed_tick')==case['public_tick'] and row['create_tick']<=case['public_tick'],
                    'Target event lifetime does not cover sample')
        by_entity[ent]=row
    pawns=[r for r in rows if r['role']=='pawn']
    require(len(pawns)==1 and pawns[0]['entity_index']==case['source_pawn_index'],'Exact source pawn class row absent')
    names=[r['class_name'] for r in rows if r is not pawns[0]]
    require(sorted(names)==sorted(NETWORK_NAMES.values()),'Class proof inventory classes differ')
    if case['network_side']=='target':
        pfull=pawns[0]['target_full_handle']
        for row in rows:
            if row is pawns[0]: continue
            require(row.get('owner_field_path')==[2] and row.get('owner_field_value')==f'U32({pfull})',
                    'Target weapon owner field does not point at exact pawn')
    return by_entity

def model_entry(models,name):
    found=[m for m in models if m['model']==name]
    require(len(found)==1,'Model absent/ambiguous in frozen order manifest: '+name)
    return found[0]

def build_contract(life,full,case,binding,provenance,out):
    rows=proof_rows(provenance,case)
    require(binding.get('schema')=='owned-world-HUD-engine-pause-census.14188.v7'
            and binding.get('acceptance') is False,'Fresh World8-compatible binding absent')
    after=binding['after']; actors=[r for r in after['player_pawns'] if r['pawn']['index']==case['source_pawn_index']]
    require(len(actors)==1,'Expected exactly one selected pawn in fresh World8')
    actor=actors[0]; pawn=actor['pawn']; handle=pawn['handle']
    require(actor['presentation']['scene_model_name']==case['expected_model'],'Live pawn model differs')
    network=rows[case['source_pawn_index']]
    require(handle==((network['serial']<<15)|pawn['index']),'Live pawn 15-bit full handle does not match DEM serial')
    sas=model_entry(full.verify()[1],case['expected_model'])
    body={'entity':pawn['index'],'serial':network['serial'],'class_id':network['class_id'],'full_handle':handle,
          'model':case['expected_model'],'manifest_bone_count':len(sas['names']),
          'bone_order_sha256':sas['bone_order_sha256'],
          'recorded_class_name':network['class_name'],'dem_handle_namespace':'14-bit entity + serial<<14',
          'native_handle_namespace':'15-bit entity + serial<<15'}
    weapon_rows=[w for w in after['world_weapons'] if w['presentation']['owner'].get('handle')==handle]
    require(sorted(w['econ_identity']['item_definition_index'] for w in weapon_rows)==list(ITEMS),
            'Live actor does not have the exact five-item carried inventory')
    weapons=[]
    for item in ITEMS:
        candidates=[w for w in weapon_rows if w['econ_identity']['item_definition_index']==item]
        require(len(candidates)==1,'Duplicate/missing exact carried item '+str(item))
        w=candidates[0]; ident=w['identity']; econ=w['econ_identity']; wp=rows[ident['index']]
        require(ident['rtti']['name']==RTTI[item] and wp['class_name']==NETWORK_NAMES[item],
                'Native RTTI / DEM class identity mismatch')
        require(ident['handle']==((wp['serial']<<15)|ident['index']),'Live weapon generation differs from DEM serial')
        require(econ['subclass_id']>=0 and type(econ['subclass_id']) is int,'Typed weapon subclass unavailable')
        name=w['presentation']['scene_model_name']; manifest=model_entry(full.verify()[1],name)
        weapons.append({'entity':ident['index'],'serial':wp['serial'],'class_id':wp['class_id'],
            'full_handle':ident['handle'],'model':name,'manifest_bone_count':len(manifest['names']),
            'bone_order_sha256':manifest['bone_order_sha256'],'rtti':ident['rtti']['name'],
            'item_definition_index':item,'subclass_id':econ['subclass_id'],'owner_full_handle':handle,
            'required_bone_name':'weapon','required_bone_index':0,
            'recorded_class_name':wp['class_name'],'dem_handle_namespace':'14-bit entity + serial<<14',
            'native_handle_namespace':'15-bit entity + serial<<15'})
    active=actor['active_weapon']
    knife=next(w for w in weapons if w['item_definition_index']==42)
    require(active.get('handle')==knife['full_handle'],'Current active weapon is not the exact carried knife')
    proof_pin={str(CLASS_PROOF.resolve()):sha(CLASS_PROOF),str(Path(case['demo']).resolve()):case['demo_sha256']}
    return {'schema':'evaluated-pose-cache-contract.14188.v1','phase':full.PHASE,'acceptance':False,
        'pins':proof_pin,'demo':{'path':str(Path(case['demo']).resolve()),'sha256':case['demo_sha256']},
        'public_tick':case['public_tick'],'body':body,'weapons':weapons,
        'active_weapon_full_handle':knife['full_handle'],
        'source_case':{'actor_index':case['source_pawn_index'],'recorded_name':case['recorded_name'],
            'donor_role':case['donor_role'],'world_binding_sha256':sha(binding_path_for(case)),
            'dem_class_id_provenance_sha256':sha(CLASS_PROOF),
            'handle_namespace_note':'The DEM proof uses entity + (serial << 14); the native World/cache identity uses entity + (serial << 15).'} }

def binding_path_for(case): return Path(case['world_binding'])

def output_path(value):
    p=Path(value)
    require(p.is_absolute() and p.resolve()==p and p.parent==SCRATCH and p.suffix=='',
            'Output must be a new direct C:.scratch child')
    require(not p.exists(),'Output already exists')
    for item in (p,*p.parents):
        require(not (item.exists() and item.stat().st_file_attributes&0x400),'Reparse output path blocked')
    return p

def make_plan(plan_path,out):
    life,full,body,pins,provenance=current_pins(); out=output_path(out)
    full.verify()
    cases=[]
    for case in CASES:
        case=dict(case)
        require(sha(case['world_binding'])==case['world_binding_sha256'],'Static world anchor changed')
        static_binding=json.loads(Path(case['world_binding']).read_text(encoding='utf-8'))
        contract=build_contract(life,full,case,static_binding,provenance,out)
        contract['source_case']['cursor_recipe']=case['cursor_recipe']
        contract_path=out/(case['label']+'-cache-contract.json')
        cases.append({'case':case,'contract_path':str(contract_path.resolve()),
                      'contract':contract,'contract_sha256':None})
    pins[str(Path(__file__).resolve())]=sha(__file__)
    return {'schema':'owned-paired-evaluated-pose-cache-operands-plan.14188.v1','plan_path':str(Path(plan_path).resolve()),
        'output_root':str(out),'runtime':{'fps_max':30,'windowed':True,'width':1280,'height':720},
        'cases':cases,'inputs':pins,
        'capture_contract':{'fresh_owned_session_per_case':True,'fresh_world8_binding_per_case':True,
            'external_exact_paused_public_tick_brackets':True,'internal_cache_reader_public_tick':None,
            'source_seek_helper_path':str(SOURCE_SEEK.resolve()),'source_seek_helper_sha256':SOURCE_SEEK_SHA,
            'source_seek_receipts':[
                {'path':str(REFERENCE_ANCHOR_RECEIPT.resolve()),'sha256':REFERENCE_ANCHOR_RECEIPT_SHA,'tick':7600},
                {'path':str(REFERENCE_TARGET_RECEIPT.resolve()),'sha256':REFERENCE_TARGET_RECEIPT_SHA,'tick':6988}],
            'source_case_anchor_tick':7600,'candidate_case_anchor_tick':7750,
            'five_weapon_roots_required_for_full_cache':True,'body_only_fallback_requires_two_pass_all_94_valid_bits':True,
            'cache_operand_diagnostic_reader_path':str(OPERAND_READER.resolve()),
            'cache_operand_diagnostic_reader_sha256':sha(OPERAND_READER),
            'cache_operand_diagnostic_records_initial_and_fresh_buffer_count_mask':True,
            'cache_operand_diagnostic_remains_strict_on_every_mismatch':True,
            'body_only_fallback_does_not_qualify_weapon_roots':True,'namespace_separation':'DEM 14-bit vs native 15-bit handle',
            'hook_injection':False,'HLAE':False,'images':0,'native_calls':0,'process_memory_writes':0,
            'physical_acceptance':False,'acceptance':False},
        'execution_performed':False,'acceptance':False}

def assert_contract_matches_plan(actual,prepared):
    def identity(contract):
        fields=('entity','serial','class_id','full_handle','model','manifest_bone_count','bone_order_sha256')
        rows=[contract['body']]
        for weapon in contract['weapons']:
            rows.append({**{k:weapon[k] for k in fields},'item_definition_index':weapon['item_definition_index'],
                         'rtti':weapon['rtti'],'subclass_id':weapon['subclass_id'],
                         'owner_full_handle':weapon['owner_full_handle']})
        return (contract['demo'],contract['public_tick'],rows,contract['active_weapon_full_handle'])
    require(identity(actual)==identity(prepared),'Live World8 identities disagree with the prepared DEM-lifetime contract')

def write_new(path,obj):
    with Path(path).open('x',encoding='utf-8') as stream: json.dump(obj,stream,indent=2,allow_nan=False);stream.write('\n')
def verify_plan(path,digest):
    require(sha(path)==digest.upper(),'Exact plan SHA differs')
    plan=json.loads(Path(path).read_text(encoding='utf-8')); expected=make_plan(path,plan['output_root'])
    require(expected==plan,'Prepared paired-cache contract/source pins changed')
    return plan
def exact_world_tick(life,nc,tick): return life.exact_tick(life.load(life.PASSIVE,'cache_exact_tick').load_helper, nc, tick)

def initialize_case_cursor(life,case,candidate,out,nc,helper,sess,pose17,startup):
    # Reuse the already-qualified V7 protocol. The source recording needs the
    # 7600 anchor because its forward seek stalls at 6340; candidate 7750 was
    # independently qualified as an ordinary backward anchor.
    expected = {'reference-b3fe': (7600, 6988), 'candidate-6b61': (7750, 1549)}
    require(case.get('label') in expected and
            (case.get('backward_anchor_tick'), case.get('public_tick')) == expected[case['label']],
            'Case cursor anchor/target differs from its qualified recording')
    seek=load(SOURCE_SEEK,'cache_bounded_seek_'+case['label'])
    result=seek.initialize_case_cursor_v5(case,candidate,out,nc,helper,sess,pose17,startup,life)
    # V7 deliberately returns the helper's ordinary exact-target receipt as
    # {demo_tick, readbacks}; preserve it verbatim and separately obtain the
    # lifecycle's uniform typed exact-tick bracket for downstream checks.
    helper_receipt=result.get('target_stable')
    if type(helper_receipt) is dict and helper_receipt.get('demo_tick')==case['public_tick']:
        require(helper_receipt.get('readbacks')==[case['public_tick'],case['public_tick']],
                'V7 helper seek receipt does not prove the exact public tick')
    else:
        helper_receipt=result.get('seek',{}).get('recovery',{}).get('exact_target_brackets')
        require(type(helper_receipt) is list and len(helper_receipt)==2
                and all(type(x) is dict and x.get('tick')==case['public_tick']
                        and x.get('stable_reads')==[case['public_tick'],case['public_tick']] for x in helper_receipt),
                'V7 bounded recovery receipts do not prove the exact public tick')
    result['target_helper_seek_receipt']=helper_receipt
    result['target_stable']=life.exact_tick(helper,nc,case['public_tick'])
    stable=result['target_stable']
    require(type(stable) is dict and type(stable.get('tick')) is int
            and stable['tick']==case['public_tick'], 'V7 cursor initializer did not hold the exact public tick')
    return result

def run_case(plan,row,out):
    life=load_lifecycle(); case=row['case']; candidate=Path(case['demo']); digest=case['demo_sha256']; out.mkdir()
    helper=load(life.PASSIVE,'paired_cache_passive_'+case['label']).load_helper(candidate,digest)
    adapter=[sys.executable,str(life.PASSIVE),'--demo',str(candidate),'--demo-sha256',digest,'--out',str(out),'--port',str(PORT)]
    stage={'case':case,'acceptance':False,'full_cache_status':'not-run','body_only_status':'not-run'}
    nc=None; handle=None; launch_attempted=False; kernel=None
    try:
        life.call(adapter+['preflight'],out/'preflight.json',timeout=60)
        launch_attempted=True
        life.call(adapter+['launch','--fps-max','30'],out/'launch.json',timeout=330)
        sess=life.owner_state(helper,out); stage['owner']=dict(sess.data)
        import ctypes as C
        from ctypes import wintypes as W
        kernel=C.WinDLL('kernel32',use_last_error=True)
        kernel.OpenProcess.argtypes=[W.DWORD,W.BOOL,W.DWORD];kernel.OpenProcess.restype=W.HANDLE
        kernel.GetExitCodeProcess.argtypes=[W.HANDLE,C.POINTER(W.DWORD)];kernel.GetExitCodeProcess.restype=W.BOOL
        kernel.CloseHandle.argtypes=[W.HANDLE]
        handle=kernel.OpenProcess(0x1000|0x100000,False,sess.data['cs2_pid']);life.require(bool(handle),'Owned exit handle unavailable')
        nc=helper.NetCon(sess);nc.connect()
        pose17=life.load(life.POSE17,'cache_pose17_'+case['label'])
        startup=life.load(STARTUP8,'cache_startup8_'+case['label'])
        cursor=initialize_case_cursor(life,case,candidate,out,nc,helper,sess,pose17,startup)
        life.require(cursor['target_stable']['tick']==case['public_tick'],'Exact external tick not held')
        stage.update({k:cursor[k] for k in ('startup_pause','backward_anchor_seek','backward_anchor_stable','seek')})
        def subprocess_json(argv,label,*,ok=True,timeout=90):
            target=out/(label+'.json')
            result=life.call([sys.executable,*[str(x) for x in argv],'--output',str(target)],
                             out/(label+'-invoke.json'),timeout=timeout,ok=ok)
            if target.exists():
                raw=json.loads(target.read_text(encoding='utf-8'))
                return result,raw,target
            sidecar=target.with_name(target.name+'.failure.json')
            raw=json.loads(sidecar.read_text(encoding='utf-8')) if sidecar.exists() else None
            return result,raw,sidecar if sidecar.exists() else target
        names_args=[life.NAMES,'--pid',str(sess.data['cs2_pid']),'--expected-process-start-utc-ticks',str(sess.data['expected_process_start_utc_ticks']),
                    '--owner-token',sess.data['owner_token'],'--indices',str(case['source_pawn_index'])]
        _,names,names_path=subprocess_json(names_args,'names')
        life.require_recorded_name(names,case)
        selector=life.load(life.SELECTOR,'cache_selector_'+case['label'])
        def observe(label):
            args=[str(WORLD8),'--pid',str(sess.data['cs2_pid']),'--expected-process-start-utc-ticks',str(sess.data['expected_process_start_utc_ticks']),
                  '--owner-token',sess.data['owner_token'],'--target-index',str(case['source_pawn_index']),
                  '--observer-control-index',str(case['source_pawn_index']),'--observer-only']
            _,raw,_=subprocess_json(args,'observer-'+label)
            return {'observer_camera':raw['observer_camera'],'desired_target_identity':raw['desired_target_identity']}
        selector_result=life.select_named_target(selector,nc,case['public_tick'],case['source_pawn_index'],sess,out,names,observe,helper)
        stage['named_selector']=selector_result
        before=life.exact_tick(helper,nc,case['public_tick'])
        bind_args=[str(WORLD8),'--pid',str(sess.data['cs2_pid']),'--expected-process-start-utc-ticks',str(sess.data['expected_process_start_utc_ticks']),
            '--owner-token',sess.data['owner_token'],'--target-index',str(case['source_pawn_index']),
            '--observer-control-index',str(case['source_pawn_index']),'--expected-handle',hex(selector_result['pawn_full_handle'])]
        _,binding,binding_path=subprocess_json(bind_args,'world8-binding')
        life.require(binding['after']['player_pawns'] and binding.get('schema')=='owned-world-HUD-engine-pause-census.14188.v7'
                     and binding.get('acceptance') is False,'Fresh World8-compatible exact binding absent')
        live_actor=next((a for a in binding['after']['player_pawns'] if a['pawn']['index']==case['source_pawn_index']),None)
        life.require(live_actor is not None and live_actor['pawn']['handle']==selector_result['pawn_full_handle'],
                     'Selected pawn generation changed before cache read')
        _,full,_,_,provenance=current_pins()
        contract=build_contract(life,full,case,binding,provenance,out)
        assert_contract_matches_plan(contract,row['contract'])
        contract_path=Path(row['contract_path']);write_new(contract_path,contract);contract_digest=sha(contract_path)
        full_out=out/'full-five-cache.json'
        full_args=[OPERAND_READER,'--pid',str(sess.data['cs2_pid']),'--expected-process-start-utc-ticks',str(sess.data['expected_process_start_utc_ticks']),
            '--owner-token',sess.data['owner_token'],'--contract',str(contract_path),'--contract-sha256',contract_digest]
        call_result,full_raw,full_path=subprocess_json(full_args,'full-five-cache',ok=False,timeout=120)
        after=life.exact_tick(helper,nc,case['public_tick'])
        stage['external_public_tick_brackets']={'before_full_reader':before,'after_full_reader':after}
        life.require(before['tick']==after['tick']==case['public_tick'],'External paused public tick changed around cache read')
        if call_result.returncode==0:
            life.require(full_raw.get('schema')=='owned-evaluated-pose-cache.14188.v1'
                and full_raw.get('two_pass_equal') is True and full_raw.get('acceptance') is False,
                'Full five-root cache result schema/two-pass guard differs')
            diagnostic=full_raw.get('cache_operand_diagnostic',{})
            life.require(diagnostic.get('path')==str(OPERAND_READER.resolve())
                and diagnostic.get('sha256')==sha(OPERAND_READER)
                and diagnostic.get('frozen_reader_sha256')=='D0D615B05576F1BCEAF9D94AFDBBE1C0DD2E19CBCF1974C157253B86A724B73A',
                'Full cache operand diagnostic lineage differs')
            stage.update({'full_cache_status':'passed-diagnostic','full_cache':{'path':str(full_path),'sha256':sha(full_path),'raw':full_raw}})
        else:
            life.require(full_raw is not None and full_raw.get('schema')=='evaluated-cache-operands-failure.14188.v1'
                and full_raw.get('measurement_unadmitted') is True
                and full_raw.get('original_output')==str(full_path.with_name('full-five-cache.json'))
                and type(full_raw.get('evaluated_cache_evidence')) is dict
                and type(full_raw['evaluated_cache_evidence'].get('initial')) is dict
                and type(full_raw['evaluated_cache_evidence'].get('fresh')) is dict,
                'Full cache fresh-operand failure evidence missing')
            stage.update({'full_cache_status':'rejected','full_cache_failure':{'path':str(full_path),'sha256':sha(full_path),'raw':full_raw}})
            # A weapon-root failure cannot be promoted by its embedded one-pass
            # body bytes. Obtain a distinct strict two-pass body-only result.
            life.require(life.exact_tick(helper,nc,case['public_tick'])['tick']==case['public_tick'],
                         'Target cursor changed before body-only fallback')
            body_args=[CACHE_CLI,'--reader','body','--pid',str(sess.data['cs2_pid']),'--expected-process-start-utc-ticks',str(sess.data['expected_process_start_utc_ticks']),
                '--owner-token',sess.data['owner_token'],'--contract',str(contract_path),'--contract-sha256',contract_digest]
            body_call,body_raw,body_path=subprocess_json(body_args,'body-only-cache',ok=False,timeout=120)
            body_after=life.exact_tick(helper,nc,case['public_tick'])
            life.require(body_after['tick']==case['public_tick'],'External paused tick changed around body-only read')
            if body_call.returncode==0:
                life.require(body_raw.get('schema')=='owned-evaluated-body-cache.14188.v1'
                    and body_raw.get('two_pass_equal') is True and body_raw.get('body_count')==94
                    and body_raw.get('body_all_valid') is True and body_raw.get('weapon_roots_qualified') is False,
                    'Body-only result does not prove a complete two-pass 94-bone body')
                stage.update({'body_only_status':'passed-diagnostic-only','body_only':{'path':str(body_path),'sha256':sha(body_path),'raw':body_raw}})
            else:
                life.require(body_raw is not None and body_raw.get('measurement_unadmitted') is True,
                             'Body-only failure evidence missing')
                stage.update({'body_only_status':'rejected','body_only_failure':{'path':str(body_path),'sha256':sha(body_path),'raw':body_raw}})
        stage['world_binding']={'path':str(binding_path),'sha256':sha(binding_path)}
        stage['names']={'path':str(names_path),'sha256':sha(names_path)}
        stage['contract']={'path':str(contract_path),'sha256':contract_digest}
        return stage
    finally:
        original_error=sys.exc_info()[1]
        if original_error is not None:stage['diagnostic_error']={'type':type(original_error).__name__,'message':str(original_error)}
        cleanup=[]
        if nc is not None:
            try:nc.close()
            except BaseException as error:cleanup.append({'type':type(error).__name__,'message':str(error)})
        session=helper.Session(out,PORT) if (out/'session.json').is_file() else None
        if launch_attempted and session is not None and session.data.get('cs2_pid'):
            try:
                first=life.call(adapter+['finish'],out/'finish-first.json',timeout=90,ok=False)
                stage['finish_first_returncode']=first.returncode
                session=helper.Session(out,PORT)
                if first.returncode!=0:
                    pid=int(stage['owner']['cs2_pid']);alive=[p for p in helper.base.game_processes() if int(p['ProcessId'])==pid]
                    life.require(not alive,'Finish retry forbidden while exact owned process remains live')
                    life.call(adapter+['finish'],out/'finish-retry.json',timeout=90,ok=True)
                session=helper.Session(out,PORT)
                life.require(session.data.get('cs2_pid') is None and session.data.get('cs2_exited') is True
                    and session.data.get('lookat_restored') is True,'Owned helper cleanup/restoration not proved')
                if handle:
                    deadline=time.monotonic()+60;code=__import__('ctypes').wintypes.DWORD()
                    while time.monotonic()<deadline:
                        life.require(kernel.GetExitCodeProcess(handle,__import__('ctypes').byref(code)),'Owned exit read failed')
                        if code.value!=259:break
                        time.sleep(.25)
                    life.require(code.value==0,'Owned CS2 process did not exit normally')
                    stage['owned_exit_code']=int(code.value)
                stage['cleanup']={'normal_finish':True,'owned_exit_code':stage.get('owned_exit_code'),
                    'config_restored':True,'session_path':str(session.path),'session_sha256':sha(session.path)}
            except BaseException as error:cleanup.append({'type':type(error).__name__,'message':str(error)})
        if handle:
            try:kernel.CloseHandle(handle)
            except Exception as error:cleanup.append({'type':type(error).__name__,'message':str(error)})
        stage['cleanup_errors']=cleanup
        if not (out/'partial-evidence.json').exists():
            try:write_new(out/'partial-evidence.json',stage)
            except Exception:pass
        if cleanup:
            error=RuntimeError('Owned cleanup/process-exit proof failed: '+repr(cleanup))
            if original_error is not None:raise error from original_error
            raise error

def execute(plan_path,plan_sha):
    plan=verify_plan(plan_path,plan_sha);out=Path(plan['output_root']);out.mkdir()
    life,_,_,_,_=current_pins()
    before=life.census(out,'host-before');life.material_scan(out,'host-before')
    result=[]
    for i,row in enumerate(plan['cases']):
        result.append(run_case(plan,row,out/row['case']['label']))
        between=life.census(out,'host-between-'+str(i+1),allow_timewait=True)
        if between.get('ports'):
            deadline=time.monotonic()+180
            while between.get('ports'):
                life.require(time.monotonic()<deadline,'Between-case PID-0 TIME_WAIT failed to drain')
                time.sleep(3);between=life.census(out,'host-between-drain-'+str(i+1)+'-'+str(int(time.monotonic())),allow_timewait=True)
        life.material_scan(out,'host-between-'+str(i+1))
    deadline=time.monotonic()+180
    while True:
        after=life.census(out,'host-after-'+str(len(list(out.glob('host-after-*.json')))+1),allow_timewait=True)
        if after.get('ports')==[] and after.get('occupancy_and_known_baselines_clear') is True:
            life.material_scan(out,'host-after');break
        life.require(time.monotonic()<deadline,'Final full-host fence did not clear')
        time.sleep(3)
    receipt={'schema':'owned-paired-evaluated-pose-cache-operands-run.14188.v1','plan_path':str(Path(plan_path).resolve()),
        'plan_sha256':plan_sha.upper(),'inputs':plan['inputs'],'cases':result,'host_before':before,'host_after':after,
        'native_function_calls':0,'process_memory_writes':0,'images':0,'acceptance':False,'physical_acceptance':False}
    write_new(out/'result.json',receipt);return receipt

def main():
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='cmd',required=True)
    prep=sub.add_parser('prepare');prep.add_argument('--plan',type=Path,required=True);prep.add_argument('--output-root',required=True)
    run=sub.add_parser('execute');run.add_argument('--plan',type=Path,required=True);run.add_argument('--plan-sha256',required=True)
    args=parser.parse_args()
    if args.cmd=='prepare':
        plan=make_plan(args.plan,args.output_root);write_new(args.plan,plan)
        print(json.dumps({'plan':str(args.plan.resolve()),'sha256':sha(args.plan),'output_root':plan['output_root'],'execute_required':True}))
    else:
        result=execute(args.plan,args.plan_sha256)
        print(json.dumps({'result':str(Path(json.loads(args.plan.read_text())['output_root'])/'result.json'),'acceptance':result['acceptance']}))
if __name__=='__main__':main()
