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
OWNED=HERE/'owned_passive_pose_helper_14188_v2.py';READER=HERE/'read_owned_world_14188_v2.py'
OWNED_SHA='699B8238C64646487B9E33A8898A90B20FCC57AC2410678479E960D6AA816BF6'
PASSIVE_INPUTS=HERE/'passive-recorder-inputs-v3.json'
PASSIVE_INPUTS_SHA='A4145E495AD1E8CF3C00F8FDE2838082A544841E6E19493FBEFDBDEEAA8DA27E'
CENSUS=Path('H:/ag2-parity/native-finalization-20260930/clean-cs2-recovery-control-v3/collect_conversion_lane_census_14188_v4_event76277.ps1')
CENSUS_SHA='32ACACB923CFB94DCA0FFA483A1ACA464C5134023701E55C8153B9A11D7B9B28'
RECOVERY_MANIFEST=ROOT/'reports/build-transition-14188-20261001/clean-recovery-diagnostic-manifest-v1/manifest-event76277-current.json'
RECOVERY_MANIFEST_SHA='1B5B2967B3BBA2293E5E86690ADEF05681400206432EC7754238CEB87578218B'
PW=Path('C:/Program Files/PowerShell/7/pwsh.exe');PORT=31402;LAST=7859
NAMED_SELECTOR_PATH=HERE/'select_reciprocal_named_chase_14188_v3.py'
NAMED_SELECTOR_SHA='9645E3CFE2C81A55E24F8BADF7D40D8B4B944B3CD24F5CF420550567697CD024'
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
FINAL_GRAFT_MANIFEST=ROOT/'reports/build-transition-14188-20261001/wb326-opening-inventory-v10/final-graft-wB-replacement-manifest-v1.json'
FINAL_GRAFT_MANIFEST_SHA='2C4B56C1DD279D3A3D3CC1CF5741D269D2E8541F2D203D0814ED015F6BC783D6'
FINAL_EXECUTION=SCRATCH/'final-graft-cumulative-v6-wb326-v10/_executor/execution-receipt.json'
FINAL_EXECUTION_SHA='7314FCD9BB140FC29329B3333895998E097D9E3101AFF050EC489E8E0450C6AF'
FINAL_GRAFT_REPORT=SCRATCH/'final-graft-cumulative-v6-wb326-v10/wF2/graft-report.json'
FINAL_GRAFT_REPORT_SHA='AD9FE98BACDB68BB9F8BB244CDEFEE0EE74BD1BE1E83064166E9139A175BDF74'
PRESERVATION=SCRATCH/'wb326-preservation-audit-v1/report.json'
PRESERVATION_SHA='03F205A0284795CBF53F8CA62FAFAE039E893ECE372B890F5F55EE8849A804A0'
FINAL_DEMO_SHA='198F381A900A9A14AFE2822AB746A4F6462434D15960EC080D5406CC78A820B6'
BASE_DEMO=SCRATCH/'final-graft-cumulative-v6-wb326-v10/wF2/old-demo-engine-recipes.dem'
BASE_DEMO_SHA=FINAL_DEMO_SHA
DERIVED_WORK=SCRATCH/'awp-sequence-age-applied-198f-v1'
DERIVED_DEMO=DERIVED_WORK/'awp-sequence-age-applied.dem'
DERIVED_DEMO_SHA='AC60548A843C222663E123997003F26BAFDC16B5B896841FAD8113E1A08EF3C9'
DERIVATION_ADAPTER=HERE/'run_cumulative_sequence_age_attachment_diagnostic_14188_v1.py'
DERIVATION_ADAPTER_SHA='C221D1C0C9700D7B33685730F9F3DA39FF636270CF7120EF3EC40DBF5DC72BFB'
DERIVATION_RECEIPT=ROOT/'reports/build-transition-14188-20261001/two-tick-geometry-cpu-checkpoint-v1/ac605-twofield-derivation-verified-v1.json'
DERIVATION_RECEIPT_SHA='93271E7A4940CFD2AD200CB9F566E14C0F0F59D92CA9E217436E2E7E68DADF9E'
PARENT_V16=HERE/'run_corrected_combined_noimage_14188_v16.py'
PARENT_V16_SHA='674C93E772D63B64FE9ADBBC5F8C238BB5BD0F94FD1EABA1D760DD873D12CC77'
def require(ok,msg):
    if not ok:raise ValueError(msg)
def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest().upper()
def load(p,name):
    s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
