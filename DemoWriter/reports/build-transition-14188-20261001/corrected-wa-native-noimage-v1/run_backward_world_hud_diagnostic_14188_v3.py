"""Prepare-only by default. Owned no-image validation requires pinned --execute.

No MetaMod staging, hooks, native function calls from readers, masks, flags,
recorder, screenshot or forced process termination. All output is create-new.
"""
from __future__ import annotations
import argparse,ctypes as C,csv,hashlib,importlib.util,json,re,subprocess,sys,time,traceback
from ctypes import wintypes as W
from pathlib import Path
from types import SimpleNamespace
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2];SCRATCH=ROOT/'.scratch'
DEMO=SCRATCH/'wA-v28-lookahead0-graft-20261001/graft/old-demo-engine-recipes.dem'
SOURCE=SCRATCH/'wA-v28-lookahead0-graft-20261001/graft/weapon-gate-source.csv'
OWNED=HERE/'owned_noimage_helper_14188_v1.py';READER=HERE/'read_owned_world_14188_v2.py'
CENSUS=ROOT/'tools/collect_conversion_lane_census_14188_v2.ps1'
PW=Path('C:/Program Files/PowerShell/7/pwsh.exe');PORT=31402;LAST=7859
CLOSURE=Path('H:/ag2-parity/native-finalization-20260930/run-v28-paired-renderer-side-camera-v2.py')
CLOSURE_SHA='B656F6E1D9AC7C81A1EE191598E7F1ECDC9D19AACC0CC5E73E95E9B0E03319D9'
ROSTER=[95,143,152,177,211,213,298,302,326,381]
AUDITOR=HERE/'audit_native_presentation_14188_v2.py'
AUDITOR_SHA='953FC520C43A484F85A3B684FA02F2DFEA51433C9FCF53F203932276DFD544E1'
WF2_TICKS=[2178,2179,2180,2278,2279,2280]
HE_TICKS=[2042,2043,2044,2045,2171,2172,2173,2174]
FAST_GUARD=ROOT/'tools/ag2_reenact_pilot/fast_owned_guard_14188_v3.py'
FAST_GUARD_SHA='A254804B76E8617A9CA2D7601BCDF7D61F2C38CD5C0E8A37997D56E7639879CF'
WORKER_EXE=Path('C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe')
PARENT_V5=HERE/'run_corrected_combined_noimage_14188_v5.py'
PARENT_V5_SHA='AA6D3A80F1236C03AFD1F9A717DFE4F3F8E439390F1B9E87537EAABCD4796CC8'
def require(ok,msg):
    if not ok:raise ValueError(msg)
def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest().upper()
def load(p,name):
    s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
def write(p,data):
    with Path(p).open('x',encoding='utf-8') as f:json.dump(data,f,indent=2);f.write('\n')
def canonical(p,parent):
    p=Path(p);require(p.is_absolute() and p.parent==parent and p.resolve()==p,'Not an exact canonical direct C child')
    for a in [p,*p.parents]:
        if a.exists():require(not bool(a.stat().st_file_attributes&0x400),'Reparse path blocked')
    require(not p.exists(),'Create-new output required');return p
def expected_at(tick):
    latest={}
    with SOURCE.open(newline='',encoding='utf-8-sig') as f:
        for row in csv.DictReader(f):
            if int(row['tick'])<=tick and int(row['pawn_entity']) in ROSTER:latest[int(row['pawn_entity'])]=row
    require(set(latest)==set(ROSTER),'Source active roster incomplete')
    return latest
