#!/usr/bin/env python3
"""Prepare/execute one isolated CT/SAS AWP-inventory control (full-census V4).

Default is a plan only. `--execute` launches one owned disposable CS2 process,
joins the human local controller to CT, gives an AWP, selects slot 3, then
requires two exact-owned current14188 inventory samples proving SAS + active
default CT knife + inactive owned AWP before SourceTV recording begins. It
never launches implicitly and normal-quits only; native execution is reserved
for the root coordinator.
"""
from __future__ import annotations
import argparse, datetime as dt, hashlib, importlib.util, json, ntpath, secrets, shutil, subprocess, sys, time
from pathlib import Path
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'tools'))
BASE_PATH=ROOT/'tools/weapon_zoo/current14188_deagle_control.py'
BASE_SHA='CC46B22755692EDE08B0322D6C328BA27C9BA5DB31CB636AEB2A9FACC22C1D60'
READER_PATH=Path(__file__).with_name('read_owned_live_inventory_14188_v1.py')
READER_SHA='3E1ECC95FFC795D11970160C8B9BD837CB5E48CB09C6DE0A118EAF09EC529665'
SCHEMA='current14188-awp-sas-control.v4'
CENSUS_PATH=ROOT/'tools/collect_conversion_lane_census_14188_v2.ps1'
CENSUS_SHA='8B1C731AD0DBA8DD2D4430D9F187FF8EA76E05CF5934A04E9ABA4C40BF7815F7'
POWERSHELL_EXE=Path(r'C:\Program Files\PowerShell\7\pwsh.exe')
POWERSHELL_SHA='BFB46AF89433268872DDB43D1CA7A3F433452EE91ED356A9786940F90118E285'
MANIFEST_PATH=ROOT/'reports/build-transition-14188-20261001/installed-build-manifest.json'
MANIFEST_SHA='91917793E96FEC8C0B138AF7FE69EB2EEF440E8820E467E80A3430EF6A0F64F6'
MATERIAL_PREFIX=r'B:\kajiya-main\target\conversation-runs'
TIME_WAIT_DRAIN_SECONDS=180.0
# Admission is rechecked around launch and before setup/give/select mutations.
# Cleanup is intentionally outside this set so a later source-file change can
# never prevent the owned recording from stopping and the process from quitting.
SOURCE_SENSITIVE_COMMANDS={'tv-enable','tv-delay','game-type','game-mode','map-load','enable-stock-give',
    'join-team','record-start','give-awp','select-ct-knife'}
BASELINE_ROWS={
 r'C:\Program Files (x86)\Steam\steamapps\common\Counter-Strike Global Offensive\game\csgo\gameinfo.gi':'8835DD99A78AF3064018388E09CEBE384D48B6B1F1C21B848E47C4FAEEADD621',
 r'C:\temp\ag2-native-finalization-20260930\lookat.txt':'8113F3E307FCDF61AD7B7A1E6B6A5C6B6140C60EDBC3332D139BEEDE9A4472F7',
 r'C:\demoparser\lookat.txt':'7A5445AF88B705D585B916A4F8E8C1BE444852588C6890AE8E0AD62835E13CB7'}

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()
def require(ok,msg):
    if not ok:raise RuntimeError(msg)

def manifest_inputs():
    require(sha(MANIFEST_PATH)==MANIFEST_SHA,'Pinned installed-build manifest changed')
    manifest=json.loads(MANIFEST_PATH.read_text(encoding='utf-8-sig'))
    require(manifest.get('schema')=='installed-cs2-build-transition.v1' and
            manifest.get('current_build')=='1.41.8.8/2000922/rev11064488' and
            manifest.get('native_launch_after_update') is False,'Current build manifest metadata mismatch')
    files=manifest.get('files');require(type(files) is list and len(files)==7,'Current manifest must contain seven file rows')
    rows=[]
    for item in files:
        require(type(item) is dict and set(item)>={'source','snapshot','bytes','sha256'},'Malformed manifest file row')
        digest=str(item['sha256']).upper()
        for label in ('source','snapshot'):
            p=Path(item[label]);require(p.is_file() and sha(p)==digest,f'Current manifest {label} hash mismatch: {p}')
            require(p.stat().st_size==int(item['bytes']),f'Current manifest {label} length mismatch: {p}')
        rows.append({'source':item['source'],'snapshot':item['snapshot'],'bytes':item['bytes'],'sha256':digest})
    return {'path':str(MANIFEST_PATH),'sha256':MANIFEST_SHA,'files':rows}

