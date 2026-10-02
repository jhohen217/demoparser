"""AnimTime diagnostic with a narrow stable exact-cursor wait extension.

This adapter composes the frozen cumulative V20 preparation/runtime; it does
not alter hooks, sample count/order, ownership, cleanup, or acceptance. Only
the two stable_tick(3, 8) reads inside simple.exact_tick receive a 20-second
wait budget. Other timing contracts remain unchanged. The original 198F/AC605
proofs remain ancestry only. A fresh two-write preservation report is
mandatory before preparing a native diagnostic plan.
"""
from pathlib import Path
import argparse, hashlib, importlib.util, json, sys

ROOT=Path('C:/demoparser/DemoWriter'); HERE=Path(__file__).resolve().parent
PARENT=HERE/'run_cumulative_rebuild_attachment_diagnostic_14188_v2.py'
PARENT_SHA='2E81550092B91397F467524042E32C0E66FC55CD54DEC3C51F19B21D3ECC09D2'
BASE=ROOT/'.scratch/final-graft-cumulative-v6-wb326-v10/wF2/old-demo-engine-recipes.dem'
BASE_SHA='198F381A900A9A14AFE2822AB746A4F6462434D15960EC080D5406CC78A820B6'
PARENT_PROOF=ROOT/'reports/build-transition-14188-20261001/two-tick-geometry-cpu-checkpoint-v1/cumulative-new-wb326-attachment-inputs-v2.json'
PARENT_PROOF_SHA='A6B9EB3F75816B2C75319468374D5E192F91E0DE17FDC2F7657B949D3C8A897B'
PARENT_SCHEDULE=ROOT/'reports/build-transition-14188-20261001/two-tick-geometry-cpu-checkpoint-v1/cumulative-new-wb326-attachment-schedule-v2.json'
BASE_PLAN=ROOT/'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1/final-ac605-noimage-v17-root-plan-v2.json'
BASE_PLAN_SHA='1E264C6F565F2517186497F2440E1999C8B2927A59168391AA8A2FAE48B648EF'
AC605=ROOT/'.scratch/awp-sequence-age-applied-198f-v1/awp-sequence-age-applied.dem'
AC605_SHA='AC60548A843C222663E123997003F26BAFDC16B5B896841FAD8113E1A08EF3C9'
AC605_RECEIPT=ROOT/'reports/build-transition-14188-20261001/two-tick-geometry-cpu-checkpoint-v1/ac605-twofield-derivation-verified-v1.json'
AC605_RECEIPT_SHA='93271E7A4940CFD2AD200CB9F566E14C0F0F59D92CA9E217436E2E7E68DADF9E'
AC605_PRESERVATION=ROOT/'.scratch/awp-sequence-age-full-preservation-v1/report.json'
AC605_PRESERVATION_SHA='7091476791FC8276A9AB90EAFFF62349C7BA761709CE7319B1F7EDE157BDF889'
ANIM=ROOT/'.scratch/awp-animtime-native-premise-schedule-v2'
DEMO=ANIM/'awp-animtime-diagnostic.dem'; DEMO_SHA='B3376CFAF57282C53BA0C6859B8EAD751AC23C8A4E137D9B6BAFBF0A55DD38D4'
SCHEDULE=ANIM/'schedule.json'; SCHEDULE_SHA='5A80C1EB54F45BA7A548CBE17B8DDA38AA50376C4E0F8520D24208ACF7E0FCE2'
PREMISE=ANIM/'proof.json'; PREMISE_SHA='D7B4640FCDB1637C8E26FDF2A7950DEFA1587263E1241BD389124ACD25FBEA48'
APPLICATION=ANIM/'application-transcript.json'; APPLICATION_SHA='0B9AD19AEEA499AA17DD4ADA668C779E9A21FBE5A9CFC528CB07F11EBCDCD4CF'
WRITER=ROOT/'.scratch/scheduled-time-ticks-cpu-v1/schedule-entity-fields-time-ticks.exe'; WRITER_SHA='03CFBD13B80319B475B19D962E6BB11383EFD45680CF9331B3EF1B7F53087C5C'
GEOMETRY_TEMPLATE=ROOT/'reports/build-transition-14188-20261001/two-tick-geometry-cpu-checkpoint-v1/attachment15-awp-root-schedule.json'
GEOMETRY_TEMPLATE_SHA='6FB761C1AB55F877439AD9C0798B0ADBEF1CD7FB74D2ABCE155B0D5585B5226A'
GEOMETRY_SCHEDULE=ROOT/'reports/build-transition-14188-20261001/awp-animtime-native-premise-schedule-v2/attachment15-awp-animtime-schedule.json'
GEOMETRY_SCHEDULE_SHA='FD974810DCBF5FAF39519830C3E56FA70B7B0BC3D87A95E8F3AB23D848CABF7B'
PRESERVATION_SCHEMA='awp-animtime-two-write-preservation.14188.v1'
PRESERVATION=ROOT/'.scratch/awp-animtime-preservation-audit-v2/audit-v2.json'
PRESERVATION_SHA='3D85AA299BE3B39BCBC9A200F82ADEE012D3B4944FDF87AE17E0D3AC43BFE780'
ACTIVE_PRESERVATION_PATH=None
ACTIVE_PRESERVATION_SHA=None
SOURCE_KIND='cumulative_animtime_diagnostic'
V1_ADAPTER=HERE/'run_cumulative_animtime_attachment_diagnostic_14188_v1.py'
V1_ADAPTER_SHA='7BF7308AD5237914C26B119B16F7A75B7FA164C9AF8FA606551E6A82573CD310'
CURSOR_BUDGET_SCHEMA='animtime-exact-cursor-budget.14188.v1'
CURSOR_READS=3
CURSOR_REQUESTED_SECONDS=8
CURSOR_EFFECTIVE_SECONDS=20