def _parent_prepare(out, candidate, candidate_sha):
    candidate=Path(candidate)
    parent_v13=HERE/'run_corrected_combined_noimage_14188_v13.py'
    require(sha(parent_v13)=='2BF340E33C533D4DA81BC3EE71D6688EA17809E47433A1A13BF13A7CBE4AAC97','Frozen V13 lineage changed')
    parent_v12=HERE/'run_corrected_combined_noimage_14188_v12.py'
    require(sha(parent_v12)=='413FE065A145CC3914DCF0A842665ECB26FD81E71B6DEA40BCABFB3AB8268E29','Frozen V12 lineage changed')
    parent_v11=HERE/'run_corrected_combined_noimage_14188_v11.py'
    require(sha(parent_v11)=='1BB2718F0B0CCB1179C86E64E2FAFA6D8DBBC9CFA80BE855845079AA201B2C27','Frozen V11 lineage changed')
    parent_v10=HERE/'run_corrected_combined_noimage_14188_v10.py'
    require(sha(parent_v10)=='A79E8EE0A995F651B0A91FFEA8F105F74C0141EBC8C1244A1720C01C464D1BC5','Frozen V10 lineage changed')
    parent_v9=HERE/'run_corrected_combined_noimage_14188_v9.py'
    require(sha(parent_v9)=='9C98DC3BC3D4547DAF4142773AEC457176A167F2E7BD44AED0AEC23452363DDF','Frozen V9 lineage changed')
    parent_v8=HERE/'run_corrected_combined_noimage_14188_v8.py'
    require(sha(parent_v8)=='307EE5C79FE6734293606944C6B9672B4DC0C21780AD281CE15489DC312AB0D4','Frozen V8 lineage changed')
    parent_v7=HERE/'run_corrected_combined_noimage_14188_v7.py'
    require(sha(parent_v7)=='7E911EA847C547BF612BD442D6F9C079F28AAAF5E9975942D595C981A77BE400','Frozen V7 lineage changed')
    parent_v6=HERE/'run_corrected_combined_noimage_14188_v6.py'
    require(sha(parent_v6)=='B59B19AA43DD31C12FB3C1CF5B006007564D9EA007B360768EFD3B0213F9CC75','Frozen V6 lineage changed')
    require(candidate.is_absolute() and candidate.resolve()==candidate and candidate.is_file() and candidate.suffix.lower()==".dem", "Exact existing absolute candidate DEM required")
    require(candidate.is_relative_to(ROOT) and not any(a.exists() and a.stat().st_file_attributes&0x400 for a in [candidate,*candidate.parents]), "Candidate outside workspace or reparse path")
    require(re.fullmatch(r"[0-9A-Fa-f]{64}",candidate_sha or "") is not None and sha(candidate)==candidate_sha.upper(), "Explicit candidate SHA differs")
    canonical(out,SCRATCH)
    require(sha(FAST_GUARD)==FAST_GUARD_SHA,'Frozen exact ownership-query backend changed')
    require(sha(PARENT_V5)==PARENT_V5_SHA,'Preserved V5 source changed')
    require(sha(CLOSURE)==CLOSURE_SHA,'Frozen gentle-closure utility changed')
    sys.path.insert(0,str(ROOT/'tools'))
    world=load(READER,'prepared_wa_world');world.build.verify_inputs();world.owned.observer.verify_inputs()
    wrapper=load(OWNED,'prepared_noimage_owned');helper=wrapper.load_helper()
    require(sha(AUDITOR)==AUDITOR_SHA,'Presentation auditor source differs');auditor=load(AUDITOR,'prepared_presentation_auditor');catalog=auditor.assets();asset_pins=auditor.verify_asset_inputs()
    paths=[Path(__file__),OWNED,READER,world.RENDER_OBJECTS,AUDITOR,auditor.ASSETS,Path(catalog['items_game']['path']),Path(catalog['vpk']['path']),world.SCHEMA,world.SCHEMA_PROOF,world.READINESS,world.HISTORY,
        Path(world.build.__file__),Path(world.owned.__file__),Path(world.owned.observer.__file__),Path(world.census.__file__),
        Path(sys.modules[world.census.identity.__module__].__file__),candidate,SOURCE,CENSUS,wrapper.BASE,CLOSURE,FAST_GUARD,WORKER_EXE]
    body=load(wrapper.BASE,'qualified_original_body_helper')
    body.verify_profile() # final prepare is admitted only after installed all7 restoration
    for p,h in [(body.MANIFEST,body.MANIFEST_SHA),(body.RECEIPT,body.RECEIPT_SHA),(body.DLL,body.DLL_SHA),(body.INJECTOR,body.INJECTOR_SHA)]:require(sha(p)==h,'Static owned-helper profile input differs')
    manifest=json.loads(body.MANIFEST.read_text())
    for e in manifest['files']:require(sha(e['snapshot'])==e['sha256'],'Offline build snapshot differs')
    compiled=json.loads(body.RECEIPT.read_text())
    for p,h in compiled['source_files'].items():require(sha(body.HERE/'isolated-source'/p)==h,'Frozen helper profile compiled source differs')
    paths += [Path(x['compiled_DATA']['path']) for x in catalog['body_models'].values()]
    paths += [Path(x['compiled_DATA']['path']) for x in catalog['knife_variants'].values()]
    paths += [Path(catalog['m4s_exact_identity_branch']['compiled_DATA']['path'])]
    paths += [body.SOURCE,body.BASE,body.CORE,body.MANIFEST,body.RECEIPT,body.DLL,body.INJECTOR]
    pins={str(p):sha(p) for p in paths};pins[str(PARENT_V5)]=PARENT_V5_SHA;pins.update(asset_pins);pins.update(world.build.verify_inputs())
    parent=HERE/'run_corrected_combined_noimage_14188_v4.py'
    require(sha(parent)=='12A93D149F19B95A1CC7577FED0A356990C6F005B13059C160012917EAB9F04B','Preserved V4 lineage changed');pins[str(parent)]=sha(parent)
    pins[str(parent_v6)]=sha(parent_v6)
    pins[str(parent_v7)]=sha(parent_v7)
    pins[str(parent_v8)]=sha(parent_v8)
    pins[str(parent_v9)]=sha(parent_v9)
    pins[str(parent_v10)]=sha(parent_v10)
    pins[str(parent_v11)]=sha(parent_v11)
    pins[str(parent_v12)]=sha(parent_v12)
    pins[str(parent_v13)]=sha(parent_v13)
    schedules=[{'seek':144,'steps':[145,146],'target':298},
        {'seek':1314,'steps':[1315,1316,1317],'target':143},
        {'seek':1547,'steps':[1548,1549,1550],'target':298},
        {'seek':2177,'steps':[2178,2179,2180],'target':95},
        {'seek':2277,'steps':[2278,2279,2280],'target':95},
        {'seek':2041,'steps':[2042,2043,2044,2045],'target':326},
        {'seek':2170,'steps':[2171,2172,2173,2174],'target':326}]
    for tick in (2043,2172):
        row=expected_at(tick)[326]
        require(row['weapon_class']=='CHEGrenade' and int(row['handle'])==10781227 and int(row['subclass_id'])==275615371,'Full source HE episode missing or changed')
    return {'schema':'corrected-combined-noimage-native-plan.14188.v14','output':str(out),'candidate':str(candidate),
        'candidate_sha256':sha(candidate),'pins':pins,'groups':schedules,'source_expected':{str(t):{str(i):r for i,r in expected_at(t).items()} for t in [145,146,1315,1316,1317,1548,1549,1550,*WF2_TICKS,*HE_TICKS]},
        'checkpoint_seeks':[600,2000,5200,3900,7750],'full_playback_last_tick':LAST,'full_playback_timeout_seconds':300,
        'routine_timeout_seconds':1800,'selector_timeout_seconds':240,'fast_exact_ownership_query_backend':True,'decorated_guard_factory_supported':True,'guard_initialization_within_socket_finally':True,'preserved_v12_source_sha256':'413FE065A145CC3914DCF0A842665ECB26FD81E71B6DEA40BCABFB3AB8268E29','stage_order':['continuous_full_playback','restart_progress_pause','five_checkpoint_seeks','ordinary_body_switch_seam_reads'],'all10_seam_body_and_weapon_reads':True,'direct_seek_1549_before_ordinary_control':True,'images_requested':False,
        'third_body_model_current_asset_admitted':True,'preserved_v8_source_sha256':'307EE5C79FE6734293606944C6B9672B4DC0C21780AD281CE15489DC312AB0D4','first_load_resume':True,'startup_bounded_step_required':True,'fresh_owned_connection_per_command':True,'seek_second_stable_read_requested_seconds':5,'seek_second_stable_read_effective_seconds':8,'seek_second_stable_reads':3,'preserved_v11_source_sha256':'1BB2718F0B0CCB1179C86E64E2FAFA6D8DBBC9CFA80BE855845079AA201B2C27','automatic_command_redispatch':False,'preserved_v10_source_sha256':'A79E8EE0A995F651B0A91FFEA8F105F74C0141EBC8C1244A1720C01C464D1BC5','startup_step_command':'demo_step_tick 1','preserved_v9_source_sha256':'9C98DC3BC3D4547DAF4142773AEC457176A167F2E7BD44AED0AEC23452363DDF','startup_settle_seconds':20,'startup_stable_reads':3,'initial_cursor_range':[0,600],'preserved_v7_source_sha256':'7E911EA847C547BF612BD442D6F9C079F28AAAF5E9975942D595C981A77BE400','preserved_v6_source_sha256':'B59B19AA43DD31C12FB3C1CF5B006007564D9EA007B360768EFD3B0213F9CC75','native_execution_performed':False,'host_preflight_performed':False,'installed_all7_verified_at_prepare':True,'preserved_v4_source_sha256':'12A93D149F19B95A1CC7577FED0A356990C6F005B13059C160012917EAB9F04B','preserved_v5_source_sha256':PARENT_V5_SHA,'extra_wf2_snapshot_ticks':WF2_TICKS,'extra_he_snapshot_ticks':HE_TICKS,'selected_knife_control':{'tick':1549,'target':381,'source_subclass':1338637359,'item':519,'ordinary_steps':0},'installed_images_will_be_required_at_actual_preflight_and_launch':True,'gpu_visibility':'unproven','acceptance':False,
        'inventory_limit':'Source serialized inventory and runtime owner census are separate; no unqualified native vector layout read.',
        'body_limit':'Raw component58/A8 conjunction and interpolation readiness; predicate callback and GPU draw are unmeasured in this no-hook run.'}