def census(path:Path):
    require(sha(CENSUS_PATH)==CENSUS_SHA,'Pinned full-census collector changed')
    require(not path.exists(),'Census output must be create-new')
    require(POWERSHELL_EXE.is_file() and not POWERSHELL_EXE.is_symlink() and sha(POWERSHELL_EXE)==POWERSHELL_SHA,
            'Pinned PowerShell 7 executable changed')
    cp=subprocess.run([str(POWERSHELL_EXE),'-NoLogo','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass',
                       '-File',str(CENSUS_PATH),'-Output',str(path)],
                      capture_output=True,text=True,timeout=60,check=False)
    require(path.is_file(),f'Full census did not write its receipt (exit {cp.returncode}): {cp.stderr[-800:]}')
    data=json.loads(path.read_text(encoding='utf-8-sig'))
    require(type(data) is dict and data.get('schema')=='conversion-lane-read-only-census.14188.v2','Full census schema mismatch')
    require(data.get('build_manifest_sha256')==MANIFEST_SHA,'Full census is not bound to current manifest')
    return data,cp.returncode

def renamed_material_paths():
    # Match by normalized executable path, irrespective of process name or command line.
    script=r'''
$ErrorActionPreference='Stop'
$prefix=[IO.Path]::GetFullPath('B:\kajiya-main\target\conversation-runs').TrimEnd('\')+'\'
$rows=@(Get-CimInstance Win32_Process | Where-Object {
  $_.ExecutablePath -and ([IO.Path]::GetFullPath([string]$_.ExecutablePath)).StartsWith($prefix,[StringComparison]::OrdinalIgnoreCase)
} | ForEach-Object { [pscustomobject]@{pid=[int]$_.ProcessId;name=[string]$_.Name;path=[IO.Path]::GetFullPath([string]$_.ExecutablePath);created=if($_.CreationDate){$_.CreationDate.ToUniversalTime().ToString('o')}else{''}} })
ConvertTo-Json -InputObject $rows -Depth 4 -Compress
'''
    require(POWERSHELL_EXE.is_file() and not POWERSHELL_EXE.is_symlink() and sha(POWERSHELL_EXE)==POWERSHELL_SHA,
            'Pinned PowerShell 7 executable changed')
    cp=subprocess.run([str(POWERSHELL_EXE),'-NoLogo','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass',
                       '-Command',script],capture_output=True,text=True,timeout=30,check=False)
    require(cp.returncode==0,f'All-process executable-path census failed: {cp.stderr[-800:]}')
    parsed=json.loads(cp.stdout or '[]')
    return parsed if isinstance(parsed,list) else [parsed]

def is_material_exec_path(path:str)->bool:
    normalized=ntpath.normcase(ntpath.normpath(path))
    prefix=ntpath.normcase(ntpath.normpath(MATERIAL_PREFIX)).rstrip('\\')+'\\'
    return normalized.startswith(prefix)

def validate_full_census(data,*,pre:bool,allow_timewait:bool=False):
    require(data.get('schema')=='conversion-lane-read-only-census.14188.v2','Census schema mismatch')
    require(data.get('build_manifest_sha256')==MANIFEST_SHA,'Census manifest pin mismatch')
    require(data.get('baselines') is not None and len(data['baselines'])==3,'Census baseline rows missing')
    observed={ntpath.normcase(ntpath.normpath(r.get('path',''))):r for r in data['baselines'] if type(r) is dict}
    expected={ntpath.normcase(ntpath.normpath(p)):digest for p,digest in BASELINE_ROWS.items()}
    require(set(observed)==set(expected),'Census baseline path set mismatch')
    require(all(r.get('matches') is True and r.get('expected_sha256')==expected[p] and r.get('observed_sha256')==expected[p] for p,r in observed.items()),'Known baseline file changed')
    nv=data.get('latest_all_nvidia_provider_event')
    require(type(nv) is dict and nv.get('provider')=='nvlddmkm' and nv.get('id')==153 and nv.get('record_id')==76139,'NVIDIA provider-event baseline changed')
    require(data.get('apps')==[],'Full census found an application process')
    endpoints=data.get('ports')
    require(type(endpoints) is list,'Full census endpoint list missing')
    if not endpoints:return {'pass':True,'time_wait_drain':False}
    if allow_timewait and all(type(x) is dict and str(x.get('State','')).upper()=='TIME_WAIT' and int(x.get('OwningProcess',-1))==0 for x in endpoints):
        return {'pass':True,'time_wait_drain':True}
    raise RuntimeError('Full census found a live or non-drainable TCP endpoint')

