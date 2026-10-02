"""Manifest-bound derived-scalar diagnostic adapter.

The base 8D278 proof is recomputed through recovery-manifest V3 (current
76277 census, startup tick 0/1, named-root-only weapon capture). F812 is then
admitted solely through the pinned two-write scalar audit; native proof and
acceptance are never inherited.
"""
from pathlib import Path
import argparse, hashlib, importlib.util, json, sys

ROOT=Path(r'C:\demoparser\DemoWriter')
HERE=ROOT/'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1'
V3_PATH=ROOT/'tools/weapon_zoo/run_named_attachment_with_recovery_manifest_14188_v3.py'
V3_SHA='87CC8F31D0498DBBCD3B8B7B3F927E2634D00EC452DC50A87B9D7896449CE477'
MANIFEST=ROOT/'reports/build-transition-14188-20261001/clean-recovery-diagnostic-manifest-v1/manifest-event76277-current.json'
MANIFEST_SHA='1B5B2967B3BBA2293E5E86690ADEF05681400206432EC7754238CEB87578218B'
BASE=ROOT/'.scratch/final-graft-cumulative-v5-root/wF2/old-demo-engine-recipes.dem'
BASE_SHA='8D2786715221E29F49DE4C7B2AD668CCA753B57EA7A71B27789CB31DAA490893'
DERIVED=ROOT/'.scratch/awp-sequence-one-field-ab-v2/diagnostic.dem'
DERIVED_SHA='F812BAE06AEDC89BD049E616375AF7D1973CFD97F7632FEC6DDD2D0BE497163A'
PROOF=ROOT/'.scratch/final-14188-backward-hud-world-v4-root/validation-receipt.json'
PROOF_SHA='FC0E4497622DED46EE90D84F0E4C8567FFF30EE4C3C75AC0E7D016C752DCD511'
SCHEDULE=ROOT/'reports/build-transition-14188-20261001/two-tick-geometry-cpu-checkpoint-v1/attachment15-awp-root-schedule.json'
SCHEDULE_SHA='6FB761C1AB55F877439AD9C0798B0ADBEF1CD7FB74D2ABCE155B0D5585B5226A'
WRITE_SCHEDULE=ROOT/'.scratch/awp-sequence-one-field-ab-v2/schedule.json'
WRITE_SCHEDULE_SHA='793AF8ED4F5EAC1D0111D7B37D38642C33525D5B79C7261C3FE40961894D50C7'
AUDIT=ROOT/'reports/build-transition-14188-20261001/awp-sequence-one-field-ab-v2-audit-v1/report.json'
AUDIT_SHA='30748E1FA074A8C41145BE82B8AC3836C0AA5A94C6D1DF80B4D8791248BD984F'
AUDIT_SCRIPT=ROOT/'reports/build-transition-14188-20261001/awp-sequence-one-field-ab-v2-audit-v1/audit_awp_sequence_one_field.py'
AUDIT_SCRIPT_SHA='46C45489BA4A3944A86EE34D9AB48A7C96E0A46C3DF03893C8A4879CBC505D95'
RAW_AUDIT=ROOT/'reports/build-transition-14188-20261001/awp-sequence-one-field-ab-v2-audit-v1/raw-frame-message-comparison.json'
RAW_AUDIT_SHA='11D5FB9FD07097800025A69F86A8E6C0CF3F0233B25D2F3E136EAA9047E98C07'
RAW_AUDIT_SCRIPT=ROOT/'reports/build-transition-14188-20261001/awp-sequence-one-field-ab-v2-audit-v1/audit_raw_frame_message_delta.py'
RAW_AUDIT_SCRIPT_SHA='55B8075E6010CB89AE4B714C301D4DDD8709C6448D062E724D078A829569222C'
SCHEDULE_WRITER=ROOT/'.scratch/current-slotpool-target/debug/schedule-entity-fields.exe'
SCHEDULE_WRITER_SHA='0A788A57C23237E861C7240584B231402BC3065F14672D0F86B9BA88C0A74F19'
WRITER_TRANSCRIPT=ROOT/'.scratch/awp-sequence-one-field-ab-v2/writer-tool-transcript-v1.json'
WRITER_TRANSCRIPT_SHA='A3E80E2FF2049351CB3D03FDD3207349AE4112378AFCA42536822D4C30AF6B9D'
PLAN_SCHEMA='named-weapon-attachment-manifest-bound-plan.14188.v1'
SOURCE_KIND='derived_scalar_diagnostic'