def prepare(out,candidate,candidate_sha):
    require(sha(HERE/'run_backward_world_hud_diagnostic_14188_v2_EXECUTED_96BED.py')=='96BED4C4162DA261CBB907D8C20F575BE5411E1DB8D36642927C2FD599AEB506','Executed V2 ancestry changed')
    require(sha(HERE/'run_corrected_combined_noimage_14188_v14.py')=='04C357817386934595B192DD436E001D6560A79BCDDFC0885C34B0A348412841','Frozen Noimage14 parent changed')
    p=_parent_prepare(out,candidate,candidate_sha)
    p['schema']='owned-backward-world-hud-diagnostic-plan.14188.v3'
    p['pins'][str(HERE/'run_corrected_combined_noimage_14188_v14.py')]='04C357817386934595B192DD436E001D6560A79BCDDFC0885C34B0A348412841'
    p['diagnostic_schedule']=[{'anchor':7750,'tick':tick,'target':target} for tick in [1549,1557,145,146] for target in [298,381]]
    p['source_expected']={str(t):{str(i):r for i,r in expected_at(t).items()} for t in [1549,1557,145,146]}
    p.update(stage_order=['startup_bounded_pause','eight_independent_backward_seek_world_HUD_snapshots'],groups=[],checkpoint_seeks=[],routine_timeout_seconds=1800,
        full_playback_required=False,ordinary_seam_measured=False,EOF_measured=False,acceptance=False,owned_collection_cap=16,global_HUD_collection_cap=64)
    p['pins'][str(HERE/'run_backward_world_hud_diagnostic_14188_v1.py')]='A01C1686BB887DF34B78C7BC98F6EFEECAE794B9EAEE6B587625A19A17F258C6'
    p['launch_fps_max_requested']=256
    p['launch_fps_setting_is_diagnostic_not_fix']=True
    p['pins'][str(HERE/'run_backward_world_hud_diagnostic_14188_v2_EXECUTED_96BED.py')]='96BED4C4162DA261CBB907D8C20F575BE5411E1DB8D36642927C2FD599AEB506'
    p['presentation_refusals_are_diagnostic_only']=True
    return p

def collect_backward_schedule(nc,helper,sess,plan,receipt,select,observe,snapshot):
    for number,row in enumerate(plan['diagnostic_schedule']):
        anchor,tick,target=row['anchor'],row['tick'],row['target']
        require(anchor==7750 and tick in [1549,1557,145,146] and target in [298,381] and anchor>tick,'Backward diagnostic schedule differs')
        sess.assert_owned();a=helper.seek_paused_tick(nc,anchor)
        receipt.setdefault('backward_seek_receipts',[]).append({'stage':'anchor','number':number,'requested_tick':anchor,'raw_receipt':a})
        require(a['readbacks']==[anchor,anchor],'Fresh high anchor arrival differs')
        exact_tick(nc,anchor);sess.assert_owned()
        b=helper.seek_paused_tick(nc,tick)
        receipt['backward_seek_receipts'].append({'stage':'measurement','number':number,'requested_tick':tick,'raw_receipt':b})
        require(b['readbacks']==[tick,tick],'Fresh backward measurement arrival differs')
        exact_tick(nc,tick);sess.assert_owned()
        receipt.setdefault('selectors',[]).append(select(nc,tick,target,sess.assert_owned,lambda label:observe(number,target,label)))
        snapshot(tick,target,'backward-'+str(tick)+'-target-'+str(target))