def require(ok,msg):
    if not ok: raise ValueError(msg)
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def read(p): return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def load(p,name):
    spec=importlib.util.spec_from_file_location(name,p); mod=importlib.util.module_from_spec(spec); sys.modules[name]=mod; spec.loader.exec_module(mod); return mod
def file_pin(path,expected):
    p=Path(path); require(p.is_file() and sha(p)==expected.upper(),'Pinned AnimTime input changed: '+str(p)); return p

require(sha(PARENT)==PARENT_SHA,'Frozen cumulative V2 parent changed')
require(sha(V1_ADAPTER)==V1_ADAPTER_SHA,'Frozen AnimTime V1 adapter changed')
parent=load(PARENT,'animtime_cumulative_parent')

def validate_schedule_rows(rows):
    expected=[
        {'tick':1549,'entity_index':574,'class_id':184,'serial':483,'field_path':[0],'value':{'type':'timeticks','value':114171}},
        {'tick':1702,'entity_index':574,'class_id':184,'serial':483,'field_path':[0],'value':{'type':'timeticks','value':113669}},
    ]
    require(rows==expected,'Only the observed AnimTime alignment and native-value restore writes are admitted')

def verify_application_core():
    file_pin(DEMO,DEMO_SHA); file_pin(SCHEDULE,SCHEDULE_SHA); file_pin(PREMISE,PREMISE_SHA); file_pin(APPLICATION,APPLICATION_SHA); file_pin(WRITER,WRITER_SHA)
    tx=read(APPLICATION)
    require(tx.get('schema')=='awp-animtime-diagnostic-application-transcript.v1','Wrong AnimTime application transcript')
    run=tx.get('actual_execution',{})
    require(type(run.get('writer_exit_code')) is int and run['writer_exit_code']==0 and run.get('writer_stdout')=='applied 2 scheduled entity-field writes; 51486043 -> 51486055 bytes','Actual two-write schedule application required')
    for key,path,pin in [('writer',WRITER,WRITER_SHA),('base',AC605,AC605_SHA),('schedule',SCHEDULE,SCHEDULE_SHA),('output_demo',DEMO,DEMO_SHA)]:
        row=tx.get(key,{})
        require(Path(row.get('path','')).resolve()==path.resolve() and row.get('sha256','').upper()==pin,'Application transcript '+key+' binding differs')
    schedule=read(SCHEDULE); require(type(schedule) is dict and set(schedule)=={'writes'} and type(schedule['writes']) is list,'Wrong AnimTime schedule envelope')
    validate_schedule_rows(schedule['writes'])
    premise=read(PREMISE)
    require(premise.get('schema')=='native-premise-gated-awp-animtime-schedule.v2' and premise.get('input_demo',{}).get('sha256')==AC605_SHA and premise.get('dem_write_performed') is False and premise.get('apply_authorized') is False and premise.get('native_acceptance') is False and premise.get('phase_qualified') is False and premise.get('physical_acceptance') is False,'Premise proof overclaims or names another base')
    require(premise.get('reset',{}).get('tick')==1702 and premise['reset'].get('wire_value')==113669 and premise['reset'].get('explicit_reset') is True,'Observed native restore row differs')
    require(tx.get('scope','').startswith('Two additional AWP574 AnimTime TimeTicks writes relative to failed sequence/start diagnostic AC605.'),'Transcript scope text differs')
    return {'schema':'animtime-application-admission.14188.v1','base_sha256':AC605_SHA,'candidate_sha256':DEMO_SHA,'writes':schedule['writes'],'writer_exit_code':0,'native_execution':False,'physical_acceptance':False,'acceptance':False,'pins':{str(p.resolve()):sha(p) for p in (DEMO,SCHEDULE,PREMISE,APPLICATION,WRITER,AC605)}}

