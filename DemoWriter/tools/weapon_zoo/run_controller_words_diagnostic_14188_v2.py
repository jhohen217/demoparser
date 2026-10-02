"""Prepare/execute a two-capture, no-image controller-word diagnostic.

Each capture uses a fresh owned CS2 process, a passive demo load, one exact
paused seek, reciprocal named chase admission, a fresh World7 binding, then
the current read-only controller-word reader. It performs no hook injection,
bone capture, native call, or process-memory write. Results are diagnostic;
they do not establish animation-sequence meaning or physical acceptance.
"""
from __future__ import annotations
import argparse, hashlib, importlib.util, json, os, subprocess, sys, time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
HERE=Path(__file__).resolve().parent
SCRATCH=ROOT/'.scratch'
REPORTS=ROOT/'reports/build-transition-14188-20261001'
WORLD=REPORTS/'corrected-wa-native-noimage-v1/read_owned_world_14188_v7.py'
PASSIVE=REPORTS/'corrected-wa-native-noimage-v1/owned_passive_pose_helper_14188_v2.py'
SELECTOR=REPORTS/'corrected-wa-native-noimage-v1/select_reciprocal_named_chase_14188_v3.py'
NAMES=HERE/'read_owned_controller_names_14188_v3.py'
WORDS=HERE/'read_owned_anim_controller_words_14188_v1.py'
STARTUP=HERE/'attachment_startup_tick01_14188_v1.py'
POSE17=REPORTS/'corrected-wa-native-noimage-v1/run_corrected_combined_exact_pose_14188_v17.py'
PASSIVE_QUERY=REPORTS/'corrected-wa-native-noimage-v1/passive_owned_query_console_14188_v1.py'
CENSUS=Path('H:/ag2-parity/native-finalization-20260930/clean-cs2-recovery-control-v3/collect_conversion_lane_census_14188_v4_event76277.ps1')
PW=Path('C:/Program Files/PowerShell/7/pwsh.exe')
RECOVERY=REPORTS/'clean-recovery-diagnostic-manifest-v1/manifest-event76277-current.json'
REFERENCE=SCRATCH/'wb326-inventory-v10-run-root/run-0d616164a9/ag2replay_0d616164a9.dem'
CANDIDATE=SCRATCH/'awp-sequence-age-applied-198f-v1/awp-sequence-age-applied.dem'
DERIVATION=REPORTS/'two-tick-geometry-cpu-checkpoint-v1/ac605-twofield-derivation-verified-v1.json'
MATCHED=REPORTS/'two-tick-geometry-cpu-checkpoint-v1/matched-wb326-reference-proof-v2.json'
REFERENCE_RESULT=SCRATCH/'wb326-inventory-v10-run-root/run-0d616164a9/result.json'
PORT=31402
PINS={
 str(PASSIVE):'699B8238C64646487B9E33A8898A90B20FCC57AC2410678479E960D6AA816BF6',
 str(WORLD):'3EB6BCC78026E4D19C6D6CEC1F095E113B0C3AA7470530E6EE6657F8AB3E213A',
 str(SELECTOR):'9645E3CFE2C81A55E24F8BADF7D40D8B4B944B3CD24F5CF420550567697CD024',
 str(NAMES):'9A5EF9540ED66E75E7F4DF3CB25018259FBDA6F7F7AF32DEDF06F70E4D58E6B5',
 str(WORDS):'9CD9DEC934CE3C91EC827BD7CD1C456C7E5D24F52D91F15BB52A2C4C1CF9FBC5',
 str(STARTUP):'0DE2508E4F48935E67A1BFC40674A4D64A51FBFE0E55217F816FFC50E27FF069',
 str(POSE17):'88E4D5AAE683829DA6D8010DBC6759DFD6700F3210C6D0C5A060F18F0CF930AA',
 str(PASSIVE_QUERY):'BCD77161BF03433DA05A38815489D49616514024C3BD99D5808034C84B10E4B2',
 str(CENSUS):'32ACACB923CFB94DCA0FFA483A1ACA464C5134023701E55C8153B9A11D7B9B28',
 str(RECOVERY):'1B5B2967B3BBA2293E5E86690ADEF05681400206432EC7754238CEB87578218B',
 str(DERIVATION):'93271E7A4940CFD2AD200CB9F566E14C0F0F59D92CA9E217436E2E7E68DADF9E',
 str(MATCHED):'4620608FB4F83F9FE77E764BCE4A2BF1EAE0844E8E8FAB8C64688A034443A6FF',
 str(REFERENCE_RESULT):'6E284111E89DCD14A3B5890C0A2F5EF34C583A29397001312BB8FF0B34EB0F36',
}
CASES=[
 {'label':'reference-b3fe','candidate':str(REFERENCE),'candidate_sha256':'B3FE51667E28B0747EE302D577C9EF8EC4B2537CFFBE26489F62D654DDAAB5EA','source_pawn_index':165,'public_tick':6988,'backward_anchor_tick':7600,'source_actor':'Stone','expected_model':'agents/models/ctm_sas/ctm_sas.vmdl','purpose':'closed current donor reference'},
 {'label':'candidate-ac605','candidate':str(CANDIDATE),'candidate_sha256':'AC60548A843C222663E123997003F26BAFDC16B5B896841FAD8113E1A08EF3C9','source_pawn_index':326,'public_tick':1549,'backward_anchor_tick':7750,'source_actor':'Stone','expected_model':'agents/models/ctm_sas/ctm_sas.vmdl','purpose':'derived candidate diagnostic; not accepted'},
]