def owned_collections(readback,cap,global_cap):
    summary=readback['target'];pawn=summary['pawn_full_handle'];active=summary['active']['identity']['handle']
    weapons=[r for r in readback['after']['world_weapons'] if (r['presentation']['owner'] or {}).get('handle')==pawn]
    handles={r['identity']['handle'] for r in weapons}
    global_proxies=readback['after']['hud_models']
    require(len(global_proxies)<=global_cap,'Global HUD diagnostic cap exceeded')
    proxies=[r for r in readback['after']['hud_models'] if (r['presentation']['owner'] or {}).get('handle') in handles|{pawn}]
    live_pawn_handles={r['pawn']['handle'] for r in readback['after']['player_pawns']}
    live_weapon_handles={r['identity']['handle'] for r in readback['after']['world_weapons']}
    unmatched=[r for r in global_proxies if not (r['presentation']['owner'] or {}).get('valid') or (r['presentation']['owner'] or {}).get('handle') not in live_pawn_handles|live_weapon_handles]
    require(len(weapons)<=cap and len(proxies)<=cap,'Selected-owner world/HUD cap exceeded')
    require(len(handles)==len(weapons) and active in handles,'Owned weapon identity list incomplete/duplicate')
    return {'pawn_full_handle':pawn,'active_full_handle':active,'all_owned_world_weapons':weapons,'all_owned_HUD_proxies':proxies,
        'global_CS2HUD_proxies_including_null_stale_owners':global_proxies,'unmatched_CS2HUD_owner_rows':unmatched,'global_cap':global_cap,
        'coverage_limit':'Frozen reader enumerates C_CS2HudModelWeapon/Arms globally, including invalid owners; legacy C_CSGOViewModel classes are not explicitly sampled.',
        'cap_per_collection':cap,'HUD_proxy_existence_is_not_visibility':True,'physical_attachment_classification':'unmeasured','GPU_visibility':'unproven'}

def exact_tick(nc,tick):
    a=nc.stable_tick(3,8);b=nc.stable_tick(3,8)
    require(type(a) is int and type(b) is int and a==b==tick,'Public cursor differs')
    return {'stable_exact':True,'demo_tick_reads':[a,b]}
def ordinary_step(nc,tick,assert_owned):
    assert_owned();before=exact_tick(nc,tick-1);reply=nc.command(['demo_step_tick 1'],timeout=10)
    after=exact_tick(nc,tick);assert_owned()
    return {'before':before,'command':'demo_step_tick 1','reply':reply,'after':after,'corrective_seek':False}
def classify(rtti):
    m=re.fullmatch(r'\.\?AVC_(\w+)@@',rtti)
    require(m is not None,'Unknown runtime weapon RTTI');return 'C'+m[1]
def numeric_checks(readback,expected):
    require(readback['comparison']['verified'] is True,'World identity/presentation two-pass failed')
    rows={r['source_pawn']:r for r in readback['actor_summaries']};require(set(rows)==set(ROSTER),'Actor coverage incomplete')
    failures=[];comparisons=[]
    for index in ROSTER:
        r=rows[index];e=expected[str(index)] if str(index) in expected else expected[index]
        if not r['qualified']:failures.append({'pawn':index,'reason':r['failure']});continue
        s=r['summary'];active=s['active'];actual=classify(active['rtti'])
        checks={'class_equal':load(AUDITOR,'active_presentation_class').same_class(active,e,int(readback.get('client_module_base','0x0'),0))['equal'],'active_scene_owner_exact':active['presentation']['scene_owner']==active['identity']['entity'],
            'active_owner_exact':active['presentation']['owner']['handle']==s['pawn_full_handle'],
            'model_nonempty':bool(active['presentation']['scene_model_name']),
            'subclass_equal':active.get('econ_identity',{}).get('subclass_id')==int(e['subclass_id'])}
        # A knife variant is verified whenever that actor's native owner census
        # includes a knife; this never guesses an inactive weapon's visibility.
        owned=[active,*s['inactive_same_owner']]
        for item in owned:
            if index in (298,381) and classify(item['rtti'])=='CKnife':
                checks['knife_item_'+str(item['identity']['handle'])]=item.get('econ_identity',{}).get('item_definition_index')=={298:516,381:519}[index]
        comparisons.append({'pawn':index,'source_class':e['weapon_class'],'actual_class':actual,'checks':checks,
            'HUD_match':s['HUD_match_measured'],'inactive_count':len(s['inactive_same_owner']),
            'detached_inactive_count':len(s['detached_inactive_same_owner'])})
        if not all(checks.values()):failures.append({'pawn':index,'checks':checks})
    return {'pass':not failures,'comparisons':comparisons,'failures':failures,'GPU_draw':'unproven',
        'multiple_hand_weapon_limit':'Census records exact active/HUD owner and detached inactive states; hand attachment and pixel multiplicity require qualified attachment/draw consumer evidence.'}
def presentation_verdict(receipt):
    base=receipt.get('snapshots',[]);extra=receipt.get('extra_wf2_snapshots',[]);he=receipt.get('extra_he_snapshots',[]);knife=receipt.get('selected_knife_snapshot')
    require([r['tick'] for r in base]==[145,146,1315,1316,1317,1549,1548,1549,1550],'Preserved nine base snapshots differ')
    require([r['tick'] for r in extra]==WF2_TICKS,'WF2 six snapshots differ')
    require([r['tick'] for r in he]==HE_TICKS and all(r['target']==326 for r in he),'HE eight selected326 snapshots differ')
    require(knife is not None and knife['tick']==1549 and knife['target']==381,'Selected Ursus control missing')
    rows=[*base,*extra,knife,*he];failed=[]
    for row in rows:
        p=row['checks']['presentation_prerequisites']
        if not (row['checks']['pass'] and p['HUD_model_and_owner_consistency_pass'] is True and p['all10_CPU_body_prerequisites_pass'] is True):failed.append({'path':row['path'],'tick':row['tick'],'selected_source_pawn':p['selected_source_pawn'],'HUD_pass':p['HUD_model_and_owner_consistency_pass'],'CPU_body_prerequisites_pass':p['all10_CPU_body_prerequisites_pass']})
    return {'pass':not failed,'snapshot_count':len(rows),'failed':failed,'all_samples_retained_before_verdict':True,'GPU_visibility':'unproven','multiple_physical_hand_weapons_measured':False,'acceptance':False}
