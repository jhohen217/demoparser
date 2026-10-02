"""Attachment diagnostic plan/execute adapter for one audited AWP sequence A/B.

The V20 binding proof is recomputed against the original 8D278 candidate only.
F812 is admitted only by its immutable one-field conversion audit; no copied
native-success or acceptance flags are created.
"""
from __future__ import annotations
import argparse, hashlib, importlib.util, json, sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=Path(r'C:\demoparser\DemoWriter')
V20=HERE/'run_named_weapon_attachment_14188_v20.py'
V20_SHA='9F8649B6643B38548122064CA928F960C17C4C94A54C91F6302FA5887273A503'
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
PLAN_SCHEMA='named-weapon-attachment-derived-scalar-plan.14188.v1'
SOURCE_KIND='derived_scalar_diagnostic'

def sha(p:Path)->str:return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def require(ok:bool,msg:str):
    if not ok: raise ValueError(msg)
def load(p:Path,name:str):
    spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);sys.modules[name]=m;spec.loader.exec_module(m);return m

v20=load(V20,'attachment_v20_derived_scalar_parent')
ORIGINAL_V20_PREPARE=v20.prepare

def verify_derivation():
    expected={BASE:BASE_SHA,DERIVED:DERIVED_SHA,PROOF:PROOF_SHA,SCHEDULE:SCHEDULE_SHA,WRITE_SCHEDULE:WRITE_SCHEDULE_SHA,AUDIT:AUDIT_SHA,
              AUDIT_SCRIPT:AUDIT_SCRIPT_SHA,RAW_AUDIT:RAW_AUDIT_SHA,SCHEDULE_WRITER:SCHEDULE_WRITER_SHA,
              WRITER_TRANSCRIPT:WRITER_TRANSCRIPT_SHA}
    for p,h in expected.items(): require(p.is_file() and sha(p)==h,f'Derivation input pin changed: {p}')
    report=json.loads(AUDIT.read_text(encoding='utf-8-sig'))
    require(report.get('schema')=='awp-sequence-one-field-ab-offline-audit.v1' and report.get('status')=='PASS'
            and report.get('acceptance') is not True,'Scalar derivation audit is not a passing diagnostic report')
    require(report.get('base_sha256_matches_pinned_current_candidate') is True
            and report['artifacts']['base_demo']['sha256'].upper()==BASE_SHA
            and report['artifacts']['diagnostic_demo']['sha256'].upper()==DERIVED_SHA,
            'Derivation report does not bind base/output demos')
    require(report.get('schedule_scope_verified')=={'writes':2,'entity_index':574,'class_id':184,'serial':483,
            'field_path':[4,9],'ticks':[1549,1550],'writes_type':'u64','restore_value':5},
            'Derivation schedule scope differs')
    require(report.get('sequence_values_by_tick')=={'1548':'U64(5)','1549':'U64(1)','1550':'U64(5)'},
            'Sequence field readback differs')
    diff=report.get('differences');require(type(diff) is list and len(diff)==1 and diff[0].get('field_path')==[4,9]
            and diff[0].get('field_name')=='CWeaponAWP.CBodyComponentBaseAnimGraph.m_hSequence'
            and diff[0].get('values_by_tick')=={'1548':'U64(5)','1549':'U64(1)','1550':'U64(5)'},
            'Other resident AWP fields changed')
    raw=json.loads(RAW_AUDIT.read_text(encoding='utf-8-sig'))
    require(raw.get('schema')=='awp-sequence-one-field-raw-frame-message-delta.v1' and raw.get('status')=='PASS'
            and raw.get('base_sha256')==BASE_SHA and raw.get('derived_sha256')==DERIVED_SHA
            and raw.get('changed_outer_frame_ticks')==[1549,1550]
            and raw.get('all_other_outer_frames_byte_identical') is True
            and raw.get('all_nonentity_network_messages_byte_identical') is True,
            'Raw frame/message derivation proof differs')
    tx=json.loads(WRITER_TRANSCRIPT.read_text(encoding='utf-8-sig'))
    require(tx.get('writer_exit_code')==0 and tx.get('base_sha256')==BASE_SHA and tx.get('output_sha256')==DERIVED_SHA
            and tx.get('schedule_sha256')==WRITE_SCHEDULE_SHA and 'applied 2 scheduled entity-field writes' in tx.get('writer_stdout',''),
            'Writer transcript does not document exact two-write derivation')
    schedule=json.loads(WRITE_SCHEDULE.read_text(encoding='utf-8-sig'))
    require(schedule=={'writes':[
      {'serial':483,'tick':1549,'value':{'value':1,'type':'u64'},'class_id':184,'entity_index':574,'field_path':[4,9]},
      {'serial':483,'tick':1550,'value':{'value':5,'type':'u64'},'class_id':184,'entity_index':574,'field_path':[4,9]}]},
      'Schedule contains an extra or changed write')
    return {'schema':'derived-scalar-field-audit-admission.14188.v1','base_demo':str(BASE),'base_demo_sha256':BASE_SHA,
            'derived_demo':str(DERIVED),'derived_demo_sha256':DERIVED_SHA,'audit_report':str(AUDIT),'audit_report_sha256':AUDIT_SHA,
            'raw_frame_message_report':str(RAW_AUDIT),'raw_frame_message_report_sha256':RAW_AUDIT_SHA,
            'changed_field':{'entity_id':574,'class_id':184,'serial':483,'path':[4,9],
                'name':'CWeaponAWP.CBodyComponentBaseAnimGraph.m_hSequence','values_by_tick':{'1548':'U64(5)','1549':'U64(1)','1550':'U64(5)'}},
            'schedule_write_count':2,'all_other_outer_frames_byte_identical':True,
            'all_nonentity_network_messages_byte_identical':True,'native_success_inherited':False,'acceptance':False}