def copy_exclusive(src:Path,dst:Path):
    require(src.is_file() and not src.is_symlink(),'Private game demo source is missing or is a reparse point')
    require(not dst.exists(),'Final C: demo destination already exists')
    dst.parent.mkdir(parents=True,exist_ok=True)
    with src.open('rb') as reader, dst.open('xb') as writer:
        shutil.copyfileobj(reader,writer,1024*1024);writer.flush()
    shutil.copystat(src,dst,follow_symlinks=False)
    require(src.stat().st_size==dst.stat().st_size and sha(src)==sha(dst),'Copied demo hash/length differs')
def load(path,name):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);sys.modules[name]=m;spec.loader.exec_module(m);return m

base=load(BASE_PATH,'awp_sas_base_control')

def _start_ticks(pid):
    import native_build_14188 as build
    from ctypes import wintypes as W
    import ctypes as C
    r=build.Reader(pid)
    try:
        r.k.GetProcessTimes.argtypes=[W.HANDLE]+[C.POINTER(W.FILETIME)]*4
        times=[W.FILETIME() for _ in range(4)]
        require(r.k.GetProcessTimes(r.handle,*(C.byref(t) for t in times)),'Process creation time unavailable')
        return ((times[0].dwHighDateTime<<32)|times[0].dwLowDateTime)+504911232000000000
    finally:r.close()

def validate_inventory(report):
    actor=report['selected'];require(report.get('two_inventory_samples_equal') is True,'Inventory samples were not admitted')
    require(actor['team']==3 and actor['model'].replace('\\','/').lower()=='agents/models/ctm_sas/ctm_sas.vmdl','Selected local actor is not CT/SAS')
    pawn=actor['pawn_full_handle'];weapons=actor['weapons']
    knives=[w for w in weapons if w['item_definition_index']==42]
    awps=[w for w in weapons if w['item_definition_index']==9]
    require(len(knives)==1 and knives[0]['rtti']=='.?AVC_Knife@@' and knives[0]['subclass_id']==294910436,'Exact default CT knife identity missing/ambiguous')
    require(actor['active_full_handle']==knives[0]['full_handle'],'Default CT knife is not active after slot3')
    require(len(awps)==1 and awps[0]['rtti']=='.?AVC_WeaponAWP@@','Exact owned AWP class/item missing or ambiguous')
    require(awps[0]['subclass_id']==2473296462,'Current AWP subclass differs from qualified item-9 identity')
    require(awps[0]['owner_full_handle']==pawn and knives[0]['owner_full_handle']==pawn,'Weapon owner full handle differs from selected pawn')
    require(awps[0]['full_handle']!=actor['active_full_handle'],'AWP must remain inactive while CT knife is active')
    return {'pawn_full_handle':pawn,'actor_name':actor['name'],'team':actor['team'],'model':actor['model'],
        'active_knife':knives[0],'inactive_awp':awps[0],'inventory_samples_equal':True}

def reader_source_pins():
    """Resolve the exact static/runtime reader chain used by plan and capture."""
    reader=load(READER_PATH,'awp_sas_inventory_reader_for_plan')
    world=load(reader.WORLD,'awp_sas_world_for_plan');build=world.build;owned=world.owned
    controller=load(reader.CONTROLLER_READER,'awp_sas_controller_for_plan')
    paths=[Path(__file__),BASE_PATH,READER_PATH,reader.WORLD,reader.SCHEMA,reader.PROOF,reader.CONTROLLER_READER,Path(controller.PROOF),
        Path(build.__file__),Path(owned.__file__),Path(owned.observer.__file__),Path(owned.observer.SCHEMA),Path(owned.SCENE_PROOF),
        Path(world.census.__file__),Path(sys.modules[world.census.identity.__module__].__file__)]
    pins={str(Path(p)):sha(p) for p in paths};pins.update(build.verify_inputs())
    controller.verify_schema();owned.observer.verify_inputs()
    return pins