def select_chase(nc,tick,target,assert_owned,observe):
    baseline=observe('baseline');attempts=[];end=time.monotonic()+240
    for i in range(16):
        require(time.monotonic()<end,'Chase selector deadline')
        assert_owned();exact_tick(nc,tick)
        commands=['spec_mode 3'] if i==0 else ['spec_next','spec_mode 3']
        reply=nc.command(commands,timeout=8);exact_tick(nc,tick);r=observe('attempt-'+str(i))
        obs=r['observer_camera']['local_current_pawn']['observer'];desired=r['desired_target_identity']
        t=obs.get('target',{});match=(obs.get('mode_u8')==3 and t.get('status')=='qualified_full_handle' and
            t.get('handle')==desired['handle'] and t.get('identity',{}).get('handle')==desired['handle'] and desired['handle']&0x7fff==target)
        attempts.append({'commands':commands,'reply':reply,'actual_target':t.get('handle'),'mode':obs.get('mode_u8'),'matched':match})
        if match:return {'pass':True,'baseline':baseline,'attempts':attempts,'scope':'Diagnostic chase selection only; does not modify DEM or reproduce user external camera.'}
    raise ValueError('Exact mode3 pawn not selected within16attempts')
def attach_fast_ownership_queries(nc,out):
    require(sha(FAST_GUARD)==FAST_GUARD_SHA,'Ownership query adapter changed before installation')
    backend=load(FAST_GUARD,'exact_fast_owned_queries')
    cls=type(nc.session);method=cls.assert_owned
    cells=dict(zip(method.__code__.co_freevars,[c.cell_contents for c in (method.__closure__ or ())]))
    helper_module=cells.get('helper');require(helper_module is not None,'Pinned natural-exit wrapper helper closure absent')
    outer,inner,namespace,base=backend.resolve_guard_namespace(helper_module)
    require(outer is method and helper_module.Session is cls,'Resolved guard factory differs from actual session')
    old_ticks=namespace['process_start_utc_ticks'];old_query=base.ps_json
    worker=backend.CimWorker(executable=WORKER_EXE)
    try:
        row=backend.install_fast_guard(helper_module,worker)
        installed_ticks=namespace['process_start_utc_ticks']
        require(cls.assert_owned is method,'Session ownership guard function replaced')
        row.update({'worker_executable_sha256':sha(WORKER_EXE),'adapter_sha256':FAST_GUARD_SHA,'owner_checks_weakened':False})
        write(out/'ownership-query-worker-installed.json',row)
    except BaseException:
        # Installation is atomic in the adapter. Restore our own backend only.
        if namespace.get('process_start_utc_ticks') is not old_ticks and getattr(namespace.get('process_start_utc_ticks'),'__module__',None)==backend.__name__:namespace['process_start_utc_ticks']=old_ticks
        if base.ps_json==worker.query_json:base.ps_json=old_query
        if getattr(helper_module,'_fast_guard_14188_installed',False):delattr(helper_module,'_fast_guard_14188_installed')
        worker.close();raise
    original_close=nc.close
    finished=False
    def final_close():
        nonlocal finished
        if finished:return
        errors=[];result={'socket_close_error':None,'backend_identity_verified':False}
        try:
            try:original_close()
            except BaseException as ex:
                result['socket_close_error']={'type':type(ex).__name__,'message':str(ex)};errors.append(ex)
            try:
                require(cls.assert_owned is method and namespace['process_start_utc_ticks'] is installed_ticks and base.ps_json==worker.query_json,'Owned query backend changed outside this adapter')
                result['backend_identity_verified']=True
            except BaseException as ex:
                errors.append(ex);result['backend_identity_error']={'type':type(ex).__name__,'message':str(ex)}
        finally:
            # Never overwrite an unrelated query backend, but always retire
            # our own worker, even when socket/identity validation failed.
            if namespace.get('process_start_utc_ticks') is installed_ticks:namespace['process_start_utc_ticks']=old_ticks
            if base.ps_json==worker.query_json:base.ps_json=old_query
            if getattr(helper_module,'_fast_guard_14188_installed',False):delattr(helper_module,'_fast_guard_14188_installed')
            result['inherited_queries_restored']=namespace.get('process_start_utc_ticks') is old_ticks and base.ps_json is old_query
            result['session_guard_method_unchanged']=cls.assert_owned is method and getattr(method,'_v4_original_assert',None) is inner
            try:result.update(worker.close())
            except BaseException as ex:
                errors.append(ex);result['worker_close_error']={'type':type(ex).__name__,'message':str(ex)}
            finished=True
            write(out/'ownership-query-worker-exit.json',result)
        if errors:raise errors[0]
        require(result['inherited_queries_restored'] and result['session_guard_method_unchanged'],'Inherited ownership query restoration failed')
    nc.close=final_close
    return original_close

def refresh_owned_connection(nc,transaction_close):
    # Establish the fresh owned socket while the previous socket can still
    # receive asynchronous EOF/fatal messages during the ownership census.
    replacement=type(nc)(nc.session)
    try:replacement.connect()
    except BaseException:
        replacement.close();raise
    new_socket=replacement.sock
    require(new_socket is not None,'Fresh connection absent')
    try:
        if nc.sock is not None:
            try:return nc.drain(0.05)
            finally:transaction_close()
        return ''
    finally:
        nc.sock=new_socket;replacement.sock=None