def verify_cached_ancestry():
    file_pin(BASE,BASE_SHA); file_pin(AC605,AC605_SHA); file_pin(BASE_PLAN,BASE_PLAN_SHA); file_pin(AC605_RECEIPT,AC605_RECEIPT_SHA); file_pin(AC605_PRESERVATION,AC605_PRESERVATION_SHA)
    plan=read(BASE_PLAN); receipt=read(AC605_RECEIPT); audit=read(AC605_PRESERVATION)
    require(plan.get('candidate_sha256')==AC605_SHA and plan.get('acceptance') is False and plan.get('native_execution_performed') is False,'Cached AC605 plan not ancestry-only or candidate differs')
    require(receipt.get('schema')=='cumulative-sequence-age-derived-admission.14188.v1' and receipt.get('base_sha256')==BASE_SHA and receipt.get('derived_sha256')==AC605_SHA and receipt.get('native_success_inherited') is False and receipt.get('physical_acceptance') is False,'Cached AC605 derivation receipt differs')
    require(audit.get('derived',{}).get('sha256')==AC605_SHA and audit.get('base',{}).get('sha256')==BASE_SHA and audit.get('native_acceptance') is False,'Cached AC605 preservation ancestry differs')
    return {'base_sha256':BASE_SHA,'ac605_sha256':AC605_SHA,'prepared_plan':{'path':str(BASE_PLAN.resolve()),'sha256':BASE_PLAN_SHA},'two_field_receipt':{'path':str(AC605_RECEIPT.resolve()),'sha256':AC605_RECEIPT_SHA},'prior_preservation':{'path':str(AC605_PRESERVATION.resolve()),'sha256':AC605_PRESERVATION_SHA},'scope':'cached ancestry only; its historical writer/source pins are not current runtime requirements'}

def verify_new_preservation(path,pin):
    require(Path(path).resolve()==PRESERVATION.resolve() and str(pin).upper()==PRESERVATION_SHA,'Exact sealed AnimTime audit v2 required')
    rpath=file_pin(path,pin); r=read(rpath)
    require(r.get('schema')==PRESERVATION_SCHEMA and r.get('status')=='PASS','Fresh complete AnimTime preservation audit must pass')
    require(r.get('base',{}).get('sha256')==AC605_SHA and Path(r['base']['path']).resolve()==AC605.resolve() and r.get('candidate',{}).get('sha256')==DEMO_SHA and Path(r['candidate']['path']).resolve()==DEMO.resolve(),'Fresh preservation audit DEM lineage differs')
    require(r.get('native_execution') is False and r.get('native_acceptance') is False,'Preservation audit overclaims native acceptance')
    fs=r.get('full_field_export',{})
    require(fs.get('all_other_field_rows_identical_in_order') is True and fs.get('candidate_all_field_writes')==fs.get('base_all_field_writes')+2,'Complete field stream differs beyond two inserted rows')
    rows=fs.get('added_field_writes'); require(type(rows) is list and len(rows)==2,'Exact two new raw field rows required')
    expected=[(1549,'24:fbfb06'),(1702,'24:85f806')]
    for row,(tick,bits) in zip(rows,expected):
        require(row.get('tick')==tick and row.get('entity_index')==574 and row.get('field_path')==[0] and row.get('raw_bits')==bits and 'CWeaponAWP.m_flAnimTime' in row.get('field',''),'AnimTime typed/raw write differs')
    life=r.get('entity_lifecycles',{}); require(life.get('equal') is True and life.get('base_sha256')==life.get('candidate_sha256'),'Entity lifecycles changed')
    frames=r.get('raw_frames',{}); changed=frames.get('changed_frames',[])
    require([x.get('tick') for x in changed]==[1549,1702] and all(x.get('nonentity_payloads_byte_identical') is True for x in changed) and frames.get('all_other_outer_frames_byte_identical') is True and frames.get('network_message_order_and_nonentity_payloads_preserved') is True and frames.get('preamble_magic_identical') is True and all(x.get('packet_nondata_envelope_byte_identical') is True for x in changed) and [x.get('target_tick') for x in frames.get('preamble_pointer_targets',[])]==[7859,7859] and all(x.get('target_equal') is True for x in frames.get('preamble_pointer_targets',[])),'Raw packet/frame preservation differs')
    pin_rows=r.get('tool_pins',{}); require(type(pin_rows) is dict and len(pin_rows)==4,'Expected four preservation tool pins')
    retained=[{'path':str(rpath.resolve()),'sha256':sha(rpath)}]
    for row in pin_rows.values():
        p=file_pin(row['path'],row['sha256']); retained.append({'path':str(p.resolve()),'sha256':sha(p)})
    for key in ('candidate_export_gzip','candidate_export_stderr','base_existing_export'):
        row=fs.get(key); require(type(row) is dict,'Missing retained full export '+key); p=file_pin(row['path'],row['sha256']); retained.append({'path':str(p.resolve()),'sha256':sha(p)})
    # The audit output itself is the independent comparison result. Rehash its
    # exact raw operands, but do not repeat the multi-million-row decode.
    return {'path':str(rpath.resolve()),'sha256':sha(rpath),'schema':PRESERVATION_SCHEMA,'status':'PASS','added_rows':rows,'field_write_counts':[fs['base_all_field_writes'],fs['candidate_all_field_writes']],'all_other_rows_ordered_equal':True,'entity_lifecycles_equal':True,'raw_frames_changed_ticks':[1549,1702],'source_pins':{x['path']:x['sha256'] for x in retained},'native_execution':False,'native_acceptance':False}