def require(ok,msg):
    if not ok: raise ValueError(msg)
def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''): h.update(block)
    return h.hexdigest().upper()
def load(path,name):
    spec=importlib.util.spec_from_file_location(name,path)
    mod=importlib.util.module_from_spec(spec);sys.modules[name]=mod;spec.loader.exec_module(mod);return mod
def check_static():
    for path,digest in PINS.items():
        require(Path(path).is_file() and sha(path)==digest,'Pinned diagnostic input changed: '+path)
    passive=load(PASSIVE,'controller_words_passive_static')
    receipt=passive.verify_static();passive.verify_installed_all7()
    expanded={str(Path(PASSIVE).resolve()):sha(PASSIVE),str(Path(receipt['package_manifest']['path']).resolve()):receipt['package_manifest']['sha256'].upper(),
              str(Path(passive.INPUTS).resolve()):sha(passive.INPUTS)}
    for path,digest in receipt['files'].items():
        require(sha(path)==digest,'Passive producer dependency changed: '+path);expanded[str(Path(path).resolve())]=digest.upper()
    installed_row=receipt['installed_all7_manifest'];installed=json.loads(Path(installed_row['path']).read_text(encoding='utf-8-sig'))
    expanded[str(Path(installed_row['path']).resolve())]=sha(installed_row['path'])
    for row in installed['files']:
        for label in ('source','snapshot'):
            require(sha(row[label])==row['sha256'],'Installed current image changed: '+row[label]);expanded[str(Path(row[label]).resolve())]=row['sha256'].upper()
    recovery=json.loads(RECOVERY.read_text(encoding='utf-8'))
    require(recovery.get('native_acceptance') is False and recovery.get('gpu_health_or_visibility_qualified') is False
            and recovery.get('execution_allowed') is True,'Recovery manifest scope differs')
    settings=recovery.get('required_runtime_settings',{})
    require(settings.get('fps_max')==30 and settings.get('windowed') is True and settings.get('width')==1280 and settings.get('height')==720,
            'Current recovery runtime settings differ')
    prior=json.loads(REFERENCE_RESULT.read_text(encoding='utf-8'))
    require(prior['checks']['whole_replay']['demo']['path']==str(REFERENCE.resolve()) and prior['checks']['whole_replay']['demo']['sha256']==sha(REFERENCE)
            and prior['checks']['whole_replay']['pass'] is True and prior['cleanup']['pass'] is True
            and prior['cleanup']['owned_normal_exit'] is True and prior['cleanup']['owned_exit_code']==0,
            'Reference run is not the exact closed successful capture')
    deriv=json.loads(DERIVATION.read_text(encoding='utf-8'))
    require(deriv['derived_sha256']==sha(CANDIDATE) and deriv['target_ticks']==[1549,1701]
            and deriv['restore_tick']==1702 and deriv['physical_acceptance'] is False,
            'Candidate two-field derivation proof differs')
    matched=json.loads(MATCHED.read_text(encoding='utf-8'))
    require(matched['capture']['path']==str(REFERENCE.resolve()) and matched['capture']['sha256']==sha(REFERENCE)
            and matched['public_tick']==6988 and matched['recorded_source_actor']['entity_index']==165
            and matched['recorded_source_actor']['controller_index']==20,
            'Reference public actor mapping proof differs')
    expanded.update({str(Path(p).resolve()):h for p,h in PINS.items()})
    # Rejoin the maintained startup/ownership-composition path used by the
    # successful no-image runner; these exact routines establish a fresh
    # initial pause before a backward anchor is attempted.
    pose17=load(POSE17,'controller_words_pose17_parent')
    startup=load(STARTUP,'controller_words_first_load_startup')
    require(sha(Path(pose17.passive_query.__file__))==PINS[str(PASSIVE_QUERY)],'Maintained passive-query producer changed')
    require(callable(pose17.cadence.startup) and callable(startup.pause_first_load),'Maintained startup routines unavailable')
    expanded[str(Path(__file__).resolve())]=sha(__file__)
    return expanded