def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def require(ok,msg):
    if not ok: raise ValueError(msg)
def load(path,name):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);sys.modules[name]=m;spec.loader.exec_module(m);return m

require(sha(V3_PATH)==V3_SHA,'Recovery manifest V3 adapter changed')
v3=load(V3_PATH,'manifest_attachment_v3_for_derived_scalar')
ORIGINAL_V3_PREPARE=v3.prepare
_initial_v2,_,_=v3.modules()
_initial_v1,_=_initial_v2._modules()
ORIGINAL_V1_PREPARE=_initial_v1.prepare

def verify_derivation():
    expected={BASE:BASE_SHA,DERIVED:DERIVED_SHA,PROOF:PROOF_SHA,SCHEDULE:SCHEDULE_SHA,
      WRITE_SCHEDULE:WRITE_SCHEDULE_SHA,AUDIT:AUDIT_SHA,AUDIT_SCRIPT:AUDIT_SCRIPT_SHA,
      RAW_AUDIT:RAW_AUDIT_SHA,RAW_AUDIT_SCRIPT:RAW_AUDIT_SCRIPT_SHA,
      SCHEDULE_WRITER:SCHEDULE_WRITER_SHA,WRITER_TRANSCRIPT:WRITER_TRANSCRIPT_SHA}
    for path,pin in expected.items():require(path.is_file() and sha(path)==pin,f'Derivation input pin changed: {path}')
    report=json.loads(AUDIT.read_text(encoding='utf-8-sig'))
    require(report.get('schema')=='awp-sequence-one-field-ab-offline-audit.v1' and report.get('status')=='PASS'
      and report.get('acceptance') is not True,'Scalar derivation audit is not a passing diagnostic report')
    require(report.get('base_sha256_matches_pinned_current_candidate') is True
      and report['artifacts']['base_demo']['sha256'].upper()==BASE_SHA
      and report['artifacts']['diagnostic_demo']['sha256'].upper()==DERIVED_SHA,'Audit demo binding differs')
    require(report.get('schedule_scope_verified')=={'writes':2,'entity_index':574,'class_id':184,'serial':483,
      'field_path':[4,9],'ticks':[1549,1550],'writes_type':'u64','restore_value':5},'Scalar write scope differs')
    values={'1548':'U64(5)','1549':'U64(1)','1550':'U64(5)'}
    require(report.get('sequence_values_by_tick')==values,'Scalar values differ')
    diffs=report.get('differences');require(type(diffs) is list and len(diffs)==1
      and diffs[0].get('field_path')==[4,9]
      and diffs[0].get('field_name')=='CWeaponAWP.CBodyComponentBaseAnimGraph.m_hSequence'
      and diffs[0].get('values_by_tick')==values,'Unexpected resident field differences')
    raw=json.loads(RAW_AUDIT.read_text(encoding='utf-8-sig'))
    require(raw.get('schema')=='awp-sequence-one-field-raw-frame-message-delta.v1' and raw.get('status')=='PASS'
      and raw.get('base_sha256')==BASE_SHA and raw.get('derived_sha256')==DERIVED_SHA
      and raw.get('changed_outer_frame_ticks')==[1549,1550]
      and raw.get('all_other_outer_frames_byte_identical') is True
      and raw.get('all_nonentity_network_messages_byte_identical') is True,'Raw frame/message comparison differs')
    tx=json.loads(WRITER_TRANSCRIPT.read_text(encoding='utf-8-sig'))
    require(tx.get('writer_exit_code')==0 and tx.get('base_sha256')==BASE_SHA and tx.get('output_sha256')==DERIVED_SHA
      and tx.get('schedule_sha256')==WRITE_SCHEDULE_SHA
      and 'applied 2 scheduled entity-field writes' in tx.get('writer_stdout',''),'Writer transcript differs')
    writes=json.loads(WRITE_SCHEDULE.read_text(encoding='utf-8-sig')).get('writes')
    require(writes==[
      {'serial':483,'tick':1549,'value':{'value':1,'type':'u64'},'class_id':184,'entity_index':574,'field_path':[4,9]},
      {'serial':483,'tick':1550,'value':{'value':5,'type':'u64'},'class_id':184,'entity_index':574,'field_path':[4,9]}],
      'Write schedule differs')
    return {'schema':'derived-scalar-field-audit-admission.14188.v1','base_demo':str(BASE.resolve()),
      'base_demo_sha256':BASE_SHA,'derived_demo':str(DERIVED.resolve()),'derived_demo_sha256':DERIVED_SHA,
      'audit_report':str(AUDIT.resolve()),'audit_report_sha256':AUDIT_SHA,
      'raw_frame_message_report':str(RAW_AUDIT.resolve()),'raw_frame_message_report_sha256':RAW_AUDIT_SHA,
      'changed_field':{'entity_id':574,'class_id':184,'serial':483,'path':[4,9],
        'name':'CWeaponAWP.CBodyComponentBaseAnimGraph.m_hSequence','values_by_tick':values},
      'schedule_write_count':2,'all_other_outer_frames_byte_identical':True,
      'all_nonentity_network_messages_byte_identical':True,'native_success_inherited':False,'acceptance':False}

