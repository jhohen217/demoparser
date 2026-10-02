"""Diagnostic admission and observed two-public-tick cadence, never full fidelity."""
import hashlib,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
DIAGNOSTIC=HERE/'run_backward_world_hud_diagnostic_14188_v4.py'
DIAGNOSTIC_SHA='98F68A9F2FA157782D4222F10B3FF2C29373E7FCC4AF4D6332E62BA69F61E607'
def require(ok,message):
    if not ok:raise ValueError(message)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def admit(path,pin,candidate,candidate_sha,load,worker_admit):
    require(sha(DIAGNOSTIC)==DIAGNOSTIC_SHA,'Frozen diagnostic source changed');require(sha(path)==pin.upper(),'Diagnostic receipt pin differs')
    r=json.loads(Path(path).read_text());require(r.get('schema')=='owned-backward-world-hud-diagnostic-run.14188.v4' and r.get('acceptance') is False,'Wrong explicit diagnostic scope')
    require(r.get('closed') is True and r.get('owned_exit_code')==0 and type(r['owned_exit_code']) is int and r.get('post_host_clear') is True,'Diagnostic normal close/full host clear absent')
    require('cleanup_failure' not in r and 'post_host_failure' not in r,'Diagnostic closure failure retained')
    require(r.get('pins',{}).get(str(DIAGNOSTIC))==DIAGNOSTIC_SHA and r['pins'].get(str(candidate))==candidate_sha.upper(),'Diagnostic source/candidate pin differs')
    for p,h in r['pins'].items():require(sha(p)==h,'Diagnostic input changed: '+p)
    owner=r['owner'];require(Path(owner['demo_path'])==Path(candidate) and owner['demo_sha256_pin'].upper()==candidate_sha.upper(),'Diagnostic owned demo differs')
    matches=[x for x in r.get('snapshots',[]) if x.get('tick')==1549 and x.get('target')==298];require(len(matches)==1,'One qualified diagnostic tick1549 row required')
    row=matches[0];require(row.get('diagnostic_only') is True and row.get('checks',{}).get('pass') is True,'Boundary source identity/presentation row unqualified')
    require(sha(row['path'])==row['sha256'],'Diagnostic raw row changed');raw=json.loads(Path(row['path']).read_text());process=raw['process']
    require(process['pid']==owner['cs2_pid'] and process['created_utc_ticks']==owner['expected_process_start_utc_ticks'] and process['owner_token']==owner['owner_token'],'Diagnostic raw owned process differs')
    d=load(DIAGNOSTIC,'geometry_diagnostic_v4');checks=d.diagnostic_checks(raw,d.expected_at(1549));require(checks==row['checks'] and checks['pass'],'Diagnostic raw checks not reproducible')
    require(raw['comparison']['verified'] is True and raw['observer_target_is_census_target'] is True and raw['target']['pawn_full_handle']&0x7fff==298 and raw['observer_camera']['local_current_pawn']['observer']['mode_u8']==3,'Diagnostic exact target/typed chase bracket absent')
    worker_pins=worker_admit(path,r)
    return {'schema':'geometry-diagnostic-admission.14188.v1','original_result':{'path':str(path),'sha256':sha(path)},'original_failure':r.get('failure'),'original_diagnostic_collection_complete':r.get('diagnostic_collection_complete',False),'qualified_row':{'tick':1549,'target':298,'path':row['path'],'sha256':row['sha256']},'worker_pins':worker_pins,'full_noimage_validation_passed':False,'acceptance':False,'scope':'Only independently reproduced body/weapon identity geometry prerequisites and normal closure; original selector failure retained'}
def step(nc,tick,assert_owned,exact_tick):
    require(type(tick) is int and tick>=2,'Actual positive two-tick endpoint required')
    assert_owned();before=exact_tick(nc,tick-2);reply=nc.command(['demo_step_tick 1'],timeout=10)
    after=exact_tick(nc,tick);assert_owned()
    return {'before':before,'command':'demo_step_tick 1','reply':reply,'after':after,'elapsed_public_ticks':2,'command_dispatches':1,'corrective_seek':False,'labels_are_actual_endpoints':True}
def schedule_steps(seek,tick,steps):
    require(type(steps) is list and all(type(x) is int for x in steps),'Exact integer cadence required')
    require(tick>=seek and tick-seek<=6 and (tick-seek)%2==0 and steps==list(range(seek+2,tick+1,2)),'Only direct paused seek or bounded actual +2 cadence')
def startup(nc,helper,demo,sess,out,load):
    require(sha(DIAGNOSTIC)==DIAGNOSTIC_SHA,'Frozen pause startup source changed')
    return load(DIAGNOSTIC,'geometry_original_pause_startup').pause_first_load(nc,helper,demo,sess,out)