def output_path(value):
    p=Path(value)
    require(p.is_absolute() and p.resolve()==p and p.parent==SCRATCH and p.suffix=='','Output must be a new direct C:.scratch child')
    for x in (p,*p.parents):
        if x.exists(): require(not (x.stat().st_file_attributes&0x400),'Reparse path blocked')
    require(not p.exists(),'Output already exists')
    return p
def make_plan(plan_path,out):
    input_pins=check_static();out=output_path(out)
    for case in CASES:
        p=Path(case['candidate']);require(p.is_file() and sha(p)==case['candidate_sha256'],'Pinned candidate changed: '+case['label'])
    input_pins[str(Path(__file__).resolve())]=sha(__file__)
    plan={'schema':'owned-controller-words-diagnostic-plan.14188.v2','plan_path':str(Path(plan_path).resolve()),
          'output_root':str(out),'port':PORT,'runtime':{'fps_max':30,'windowed':True,'width':1280,'height':720},
          'cases':[dict(case) for case in CASES],'inputs':input_pins,
          'capture_contract':{'named_chase_v3':True,'world_reader':'World7','world_binding_fresh_per_capture':True,
             'maintained_startup_pause':True,'passive_query_worker_installed_before_startup':True,
             'backward_anchor_before_each_exact_target_seek':True,
             'raw_words_reader_sha256':PINS[str(WORDS)],'controller_bytes':'B0..C3 (20 bytes)','entity_clock_bytes':'3B4..3BB (8 bytes)',
             'two_passes_required':True,'hook_injection':False,'bone_capture':False,'images':0,'native_calls':0,'memory_writes':0,
             'sequence_semantics':'unproven','acceptance':False},
          'reference_provenance':{'matched_wb326_reference_proof_sha256':sha(MATCHED),'ac605_derivation_receipt_sha256':sha(DERIVATION)},
          'execution_performed':False,'acceptance':False}
    return plan
def write_new(path,obj):
    with Path(path).open('x',encoding='utf-8') as f: json.dump(obj,f,indent=2,allow_nan=False);f.write('\n')
def verify_plan(path,digest):
    require(sha(path)==digest.upper(),'Exact plan SHA differs')
    plan=json.loads(Path(path).read_text(encoding='utf-8'))
    expected=make_plan(path,plan['output_root'])
    require(expected==plan,'Prepared contract/source pins changed')
    return plan
def call(args,logpath,*,timeout=240,ok=True):
    proc=subprocess.run(args,capture_output=True,text=True,timeout=timeout)
    write_new(logpath,{'argv':[str(x) for x in args],'returncode':proc.returncode,'stdout':proc.stdout,'stderr':proc.stderr})
    if ok: require(proc.returncode==0,'Command failed: '+str(args[0]))
    return proc