def record_console_commands(nc,out,assert_owned):
    original=nc.command;counter=0
    transaction_close=attach_fast_ownership_queries(nc,out)
    def command(commands,timeout=5.0):
        nonlocal counter
        counter+=1;path=out/('console-command-'+str(counter).zfill(5)+'.json')
        row={'commands':list(commands),'timeout':timeout,'reply':None,'error':None,
             'pre_dispatch_unsolicited':'','fresh_connection':False,'dispatch_count':0}
        try:
            # Both connections overlap; old output remains diagnostics only.
            row['pre_dispatch_unsolicited']=refresh_owned_connection(nc,transaction_close)
            row['overlapping_connection_handoff']=True
            row['fresh_connection']=True
            row['dispatch_count']=1
            original_drain=nc.drain;raw_reads=[]
            def diagnostic_drain(seconds):
                text=original_drain(seconds);raw_reads.append(text);return text
            nc.drain=diagnostic_drain
            try:row['fresh_connection_reply']=original(commands,timeout=timeout)
            finally:
                nc.drain=original_drain
                row['fresh_transport_raw_read']=''.join(raw_reads)
            row['reply']=row['fresh_connection_reply']
            # Original command parsing returns only text before its echo. Keep
            # post-echo EOF/fatal text for diagnostics, never tick/ack parsing.
            nc.last_transport_unsolicited=row['pre_dispatch_unsolicited']+row['fresh_transport_raw_read']
        except BaseException as ex:
            row['error']={'type':type(ex).__name__,'message':str(ex)};write(path,row);raise
        # Preserve raw output before caller parsing or the post-ownership gate.
        write(path,row);assert_owned();return row['reply']
    nc.command=command
    original_stable=nc.stable_tick;stable_counter=0
    def stable_tick(reads=3,timeout=10.0):
        nonlocal stable_counter
        # The inherited seek helper requests 3 polls in five seconds. Full
        # process ownership checks make that shorter than 3 transactions.
        # Use the already-established eight-second read budget for that exact
        # request only; preserve three equal polls and every other deadline.
        effective=8 if type(reads) is int and reads==3 and timeout==5 else timeout
        if effective==timeout:return original_stable(reads,timeout)
        stable_counter+=1;path=out/('stable-read-budget-'+str(stable_counter).zfill(4)+'.json')
        row={'reads':reads,'requested_seconds':timeout,'effective_seconds':effective,'result':None,'error':None}
        try:
            row['result']=original_stable(reads,effective)
        except BaseException as ex:
            row['error']={'type':type(ex).__name__,'message':str(ex)};write(path,row);raise
        write(path,row);return row['result']
    nc.stable_tick=stable_tick

def dispatch_playdemo(nc,helper,demo,assert_owned,out,label,commands):
    assert_owned();initial=nc.command(commands,timeout=30)
    write(out/(label+'-initial-reply.json'),{'commands':commands,'reply':initial})
    assert_owned();drained='';reply=initial
    if not helper.demo_loaded(reply,demo):
        # Match the frozen launch helper: one dispatch, then a bounded receive only.
        drained=nc.drain(2.0)
        write(out/(label+'-drain-reply.json'),{'seconds':2.0,'reply':drained})
        assert_owned();reply+=drained
    row={'initial_reply':initial,'drain_reply':drained,'combined_reply':reply,'playdemo_dispatches':1,'basename_acknowledged':helper.demo_loaded(reply,demo)}
    write(out/(label+'-acknowledgement.json'),row)
    require(row['basename_acknowledged'],label+' acknowledgement differs after one dispatch and bounded drain')
    return reply

def pause_first_load(nc,helper,demo,sess,out):
    """Establish one bounded startup pause, then resume the same early owned load."""
    sess.assert_owned();data=sess.data
    require(data.get('demo_path')==str(demo) and data.get('demo_sha256_pin','').upper()==sha(demo),'First loaded candidate path/hash differs')
    require(type(data.get('paused_after_load_demo_tick')) is int and data['paused_after_load_demo_tick']==0,'Helper did not admit fresh paused tick0')
    # The launch helper's slow-motion three fast reads can falsely look held.
    # Use the existing bounded-step pause contract; do not reload or seek.
    token=data.get('owner_token');require(isinstance(token,str) and token,'Fresh owner token absent')
    hold_marker='NOIMAGE_STARTUP_STEP_'+hashlib.sha256((token+'\n'+str(demo)).encode()).hexdigest()[:24]
    hold_commands=['demo_step_tick 1','echo '+hold_marker]
    hold_reply=nc.command(hold_commands,timeout=8);sess.assert_owned()
    write(out/'first-load-startup-step-initial-reply.json',{'commands':hold_commands,'reply':hold_reply,'bounded_step_dispatches':1,'playdemo_dispatches':0})
    hold_drain=''
    if hold_reply.count(hold_marker)==0:
        hold_drain=nc.drain(2.0);sess.assert_owned()
        write(out/'first-load-startup-step-drain-reply.json',{'seconds':2.0,'reply':hold_drain})
    hold_count=(hold_reply+hold_drain).count(hold_marker)
    hold={'commands':hold_commands,'initial_reply':hold_reply,'drain_reply':hold_drain,'bounded_step_dispatches':1,'playdemo_dispatches':0,'fresh_marker':hold_marker,'fresh_marker_count':hold_count,'pause_contract':'demo_step_tick plays one bounded tick and pauses','independent_paused_state_readback':None}
    write(out/'first-load-startup-step-acknowledgement.json',hold)
    require(hold_count==1,'Fresh startup bounded-step marker acknowledgement differs')
    settled=nc.stable_tick(3,20);sess.assert_owned()
    write(out/'first-load-startup-settled.json',{'helper_claimed_paused_tick':data['paused_after_load_demo_tick'],'observed_stable_tick':settled,'startup_settle_seconds':20,'startup_stable_reads':3,'allowed_initial_cursor_range':[0,600]})
    require(type(settled) is int and 0<=settled<=600,'Stable initial cursor outside existing full-play early range')
    initial=exact_tick(nc,settled);sess.assert_owned()
    text=nc.command(['demo_marktick'],timeout=8)
    write(out/'first-load-fresh-tick-ack.json',{'commands':['demo_marktick'],'reply':text,'stable_reads':initial})
    sess.assert_owned();matches=re.findall(r"Marked tick\s+(-?\d+)\s+in '([^'\r\n]+)'",text)
    require(len(matches)==1 and int(matches[0][0])==settled and Path(matches[0][1])==demo,'Fresh exact candidate settled-tick acknowledgement differs')
    confirmed=exact_tick(nc,settled);sess.assert_owned()
    row={'startup_bounded_step':hold,'actual_initial_tick':settled,'stable_initial_cursor':initial,'stable_cursor_after_fresh_ack':confirmed,'fresh_tick_ack':text,'helper_claimed_paused_tick':data['paused_after_load_demo_tick'],'resume_dispatches':0,'playdemo_dispatches':0}
    write(out/'startup-pause-acknowledgement.json',row)
    return row

