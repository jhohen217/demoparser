import hashlib, importlib.util, json, tempfile, unittest
from pathlib import Path
ROOT=Path(r'C:\\demoparser\\DemoWriter')
ADAPTER=ROOT/'tools/weapon_zoo/run_named_attachment_with_recovery_manifest_14188_v1.py'
MANIFEST_HIST=ROOT/'reports/build-transition-14188-20261001/clean-recovery-diagnostic-manifest-v1/manifest-event76274-historical.json'
MANIFEST=ROOT/'reports/build-transition-14188-20261001/clean-recovery-diagnostic-manifest-v1/manifest-event76277-current.json'
HERE=ROOT/'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1'
def load(p,n):
 s=importlib.util.spec_from_file_location(n,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def digest(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
class RecoveryManifestCallerTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.adapter=load(ADAPTER,'attachment_manifest_adapter_tests')
 def _prepared(self,version,tmp,manifest=MANIFEST):
  base,verifier,*_=self.adapter.load_base(version)
  old='attachment19-awp-sas-reference-plan-v1.json' if version=='v19' else 'attachment20-candidate-plan-v1.json'
  q=json.loads((HERE/old).read_text())
  return base,verifier,self.adapter.prepare(base,verifier,version,manifest,digest(manifest),ROOT/f'.scratch/test-{version}-{tmp}',Path(q['candidate']),q['candidate_sha256'],Path(q['schedule']),q['kind'],Path(q['proof']),q['proof_sha256'],q.get('source_kind','standard'))
 def test_real_manifest_is_historical_only_and_keeps_health_scope_separate(self):
  a=self.adapter.load_base('v19')[1].verify_manifest(MANIFEST,digest(MANIFEST))
  self.assertTrue(a['diagnostic_control_context_qualified']);self.assertTrue(a['execution_allowed']);self.assertFalse(a['gpu_health_or_visibility_qualified']);self.assertFalse(a['native_acceptance']);self.assertEqual(a['expected_nvidia_event_record_id'],76277)
  old=self.adapter.load_base('v19')[1].verify_manifest(MANIFEST_HIST,digest(MANIFEST_HIST));self.assertFalse(old['execution_allowed']);self.assertEqual(old['expected_nvidia_event_record_id'],76274)
 def test_both_frozen_callers_prepare_with_manifest_bound_30fps_contract(self):
  for version in ('v19','v20'):
   base,_,p=self._prepared(version,'contract')
   self.assertEqual(p['requested_launch_contract']['fps_max'],30);self.assertEqual(p['requested_launch_contract']['width'],1280);self.assertEqual(p['requested_launch_contract']['height'],720)
   self.assertTrue(p['execution_allowed_by_manifest']);self.assertEqual(p['recovery_context_admission']['expected_nvidia_event_record_id'],76277)
   self.assertEqual(str(base.simple.CENSUS),p['effective_census_path'])
   self.assertEqual(p['pins'][p['effective_census_path']],p['effective_census_sha256'])
   self.assertIn(p['recovery_manifest_path'],p['pins']);self.assertIn(p['manifest_adapter_path'],p['pins'])
 def test_specialization_is_single_event_guard_and_only_uses_manifest_event_id(self):
  for version in ('v19','v20'):
   base,_,path,pin,adapted=self.adapter.load_base(version)
   raw=path.read_text();self.assertEqual(raw.count("record_id']==76139"),1)
   self.assertNotIn('76139',base.execute.__code__.co_consts)
   self.assertEqual(base._base_prepare_for_recovery.__name__,'prepare')
   self.assertEqual(pin,digest(path));self.assertEqual(len(adapted),64)
 def test_disabled_manifest_refuses_before_base_execute_or_external_work(self):
  base,_,p=self._prepared('v20','blocked',MANIFEST_HIST)
  with tempfile.TemporaryDirectory() as td:
   plan=Path(td)/'plan.json';plan.write_text(json.dumps(p),encoding='utf-8');called=[];old=base.execute
   base.execute=lambda *a:called.append(a)
   try:
    with self.assertRaisesRegex(ValueError,'historical or execution-disabled'):
     self.adapter.execute(plan,digest(plan),MANIFEST_HIST,digest(MANIFEST_HIST))
    self.assertEqual(called,[])
   finally:base.execute=old
 def test_wrong_manifest_hash_and_plan_manifest_swap_fail_closed(self):
  verifier=self.adapter.load_base('v19')[1]
  with self.assertRaisesRegex(ValueError,'manifest missing or SHA256 mismatch'):verifier.verify_manifest(MANIFEST,'0'*64)
  _,_,p=self._prepared('v19','swap')
  with tempfile.TemporaryDirectory() as td:
   plan=Path(td)/'p.json';plan.write_text(json.dumps(p),encoding='utf-8')
   with self.assertRaisesRegex(ValueError,'Execution manifest differs'):
    self.adapter.execute(plan,digest(plan),MANIFEST_HIST,digest(MANIFEST_HIST))
if __name__=='__main__':unittest.main(verbosity=2)

