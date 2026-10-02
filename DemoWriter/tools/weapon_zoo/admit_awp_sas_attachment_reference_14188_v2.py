"""Exact V6 reference diagnostic admission with runtime RTTI namespace kept distinct."""
from __future__ import annotations
import hashlib, importlib.util, json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
SOURCE=ROOT/'tools/weapon_zoo/admit_awp_sas_reference_diagnostic_14188_v1.py'
SOURCE_SHA='1B56E9C85491A75757BA819449DF476AEDF235EBE027F4B69FD3644D3E04D1E9'
PROOF=ROOT/'reports/build-transition-14188-20261001/awp-sas-v4-reference-audit/genuine-recording-diagnostic-v5/genuine-recording-diagnostic-source-proof.json'
PROOF_SHA='4F79FBFEADEBF5284BEDEAB0A5694E8C4E91DBA7206BC86557492478C1BB3687'
SCHEDULE=ROOT/'reports/build-transition-14188-20261001/awp-sas-v4-reference-audit/genuine-recording-diagnostic-v6/awp-sas-recorded-reference-schedule-v6.json'
SCHEDULE_SHA='FE1692A2601E0C5AF39590F52FDFD2D06448C7A0C4D54B9B26A5ECFCA1F46EAA'
DEMO_SHA='100C1FF95DB3CEEA213B561EBA7AD093D51974709E4008F5E4004C2E5EF506E5'
def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()
def require(ok,msg):
    if not ok: raise ValueError(msg)
def verify(demo,demo_sha256,proof_path,proof_sha256,schedule_path,schedule_sha256):
    require(sha(SOURCE)==SOURCE_SHA,'Source verifier changed')
    require(Path(proof_path).resolve()==PROOF.resolve() and proof_sha256.upper()==PROOF_SHA and sha(proof_path)==PROOF_SHA,'Source proof pin differs')
    require(Path(schedule_path).resolve()==SCHEDULE.resolve() and schedule_sha256.upper()==SCHEDULE_SHA and sha(schedule_path)==SCHEDULE_SHA,'V6 schedule pin differs')
    spec=importlib.util.spec_from_file_location('awp_sas_source_proof_exact_v6',SOURCE); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    expected_proof,_,source_pins=m.verify_reference(); supplied=json.loads(Path(proof_path).read_text(encoding='utf-8'))
    require(supplied==expected_proof,'Proof differs from fresh source audit')
    require(demo_sha256.upper()==DEMO_SHA and Path(demo).resolve()==m.DEMO.resolve() and sha(demo)==DEMO_SHA,'Reference DEM differs')
    expected=m.build_schedule(PROOF,PROOF_SHA); expected['schema']='named-weapon-attachment-schedule.14188.v6'
    row=expected['samples'][0]; row['label']='AwpSasRef1300'; row['geometry_key']='AwpSasRef1300'; row['active_rtti']=supplied['native_expectation']['active_class']
    actual=json.loads(Path(schedule_path).read_text(encoding='utf-8'))
    require(actual==expected,'V6 schedule is not exact source schedule plus approved native RTTI/label projection')
    require(supplied['recorded_source_actor']['entity_index']==421 and supplied['recorded_source_actor']['source_model_path']=='agents/models/ctm_sas/ctm_sas.vmdl','Recorded actor reference differs')
    require(supplied['native_expectation']['active_class']=='.?AVC_Knife@@','Native knife RTTI source pin differs')
    require(supplied['recorded_source_actor'].get('source_full_handle')==3621285 and supplied['recorded_source_actor'].get('runtime_live_handle_equivalence') is False,'Recorded fullhandle namespace was conflated')
    require(supplied['scope']['diagnostic_only'] is True and supplied['scope']['acceptance'] is False and supplied['capture_lifecycle']['original_result_status']=='failed_or_unqualified','Diagnostic-only failure provenance missing')
    return {'schema':'awp-sas-source-reference-admission.14188.v2','source_proof_path':str(PROOF),'source_proof_sha256':PROOF_SHA,'schedule_path':str(SCHEDULE),'schedule_sha256':SCHEDULE_SHA,'source_pin_count':len(source_pins),'recorded_source_actor_index':421,'recorded_handle_namespace':'SourceTV/DEM only; never copied into runtime identity','recorded_knife_class':'CKnife','runtime_knife_rtti':'.?AVC_Knife@@','diagnostic_only':True,'acceptance':False,'pose_or_visibility_accepted':False}