def restart_paused(nc,helper,demo,assert_owned,out):
    reply=dispatch_playdemo(nc,helper,demo,assert_owned,out,'post-eof-restart',[helper.playdemo_command(demo)])
    end=time.monotonic()+45;progress=[]
    while time.monotonic()<end:
        assert_owned();text=nc.command(['demo_marktick'],timeout=8)
        ticks=re.findall(r'Marked tick\s+(-?\d+)\s+in',text)
        if len(ticks)==1:
            tick=int(ticks[0]);progress.append(tick)
            if 1<tick<600:break
        time.sleep(.1)
    else:raise ValueError('Post-EOF restart did not reach fresh early progress')
    pause_reply=nc.command(['demo_pause'],timeout=8);held=nc.stable_tick(3,8)
    require(type(held) is int and 1<held<600,'Post-EOF pause is outside fresh early cursor')
    exact_tick(nc,held);assert_owned()
    return {'reply':reply,'progress':progress,'pause_reply':pause_reply,'paused_tick':held,'fresh_restart':True}

def diagnostic_checks(readback,expected):
    comparison=readback['comparison']
    if comparison['verified'] is not True:
        return {'pass':False,'raw_unqualified_comparison':comparison,
            'scope':'Retained diagnostic observation; no stable-census or presentation qualification',
            'presentation_prerequisites':{'pass':False,'qualified':False,'auditor_invoked':False,
                'reason':'Stable typed census required','raw_unqualified_comparison':comparison}}
    checks=numeric_checks(readback,expected)
    try:
        presentation=load(AUDITOR,'active_presentation_audit').audit(readback)
    except ValueError as error:
        presentation={'pass':False,'qualified':False,'auditor_invoked':True,
            'error_type':type(error).__name__,'error':str(error),
            'scope':'Retained typed presentation-auditor refusal; no presentation qualification'}
        checks['pass']=False
    checks['presentation_prerequisites']=presentation
    return checks