def all_source_pins():
    pins=reader_source_pins()
    pins[str(CENSUS_PATH.resolve())]=sha(CENSUS_PATH)
    require(POWERSHELL_EXE.is_file() and not POWERSHELL_EXE.is_symlink() and sha(POWERSHELL_EXE)==POWERSHELL_SHA,
            'Pinned PowerShell 7 executable changed')
    pins[str(POWERSHELL_EXE.resolve())]=POWERSHELL_SHA
    manifest=manifest_inputs()
    pins[str(MANIFEST_PATH.resolve())]=manifest['sha256']
    for row in manifest['files']:
        pins[str(Path(row['source']).resolve())]=row['sha256']
        pins[str(Path(row['snapshot']).resolve())]=row['sha256']
    return dict(sorted(pins.items(),key=lambda row:row[0].casefold()))

class AWPControlV4(base.DeagleControl):
    def __init__(self,config,*,popen=None,**kwargs):
        self.record_token=secrets.token_hex(16)
        self.record_stem=f'ag2_deagle_{self.record_token}'
        self.owner_token='n14185_owner_'+secrets.token_hex(12)
        raw_popen=popen or base.subprocess.Popen
        def owned_popen(argv,**opts):
            self._rehash_admitted_plan('immediately-before-Popen')
            argv.extend(['+echo',self.owner_token])
            return raw_popen(argv,**opts)
        super().__init__(config,popen=owned_popen,**kwargs)
        self.pre_record_inventory=None
        self._awp_mode=True
        self.demo_source=base.GAME_CSGO/f'{self.record_stem}.dem'
        self.full_census_rows=[]
        self.material_path_rows=[]
        self.admitted_plan=None
        self.admitted_plan_path=None
        self.admitted_plan_sha256=None

    def _live_inventory(self):
        require(sha(READER_PATH)==READER_SHA,'Pinned live inventory reader changed')
        reader=load(READER_PATH,'awp_sas_inventory_reader')
        ticks=_start_ticks(self.proc.pid)
        out=self.cfg.out/'pre-record-live-inventory.json'
        require(not out.exists(),'Pre-record inventory output already exists')
        report=reader.capture(SimpleNamespace(pid=self.proc.pid,expected_process_start_utc_ticks=ticks,
            owner_token=self.owner_token,actor_name=None,local_controller=True,require_sas=False))
        with out.open('x',encoding='utf-8') as f:json.dump(report,f,indent=2);f.write('\n')
        self.result['pre_record_inventory_attempt']={'path':str(out),'sha256':base.sha256_file(out),'reader_sha256':READER_SHA}
        self._save()
        exact=validate_inventory(report)
        self.result['pre_record_inventory']={'path':str(out),'sha256':base.sha256_file(out),'qualification':exact,
            'reader_sha256':READER_SHA,'clock_policy':report['clock_policy']}
        self._save()

    def _send(self,command,name,wait=0.0):
        if name in SOURCE_SENSITIVE_COMMANDS:
            self._rehash_admitted_plan(f'before-{name}')
        if name=='join-team':command='jointeam 3 1'
        if name=='record-start':
            require(command==f'tv_record "{self.record_stem}"','Unexpected or unowned SourceTV basename')
            require(not self.demo_source.exists() and not self.demo_source.is_symlink(),
                    'Private SourceTV basename must be absent immediately before tv_record')
        if name=='record-start':
            # The reader and exact item predicates run before TV recording; an
            # uncertain or mismatched inventory therefore cannot create a demo.
            self._send('give weapon_awp','give-awp',wait=0.5)
            self._send('slot3','select-ct-knife',wait=0.5)
            self._live_inventory()
            self._rehash_admitted_plan('after-live-inventory-before-tv_record')
        if name in ('give-deagle','select-pistol'):
            self.result.setdefault('not_dispatched_base_steps',[]).append({'name':name,'reason':'AWP/SAS control replaces Deagle-specific post-record steps'})
            self._save()
            if wait:self.sleep(wait)
            return 'not dispatched in AWP control'
        return base.DeagleControl._send(self,command,name,wait)

    def _collect_full_census(self,tag):
        path=ROOT/'.scratch'/'awp-sas-control-v4'/f'{tag}-{secrets.token_hex(8)}.json'
        path.parent.mkdir(parents=True,exist_ok=True)
        data,exit_code=census(path)
        material=renamed_material_paths()
        self.full_census_rows.append({'path':str(path),'sha256':sha(path),'exit_code':exit_code,
                                      'census':data,'renamed_material_path_processes':material})
        return data,exit_code,material,path

    def _post_census(self,normal_exit):
        deadline=time.monotonic()+(TIME_WAIT_DRAIN_SECONDS if normal_exit else 0.0)
        attempts=[]
        while True:
            data,exit_code,material,path=self._collect_full_census(f'post-{len(attempts):02d}')
            base_row={'path':str(path),'sha256':sha(path),'collector_exit_code':exit_code,
                      'renamed_material_path_processes':material}
            if data.get('apps') or material:
                error=('Full census process rows remain' if data.get('apps') else
                       'Executable path under renamed Material conversation-runs tree remains active')
                attempts.append({**base_row,'pass':False,'error':error})
                return {'pass':False,'attempts':attempts,'error':error}
            try:
                admission=validate_full_census(data,pre=False,allow_timewait=normal_exit)
                attempts.append({**base_row,'drainable_time_wait':admission['time_wait_drain'],'pass':True})
                if not admission['time_wait_drain']:
                    return {'pass':True,'attempts':attempts,'elapsed_seconds':TIME_WAIT_DRAIN_SECONDS-(deadline-time.monotonic())}
            except Exception as exc:
                attempts.append({**base_row,'pass':False,'error':f'{type(exc).__name__}: {exc}'})
                if not normal_exit or time.monotonic()>=deadline:
                    return {'pass':False,'attempts':attempts,'error':attempts[-1]['error']}
                if any(type(x) is not dict or str(x.get('State','')).upper()!='TIME_WAIT' or int(x.get('OwningProcess',-1))!=0
                       for x in data.get('ports',[])):
                    return {'pass':False,'attempts':attempts,'error':attempts[-1]['error']}
            if time.monotonic()>=deadline:
                return {'pass':False,'attempts':attempts,'error':'PID 0 TIME_WAIT drain exceeded 180 seconds'}
            time.sleep(min(5.0,max(0.1,deadline-time.monotonic())))

    def _rehash_admitted_plan(self,stage):
        require(self.admitted_plan is not None and self.admitted_plan_path is not None and self.admitted_plan_sha256 is not None,
                'Execution has no admitted saved plan')
        require(self.admitted_plan_path.is_file() and not self.admitted_plan_path.is_symlink() and
                sha(self.admitted_plan_path)==self.admitted_plan_sha256,'Saved plan changed after admission')
        for path,digest in self.admitted_plan['all_source_pins'].items():
            p=Path(path)
            require(p.is_file() and not p.is_symlink() and sha(p)==digest,
                    f'Saved-plan source pin changed {stage}: {p}')

    def admit_plan(self,plan_path:Path,plan_digest:str):
        require(plan_path.is_absolute() and plan_path.resolve().is_relative_to(ROOT.resolve()),
                'Saved plan must be an absolute file inside the workspace')
        require(plan_path.is_file() and not plan_path.is_symlink(),'Saved plan must be an existing regular file')
        expected=str(plan_digest).upper()
        require(len(expected)==64 and all(ch in '0123456789ABCDEF' for ch in expected),'Plan SHA256 must be 64 hex characters')
        require(sha(plan_path)==expected,'Saved plan SHA256 does not match --plan-sha256')
        try:
            saved=json.loads(plan_path.read_text(encoding='utf-8-sig'))
        except (OSError,json.JSONDecodeError) as exc:
            raise RuntimeError(f'Saved plan is unreadable: {exc}') from exc
        current=plan_summary()
        require(type(saved) is dict and saved==current,'Saved plan semantics/source pins differ from current runner inputs')
        self.admitted_plan=saved;self.admitted_plan_path=plan_path.resolve();self.admitted_plan_sha256=expected
        self._rehash_admitted_plan('after-plan-admission')
        return {'path':str(self.admitted_plan_path),'sha256':expected,
                'source_pin_count':len(saved['all_source_pins']),'runner_sha256':saved['runner_sha256']}

    def run(self,*,plan_path:Path,plan_digest:str,demo_out:Path|None=None):
        admission=self.admit_plan(plan_path,plan_digest)
        require(sha(BASE_PATH)==BASE_SHA,'Pinned base control changed')
        require(sha(READER_PATH)==READER_SHA,'Pinned inventory reader changed')
        require(sha(CENSUS_PATH)==CENSUS_SHA,'Pinned full-census collector changed')
        require(not self.cfg.out.exists() and self.cfg.out.is_absolute() and self.cfg.out.drive.lower()=='c:',
                'Control output must be a create-new absolute C: path')
        require(demo_out is None or (demo_out.is_absolute() and demo_out.drive.lower()=='c:' and not demo_out.exists() and
                demo_out.resolve().is_relative_to(self.cfg.out.resolve()) and demo_out.name!='deagle-control.dem'),
                'Optional control DEM destination must be a create-new C: child of this run output')
        self.manifest=manifest_inputs()
        self.result['manifest_inputs']=self.manifest
        self.result['execution_plan_admission']=admission
        self.result['private_demo_source']={'path':str(self.demo_source),'must_be_absent_before_launch':True}
        require(not self.demo_source.exists() and not self.demo_source.is_symlink(),
                'Unique private SourceTV basename already exists before launch')
        pre,code,material,pre_path=self._collect_full_census('pre')
        require(code==0,'Full preflight census did not report a clear lane')
        validate_full_census(pre,pre=True)
        require(not material,'A process executable path is under renamed Material conversation-runs tree')
        self.result['host_preflight']={'path':str(pre_path),'sha256':sha(pre_path),'clear':True,
            'renamed_material_path_processes':material,'manifest':self.manifest}

        # The base implementation generates its SourceTV token at its first
        # token_hex(16) call. Bind that value so its exact private basename was
        # checked before Popen; every later NetCon nonce remains random.
        original_token_hex=base.secrets.token_hex
        first_token=[True]
        def pinned_first_token(n=None):
            if n==16 and first_token[0]:
                first_token[0]=False
                return self.record_token
            return original_token_hex(n) if n is not None else original_token_hex()
        original_move=base.shutil.move
        stage=self.cfg.out/'deagle-control.dem'
        def retain_private_source_move(src,dst,*args,**kwargs):
            if Path(src).resolve()==self.demo_source.resolve() and Path(dst).resolve()==stage.resolve():
                copy_exclusive(self.demo_source,stage)
                return str(stage)
            return original_move(src,dst,*args,**kwargs)
        base.secrets.token_hex=pinned_first_token
        base.shutil.move=retain_private_source_move
        try:
            result=super().run()
            result['schema']='current14188-awp-sas-control.v4'
        finally:
            base.secrets.token_hex=original_token_hex
            base.shutil.move=original_move

        normal_exit=((result.get('normal_quit_sent') is True and type(result.get('exit_code')) is int and result.get('exit_code')==0) or
                     (result.get('cleanup_quit_sent') is True and type(result.get('cleanup_exit_code')) is int and result.get('cleanup_exit_code')==0))
        if self.demo_source.exists():
            require(normal_exit,'Private game SourceTV file remains because exact normal process exit was not proved')
            require(self.demo_source.is_file() and not self.demo_source.is_symlink(),'Private game DEM is not a regular file')
            require(not stage.exists() or stage.is_file(),'C: run staging path is not a regular file')
            source_row={'path':str(self.demo_source),'size':self.demo_source.stat().st_size,'sha256':sha(self.demo_source),
                        'staging_path':str(stage),'staging_sha256':sha(stage) if stage.is_file() else None,
                        'copied_before_cleanup':True}
            if stage.is_file():
                require(source_row['size']==stage.stat().st_size and source_row['sha256']==source_row['staging_sha256'],
                        'Retained game SourceTV source and C: staging copy differ')
            final=demo_out or (self.cfg.out/('awp-sas-control.dem' if result.get('status')=='captured_pending_sourcetv_qualification'
                                             else 'partial-awp-sas-control.dem'))
            require(not final.exists(),'Final control DEM path already exists')
            copy_from=stage if stage.is_file() else self.demo_source
            if copy_from.resolve()!=final.resolve():copy_exclusive(copy_from,final)
            require(sha(final)==source_row['sha256'] and final.stat().st_size==source_row['size'],
                    'Final private control DEM copy differs from SourceTV source')
            result['private_demo_source']={**source_row,'final_path':str(final),'final_sha256':sha(final),
                'source_removed_after_verified_copy':False}
            residue_receipt=self.cfg.out/'private-demo-copy-receipt.json'
            with residue_receipt.open('x',encoding='utf-8') as stream:
                json.dump({'schema':'private-control-demo-copy.v1','source':str(self.demo_source),
                    'source_size':source_row['size'],'source_sha256':source_row['sha256'],
                    'staging_path':str(stage),'staging_sha256':source_row['staging_sha256'],
                    'final_path':str(final),'final_sha256':sha(final),'verified_equal':True,
                    'cleanup_scope':'only the unique token-owned game source and this run staging copy'},stream,indent=2)
                stream.write('\n')
            result['private_demo_source']['copy_receipt']={'path':str(residue_receipt),'sha256':sha(residue_receipt)}
            # Remove only this unique token-owned SourceTV file, after the source,
            # stage, and final hashes are all durably recorded.
            require(self.demo_source.resolve().parent==base.GAME_CSGO.resolve() and
                    self.demo_source.name==f'{self.record_stem}.dem' and not self.demo_source.is_symlink(),
                    'Refusing cleanup outside the exact private SourceTV file')
            self.demo_source.unlink()
            require(not self.demo_source.exists(),'Private game SourceTV residue remained after cleanup')
            if stage.is_file() and stage.resolve()!=final.resolve():
                require(stage.resolve().parent==self.cfg.out.resolve() and stage.name=='deagle-control.dem' and not stage.is_symlink(),
                        'Refusing cleanup outside the exact run staging DEM')
                stage.unlink()
                require(not stage.exists(),'C: staging DEM remained after final copy')
            result['private_demo_source']['source_removed_after_verified_copy']=True
            result['private_demo_source']['staging_removed_after_verified_copy']=not stage.exists()
            result['private_demo_source']['source_absent_after_cleanup']=not self.demo_source.exists()
            result['private_demo_source']['artifact_status']=result.get('status')
            if result.get('status')=='captured_pending_sourcetv_qualification':
                result['demo']={'path':str(final),'size':final.stat().st_size,'sha256':sha(final)}
            else:
                result['partial_demo']={'path':str(final),'size':final.stat().st_size,'sha256':sha(final),
                                        'acceptance':False,'reason':'capture run did not reach qualified control status'}
            result['schema']='current14188-awp-sas-control.v4'
            result['validation_required']={
                'pre_record_live_inventory':'exact two-pass owner/controller/team/model/weapon identity is recorded before tv_record',
                'recorded_current_build_source_tv':'must independently confirm CT/SAS pawn, item-9 AWP, item-42 knife, and active knife full-handle timeline',
                'pose_or_visibility':'not measured by this control','acceptance':False}
        try:
            post=self._post_census(normal_exit)
        except Exception as exc:
            # A post-run census error must not erase the fact that the owned
            # process already ran and closed; preserve both records explicitly.
            post={'pass':False,'attempts':[],'error':f'{type(exc).__name__}: {exc}','collector_exception':True}
        result['full_census']={'preflight':self.result.get('host_preflight'),'post_cleanup':post,
            'collector_sha256':CENSUS_SHA,'manifest':self.manifest,
            'material_path_prefix':MATERIAL_PREFIX,'material_path_policy':'any executable path beneath this tree blocks preflight and post-cleanup, regardless of process name',
            'baseline_policy':'gameinfo.gi/lookat baselines are verified unchanged; broad Steam userconfig is not rolled back',
            'time_wait_policy':f'only owner PID 0 TIME_WAIT endpoints may drain after exact normal exit, bounded to {TIME_WAIT_DRAIN_SECONDS:.0f}s'}
        if not post['pass'] or not normal_exit:
            result['full_census']['pass']=False
            result['status']='failed_or_unqualified'
            result['failure']=result.get('failure') or ('Full post-cleanup census did not clear' if not post['pass'] else 'Normal owned process exit was not proved')
        else: result['full_census']['pass']=True
        result['full_census']['normal_owned_exit']=normal_exit
        self.result=result
        self._save()
        return result