def material_scan(out,name):
    dest=out/(name+'-material-paths.json')
    script=r'''$ErrorActionPreference='Stop'; $prefix=[IO.Path]::GetFullPath('B:\kajiya-main\target\conversation-runs').TrimEnd('\')+'\'; $rows=@(Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and ([IO.Path]::GetFullPath([string]$_.ExecutablePath)).StartsWith($prefix,[StringComparison]::OrdinalIgnoreCase) } | ForEach-Object { [pscustomobject]@{pid=[int]$_.ProcessId;name=[string]$_.Name;path=[IO.Path]::GetFullPath([string]$_.ExecutablePath);created=if($_.CreationDate){$_.CreationDate.ToUniversalTime().ToString('o')}else{''}} }); ConvertTo-Json -InputObject $rows -Depth 4 -Compress'''
    r=call([str(PW),'-NoProfile','-NonInteractive','-Command',script],out/(name+'-material-scan-invoke.json'),timeout=30,ok=False)
    require(r.returncode==0,'Material executable-path scan failed')
    # The output is retained in the invocation record; parse the stdout there.
    rows=json.loads(r.stdout or '[]');rows=rows if isinstance(rows,list) else [rows]
    write_new(dest,{'schema':'material-executable-path-scan.14188.v1','rows':rows,'clear':not rows})
    require(not rows,'Renamed Material viewer process is present')
    return rows
def census(out,name,allow_timewait=False):
    dest=out/(name+'.json')
    r=call([str(PW),'-NoProfile','-NonInteractive','-File',str(CENSUS),'-Output',str(dest)],out/(name+'-invoke.json'),timeout=30,ok=False)
    require(dest.is_file(),'Census did not persist output')
    data=json.loads(dest.read_text(encoding='utf-8-sig'))
    require(data.get('schema')=='conversion-lane-read-only-census.14188.v2' and data.get('build_manifest_sha256')=='91917793E96FEC8C0B138AF7FE69EB2EEF440E8820E467E80A3430EF6A0F64F6','Census schema/build differs')
    require(data.get('apps')==[] and all(x.get('matches') is True for x in data.get('baselines',[])),'Host app/baseline fence failed')
    if not allow_timewait:
        require(data.get('ports')==[] and data.get('occupancy_and_known_baselines_clear') is True and r.returncode==0,'Full host census is not clear')
    else:
        require(all(int(x.get('OwningProcess',-1))==0 and str(x.get('State','')).lower() in ('11','timewait','time_wait') for x in data.get('ports',[])), 'Post-run endpoint is not inert PID-0 TIME_WAIT')
    require(data.get('latest_all_nvidia_provider_event',{}).get('record_id')==76277,'Current recovery event changed')
    return data
def owner_state(helper,out):
    s=helper.Session(out,PORT);s.assert_owned();return s
def exact_tick(helper,nc,tick):
    a=nc.stable_tick(3,8);b=nc.stable_tick(3,8)
    require(a==b==tick,'Paused public tick differs')
    return {'stable_reads':[a,b],'tick':tick}
def initialize_case_cursor(case,candidate,out,nc,helper,sess,pose17,startup):
    """Apply the maintained startup/anchor protocol before the exact sample seek."""
    pose17.passive_query.record_console_commands(helper,nc,out,sess.assert_owned)
    startup_row=startup.pause_first_load(nc,helper,candidate,sess,out)
    anchor=case['backward_anchor_tick']
    anchor_seek=helper.seek_paused_tick(nc,anchor)
    anchor_read=exact_tick(helper,nc,anchor)
    target_seek=helper.seek_paused_tick(nc,case['public_tick'])
    target_read=exact_tick(helper,nc,case['public_tick'])
    return {'startup_pause':startup_row,'backward_anchor_seek':anchor_seek,
            'backward_anchor_stable':anchor_read,'seek':target_seek,
            'target_stable':target_read}
def world_cli_args(case,sess,*,observer_only=False,expected_handle=None):
    args=[str(WORLD),'--pid',str(sess.data['cs2_pid']),'--expected-process-start-utc-ticks',str(sess.data['expected_process_start_utc_ticks']),
          '--owner-token',sess.data['owner_token'],'--target-index',str(case['source_pawn_index']),
          '--observer-control-index',str(case['source_pawn_index'])]
    if expected_handle is not None:args += ['--expected-handle',hex(expected_handle)]
    if observer_only:args.append('--observer-only')
    return args
def select_named_target(selector,nc,tick,target,sess,out,names,observe,helper):
    return selector.select(nc,tick,target,sess,out,lambda:names,observe,
                            lambda c,t:exact_tick(helper,c,t),write_new)