NAMED_SELECTOR=load(NAMED_SELECTOR_PATH,'noimage_named_selector_v3')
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
def admit_fresh_graft(candidate,candidate_sha):
    require(sha(candidate)==FINAL_DEMO_SHA==candidate_sha.upper(),'Fresh 198F final candidate differs')
    require(sha(FINAL_GRAFT_MANIFEST)==FINAL_GRAFT_MANIFEST_SHA,'Fresh six-stage manifest changed')
    require(sha(FINAL_EXECUTION)==FINAL_EXECUTION_SHA,'Fresh six-stage execution receipt changed')
    require(sha(FINAL_GRAFT_REPORT)==FINAL_GRAFT_REPORT_SHA,'Fresh final-stage graft report changed')
    require(sha(PRESERVATION)==PRESERVATION_SHA,'Fresh preservation summary changed')
    manifest=json.loads(FINAL_GRAFT_MANIFEST.read_text(encoding='utf-8'))
    execution=json.loads(FINAL_EXECUTION.read_text(encoding='utf-8'))
    graft=json.loads(FINAL_GRAFT_REPORT.read_text(encoding='utf-8'))
    preservation=json.loads(PRESERVATION.read_text(encoding='utf-8'))
    require(execution.get('schema')=='final-graft-rebuild-execution.v2' and
            execution.get('status')=='completed_all_six_cpu_graft_stages' and
            execution.get('manifest_sha256')==FINAL_GRAFT_MANIFEST_SHA and
            execution.get('final_demo')==str(candidate) and execution.get('final_sha256')==FINAL_DEMO_SHA and
            execution.get('native_launch') is False and execution.get('acceptance_passed') is False,
            'Fresh six-stage execution is not the exact closed CPU chain')
    stages=execution.get('stages',[])
    require([x.get('window') for x in stages]==['wB','wC','wD','wE','wF1','wF2'] and
            all(x.get('status')=='passed' for x in stages),'Fresh six-stage ordering/status differs')
    require(graft.get('final_demo')==str(candidate) and graft.get('final_sha256')==FINAL_DEMO_SHA and
            graft.get('weapon_input_gate_required') is True and graft.get('weapon_input_gate_advisory') is False and
            len(graft.get('weapon_input_gates',[]))==10 and graft.get('packet_lag')==1,
            'Fresh final graft report candidate/strict gate binding differs')
    require(preservation.get('candidate',{}).get('path')==str(candidate) and
            preservation.get('candidate',{}).get('sha256')==FINAL_DEMO_SHA and
            preservation.get('native_execution') is False and preservation.get('acceptance') is False,
            'Fresh preservation summary candidate/scope differs')
    report_pins={}
    for name,row in preservation.get('reports',{}).items():
        p=Path(row['path']);require(p.is_file() and sha(p)==row['sha256'],'Preservation child report changed: '+name)
        report_pins[str(p)]=row['sha256']
        child=json.loads(p.read_text(encoding='utf-8'))
        if name in ('motion','inventory','vectors'):
            require(child.get('pass') is True,'Preservation child did not pass: '+name)
        elif name=='events':
            ev=child.get('game_events',{})
            require(ev.get('source_count')==859 and ev.get('target_count')==859 and
                    ev.get('exact_tick_payload_matches')==859 and ev.get('missing_or_changed')==0 and
                    ev.get('added_or_changed')==0 and ev.get('same_payload_shifted')==0,
                    'Event preservation evidence differs')
        elif name=='outside_recipe_fields':
            require(child.get('all_nonrecipe_entity_fields_byte_identical') is True and
                    child.get('all_nonentity_network_messages_byte_identical') is True and
                    child.get('only_recipe_fields_changed') is True and
                    child.get('entity_lifecycles_equal') is True and
                    child.get('all_other_outer_frames_byte_identical') is True,
                    'Outside-recipe preservation evidence differs')
    require(set(preservation.get('reports',{}))=={'events','motion','inventory','vectors','outside_recipe_fields'},
            'Preservation report set incomplete')
    return {'schema':'fresh-six-stage-and-preservation-admission.14188.v1','candidate':str(candidate),
            'candidate_sha256':FINAL_DEMO_SHA,'manifest':str(FINAL_GRAFT_MANIFEST),'manifest_sha256':FINAL_GRAFT_MANIFEST_SHA,
            'execution_receipt':str(FINAL_EXECUTION),'execution_receipt_sha256':FINAL_EXECUTION_SHA,
            'final_graft_report':str(FINAL_GRAFT_REPORT),'final_graft_report_sha256':FINAL_GRAFT_REPORT_SHA,
            'preservation_report':str(PRESERVATION),'preservation_report_sha256':PRESERVATION_SHA,
            'preservation_children':report_pins,'stages':[x['window'] for x in stages],
            'native_playback_performed':False,'acceptance':False}