def verify_recovery_inputs(manifest_path,manifest_sha):
    require(Path(manifest_path).resolve()==MANIFEST.resolve() and str(manifest_sha).upper()==MANIFEST_SHA,
            'Only the pinned current event76277 recovery manifest is admitted')
    require(sha(MANIFEST)==MANIFEST_SHA,'Current recovery manifest changed')
    state=json.loads(MANIFEST.read_text(encoding='utf-8-sig'))
    require(state.get('execution_allowed') is True and state.get('expected_nvidia_event_record_id')==76277
            and state.get('native_acceptance') is False and state.get('gpu_health_or_visibility_qualified') is False,
            'Recovery manifest scope differs')
    return state

def prepare(base,verifier,version,manifest_path,manifest_sha,out,demo,demo_sha,schedule,kind,proof,proof_sha,source_kind=SOURCE_KIND):
    require(source_kind==SOURCE_KIND and kind=='diagnostic','Only the fixed derived-scalar diagnostic is admitted')
    require(version=='v20','Only frozen Attachment V20 ancestry is admitted')
    require(Path(demo).resolve()==DERIVED.resolve() and str(demo_sha).upper()==DERIVED_SHA,
            'Derived demo path/hash must be exact F812 output')
    require(Path(schedule).resolve()==SCHEDULE.resolve() and sha(SCHEDULE)==SCHEDULE_SHA,
            'Capture schedule must be the pinned two-repeat 1549 AWP schedule')
    require(Path(proof).resolve()==PROOF.resolve() and str(proof_sha).upper()==PROOF_SHA,
            'Parent proof must remain the original 8D278 proof')
    verify_recovery_inputs(manifest_path,manifest_sha)
    derivation=verify_derivation()
    # Recompute the parent plan only against its original candidate and proof.
    # During V3 execution, its V1.prepare hook is deliberately replaced with
    # this wrapper. Temporarily restore the frozen V1 implementation only while
    # recomputing the base plan, then restore V3's hook for its normal caller.
    v2,_,_=v3.modules();v1,_=v2._modules();old_v1_prepare=v1.prepare
    v1.prepare=ORIGINAL_V1_PREPARE
    try:
        plan=ORIGINAL_V3_PREPARE(base,verifier,version,manifest_path,manifest_sha,out,
                                 BASE,BASE_SHA,SCHEDULE,'diagnostic',PROOF,PROOF_SHA,'standard')
    finally:
        v1.prepare=old_v1_prepare
    require(plan.get('candidate')==str(BASE.resolve()) and plan.get('candidate_sha256')==BASE_SHA,
            'Manifest V3 did not bind the original 8D278 candidate')
    ctx=plan.get('recovery_context_admission',{})
    require(ctx.get('expected_nvidia_event_record_id')==76277 and ctx.get('execution_allowed') is True,
            'Current V3 recovery context was not applied')
    require(plan.get('startup_claimed_tick_contract')==[0,1], 'V3 plan lost startup tick 0/1 contract')
    require(plan.get('root_only_metric_sha256')=='4ADD0B96732825ECD5E327204042A4AE3A793499D9CAC40015C28E30D38E0639'
            and plan.get('root_only_physical_acceptance') is False,
            'V3 named-root diagnostic qualifier is missing')
    plan.update(source_kind=SOURCE_KIND,candidate=str(DERIVED.resolve()),candidate_sha256=DERIVED_SHA,
                derived_scalar_admission=derivation,
                derived_scalar_parent={'candidate':str(BASE.resolve()),'candidate_sha256':BASE_SHA,
                    'proof':str(PROOF.resolve()),'proof_sha256':PROOF_SHA,
                    'proof_scope':'Original 8D278 candidate only; never copied to F812'},
                native_success_inherited=False,full_noimage_validation_passed=False,acceptance=False)
    # Preserve V3's manifest schema and every V3 startup/root-only/recovery guard.
    plan['pins'][str(DERIVED.resolve())]=DERIVED_SHA
    plan['pins'][str(Path(__file__).resolve())]=sha(__file__)
    for p,h in ((AUDIT,AUDIT_SHA),(AUDIT_SCRIPT,AUDIT_SCRIPT_SHA),(RAW_AUDIT,RAW_AUDIT_SHA),
                (RAW_AUDIT_SCRIPT,RAW_AUDIT_SCRIPT_SHA),(WRITE_SCHEDULE,WRITE_SCHEDULE_SHA),
                (SCHEDULE_WRITER,SCHEDULE_WRITER_SHA),(WRITER_TRANSCRIPT,WRITER_TRANSCRIPT_SHA)):
        plan['pins'][str(p.resolve())]=h
    return plan