def admit_word_result(raw):
    require(raw.get('schema')=='owned-native-animation-controller-raw-words.14188.v1' and raw.get('acceptance') is False,
            'Raw controller word result schema/acceptance differs')
    obs=raw['observation'];require(obs.get('sampled_state_equal') is True and len(obs.get('observations',[]))==3,
            'Raw word two-pass state proof differs')
    first,last=obs['before'],obs['after']
    require(len(bytes.fromhex(first['controller_b0_c3_raw_hex']))==20 and len(bytes.fromhex(first['entity_3b4_3bb_raw_hex']))==8,
            'Raw controller/entity word lengths differ')
    require(first['controller_b0_c3_raw_hex']==last['controller_b0_c3_raw_hex']
            and first['entity_3b4_3bb_raw_hex']==last['entity_3b4_3bb_raw_hex'],
            'Raw words changed across exact paused samples')
    require(first['pointer_acquisition']['stable_two_pass'] is True
            and last['pointer_acquisition']['stable_two_pass'] is True,
            'Controller pointer acquisition is not stable')
    return obs
def run_case(plan,case,out):
    candidate=Path(case['candidate']);digest=case['candidate_sha256']
    out.mkdir()
    adapter=[sys.executable,str(PASSIVE),'--demo',str(candidate),'--demo-sha256',digest,'--out',str(out),'--port',str(PORT)]
    helper=load(PASSIVE,'controller_words_passive_'+case['label']).load_helper(candidate,digest)
    stage={'case':case,'owner':None,'acceptance':False};nc=None;handle=None;launch_attempted=False
    try:
        # The helper's original owned launch/quit path is used without injection.
        call(adapter+['preflight'],out/(case['label']+'-preflight.json'),timeout=60)
        launch_attempted=True
        call(adapter+['launch','--fps-max','30'],out/(case['label']+'-launch.json'),timeout=330)
        sess=owner_state(helper,out);stage['owner']=dict(sess.data)
        kernel=__import__('ctypes').WinDLL('kernel32',use_last_error=True)
        from ctypes import wintypes as W
        kernel.OpenProcess.argtypes=[W.DWORD,W.BOOL,W.DWORD];kernel.OpenProcess.restype=W.HANDLE
        kernel.GetExitCodeProcess.argtypes=[W.HANDLE,__import__('ctypes').POINTER(W.DWORD)];kernel.GetExitCodeProcess.restype=W.BOOL
        kernel.CloseHandle.argtypes=[W.HANDLE]
        handle=kernel.OpenProcess(0x1000|0x100000,False,sess.data['cs2_pid']);require(bool(handle),'Owned process exit handle unavailable')
        nc=helper.NetCon(sess)
        nc.connect()
        pose17=load(POSE17,'controller_words_pose17_runtime_'+case['label'])
        startup=load(STARTUP,'controller_words_startup_runtime_'+case['label'])
        cursor=initialize_case_cursor(case,candidate,out,nc,helper,sess,pose17,startup)
        stage.update({k:cursor[k] for k in ('startup_pause','backward_anchor_seek','backward_anchor_stable','seek')})
        def subprocess_json(argv,label):
            target=out/(case['label']+'-'+label+'.json')
            call([sys.executable,*[str(x) for x in argv],'--output',str(target)],out/(case['label']+'-'+label+'-invoke.json'),timeout=90)
            return json.loads(target.read_text(encoding='utf-8')),target
        names,names_path=subprocess_json([NAMES,'--pid',str(sess.data['cs2_pid']),'--expected-process-start-utc-ticks',str(sess.data['expected_process_start_utc_ticks']),'--owner-token',sess.data['owner_token'],'--indices',str(case['source_pawn_index'])],'names')
        require(names.get('schema')=='owned-reciprocal-controller-name-census.14188.v3','Current reciprocal name proof absent')
        require(names['after'][0]['name']==case['source_actor'],'Reciprocal actor name differs from the matched case')
        selector=load(SELECTOR,'controller_words_selector_'+case['label'])
        observer_index=case['source_pawn_index']
        def observe(label):
            j,p=subprocess_json([WORLD,'--pid',str(sess.data['cs2_pid']),'--expected-process-start-utc-ticks',str(sess.data['expected_process_start_utc_ticks']),'--owner-token',sess.data['owner_token'],'--target-index',str(case['source_pawn_index']),'--observer-control-index',str(observer_index),'--observer-only'],case['label']+'-'+label)
            return {'observer_camera':j['observer_camera'],'desired_target_identity':j['desired_target_identity']}
        selector_result=select_named_target(selector,nc,case['public_tick'],case['source_pawn_index'],sess,out,names,observe,helper)
        stage['named_selector']=selector_result
        binding,binding_path=subprocess_json(world_cli_args(case,sess,expected_handle=selector_result['pawn_full_handle']),'world-binding')
        require(binding.get('schema')=='owned-world-HUD-engine-pause-census.14188.v7' and binding.get('acceptance') is False,'Fresh World7 binding absent')
        owner_handle=selector_result['pawn_full_handle']
        pawns=[x for x in binding['after']['player_pawns'] if x['pawn']['index']==case['source_pawn_index']]
        require(len(pawns)==1 and pawns[0]['pawn']['handle']==owner_handle
                and pawns[0]['presentation']['scene_model_name']==case['expected_model'],
                'Fresh World7 actor generation/model differs from matched case')
        awps=[x for x in binding['after']['world_weapons'] if x['presentation']['owner']['handle']==owner_handle and x['econ_identity']['item_definition_index']==9 and x['econ_identity']['subclass_id']==2473296462]
        require(len(awps)==1,'Exact owned AWP generation not uniquely found in World7')
        awp=awps[0];weapon_index=awp['identity']['index']
        stage['live_actor']={'pawn_index':case['source_pawn_index'],'full_handle':owner_handle,'controller_full_handle':selector_result['controller_full_handle'],'name':case['source_actor'],'model':pawns[0]['presentation']['scene_model_name']}
        stage['live_awp_identity']={'weapon_index':weapon_index,'full_handle':awp['identity']['handle'],'owner_full_handle':owner_handle,'item_definition_index':9,'subclass_id':2473296462,'rtti':awp['identity']['rtti']['name']}
        raw,path=subprocess_json([WORDS,'--pid',str(sess.data['cs2_pid']),'--expected-process-start-utc-ticks',str(sess.data['expected_process_start_utc_ticks']),'--owner-token',sess.data['owner_token'],'--target-index',str(weapon_index),'--binding-receipt',str(binding_path),'--binding-receipt-sha256',sha(binding_path)],'controller-words')
        obs=admit_word_result(raw)
        stage['words']={'path':str(path),'sha256':sha(path),'raw':raw,'public_tick_bracket':[exact_tick(helper,nc,case['public_tick']),exact_tick(helper,nc,case['public_tick'])]}
        stage['world_binding']={'path':str(binding_path),'sha256':sha(binding_path)}
        stage['names']={'path':str(names_path),'sha256':sha(names_path)}
        return stage
    finally:
        original_error=sys.exc_info()[1]
        if original_error is not None:
            stage['diagnostic_error']={'type':type(original_error).__name__,'message':str(original_error)}
        cleanup_errors=[]
        if nc is not None:
            try:nc.close()
            except BaseException as e:cleanup_errors.append({'type':type(e).__name__,'message':str(e)})
        sess=helper.Session(out,PORT) if (out/'session.json').is_file() else None
        if launch_attempted and sess is not None and sess.data.get('cs2_pid'):
            try:
                first=call(adapter+['finish'],out/(case['label']+'-finish.json'),timeout=90,ok=False)
                stage['finish_first_returncode']=first.returncode
                sess=helper.Session(out,PORT)
                if first.returncode!=0:
                    owned_pid=int(stage['owner']['cs2_pid']) if stage.get('owner') and stage['owner'].get('cs2_pid') else None
                    others=[p for p in helper.base.game_processes() if owned_pid is not None and int(p['ProcessId'])==owned_pid]
                    require(not others,'Finish retry forbidden while exact owned process remains live')
                    call(adapter+['finish'],out/(case['label']+'-finish-retry.json'),timeout=90,ok=True)
                sess=helper.Session(out,PORT)
                require(sess.data.get('cs2_pid') is None and sess.data.get('cs2_exited') is True and sess.data.get('lookat_restored') is True,'Owned cleanup/restoration not proved')
                if handle:
                    deadline=time.monotonic()+60;code=__import__('ctypes').wintypes.DWORD()
                    while time.monotonic()<deadline:
                        require(kernel.GetExitCodeProcess(handle,__import__('ctypes').byref(code)),'Owned process exit read failed')
                        if code.value!=259:break
                        time.sleep(.25)
                    require(code.value==0,'Owned CS2 did not exit with code 0')
                    stage['owned_exit_code']=int(code.value)
                stage['cleanup']={'session_path':str(sess.path),'session_sha256':sha(sess.path),'owned_pid_released':sess.data.get('pid_released'),'normal_finish':True,'config_restored':True}
            except BaseException as e:cleanup_errors.append({'type':type(e).__name__,'message':str(e)})
        elif launch_attempted and sess is not None and sess.data.get('cs2_pid') is None:
            stage['cleanup']={'session_path':str(sess.path),'session_sha256':sha(sess.path),'normal_finish':sess.data.get('cs2_exited') is True,'config_restored':sess.data.get('lookat_restored') is True}
        if handle:
            try:kernel.CloseHandle(handle)
            except Exception as e:cleanup_errors.append({'type':type(e).__name__,'message':str(e)})
        stage['cleanup_errors']=cleanup_errors
        if not (out/'partial-evidence.json').exists():
            try:write_new(out/'partial-evidence.json',stage)
            except Exception:pass
        if cleanup_errors:
            failure=RuntimeError('Owned cleanup or process-exit proof failed: '+repr(cleanup_errors))
            if original_error is not None:raise failure from original_error
            raise failure