def verify_ac605_derivation():
    require(sha(DERIVATION_ADAPTER)==DERIVATION_ADAPTER_SHA,'Frozen exact two-field derivation adapter changed')
    require(sha(DERIVATION_RECEIPT)==DERIVATION_RECEIPT_SHA,'Frozen two-field derivation verification receipt changed')
    receipt=json.loads(DERIVATION_RECEIPT.read_text(encoding='utf-8'))
    require(receipt.get('schema')=='cumulative-sequence-age-derived-admission.14188.v1' and
            receipt.get('adapter_sha256')==DERIVATION_ADAPTER_SHA and
            receipt.get('base_sha256')==BASE_DEMO_SHA and receipt.get('derived_sha256')==DERIVED_DEMO_SHA and
            receipt.get('fields')==[[4,9],[4,10]] and receipt.get('target_ticks')==[1549,1701] and
            receipt.get('restore_tick')==1702 and receipt.get('applied_write_count')==308 and
            receipt.get('resident_changed_cells')==306 and receipt.get('all_other_raw_field_writes_equal') is True and
            receipt.get('all_nonentity_messages_equal') is True and receipt.get('entity_lifecycles_equal') is True and
            receipt.get('native_success_inherited') is False and receipt.get('physical_acceptance') is False,
            'Two-field derivation receipt scope/status differs')
    pins=receipt.get('source_pins',{})
    require(type(pins) is dict and len(pins)>=40,'Complete two-field source pin set is missing')
    for path,digest in pins.items():
        q=Path(path);require(q.is_file() and sha(q)==digest,'Two-field derivation input changed: '+path)
    require(sha(BASE_DEMO)==BASE_DEMO_SHA and sha(DERIVED_DEMO)==DERIVED_DEMO_SHA,'Exact 198F→AC605 DEM binding differs')
    return receipt

def admit_ac605_candidate(candidate,candidate_sha):
    candidate=Path(candidate)
    require(candidate.resolve()==DERIVED_DEMO.resolve() and candidate_sha.upper()==DERIVED_DEMO_SHA,
            'Only the exact derived AC605 diagnostic candidate is admitted')
    derivation=verify_ac605_derivation()
    base_admission=admit_fresh_graft(BASE_DEMO,BASE_DEMO_SHA)
    return {'schema':'ac605-derived-candidate-admission.14188.v1','candidate':str(DERIVED_DEMO),
            'candidate_sha256':DERIVED_DEMO_SHA,'base_six_stage_candidate':str(BASE_DEMO),
            'base_six_stage_sha256':BASE_DEMO_SHA,'base_six_stage_admission':base_admission,
            'two_field_derivation_receipt':str(DERIVATION_RECEIPT),
            'two_field_derivation_receipt_sha256':DERIVATION_RECEIPT_SHA,
            'two_field_derivation':derivation,'native_acceptance':False,'physical_acceptance':False}