def plan_summary():
    require(sha(BASE_PATH)==BASE_SHA,'Pinned base control changed')
    require(sha(READER_PATH)==READER_SHA,'Pinned live inventory reader changed')
    manifest=manifest_inputs()
    require(POWERSHELL_EXE.is_file() and not POWERSHELL_EXE.is_symlink() and sha(POWERSHELL_EXE)==POWERSHELL_SHA,
            'Pinned PowerShell 7 executable changed')
    return {'schema':'current14188-awp-sas-control.v4','execution_default':False,'native_run_performed':False,
        'runner_sha256':sha(Path(__file__)),'full_census_collector_sha256':CENSUS_SHA,'installed_build_manifest':manifest,
        'powershell_executable':{'path':str(POWERSHELL_EXE.resolve()),'sha256':POWERSHELL_SHA},
        'base_control_sha256':BASE_SHA,'live_inventory_reader_sha256':READER_SHA,'all_source_pins':all_source_pins(),
        'commands':['tv_enable 1','tv_delay 0','game_type 0','game_mode 1','map de_nuke','sv_cheats 1','jointeam 3 1',
            'give weapon_awp','slot3','two-pass exact-owned live inventory qualification','tv_record <unique>','bounded recorded interval','tv_stoprecord','quit'],
        'pre_record_gate':'before tv_record: local reciprocal controller + current CT/SAS model + item-42/subclass-294910436 active knife + exactly one owned item-9/subclass-2473296462 AWP inactive; exact full handles and owner links',
        'preflight':'full installed-manifest census plus exact three known baseline hashes, NVIDIA event 153/76139, all-state scoped TCP census, and CIM executable-path scan under B:\\kajiya-main\\target\\conversation-runs',
        'cleanup':'normal quit only; never force-terminate; post-full-census waits up to 180 seconds only for PID 0 TIME_WAIT; sourceTV file is copied and hash-verified before removal of only its exact unique path',
        'user_config_policy':'does not roll back broad Steam userconfig; pinned gameinfo/lookat baselines must remain unchanged',
        'acceptance':False}