def execute(plan_path,plan_sha):
    require(sha(plan_path)==plan_sha.upper(),'Explicit plan hash differs');plan=json.loads(plan_path.read_text())
    require(prepare(Path(plan['output']),Path(plan['candidate']),plan['candidate_sha256'])==plan,'Current prepared contract differs')
    demo=Path(plan['candidate']);out=Path(plan['output']);out.mkdir();wrapper=load(OWNED,'active_noimage_helper');helper=wrapper.load_helper()
    receipt={'schema':'owned-backward-world-hud-diagnostic-run.14188.v3','plan_sha256':plan_sha,'pins':plan['pins'],'images':0,'acceptance':False,'snapshots':[],'closed':False}
    deadline=time.monotonic()+plan['routine_timeout_seconds'];attempted=False;failure=None;handle=None
    def remaining():require(time.monotonic()<deadline,'Routine deadline');return deadline-time.monotonic()
    base=[sys.executable,str(OWNED),'--out',str(out),'--demo',str(demo),'--demo-sha256',plan['candidate_sha256'],'--port',str(PORT)]
    def call(argv,label):
        remaining();p=subprocess.run(argv,capture_output=True,text=True)
        write(out/(label+'-invocation.json'),{'argv':argv,'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr})
        require(p.returncode==0,label+' failed');return p
    def snapshot(tick,target,label):
        exact_tick(nc,tick);sess.assert_owned()
        path=out/(label+'.json');call([sys.executable,str(READER),'--pid',str(sess.data['cs2_pid']),
            '--expected-process-start-utc-ticks',str(sess.data['expected_process_start_utc_ticks']),
            '--owner-token',sess.data['owner_token'],'--target-index',str(target),'--output',str(path)],label+'-read')
        r=json.loads(path.read_text());exact_tick(nc,tick)
        checks=diagnostic_checks(r,plan['source_expected'][str(tick)])
        require(r['observer_target_is_census_target'] and r['observer_camera']['local_current_pawn']['observer'].get('mode_u8')==3,'Controlled chase target differs')
        row={'tick':tick,'target':target,'path':str(path),'sha256':sha(path),'checks':checks}
        row['owned_collections']=owned_collections(r,plan['owned_collection_cap'],plan['global_HUD_collection_cap'])
        row['diagnostic_only']=True
        receipt['snapshots'].append(row)
        return r
    try:
        call([str(PW),'-NoProfile','-File',str(CENSUS),'-Output',str(out/'before-host.json')],'before-host')
        require(not any(p.exists() for p in (helper.LOOKAT,helper.HOOK_LOG,helper.HOOK_OUTPUT)),'Stale private recorder/config blocks launch')
        call(base+['preflight'],'preflight');attempted=True;call(base+['launch','--fps-max',str(plan['launch_fps_max_requested'])],'launch')
        sess=helper.Session(out,PORT);sess.assert_owned();receipt['owner']=dict(sess.data)
        kernel=C.WinDLL('kernel32',use_last_error=True);kernel.OpenProcess.argtypes=[W.DWORD,W.BOOL,W.DWORD];kernel.OpenProcess.restype=W.HANDLE
        kernel.GetExitCodeProcess.argtypes=[W.HANDLE,C.POINTER(W.DWORD)];kernel.CloseHandle.argtypes=[W.HANDLE]
        handle=kernel.OpenProcess(0x1000|0x100000,False,sess.data['cs2_pid']);require(bool(handle),'Cannot retain owned exit handle')
        nc=helper.NetCon(sess)
        try:
            nc.connect()
            record_console_commands(nc,out,sess.assert_owned)
            receipt['startup_pause']=pause_first_load(nc,helper,demo,sess,out)
            sess.assert_owned();fps_reply=nc.command(['fps_max'],timeout=8);sess.assert_owned()
            receipt['controlled_launch_fps']={'launch_fps_max_requested':plan['launch_fps_max_requested'],'query_commands':['fps_max'],'raw_reply':fps_reply,'query_dispatches':1,'fix_claim':False}
            write(out/'controlled-launch-fps-readback.json',receipt['controlled_launch_fps'])
            def observe(number,target,label):
                path=out/('selector-'+str(number)+'-'+label+'.json')
                call([sys.executable,str(READER),'--pid',str(sess.data['cs2_pid']),
                    '--expected-process-start-utc-ticks',str(sess.data['expected_process_start_utc_ticks']),
                    '--owner-token',sess.data['owner_token'],'--target-index',str(target),
                    '--observer-only','--output',str(path)],path.stem+'-read')
                return json.loads(path.read_text())
            collect_backward_schedule(nc,helper,sess,plan,receipt,select_chase,observe,snapshot)
            require([(r['tick'],r['target']) for r in receipt['snapshots']]==[(r['tick'],r['target']) for r in plan['diagnostic_schedule']],'Eight diagnostic snapshots incomplete')
            receipt['diagnostic_collection_complete']=True
            receipt['all_source_identity_checks_pass']=all(r['checks']['pass'] for r in receipt['snapshots'])
            receipt['ordinary_seam_measured']=False;receipt['full_playback_measured']=False;receipt['GPU_visibility']='unproven'
        finally:nc.close()
    except BaseException as ex:
        failure=ex;receipt['failure']={'type':type(ex).__name__,'message':str(ex),'traceback':traceback.format_exc()}
    finally:
        if attempted and (out/'session.json').exists():
            try:
                # Reuse only the reviewed gentle quit/absence/finish utility;
                # its force-finish branch is gated by all game process absence.
                require(sha(CLOSURE)==CLOSURE_SHA,'Closure utility changed before quit')
                utility=load(CLOSURE,'noimage_graceful_closure')
                receipt['cleanup']=utility.graceful_release(out,SimpleNamespace(HELPER=OWNED,DEMO=demo,DEMO_SHA256=plan['candidate_sha256'],HLAE=helper.HLAE),helper,timeout=15)
                code=W.DWORD();require(handle is not None and kernel.GetExitCodeProcess(handle,C.byref(code)),'Owned exit code unavailable')
                receipt['owned_exit_code']=code.value;require(code.value==0,'Owned process abnormal exit')
                receipt['closed']=True
            except BaseException as ex:receipt['cleanup_failure']={'type':type(ex).__name__,'message':str(ex)}
        if handle:kernel.CloseHandle(handle)
        if receipt['closed']:
            drain_end=time.monotonic()+180;samples=[]
            try:
                while True:
                    path=out/('post-host-'+str(len(samples))+'.json')
                    p=subprocess.run([str(PW),'-NoProfile','-File',str(CENSUS),'-Output',str(path)],capture_output=True,text=True)
                    write(out/(path.stem+'-invocation.json'),{'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr})
                    require(path.exists(),'Post-census query failed without retained report')
                    state=json.loads(path.read_text(encoding='utf-8-sig'));samples.append({'path':str(path),'sha256':sha(path),'report':state})
                    receipt['post_host_census_samples']=samples
                    if p.returncode==0 and state['occupancy_and_known_baselines_clear'] is True:break
                    require(not state['apps'] and all(b['matches'] for b in state['baselines']) and state['latest_all_nvidia_provider_event']['id']==153 and state['latest_all_nvidia_provider_event']['record_id']==76139,'Post-run host baseline/app mismatch')
                    require(state['ports'] and all(type(r['OwningProcess']) is int and r['OwningProcess']==0 and (type(r['State']) is int and r['State']==11 or r['State']=='TimeWait') for r in state['ports']),'Post-run non-inert endpoint or query failure')
                    require(time.monotonic()<drain_end,'Post-run TIME_WAIT did not drain within180seconds');time.sleep(5)
                receipt['post_host_clear']=True
            except BaseException as ex:receipt['post_host_failure']={'type':type(ex).__name__,'message':str(ex)}
        write(out/'validation-receipt.json',receipt)
    if failure:raise failure
    require(receipt['closed'] and receipt.get('post_host_clear') is True,'Graceful normal cleanup/full host clear unproved')
    return receipt
def main():
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path);p.add_argument('--plan',type=Path,required=True)
    p.add_argument('--candidate',type=Path);p.add_argument('--candidate-sha256')
    p.add_argument('--execute',action='store_true');p.add_argument('--plan-sha256');a=p.parse_args()
    if not a.execute:
        require(a.out is not None,'Prepare requires absent direct C scratch child --out');require(a.candidate is not None and a.candidate_sha256 is not None,'Prepare requires explicit final candidate path/SHA');plan=prepare(a.out,a.candidate,a.candidate_sha256);write(a.plan,plan)
        print(json.dumps({'plan':str(a.plan),'sha256':sha(a.plan),'native_execution':False}));return
    require(bool(a.plan_sha256),'Execute requires explicitly pinned plan hash');execute(a.plan,a.plan_sha256)
if __name__=='__main__':main()