def prepare(out,demo,pin,schedule,kind,proof,proof_sha,source_kind=SOURCE_KIND):
    require(source_kind==SOURCE_KIND and kind=='diagnostic','Only the fixed derived-scalar diagnostic scope is admitted')
    require(Path(demo).resolve()==DERIVED.resolve() and pin.upper()==DERIVED_SHA,'Derived demo path/hash must be the exact F812 output')
    require(Path(schedule).resolve()==SCHEDULE.resolve() and sha(SCHEDULE)==SCHEDULE_SHA,'Schedule must be the pinned all-five-weapon/two-repeat 1549 sample')
    require(Path(proof).resolve()==PROOF.resolve() and proof_sha.upper()==PROOF_SHA,'Parent proof must remain the original 8D278 proof')
    derivation=verify_derivation()
    # Delegate original native/diagnostic binding only with its actual candidate.
    base_plan=ORIGINAL_V20_PREPARE(out,BASE,BASE_SHA,SCHEDULE,'diagnostic',PROOF,PROOF_SHA,'standard')
    require(base_plan.get('candidate_sha256')==BASE_SHA and base_plan.get('candidate')==str(BASE),
            'Parent adapter did not bind the original candidate')
    plan=dict(base_plan)
    plan.update(schema=PLAN_SCHEMA,source_kind=SOURCE_KIND,candidate=str(DERIVED),candidate_sha256=DERIVED_SHA,
                derived_scalar_admission=derivation,derived_scalar_parent={'candidate':str(BASE),'candidate_sha256':BASE_SHA,
                'proof':str(PROOF),'proof_sha256':PROOF_SHA,'proof_scope':'Original 8D278 candidate only; not copied to F812'})
    # V20's plan has no top-level diagnostic_admission field; its binding is
    # represented by the candidate/proof/schedule fields and pinned inputs.
    # Keep that original plan shape intact and state the limited parent scope
    # only in our explicit derived_scalar_parent receipt above.
    plan['full_noimage_validation_passed']=False
    plan['native_success_inherited']=False
    plan['acceptance']=False
    plan['pins'][str(DERIVED)]=DERIVED_SHA
    plan['pins'][str(Path(__file__).resolve())]=sha(Path(__file__).resolve())
    for p in (AUDIT,AUDIT_SCRIPT,RAW_AUDIT,RAW_AUDIT_SCRIPT,SCHEDULE_WRITER,WRITER_TRANSCRIPT,SCHEDULE,WRITE_SCHEDULE):
        plan['pins'][str(p.resolve())]=sha(p)
    plan['pins'][str(V20.resolve())]=V20_SHA
    return plan

def execute(plan_path,plan_sha):
    # V20's unchanged execute path re-runs this V21 prepare hook before external action.
    v20.prepare=prepare
    return v20.execute(plan_path,plan_sha)

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--plan',type=Path,required=True);ap.add_argument('--out',type=Path)
    ap.add_argument('--demo',type=Path);ap.add_argument('--demo-sha256');ap.add_argument('--schedule',type=Path)
    ap.add_argument('--kind',choices=['diagnostic']);ap.add_argument('--source-kind',choices=[SOURCE_KIND],default=SOURCE_KIND)
    ap.add_argument('--proof',type=Path);ap.add_argument('--proof-sha256');ap.add_argument('--execute',action='store_true');ap.add_argument('--plan-sha256')
    a=ap.parse_args()
    if a.execute:
        require(type(a.plan_sha256) is str and len(a.plan_sha256)==64,'Saved plan SHA required');execute(a.plan,a.plan_sha256)
    else:
        require(all([a.out,a.demo,a.demo_sha256,a.schedule,a.kind,a.proof,a.proof_sha256]),'Explicit derived prepare inputs required')
        plan=prepare(a.out,a.demo,a.demo_sha256,a.schedule,a.kind,a.proof,a.proof_sha256,a.source_kind)
        v20.write(a.plan,plan);print(json.dumps({'plan':str(a.plan),'sha256':sha(a.plan),'native_execution':False,'acceptance':False}))
if __name__=='__main__':main()