def execute(plan_path,plan_sha,manifest_path,manifest_sha):
    require(sha(plan_path)==str(plan_sha).upper(),'Reviewed derived-scalar plan hash mismatch')
    verify_recovery_inputs(manifest_path,manifest_sha)
    plan=json.loads(Path(plan_path).read_text(encoding='utf-8-sig'))
    require(plan.get('schema')==PLAN_SCHEMA and plan.get('kind')=='diagnostic'
            and plan.get('source_kind')==SOURCE_KIND,'Wrong manifest-bound derived-scalar plan')
    require(plan.get('candidate')==str(DERIVED.resolve()) and plan.get('candidate_sha256')==DERIVED_SHA,
            'Plan candidate differs from F812')
    require(plan.get('derived_scalar_parent',{}).get('candidate_sha256')==BASE_SHA
            and plan['derived_scalar_parent'].get('proof_sha256')==PROOF_SHA,
            'Original 8D278 proof ancestry differs')
    require(plan.get('recovery_context_admission',{}).get('expected_nvidia_event_record_id')==76277,
            'Plan does not bind current event76277 context')
    require(plan.get('startup_claimed_tick_contract')==[0,1]
            and plan.get('root_only_physical_acceptance') is False,
            'Plan lost V3 startup/root-only constraints')
    require(plan.get('acceptance') is False and plan.get('full_noimage_validation_passed') is False
            and plan.get('native_success_inherited') is False,'Derived plan overclaims native validation')
    require(plan.get('pins') and all(sha(p)==h for p,h in plan['pins'].items()),'A reviewed plan input changed')
    old_prepare=v3.prepare
    v3.prepare=prepare
    try:
        return v3._execute(plan_path,plan_sha,manifest_path,manifest_sha)
    finally:
        v3.prepare=old_prepare

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--recovery-manifest',type=Path,required=True);ap.add_argument('--recovery-manifest-sha256',required=True)
    ap.add_argument('--plan',type=Path,required=True);ap.add_argument('--plan-sha256')
    ap.add_argument('--out',type=Path);ap.add_argument('--demo',type=Path);ap.add_argument('--demo-sha256')
    ap.add_argument('--schedule',type=Path);ap.add_argument('--kind',choices=['diagnostic'])
    ap.add_argument('--proof',type=Path);ap.add_argument('--proof-sha256');ap.add_argument('--execute',action='store_true')
    a=ap.parse_args()
    if a.execute:
        require(type(a.plan_sha256) is str and len(a.plan_sha256)==64,'Reviewed plan SHA required')
        execute(a.plan,a.plan_sha256,a.recovery_manifest,a.recovery_manifest_sha256)
    else:
        require(all([a.out,a.demo,a.demo_sha256,a.schedule,a.kind,a.proof,a.proof_sha256]),'Explicit derived prepare inputs required')
        base,verifier,*_=v3.load_base('v20')
        v2,_,_=v3.modules();v1,_=v2._modules();v1.bind(base,verifier,a.recovery_manifest,a.recovery_manifest_sha256)
        result=prepare(base,verifier,'v20',a.recovery_manifest,a.recovery_manifest_sha256,a.out,a.demo,a.demo_sha256,
                       a.schedule,a.kind,a.proof,a.proof_sha256,SOURCE_KIND)
        if a.plan.exists(): raise FileExistsError('Refusing to overwrite prepared plan')
        a.plan.parent.mkdir(parents=True,exist_ok=True)
        a.plan.write_text(json.dumps(result,indent=2,allow_nan=False)+'\n',encoding='utf-8')
        print(json.dumps({'plan':str(a.plan.resolve()),'sha256':sha(a.plan),'native_execution':False,'acceptance':False}))
if __name__=='__main__':main()