def write_plan(path:Path):
    require(path.is_absolute() and path.resolve().is_relative_to(ROOT.resolve()),'Plan output must be an absolute workspace path')
    require(path.parent.is_dir() and not path.exists(),'Plan output parent must exist and target must be create-new')
    payload=json.dumps(plan_summary(),indent=2,sort_keys=True)+'\n'
    with path.open('x',encoding='utf-8',newline='\n') as stream:stream.write(payload)
    return {'status':'plan_saved','path':str(path.resolve()),'sha256':sha(path),'runner_sha256':sha(Path(__file__))}

def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--execute',action='store_true');ap.add_argument('--out',type=Path);ap.add_argument('--port',type=int);ap.add_argument('--demo-out',type=Path,help='optional create-new absolute C: final DEM path; defaults inside --out');ap.add_argument('--write-plan',type=Path);ap.add_argument('--plan',type=Path);ap.add_argument('--plan-sha256');args=ap.parse_args(argv)
    if not args.execute:
        if args.plan is not None or args.plan_sha256 is not None:ap.error('--plan and --plan-sha256 are only valid with --execute')
        result=write_plan(args.write_plan) if args.write_plan is not None else plan_summary()
        print(json.dumps(result,indent=2));return 0
    if args.out is None:ap.error('--execute requires --out')
    if args.plan is None or args.plan_sha256 is None:ap.error('--execute requires --plan and --plan-sha256')
    if args.write_plan is not None:ap.error('--write-plan cannot be combined with --execute')
    try:
        runner=AWPControlV4(base.Config(base.CS2_EXE,args.out,port=args.port,record_seconds=3.0))
        result=runner.run(plan_path=args.plan,plan_digest=args.plan_sha256,demo_out=args.demo_out);print(json.dumps(result,indent=2,sort_keys=True))
        return 0 if result.get('status')=='captured_pending_sourcetv_qualification' else 2
    except Exception as exc:
        print(json.dumps({'status':'refused','error':f'{type(exc).__name__}: {exc}','native_run_performed':False}),file=sys.stderr);return 2

if __name__=='__main__':raise SystemExit(main())