def prepare(base,verifier,version,mp,mh,out,demo,demo_sha,schedule,kind,proof,proof_sha,source_kind=SOURCE_KIND,preservation_path=None,preservation_sha256=None):
    if preservation_path is None: preservation_path=ACTIVE_PRESERVATION_PATH or PRESERVATION
    if preservation_sha256 is None: preservation_sha256=ACTIVE_PRESERVATION_SHA or PRESERVATION_SHA
    require(version=='v20' and kind=='diagnostic' and source_kind==SOURCE_KIND,'Only exact AnimTime diagnostic V20 is admitted')
    require(Path(demo).resolve()==DEMO.resolve() and str(demo_sha).upper()==DEMO_SHA,'AnimTime candidate DEM/SHA differs')
    require(Path(proof).resolve()==APPLICATION.resolve() and str(proof_sha).upper()==APPLICATION_SHA,'Exact two-write application transcript required')
    require(Path(schedule).resolve()==GEOMETRY_SCHEDULE.resolve(),'Exact derived Attachment15 schedule required')
    admission=verify_application_core(); ancestry=verify_cached_ancestry()
    require(sha(GEOMETRY_TEMPLATE)==GEOMETRY_TEMPLATE_SHA and sha(GEOMETRY_SCHEDULE)==GEOMETRY_SCHEDULE_SHA,'Frozen/direct schedule input changed')
    expected=read(GEOMETRY_TEMPLATE); expected['mapping_proof']={'path':str(APPLICATION.resolve()),'sha256':APPLICATION_SHA}
    require(read(schedule)==expected,'Only direct1549/source326/two-repeat attachment scope with the new application mapping is admitted')
    preservation=verify_new_preservation(preservation_path,preservation_sha256)
    # Reuse the exact prepared base recipe and sealed AC605 ancestry. Re-enter
    # the maintained V3 preparation directly; do not rerun cumulative stages
    # or the historical 5.8M-row derivation scan.
    v2,_,_=parent.v3.modules(); v1,_=v2._modules(); old_v1_prepare=v1.prepare; v1.prepare=parent.ORIGINAL_V1_PREPARE
    try:
        plan=parent.ORIGINAL_V3_PREPARE(base,verifier,version,mp,mh,out,parent.BASE,parent.BASE_SHA,parent.BASE_SCHEDULE,'diagnostic',parent.BASE_PROOF,parent.BASE_PROOF_SHA,'standard')
    finally: v1.prepare=old_v1_prepare
    require(plan['candidate']==str(parent.BASE.resolve()) and plan['candidate_sha256']==parent.BASE_SHA,'Original native plan was not confined to historical base demo')
    require(read(BASE_PLAN)['derived_candidate_sha256']==AC605_SHA and read(AC605_RECEIPT)['derived_sha256']==AC605_SHA,'Cached AC605 ancestry proof missing')
    plan['original_base_only_native_plan']={'candidate':str(parent.BASE.resolve()),'candidate_sha256':parent.BASE_SHA,'proof':str(parent.BASE_PROOF.resolve()),'proof_sha256':parent.BASE_PROOF_SHA,'scope':'historical base only; no native result inherited for the derived candidate'}
    plan.update(candidate=str(DEMO.resolve()),candidate_sha256=DEMO_SHA,schedule=str(Path(schedule).resolve()),proof=str(APPLICATION.resolve()),proof_sha256=APPLICATION_SHA,source_kind=SOURCE_KIND,
        animtime_application_admission=admission,animtime_preservation_admission=preservation,prior_sequence_age_ancestry=ancestry,
        native_success_inherited=False,full_noimage_validation_passed=False,acceptance=False,
        animtime_adapter_path=str(Path(__file__).resolve()),animtime_adapter_sha256=sha(__file__))
    plan['pins'].update(admission['pins']); plan['pins'].update({str(Path(p).resolve()):h for p,h in preservation['source_pins'].items()})
    for p in (Path(__file__),PARENT,GEOMETRY_TEMPLATE,Path(schedule),Path(proof),Path(demo),Path(preservation_path),BASE_PLAN,AC605_RECEIPT,AC605_PRESERVATION,parent.BASE,parent.BASE_PROOF,PARENT_PROOF,PARENT_SCHEDULE):plan['pins'][str(p.resolve())]=sha(p)
    plan['pins'][str(V1_ADAPTER.resolve())]=V1_ADAPTER_SHA
    plan['stable_exact_cursor_budget']={
        'schema':CURSOR_BUDGET_SCHEMA,
        'scope':'Only simple.exact_tick; its two sequential stable_tick(3,8) reads receive timeout 20 seconds.',
        'reads':CURSOR_READS,'requested_timeout_seconds':CURSOR_REQUESTED_SECONDS,
        'effective_timeout_seconds':CURSOR_EFFECTIVE_SECONDS,
        'two_independent_held_reads_required':True,'exact_requested_tick_required':True,
        'other_stable_tick_requests_unchanged':True,
    }
    return plan