def prepare(out, candidate, candidate_sha):
    require(sha(PARENT_V16)==PARENT_V16_SHA,'Frozen V16 full-validator parent changed')
    candidate=Path(candidate)
    derived_admission=admit_ac605_candidate(candidate,candidate_sha)
    fresh_graft=derived_admission['base_six_stage_admission']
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
    require(sha(NAMED_SELECTOR_PATH)==NAMED_SELECTOR_SHA,'Frozen reciprocal named selector V3 changed')
    parent_v14=HERE/'run_corrected_combined_noimage_14188_v14.py'
    require(sha(parent_v14)=='04C357817386934595B192DD436E001D6560A79BCDDFC0885C34B0A348412841','Frozen V14 parent changed')
    require(sha(CLOSURE)==CLOSURE_SHA,'Frozen gentle-closure utility changed')
    sys.path.insert(0,str(ROOT/'tools'))
    world=load(READER,'prepared_wa_world');world.build.verify_inputs();world.owned.observer.verify_inputs()
    require(sha(OWNED)==OWNED_SHA,'Frozen passive-owned helper V2 changed')
    require(sha(PASSIVE_INPUTS)==PASSIVE_INPUTS_SHA,'Frozen passive helper input receipt changed')
    require(sha(CENSUS)==CENSUS_SHA,'Current event76277 census V4 changed')
    require(RECOVERY_MANIFEST_SHA!='REPLACE_ME' and sha(RECOVERY_MANIFEST)==RECOVERY_MANIFEST_SHA,'Current controlled recovery manifest changed')
    recovery=json.loads(RECOVERY_MANIFEST.read_text(encoding='utf-8'))
    require(recovery.get('schema')=='clean-recovery-diagnostic-manifest.14188.v1' and recovery.get('admission_status')=='current_closed_recovery' and recovery.get('execution_allowed') is True and recovery.get('native_acceptance') is False and recovery.get('expected_nvidia_event_record_id')==76277 and recovery.get('required_runtime_settings')=={'fps_max':30,'windowed':True,'width':1280,'height':720} and recovery.get('artifacts',{}).get('census_collector',{}).get('path')==str(CENSUS) and recovery.get('artifacts',{}).get('census_collector',{}).get('sha256')==CENSUS_SHA,'Current closed recovery manifest/settings/census do not match')
    wrapper=load(OWNED,'prepared_passive_owned');helper=wrapper.load_helper(candidate,candidate_sha)
    passive_inputs=wrapper.verify_static();installed=wrapper.verify_installed_all7()
    require(installed.get('installed_all7_verified') is True,'Passive helper did not verify current installed all7')
    require(sha(AUDITOR)==AUDITOR_SHA,'Presentation auditor source differs');auditor=load(AUDITOR,'prepared_presentation_auditor');catalog=auditor.assets();asset_pins=auditor.verify_asset_inputs()
    paths=[Path(__file__),OWNED,PASSIVE_INPUTS,RECOVERY_MANIFEST,CENSUS,READER,world.RENDER_OBJECTS,AUDITOR,auditor.ASSETS,Path(catalog['items_game']['path']),Path(catalog['vpk']['path']),world.SCHEMA,world.SCHEMA_PROOF,world.READINESS,world.HISTORY,NAMED_SELECTOR_PATH,Path(NAMED_SELECTOR.NAMES),FINAL_GRAFT_MANIFEST,FINAL_EXECUTION,FINAL_GRAFT_REPORT,PRESERVATION,*[Path(x) for x in fresh_graft['preservation_children']],
        Path(world.build.__file__),Path(world.owned.__file__),Path(world.owned.observer.__file__),Path(world.census.__file__),parent_v14,
        Path(sys.modules[world.census.identity.__module__].__file__),PARENT_V16,candidate,BASE_DEMO,DERIVATION_ADAPTER,DERIVATION_RECEIPT,*[Path(x) for x in derived_admission['two_field_derivation']['source_pins']],SOURCE,CENSUS,wrapper.SOURCE,wrapper.INPUTS,Path(passive_inputs['package_manifest']['path']),Path(passive_inputs['installed_all7_manifest']['path']),*[Path(x) for x in passive_inputs['files']],CLOSURE,FAST_GUARD,WORKER_EXE]
    paths += [Path(x['compiled_DATA']['path']) for x in catalog['body_models'].values()]
    paths += [Path(x['compiled_DATA']['path']) for x in catalog['knife_variants'].values()]
    paths += [Path(catalog['m4s_exact_identity_branch']['compiled_DATA']['path'])]
    pins={str(p):sha(p) for p in paths};pins[str(PARENT_V5)]=PARENT_V5_SHA;pins[str(parent_v14)]=sha(parent_v14);pins.update(asset_pins);pins.update(world.build.verify_inputs())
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
    return {'schema':'corrected-combined-noimage-native-plan.14188.v17','output':str(out),'candidate':str(candidate),
        'candidate_sha256':sha(candidate),'pins':pins,'groups':schedules,'source_expected':{str(t):{str(i):r for i,r in expected_at(t).items()} for t in [145,146,1315,1316,1317,1548,1549,1550,*WF2_TICKS,*HE_TICKS]},
        'checkpoint_seeks':[600,2000,5200,3900,7750],'full_playback_last_tick':LAST,'full_playback_timeout_seconds':300,
        'routine_timeout_seconds':1800,'selector_timeout_seconds':240,'fast_exact_ownership_query_backend':True,'decorated_guard_factory_supported':True,'guard_initialization_within_socket_finally':True,'fresh_graft_admission':fresh_graft,'derived_candidate_admission':derived_admission,'preserved_v16_source_sha256':PARENT_V16_SHA,'preserved_v14_source_sha256':sha(HERE/'run_corrected_combined_noimage_14188_v14.py'),'named_selector_path':str(NAMED_SELECTOR_PATH),'named_selector_sha256':NAMED_SELECTOR_SHA,'expected_nvidia_event_record_id':76277,'fps_max':30,'runtime_settings_manifest':str(RECOVERY_MANIFEST),'runtime_settings_manifest_sha256':RECOVERY_MANIFEST_SHA,'runtime_settings':recovery['required_runtime_settings'],'census_path':str(CENSUS),'census_sha256':CENSUS_SHA,'owned_helper_path':str(OWNED),'owned_helper_sha256':OWNED_SHA,'derived_candidate_sha256':DERIVED_DEMO_SHA,'derivation_adapter_path':str(DERIVATION_ADAPTER),'derivation_adapter_sha256':DERIVATION_ADAPTER_SHA,'derivation_receipt_path':str(DERIVATION_RECEIPT),'derivation_receipt_sha256':DERIVATION_RECEIPT_SHA,'preserved_v12_source_sha256':'413FE065A145CC3914DCF0A842665ECB26FD81E71B6DEA40BCABFB3AB8268E29','stage_order':['continuous_full_playback','restart_progress_pause','five_checkpoint_seeks','ordinary_body_switch_seam_reads'],'all10_seam_body_and_weapon_reads':True,'direct_seek_1549_before_ordinary_control':True,'images_requested':False,
        'third_body_model_current_asset_admitted':True,'preserved_v8_source_sha256':'307EE5C79FE6734293606944C6B9672B4DC0C21780AD281CE15489DC312AB0D4','first_load_resume':True,'startup_bounded_step_required':True,'fresh_owned_connection_per_command':True,'seek_second_stable_read_requested_seconds':5,'seek_second_stable_read_effective_seconds':8,'seek_second_stable_reads':3,'preserved_v11_source_sha256':'1BB2718F0B0CCB1179C86E64E2FAFA6D8DBBC9CFA80BE855845079AA201B2C27','automatic_command_redispatch':False,'preserved_v10_source_sha256':'A79E8EE0A995F651B0A91FFEA8F105F74C0141EBC8C1244A1720C01C464D1BC5','startup_step_command':'demo_step_tick 1','preserved_v9_source_sha256':'9C98DC3BC3D4547DAF4142773AEC457176A167F2E7BD44AED0AEC23452363DDF','startup_settle_seconds':20,'startup_stable_reads':3,'initial_cursor_range':[0,600],'preserved_v7_source_sha256':'7E911EA847C547BF612BD442D6F9C079F28AAAF5E9975942D595C981A77BE400','preserved_v6_source_sha256':'B59B19AA43DD31C12FB3C1CF5B006007564D9EA007B360768EFD3B0213F9CC75','native_execution_performed':False,'host_preflight_performed':False,'installed_all7_verified_at_prepare':True,'preserved_v4_source_sha256':'12A93D149F19B95A1CC7577FED0A356990C6F005B13059C160012917EAB9F04B','preserved_v5_source_sha256':PARENT_V5_SHA,'extra_wf2_snapshot_ticks':WF2_TICKS,'extra_he_snapshot_ticks':HE_TICKS,'selected_knife_control':{'tick':1549,'target':381,'source_subclass':1338637359,'item':519,'ordinary_steps':0},'installed_images_will_be_required_at_actual_preflight_and_launch':True,'gpu_visibility':'unproven','acceptance':False,
        'inventory_limit':'Source serialized inventory and runtime owner census are separate; no unqualified native vector layout read.',
        'body_limit':'Raw component58/A8 conjunction and interpolation readiness; predicate callback and GPU draw are unmeasured in this no-hook run.'}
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
def select_chase(nc,tick,target,sess,out,names,observe,label):
    # Preserve the caller's stable tick gate and use only the reviewed
    # reciprocal-name/full-handle selector transaction.
    require(sha(NAMED_SELECTOR_PATH)==NAMED_SELECTOR_SHA,'Frozen reciprocal named selector V3 changed')
    return NAMED_SELECTOR.select(nc,tick,target,sess,out,names,observe,exact_tick,write,attempt_label=label)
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

