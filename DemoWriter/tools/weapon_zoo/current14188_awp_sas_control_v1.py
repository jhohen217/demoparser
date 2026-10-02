#!/usr/bin/env python3
"""Prepare/execute one isolated CT/SAS AWP-inventory control.

Default is a plan only. `--execute` launches one owned disposable CS2 process,
joins the human local controller to CT, gives an AWP, selects slot 3, then
requires two exact-owned current14188 inventory samples proving SAS + active
default CT knife + inactive owned AWP before SourceTV recording begins. It
never launches implicitly and normal-quits only; native execution is reserved
for the root coordinator.
"""
from __future__ import annotations
import argparse, datetime as dt, hashlib, importlib.util, json, secrets, struct, sys
from pathlib import Path
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'tools'))
BASE_PATH=ROOT/'tools/weapon_zoo/current14188_deagle_control.py'
BASE_SHA='CC46B22755692EDE08B0322D6C328BA27C9BA5DB31CB636AEB2A9FACC22C1D60'
READER_PATH=Path(__file__).with_name('read_owned_live_inventory_14188_v1.py')
READER_SHA='3E1ECC95FFC795D11970160C8B9BD837CB5E48CB09C6DE0A118EAF09EC529665'
SCHEMA='current14188-awp-sas-control.v1'

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()
def require(ok,msg):
    if not ok:raise RuntimeError(msg)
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

class AWPControl(base.DeagleControl):
    def __init__(self,config,*,popen=None,**kwargs):
        self.owner_token='n14185_owner_'+secrets.token_hex(12)
        raw_popen=popen or base.subprocess.Popen
        def owned_popen(argv,**opts):
            argv.extend(['+echo',self.owner_token])
            return raw_popen(argv,**opts)
        super().__init__(config,popen=owned_popen,**kwargs)
        self.pre_record_inventory=None
        self._awp_mode=True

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
        if name=='join-team':command='jointeam 3 1'
        if name=='record-start':
            # The reader and exact item predicates run before TV recording; an
            # uncertain or mismatched inventory therefore cannot create a demo.
            base.DeagleControl._send(self,'give weapon_awp','give-awp',wait=0.5)
            base.DeagleControl._send(self,'slot3','select-ct-knife',wait=0.5)
            self._live_inventory()
        if name in ('give-deagle','select-pistol'):
            self.result.setdefault('not_dispatched_base_steps',[]).append({'name':name,'reason':'AWP/SAS control replaces Deagle-specific post-record steps'})
            self._save()
            if wait:self.sleep(wait)
            return 'not dispatched in AWP control'
        return base.DeagleControl._send(self,command,name,wait)

    def run(self):
        require(sha(BASE_PATH)==BASE_SHA,'Pinned base control changed')
        require(sha(READER_PATH)==READER_SHA,'Pinned inventory reader changed')
        self.result['source_pins']=reader_source_pins()
        result=super().run()
        if result.get('status')=='captured_pending_sourcetv_qualification':
            old=Path(result['demo']['path']);new=old.with_name('awp-sas-control.dem')
            require(not new.exists(),'AWP/SAS demo destination already exists')
            old.rename(new)
            result['schema']=SCHEMA
            result['demo']['path']=str(new)
            result['demo']['sha256']=base.sha256_file(new)
            result['validation_required']={
                'pre_record_live_inventory':'exact two-pass owner/controller/team/model/weapon identity is recorded before tv_record',
                'recorded_current_build_source_tv':'must independently confirm CT/SAS pawn, item-9 AWP, item-42 knife, and active knife full-handle timeline',
                'pose_or_visibility':'not measured by this control',
                'acceptance':False,
            }
            self._save()
        return result

def plan_summary():
    require(sha(BASE_PATH)==BASE_SHA,'Pinned base control changed')
    require(sha(READER_PATH)==READER_SHA,'Pinned live inventory reader changed')
    return {'schema':SCHEMA,'execution_default':False,'native_run_performed':False,
        'base_control_sha256':BASE_SHA,'live_inventory_reader_sha256':READER_SHA,'all_source_pins':reader_source_pins(),
        'commands':['tv_enable 1','tv_delay 0','game_type 0','game_mode 1','map de_nuke','sv_cheats 1','jointeam 3 1',
            'give weapon_awp','slot3','two-pass exact-owned live inventory qualification','tv_record <unique>','bounded recorded interval','tv_stoprecord','quit'],
        'pre_record_gate':'before tv_record: local reciprocal controller + current CT/SAS model + item-42/subclass-294910436 active knife + exactly one owned item-9/subclass-2473296462 AWP inactive; exact full handles and owner links',
        'cleanup':'normal quit only; never force-terminate; existing host/process/listener guards retained',
        'acceptance':False}

def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--execute',action='store_true');ap.add_argument('--out',type=Path);ap.add_argument('--port',type=int);args=ap.parse_args(argv)
    if not args.execute:print(json.dumps(plan_summary(),indent=2));return 0
    if args.out is None:ap.error('--execute requires --out')
    try:
        runner=AWPControl(base.Config(base.CS2_EXE,args.out,port=args.port,record_seconds=3.0))
        result=runner.run();print(json.dumps(result,indent=2,sort_keys=True))
        return 0 if result.get('status')=='captured_pending_sourcetv_qualification' else 2
    except Exception as exc:
        print(json.dumps({'status':'refused','error':f'{type(exc).__name__}: {exc}','native_run_performed':False}),file=sys.stderr);return 2

if __name__=='__main__':raise SystemExit(main())