def reconstruct_plan(plan_path,plan_sha):
    require(sha(plan_path)==str(plan_sha).upper(),'Reviewed AnimTime plan changed'); plan=read(plan_path)
    require(plan.get('kind')=='diagnostic' and plan.get('source_kind')==SOURCE_KIND and plan.get('animtime_adapter_sha256')==sha(__file__) and plan.get('native_success_inherited') is False and plan.get('acceptance') is False,'AnimTime diagnostic plan scope differs')
    require(plan.get('pins') and all(sha(p)==h for p,h in plan['pins'].items()),'An AnimTime plan input changed')
    base,verifier,*_=parent.v3.load_base('v20'); v2,_,_=parent.v3.modules(); v1,_=v2._modules(); v1.bind(base,verifier,plan['recovery_manifest_path'],plan['recovery_manifest_sha256'])
    regenerated=prepare(base,verifier,'v20',Path(plan['recovery_manifest_path']),plan['recovery_manifest_sha256'],Path(plan['output']),Path(plan['candidate']),plan['candidate_sha256'],Path(plan['schedule']),plan['kind'],Path(plan['proof']),plan['proof_sha256'],SOURCE_KIND,Path(plan['animtime_preservation_admission']['path']),plan['animtime_preservation_admission']['sha256'])
    require(regenerated==plan,'Serialized AnimTime plan does not equal fresh maintained prepare reconstruction')
    require(not Path(plan['output']).exists(),'Prepare output was created before native execution')
    return plan

def install_exact_tick_budget(simple):
    """Wrap only the frozen exact-tick assertion's two 3/8-second polls."""
    original=simple.exact_tick
    require(callable(original),'Frozen exact_tick entrypoint unavailable')
    def exact_tick_with_budget(nc,tick):
        stable=nc.stable_tick
        def extended(reads=3,timeout=10.0):
            if type(reads) is int and reads==CURSOR_READS and type(timeout) in (int,float) and timeout==CURSOR_REQUESTED_SECONDS:
                return stable(reads,CURSOR_EFFECTIVE_SECONDS)
            return stable(reads,timeout)
        nc.stable_tick=extended
        try:return original(nc,tick)
        finally:nc.stable_tick=stable
    simple.exact_tick=exact_tick_with_budget
    return original