def resume_first_load(nc,helper,demo,sess,out):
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
    token=data.get('owner_token');require(isinstance(token,str) and token,'Fresh owner token absent')
    marker='NOIMAGE_FIRST_RESUME_'+hashlib.sha256((token+'\n'+str(demo)).encode()).hexdigest()[:24]
    commands=['demo_timescale 1','demo_resume','echo '+marker]
    reply=nc.command(commands,timeout=8)
    write(out/'first-load-resume-initial-reply.json',{'commands':commands,'reply':reply,'resume_dispatches':1,'playdemo_dispatches':0})
    sess.assert_owned();drained=''
    if not re.search(r'(?m)^'+re.escape(marker)+r'\r?$',reply):
        drained=nc.drain(2.0);write(out/'first-load-resume-drain-reply.json',{'seconds':2.0,'reply':drained});sess.assert_owned()
    combined=reply+drained;count=len(re.findall(r'(?m)^'+re.escape(marker)+r'\r?$',combined))
    row={'startup_bounded_step':hold,'startup_bounded_step_applied':True,'fresh_tick_ack':text,'stable_initial_cursor':initial,'stable_cursor_after_fresh_ack':confirmed,'helper_claimed_paused_tick':data['paused_after_load_demo_tick'],'actual_initial_tick':settled,'startup_settle_seconds':20,'startup_stable_reads':3,'commands':commands,'initial_reply':reply,'drain_reply':drained,'combined_reply':combined,'resume_dispatches':1,'playdemo_dispatches':0,'fresh_resume_marker':marker,'fresh_resume_marker_count':count,'first_load_resume':True}
    write(out/'first-load-resume-acknowledgement.json',row)
    require(count==1,'Fresh once-only resume acknowledgement absent or duplicated')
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