def execute(plan_path,plan_sha):
    plan=verify_plan(plan_path,plan_sha);out=Path(plan['output_root']);out.mkdir()
    check_static();before=census(out,'host-before');material_scan(out,'host-before')
    results=[]
    for i,case in enumerate(plan['cases']):
        result=run_case(plan,case,out/(case['label']));results.append(result)
        between=census(out,'host-between-'+str(i+1),allow_timewait=True)
        if between.get('ports'):
            deadline=time.monotonic()+180
            while between.get('ports'):
                require(time.monotonic()<deadline,'Inter-case TIME_WAIT did not drain')
                time.sleep(3);between=census(out,'host-between-drain-'+str(i+1)+'-'+str(int(time.monotonic())),allow_timewait=True)
        material_scan(out,'host-between-'+str(i+1))
    deadline=time.monotonic()+180
    while True:
        after=census(out,'host-after-'+str(len(list(out.glob('host-after-*.json')))+1),allow_timewait=True)
        if after.get('ports')==[] and after.get('occupancy_and_known_baselines_clear') is True:
            material_scan(out,'host-after');break
        require(time.monotonic()<deadline,'Full post-run host fence did not clear')
        time.sleep(3)
    receipt={'schema':'owned-controller-words-diagnostic-run.14188.v2','plan_path':str(Path(plan_path).resolve()),'plan_sha256':plan_sha.upper(),
      'inputs':plan['inputs'],'cases':results,'host_before':before,'host_after':after,'normal_owned_cleanup':True,
      'images':0,'native_calls':0,'process_memory_writes':0,'animation_sequence_semantics':'unproven','acceptance':False}
    write_new(out/'result.json',receipt);return receipt
def main():
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest='cmd',required=True)
    prep=sub.add_parser('prepare');prep.add_argument('--plan',type=Path,required=True);prep.add_argument('--output-root',required=True)
    run=sub.add_parser('execute');run.add_argument('--plan',type=Path,required=True);run.add_argument('--plan-sha256',required=True)
    a=p.parse_args()
    if a.cmd=='prepare':
        plan=make_plan(a.plan,a.output_root);write_new(a.plan,plan);print(json.dumps({'plan':str(a.plan.resolve()),'sha256':sha(a.plan),'output_root':plan['output_root'],'execute_required':True}))
    else:
        receipt=execute(a.plan,a.plan_sha256);print(json.dumps({'result':str(Path(json.loads(a.plan.read_text())['output_root'])/'result.json'),'acceptance':receipt['acceptance']}))
if __name__=='__main__':main()