def install_runtime_budget(v3):
    """Wrap the V3-loaded base's exact-tick entrypoint for this execution."""
    old_load_base=v3.load_base; patched=[]
    def budgeted_load_base(version):
        base,*rest=old_load_base(version)
        simple=getattr(base,'simple',None)
        require(simple is not None,'Frozen base simple module unavailable')
        if not getattr(simple,'_animtime_v2_budget_installed',False):
            original=install_exact_tick_budget(simple)
            simple._animtime_v2_budget_installed=True
            patched.append((simple,original))
        return base,*rest
    v3.load_base=budgeted_load_base
    return old_load_base,patched

def restore_runtime_budget(v3,old_load_base,patched):
    for simple,original in patched:
        simple.exact_tick=original
        delattr(simple,'_animtime_v2_budget_installed')
    v3.load_base=old_load_base

def execute(plan_path,plan_sha,mp,mh):
    plan=reconstruct_plan(plan_path,plan_sha)
    require(plan.get('stable_exact_cursor_budget')=={
        'schema':CURSOR_BUDGET_SCHEMA,
        'scope':'Only simple.exact_tick; its two sequential stable_tick(3,8) reads receive timeout 20 seconds.',
        'reads':CURSOR_READS,'requested_timeout_seconds':CURSOR_REQUESTED_SECONDS,
        'effective_timeout_seconds':CURSOR_EFFECTIVE_SECONDS,
        'two_independent_held_reads_required':True,'exact_requested_tick_required':True,
        'other_stable_tick_requests_unchanged':True,
    },'Exact-cursor wait budget contract differs')
    global ACTIVE_PRESERVATION_PATH, ACTIVE_PRESERVATION_SHA
    admission=plan['animtime_preservation_admission']
    ACTIVE_PRESERVATION_PATH=Path(admission['path']); ACTIVE_PRESERVATION_SHA=admission['sha256']
    v3=parent.v3; old=v3.prepare; v3.prepare=prepare
    old_load_base,patched=install_runtime_budget(v3)
    try:return v3._execute(plan_path,plan_sha,mp,mh)
    finally:
        restore_runtime_budget(v3,old_load_base,patched)
        v3.prepare=old
        ACTIVE_PRESERVATION_PATH=None; ACTIVE_PRESERVATION_SHA=None

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--recovery-manifest',type=Path,required=True); ap.add_argument('--recovery-manifest-sha256',required=True); ap.add_argument('--plan',type=Path,required=True); ap.add_argument('--plan-sha256'); ap.add_argument('--out',type=Path); ap.add_argument('--demo',type=Path); ap.add_argument('--demo-sha256'); ap.add_argument('--schedule',type=Path); ap.add_argument('--proof',type=Path); ap.add_argument('--proof-sha256'); ap.add_argument('--preservation',type=Path,default=PRESERVATION); ap.add_argument('--preservation-sha256',default=PRESERVATION_SHA); ap.add_argument('--execute',action='store_true'); a=ap.parse_args()
    if a.execute:
        require(a.plan_sha256,'Reviewed plan SHA required'); execute(a.plan,a.plan_sha256,a.recovery_manifest,a.recovery_manifest_sha256)
    else:
        require(all([a.out,a.demo,a.demo_sha256,a.schedule,a.proof,a.proof_sha256,a.preservation,a.preservation_sha256]),'Fresh output, DEM, schedule, application proof, and full preservation pin required')
        base,verifier,*_=parent.v3.load_base('v20'); v2,_,_=parent.v3.modules(); v1,_=v2._modules(); v1.bind(base,verifier,a.recovery_manifest,a.recovery_manifest_sha256)
        p=prepare(base,verifier,'v20',a.recovery_manifest,a.recovery_manifest_sha256,a.out,a.demo,a.demo_sha256,a.schedule,'diagnostic',a.proof,a.proof_sha256,SOURCE_KIND,a.preservation,a.preservation_sha256)
        if a.plan.exists(): raise FileExistsError('Refusing to overwrite AnimTime prepared plan')
        a.plan.parent.mkdir(parents=True,exist_ok=True); a.plan.write_text(json.dumps(p,indent=2,allow_nan=False)+'\n',encoding='utf-8')
        print(json.dumps({'plan':str(a.plan.resolve()),'sha256':sha(a.plan),'native_execution':False,'acceptance':False}))
if __name__=='__main__': main()