def validate_prepared_plan(plan):
    require(plan.get('schema')=='corrected-combined-noimage-native-plan.14188.v17' and plan.get('preserved_v16_source_sha256')==PARENT_V16_SHA and
            plan.get('candidate')==str(DERIVED_DEMO) and plan.get('candidate_sha256')==DERIVED_DEMO_SHA and
            plan.get('derived_candidate_sha256')==DERIVED_DEMO_SHA and plan.get('checkpoint_seeks')==[600,2000,5200,3900,7750] and
            plan.get('full_playback_last_tick')==LAST and plan.get('expected_nvidia_event_record_id')==76277 and
            plan.get('runtime_settings')=={'fps_max':30,'windowed':True,'width':1280,'height':720} and
            plan.get('census_path')==str(CENSUS) and plan.get('census_sha256')==CENSUS_SHA and
            plan.get('images_requested') is False and plan.get('native_execution_performed') is False and
            plan.get('acceptance') is False,'Prepared AC605 plan scope differs')
    require(Path(plan['output']).parent==SCRATCH and not Path(plan['output']).exists(),'Fresh direct C scratch output required')
    require(sha(DERIVED_DEMO)==DERIVED_DEMO_SHA and sha(BASE_DEMO)==BASE_DEMO_SHA and
            sha(DERIVATION_ADAPTER)==DERIVATION_ADAPTER_SHA and sha(DERIVATION_RECEIPT)==DERIVATION_RECEIPT_SHA,
            'Prepared AC605 derivation chain changed')
    require(sha(PARENT_V16)==PARENT_V16_SHA and sha(RECOVERY_MANIFEST)==RECOVERY_MANIFEST_SHA and sha(CENSUS)==CENSUS_SHA and sha(OWNED)==OWNED_SHA,
            'Prepared recovery/census/helper pins changed')
    pins=plan.get('pins',{});require(type(pins) is dict and len(pins)>=140,'Prepared full pin set missing')
    for path,digest in pins.items():
        q=Path(path);require(q.is_file() and sha(q)==digest,'Prepared input pin changed: '+path)
    require(plan.get('derived_candidate_admission',{}).get('two_field_derivation_receipt_sha256')==DERIVATION_RECEIPT_SHA and
            plan.get('fresh_graft_admission',{}).get('candidate_sha256')==BASE_DEMO_SHA,
            'Prepared AC605/base ancestry binding differs')
    return plan

def execute(plan_path,plan_sha):
    require(sha(plan_path)==plan_sha.upper(),'Explicit plan hash differs');plan=validate_prepared_plan(json.loads(plan_path.read_text()))
    demo=Path(plan['candidate']);out=Path(plan['output']);out.mkdir();require(sha(OWNED)==OWNED_SHA and sha(PASSIVE_INPUTS)==PASSIVE_INPUTS_SHA and sha(CENSUS)==CENSUS_SHA and sha(RECOVERY_MANIFEST)==RECOVERY_MANIFEST_SHA,'Pinned current helper/census/recovery input changed')
    wrapper=load(OWNED,'active_passive_owned');helper=wrapper.load_helper(plan['candidate'],plan['candidate_sha256'])
    receipt={'schema':'corrected-combined-noimage-run.14188.v17','plan_sha256':plan_sha,'pins':plan['pins'],'images':0,'acceptance':False,'snapshots':[],'closed':False}
    deadline=time.monotonic()+plan['routine_timeout_seconds'];attempted=False;failure=None;handle=None
    def remaining():require(time.monotonic()<deadline,'Routine deadline');return deadline-time.monotonic()
    base=[sys.executable,str(OWNED),'--demo',str(demo),'--demo-sha256',plan['candidate_sha256'],'--out',str(out),'--port',str(PORT)]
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
        checks=numeric_checks(r,plan['source_expected'][str(tick)])
        presentation=load(AUDITOR,'active_presentation_audit').audit(r)
        checks['presentation_prerequisites']=presentation
        require(r['observer_target_is_census_target'] and r['observer_camera']['local_current_pawn']['observer'].get('mode_u8')==3,'Controlled chase target differs')
        require(r['target']['HUD_match_measured'],'Selected target has no HUD proxy for exact active weapon')
        row={'tick':tick,'target':target,'path':str(path),'sha256':sha(path),'checks':checks}
        if label=='selected-knife-381-1549':receipt['selected_knife_snapshot']=row
        else:
            store='extra_he_snapshots' if tick in HE_TICKS else 'extra_wf2_snapshots' if tick in WF2_TICKS else 'snapshots'
            receipt.setdefault(store,[]).append(row)
        require(checks['pass'],'Native held active/model/econ gate failed; raw snapshot retained')
        return r
    try:
        call([str(PW),'-NoProfile','-File',str(CENSUS),'-Output',str(out/'before-host.json')],'before-host')
        before_host=json.loads((out/'before-host.json').read_text(encoding='utf-8-sig'))
        require(before_host.get('schema')=='conversion-lane-read-only-census.14188.v2' and before_host.get('collector',{}).get('path')==str(CENSUS) and before_host.get('collector',{}).get('sha256')==CENSUS_SHA and before_host.get('build_manifest_sha256')=='91917793E96FEC8C0B138AF7FE69EB2EEF440E8820E467E80A3430EF6A0F64F6' and before_host.get('occupancy_and_known_baselines_clear') is True and before_host.get('apps')==[] and before_host.get('ports')==[] and all(x.get('matches') is True for x in before_host.get('baselines',[])) and before_host.get('latest_all_nvidia_provider_event',{}).get('record_id')==plan['expected_nvidia_event_record_id'],'Fresh pre-run current V4 host census/event76277 differs')
        require(not any(p.exists() for p in (helper.LOOKAT,helper.HOOK_LOG,helper.HOOK_OUTPUT)),'Stale private recorder/config blocks launch')
        call(base+['preflight'],'preflight');attempted=True;call(base+['launch','--fps-max',str(plan['fps_max'])],'launch')
        launched=json.loads((out/'session.json').read_text(encoding='utf-8'))
        la=launched.get('launch_args',[])
        require('-windowed' in la and la[la.index('-w')+1]=='1280' and la[la.index('-h')+1]=='720' and la[la.index('+fps_max')+1]=='30','Owned launch did not use recovery manifest 30fps/windowed 1280x720 settings')
        sess=helper.Session(out,PORT);sess.assert_owned();receipt['owner']=dict(sess.data)
        kernel=C.WinDLL('kernel32',use_last_error=True);kernel.OpenProcess.argtypes=[W.DWORD,W.BOOL,W.DWORD];kernel.OpenProcess.restype=W.HANDLE
        kernel.GetExitCodeProcess.argtypes=[W.HANDLE,C.POINTER(W.DWORD)];kernel.CloseHandle.argtypes=[W.HANDLE]
        handle=kernel.OpenProcess(0x1000|0x100000,False,sess.data['cs2_pid']);require(bool(handle),'Cannot retain owned exit handle')
        nc=helper.NetCon(sess)
        try:
            nc.connect()
            record_console_commands(nc,out,sess.assert_owned)
            # Continuous playback first; no seeks or steps during this stage.
            receipt['first_load_resume']=resume_first_load(nc,helper,demo,sess,out)
            reply=receipt['first_load_resume']['combined_reply']
            samples=[];responses=[reply];eof=None;end=time.monotonic()+300
            while time.monotonic()<end:
                remaining();sess.assert_owned();text=nc.command(['demo_marktick'],timeout=8);responses.append(text)
                asynchronous=getattr(nc,'last_transport_unsolicited','');diagnostic=asynchronous+text
                if re.search(r'(?i)FATAL ERROR|CopyExistingEntity:|missing client entity|Host_Error|Decode path.*out of range',diagnostic):raise ValueError('Fresh native decode/fatal error')
                found=re.search(r'(?im)^.*Demo playback finished[^\r\n]*',diagnostic)
                if found:eof=found[0];break
                ticks=re.findall(r'Marked tick\s+(-?\d+)\s+in',text)
                require(len(ticks)==1,'Full playback fresh tick unavailable')
                samples.append(int(ticks[0]));time.sleep(0 if samples[-1]>=LAST-640 else .8)
            write(out/'full-playback-raw.json',{'samples':samples,'responses':responses,'eof':eof})
            require(eof is not None and len(samples)>=10 and 0<=samples[0]<=600 and max(samples)>=LAST-192 and samples==sorted(samples),'Continuous playback endpoint/sample gate failed')
            require(all(any(a<=t<=b for t in samples) for a,b in [(0,1266),(1267,2547),(2548,LAST)]),'Full playback segment gap')
            receipt['full_playback']={'pass':True,'last_observed':max(samples),'eof':eof,'sample_count':len(samples),'no_seeks_during_playback':True}
            receipt['restart_after_eof']=restart_paused(nc,helper,demo,sess.assert_owned,out)
            for t in plan['checkpoint_seeks']:
                sess.assert_owned();r=helper.seek_paused_tick(nc,t);require(r['readbacks']==[t,t],'Checkpoint paused arrival differs')
                receipt.setdefault('checkpoints',[]).append(r)
            for group in plan['groups']:
                prefix='selector-'+str(group['seek']);observer_target=group['target']
                def observe(label):
                    path=out/(prefix+'-'+label+'.json')
                    call([sys.executable,str(READER),'--pid',str(sess.data['cs2_pid']),
                        '--expected-process-start-utc-ticks',str(sess.data['expected_process_start_utc_ticks']),
                        '--owner-token',sess.data['owner_token'],'--target-index',str(observer_target),
                        '--observer-only','--output',str(path)],path.stem+'-read')
                    return json.loads(path.read_text())
                def select_named(tick,target,label):
                    def names():
                        path=out/(prefix+'-'+label+'-reciprocal-controller-names.json')
                        call([sys.executable,str(NAMED_SELECTOR.NAMES),'--pid',str(sess.data['cs2_pid']),
                            '--expected-process-start-utc-ticks',str(sess.data['expected_process_start_utc_ticks']),
                            '--owner-token',sess.data['owner_token'],'--indices',str(target),'--output',str(path)],
                            path.stem+'-read')
                        return json.loads(path.read_text())
                    return select_chase(nc,tick,target,sess,out,names,observe,label)
                if group['seek']==1547:
                    prefix='selector-direct-1549'
                    helper.seek_paused_tick(nc,1549);sess.assert_owned()
                    receipt.setdefault('selectors',[]).append(select_named(1549,group['target'],'direct1549'))
                    snapshot(1549,group['target'],'direct-seek-1549')
                    receipt['direct_seek_control']={'tick':1549,'all10_read':True,'path':str(out/'direct-seek-1549.json'),'ordinary_steps_between_seek_and_read':0,'conversion_fixed_claim':False}
                    prefix='selector-knife-381-1549'
                    observer_target=381
                    receipt.setdefault('selectors',[]).append(select_named(1549,381,'knife1549'))
                    knife=snapshot(1549,381,'selected-knife-381-1549')
                    active=knife['target']['active'];require(active['econ_identity']['item_definition_index']==519 and active['econ_identity']['subclass_id']==1338637359,'Selected Ursus identity differs')
                    prefix='selector-return-298-1549'
                    observer_target=298
                    receipt.setdefault('selectors',[]).append(select_named(1549,298,'return1549'))
                    prefix='selector-'+str(group['seek'])
                helper.seek_paused_tick(nc,group['seek']);sess.assert_owned()
                receipt.setdefault('selectors',[]).append(select_named(group['seek'],group['target'],'checkpoint'+str(group['seek'])))
                for t in group['steps']:
                    receipt.setdefault('ordinary_steps',[]).append(ordinary_step(nc,t,sess.assert_owned))
                    snapshot(t,group['target'],'held-'+str(t))
                    if t==1549:
                        receipt['same_tick_seek_vs_ordinary']={'tick':1549,'direct_read':str(out/'direct-seek-1549.json'),'ordinary_read':str(out/'held-1549.json'),'direct_read_sha256':sha(out/'direct-seek-1549.json'),'ordinary_read_sha256':sha(out/'held-1549.json'),'source_tick_shift':0,'scope':'Exact same public demo tick; all10 raw render/readiness and active/model/HUD observations. Mutable flags are observations, no mutation or GPU claim.'}
            receipt['presentation_verdict']=presentation_verdict(receipt)
            require(receipt['presentation_verdict']['pass'],'HUD/model/econ or CPU body prerequisite failed; all24 snapshots retained')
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
                    require(state.get('schema')=='conversion-lane-read-only-census.14188.v2' and state.get('collector',{}).get('path')==str(CENSUS) and state.get('collector',{}).get('sha256')==CENSUS_SHA and state.get('build_manifest_sha256')=='91917793E96FEC8C0B138AF7FE69EB2EEF440E8820E467E80A3430EF6A0F64F6','Post-run current V4 census provenance differs')
                    if p.returncode==0 and state['occupancy_and_known_baselines_clear'] is True:break
                    require(not state['apps'] and all(b['matches'] for b in state['baselines']) and state['latest_all_nvidia_provider_event']['id']==153 and state['latest_all_nvidia_provider_event']['record_id']==plan['expected_nvidia_event_record_id'],'Post-run host baseline/app mismatch')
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

